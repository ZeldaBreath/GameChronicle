"""Online Professional Game Review & Community Consensus Retriever.

Fetches grounded external game-critique material (zero API key required) to complement
local screenshots & play sessions — covering dimensions static screenshots cannot show:
combat feel / controls, core systems, level pacing, sound/music, critic consensus & flaws.

Sources (queried concurrently with graceful timeouts & 7-day disk cache):
1. Wikipedia (zh-cn & en): Gameplay / Combat systems + Reception (IGN/Famitsu/GameSpot/Metacritic)
2. Bangumi v0 Subject Details: score, rank, rating histogram, staff/developer, top community tags, summary
3. Steam Store + High-Voted Reviews (best-effort when appid/PC title is reachable): Metacritic, approval %, top long reviews
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import httpx

from app import ai_service, cover_fetcher, db
from app.config import DATA_DIR

_UA = "GameChronicle/1.0 (https://github.com/ZeldaBreath/GameChronicle)"
_CACHE_FILE = DATA_DIR / "review_research_cache.json"
_CACHE_TTL_SEC = 7 * 86400
_CACHE_LOCK = threading.Lock()

_WIKI_GAMEPLAY_KEYS = (
    "gameplay", "combat", "mechanics", "battle", "system",
    "玩法", "游戏系统", "遊戲系統", "游戏玩法", "遊戲玩法", "系统", "系統", "战斗", "戰鬥", "操作",
)
_WIKI_RECEPTION_KEYS = (
    "reception", "critical", "review", "legacy", "accolades",
    "评价", "評價", "反响", "反響", "评论", "評論", "媒体", "媒體", "业界", "業界", "获奖", "獲獎",
)


def _load_cache() -> dict[str, Any]:
    with _CACHE_LOCK:
        if not _CACHE_FILE.exists():
            return {}
        try:
            data = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


def _save_cache(cache: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        tmp_p: Path | None = None
        try:
            _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            # Keep most recent 120 entries so the file stays compact
            if len(cache) > 120:
                ordered = sorted(cache.items(), key=lambda kv: float((kv[1] or {}).get("fetched_at") or 0), reverse=True)
                cache = dict(ordered[:120])
            tmp_p = _CACHE_FILE.parent / f".{_CACHE_FILE.name}.{secrets.token_hex(4)}.tmp"
            tmp_p.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_p, _CACHE_FILE)
            tmp_p = None
        except Exception:
            pass
        finally:
            if tmp_p is not None:
                try:
                    tmp_p.unlink(missing_ok=True)
                except Exception:
                    pass


def _build_client(timeout: float = 7.5) -> httpx.Client:
    proxy = ai_service._normalize_proxy_url(db.get_all_settings().get("ai_proxy"))
    kw: dict[str, Any] = {
        "timeout": timeout,
        "follow_redirects": True,
        "headers": {"User-Agent": _UA},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


def _trim_text(text: str, limit: int) -> str:
    s = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for sep in ("。", ". ", "\n"):
        idx = cut.rfind(sep)
        if idx >= int(limit * 0.65):
            return cut[: idx + len(sep)].strip()
    return cut.strip() + "..."


def _fetch_bangumi_dossier(game_name: str, sub_platform: str = "") -> dict[str, Any]:
    """Fetch Bangumi v0 subject details (score, rank, tags, staff, summary, orig_title)."""
    cleaned = cover_fetcher._clean_search_name(game_name)
    if not cleaned:
        return {}
    try:
        with _build_client(timeout=7.0) as client:
            # Reuse our platform-aware Bangumi search logic to avoid wrong-console matches
            target_tags = cover_fetcher._BANGUMI_PLATFORM_TAGS.get(sub_platform, []) if sub_platform else []
            target_lower = {t.lower() for t in target_tags}
            candidates: list[tuple[float, dict[str, Any]]] = []

            def _probe(body: dict[str, Any], forced_match: bool) -> None:
                r = client.post("https://api.bgm.tv/v0/search/subjects?limit=6", json=body, timeout=6.5)
                if r.status_code != 200:
                    return
                for it in (r.json() or {}).get("data") or []:
                    cn = str(it.get("name_cn") or "").strip()
                    orig = str(it.get("name") or "").strip()
                    sc = max(cover_fetcher._match_score(cleaned, cn), cover_fetcher._match_score(cleaned, orig))
                    if sc < 0.50:
                        continue
                    item_plats = {p.lower() for p in cover_fetcher._extract_bgm_platform_tags(it)}
                    if target_lower:
                        if forced_match or (item_plats & target_lower):
                            sc = min(1.0, sc + 0.10)
                        elif item_plats:
                            continue  # Reject conflicting console
                    candidates.append((sc, it))

            if target_tags:
                _probe({"keyword": cleaned, "filter": {"type": [4], "meta_tags": [target_tags[0]]}}, forced_match=True)
            if not any(sc >= 0.72 for sc, _ in candidates):
                _probe({"keyword": cleaned, "filter": {"type": [4]}}, forced_match=False)

            if not candidates:
                return {}
            candidates.sort(key=lambda x: x[0], reverse=True)
            best_sc, best_it = candidates[0]
            if best_sc < 0.56:
                return {}
            sid = int(best_it.get("id") or 0)
            if not sid:
                return {}

            r_det = client.get(f"https://api.bgm.tv/v0/subjects/{sid}", timeout=6.5)
            det = r_det.json() if r_det.status_code == 200 else best_it

            rating = det.get("rating") or {}
            score = rating.get("score")
            total = int(rating.get("total") or 0)
            rank = rating.get("rank")
            tags = [
                f"{t.get('name')}({t.get('count')})"
                for t in (det.get("tags") or [])[:12]
                if isinstance(t, dict) and t.get("name")
            ]

            # Extract key infobox credits (开发/发行/导演/音乐/游戏类型/平台) + English alias for EN Wikipedia bridge
            info_pick: list[str] = []
            en_aliases: list[str] = []
            want_keys = ("开发", "发行", "游戏类型", "平台", "导演", "监督", "剧本", "音乐", "美术", "制作人")
            for ib in (det.get("infobox") or []):
                if not isinstance(ib, dict):
                    continue
                k = str(ib.get("key") or "").strip()
                val = ib.get("value")
                if "别名" in k:
                    vals = [str(x.get("v") or "").strip() for x in val if isinstance(x, dict)] if isinstance(val, list) else [str(val or "").strip()]
                    for av in vals:
                        if av and re.search(r"[A-Za-z]{3,}", av) and not re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", av):
                            en_aliases.append(av)
                    continue
                if not any(wk in k for wk in want_keys):
                    continue
                if isinstance(val, list):
                    vtxt = " / ".join(str(x.get("v") or "") for x in val if isinstance(x, dict) and x.get("v"))
                else:
                    vtxt = str(val or "").strip()
                if vtxt:
                    info_pick.append(f"{k}：{vtxt[:80]}")

            return {
                "source": "Bangumi",
                "title_cn": str(det.get("name_cn") or "").strip(),
                "title_orig": str(det.get("name") or "").strip(),
                "en_aliases": en_aliases[:3],
                "date": str(det.get("date") or "").strip(),
                "score": score,
                "votes": total,
                "rank": rank,
                "tags": tags,
                "infobox": info_pick[:8],
                "summary": _trim_text(str(det.get("summary") or ""), 450),
            }
    except Exception:
        return {}


def _fetch_wikipedia_section_dossier(query: str, lang: str = "zh") -> dict[str, Any]:
    """Search Wikipedia (zh-cn or en) and extract Lead + Gameplay + Reception sections."""
    q = (query or "").strip()
    if not q or len(q) < 2:
        return {}
    try:
        with _build_client(timeout=7.5) as client:
            api = f"https://{lang}.wikipedia.org/w/api.php"
            # Search with game context first, fall back to plain title
            search_queries = [q]
            if lang == "en" and "video game" not in q.lower():
                search_queries = [f"{q} video game", q]
            elif lang == "zh" and "游戏" not in q:
                search_queries = [q, f"{q} 游戏"]

            chosen_title = ""
            for sq in search_queries:
                params: dict[str, Any] = {
                    "action": "query",
                    "list": "search",
                    "srsearch": sq,
                    "srlimit": 5,
                    "format": "json",
                }
                if lang == "zh":
                    params["variant"] = "zh-cn"
                rs = client.get(api, params=params, timeout=6.5)
                if rs.status_code != 200:
                    continue
                hits = (rs.json().get("query") or {}).get("search") or []
                for h in hits:
                    ht = str(h.get("title") or "").strip()
                    snip = re.sub(r"<[^>]+>", "", str(h.get("snippet") or "")).lower()
                    # Strip parenthetical disambiguator like "(video game)" / "(电子游戏)" when scoring title
                    ht_base = re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", ht).strip()
                    sc = cover_fetcher._match_score(q, ht_base)
                    is_game_hint = any(
                        k in (ht.lower() + " " + snip)
                        for k in (
                            "video game", "gameplay", "playstation", "nintendo", "dreamcast", "saturn",
                            "xbox", "steam", "rpg", "action", "platformer", "developer",
                            "电子游戏", "電子遊戲", "游戏", "遊戲", "动作角色扮演", "任天堂", "索尼", "世嘉", "发行的", "开发的", "玩法",
                        )
                    )
                    if sc >= 0.62 and is_game_hint:
                        chosen_title = ht
                        break
                    if sc >= 0.85 and not any(bad in ht.lower() for bad in ("电影", "动画", "漫画", "film", "movie", "anime", "manga", "tv series", "novel")):
                        chosen_title = ht
                        break
                if chosen_title:
                    break

            if not chosen_title:
                return {}

            eparams: dict[str, Any] = {
                "action": "query",
                "prop": "extracts|langlinks",
                "explaintext": 1,
                "lllang": "en",
                "titles": chosen_title,
                "format": "json",
            }
            if lang == "zh":
                eparams["variant"] = "zh-cn"
            rt = client.get(api, params=eparams, timeout=7.5)
            if rt.status_code != 200:
                return {}
            pages = (rt.json().get("query") or {}).get("pages") or {}
            page_obj = next(iter(pages.values()), {})
            extract = str(page_obj.get("extract") or "").strip()
            if not extract:
                return {}
            en_link = ""
            for ll in (page_obj.get("langlinks") or []):
                if isinstance(ll, dict) and ll.get("lang") == "en" and ll.get("*"):
                    en_link = str(ll["*"]).strip()
                    break

            parts = re.split(r"(?m)^==\s*([^=]+?)\s*==\s*$", extract)
            lead = _trim_text(parts[0], 420)
            gameplay_chunks: list[str] = []
            reception_chunks: list[str] = []

            for i in range(1, len(parts) - 1, 2):
                heading = parts[i].strip()
                hl = heading.lower()
                body = parts[i + 1].strip()
                if not body:
                    continue
                if any(k in hl for k in _WIKI_GAMEPLAY_KEYS):
                    gameplay_chunks.append(body)
                elif any(k in hl for k in _WIKI_RECEPTION_KEYS):
                    reception_chunks.append(body)

            gameplay = _trim_text("\n".join(gameplay_chunks), 1150) if gameplay_chunks else ""
            reception = _trim_text("\n".join(reception_chunks), 1400) if reception_chunks else ""
            if not lead and not gameplay and not reception:
                return {}

            return {
                "source": "中文维基百科" if lang == "zh" else "English Wikipedia",
                "title": chosen_title,
                "en_title": en_link,
                "lead": lead,
                "gameplay": gameplay,
                "reception": reception,
            }
    except Exception:
        return {}


def _fetch_steam_reviews_dossier(steam_appid: str) -> dict[str, Any]:
    """Best-effort fetch of Steam Metacritic score, approval summary, and top helpful long reviews."""
    aid = str(steam_appid or "").strip()
    if not aid or not aid.isdigit():
        return {}
    out: dict[str, Any] = {}
    try:
        with _build_client(timeout=4.5) as client:
            try:
                rd = client.get(
                    "https://store.steampowered.com/api/appdetails",
                    params={"appids": aid, "l": "schinese"},
                    timeout=4.0,
                )
                if rd.status_code == 200:
                    entry = (rd.json() or {}).get(aid) or {}
                    if entry.get("success") and isinstance(entry.get("data"), dict):
                        d = entry["data"]
                        mc = d.get("metacritic") or {}
                        if mc.get("score"):
                            out["metacritic_score"] = int(mc["score"])
                        short_desc = str(d.get("short_description") or "").strip()
                        if short_desc:
                            out["short_description"] = _trim_text(short_desc, 260)
            except Exception:
                pass

            for lang in ("schinese", "english"):
                try:
                    rr = client.get(
                        f"https://store.steampowered.com/appreviews/{aid}",
                        params={
                            "json": 1,
                            "language": lang,
                            "filter": "all",
                            "num_per_page": 8,
                            "day_range": 365,
                            "purchase_type": "all",
                        },
                        timeout=4.5,
                    )
                    if rr.status_code != 200:
                        continue
                    data = rr.json() or {}
                    qs = data.get("query_summary") or {}
                    tot = int(qs.get("total_reviews") or 0)
                    pos = int(qs.get("total_positive") or 0)
                    if tot > 0 and "approval_pct" not in out:
                        out["approval_pct"] = round(pos * 100.0 / tot, 1)
                        out["total_reviews"] = tot
                        out["score_desc"] = str(qs.get("review_score_desc") or "")

                    # Pick up to 3 substantive reviews (skip one-liner memes)
                    snippets: list[str] = []
                    for rev in (data.get("reviews") or []):
                        txt = re.sub(r"\[/?[a-z0-9=*_ -]+\]", "", str(rev.get("review") or ""), flags=re.I)
                        txt = re.sub(r"\s+", " ", txt).strip()
                        if len(txt) < 90:
                            continue
                        vote_lbl = "推荐" if rev.get("voted_up") else "不推荐"
                        hrs = round(int((rev.get("author") or {}).get("playtime_forever") or 0) / 60.0, 1)
                        snippets.append(f"[{vote_lbl}·游玩{hrs}h] {_trim_text(txt, 300)}")
                        if len(snippets) >= 3:
                            break
                    if snippets:
                        out["top_reviews"] = snippets
                        break
                except Exception:
                    continue
    except Exception:
        return {}
    if out:
        out["source"] = "Steam 社区与媒体口碑"
    return out


def fetch_game_review_dossier(
    game_name: str,
    platform: str = "",
    sub_platform: str = "",
    steam_appid: str = "",
    editions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fetch & format online professional review consensus (Gameplay/Feel/Reception/Scores) with 7-day cache.

    Returns:
        {
            "dossier_text": str,       # Ready to inject into AI review prompt
            "sources_used": list[str], # Human-readable names of hit sources
            "cached": bool,
        }
    """
    cleaned = cover_fetcher._clean_search_name(game_name)
    if not cleaned:
        return {"dossier_text": "", "sources_used": [], "cached": False}

    ckey_raw = f"{cleaned.lower()}|{platform.lower()}|{sub_platform.lower()}|{steam_appid}"
    ckey = hashlib.sha1(ckey_raw.encode("utf-8")).hexdigest()[:16]
    cache = _load_cache()
    hit = cache.get(ckey)
    if isinstance(hit, dict) and (time.time() - float(hit.get("fetched_at") or 0)) < _CACHE_TTL_SEC:
        return {
            "dossier_text": str(hit.get("dossier_text") or ""),
            "sources_used": list(hit.get("sources_used") or []),
            "cached": True,
        }

    # Build English candidate query (from game name or ROM path) for EN Wikipedia
    en_cands = cover_fetcher._extract_english_rom_candidates(cleaned, editions=editions)
    en_query = en_cands[0] if en_cands else (cleaned if re.search(r"[A-Za-z]{3,}", cleaned) else "")

    bgm_res: dict[str, Any] = {}
    zh_wiki: dict[str, Any] = {}
    en_wiki: dict[str, Any] = {}
    steam_res: dict[str, Any] = {}

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {
            pool.submit(_fetch_bangumi_dossier, cleaned, sub_platform): "bgm",
            pool.submit(_fetch_wikipedia_section_dossier, cleaned, "zh"): "zh_wiki",
        }
        if en_query:
            futs[pool.submit(_fetch_wikipedia_section_dossier, en_query, "en")] = "en_wiki"
        if steam_appid:
            futs[pool.submit(_fetch_steam_reviews_dossier, steam_appid)] = "steam"

        for fut in as_completed(futs):
            tag = futs[fut]
            try:
                val = fut.result() or {}
            except Exception:
                val = {}
            if tag == "bgm":
                bgm_res = val
            elif tag == "zh_wiki":
                zh_wiki = val
            elif tag == "en_wiki":
                en_wiki = val
            elif tag == "steam":
                steam_res = val

    # Bridge: fetch EN Wikipedia via zh_wiki langlink OR Bangumi English alias / orig title!
    # EN Wikipedia typically has the richest IGN / Famitsu / GameSpot / Metacritic Reception & Gameplay sections.
    if not en_wiki:
        en_bridge_cands: list[str] = []
        if zh_wiki.get("en_title"):
            en_bridge_cands.append(str(zh_wiki["en_title"]))
        for al in (bgm_res.get("en_aliases") or []):
            if al not in en_bridge_cands:
                en_bridge_cands.append(al)
        bgm_orig = str(bgm_res.get("title_orig") or "").strip()
        if bgm_orig and re.search(r"[A-Za-z]{3,}", bgm_orig) and bgm_orig not in en_bridge_cands:
            en_bridge_cands.append(bgm_orig)
        for cand_en in en_bridge_cands[:2]:
            en_wiki = _fetch_wikipedia_section_dossier(cand_en, "en")
            if en_wiki:
                break

    # Assemble structured, concise prompt dossier
    sections: list[str] = []
    sources_used: list[str] = []

    if steam_res:
        sources_used.append("Steam 口碑/高赞长评")
        s_lines = ["【Steam 玩家口碑与 Metacritic】"]
        meta_bits: list[str] = []
        if steam_res.get("metacritic_score"):
            meta_bits.append(f"Metacritic 媒体均分：{steam_res['metacritic_score']}/100")
        if steam_res.get("approval_pct") is not None:
            meta_bits.append(
                f"Steam 好评率：{steam_res['approval_pct']}%（{steam_res.get('score_desc') or ''}，共 {steam_res.get('total_reviews', 0)} 篇）"
            )
        if meta_bits:
            s_lines.append("- " + "；".join(meta_bits))
        if steam_res.get("short_description"):
            s_lines.append(f"- 官方定位：{steam_res['short_description']}")
        for idx, rev in enumerate(steam_res.get("top_reviews") or [], 1):
            s_lines.append(f"- 高赞玩家评 #{idx}：{rev}")
        sections.append("\n".join(s_lines))

    if bgm_res:
        sources_used.append("Bangumi 玩家评分与条目")
        b_lines = ["【Bangumi 评分、制作背景与玩家标签】"]
        title_line = bgm_res.get("title_cn") or bgm_res.get("title_orig") or cleaned
        if bgm_res.get("title_orig") and bgm_res["title_orig"] != title_line:
            title_line += f"（原名：{bgm_res['title_orig']}）"
        b_lines.append(f"- 收录作品：{title_line}" + (f" | 发售：{bgm_res['date']}" if bgm_res.get("date") else ""))
        if bgm_res.get("score") and bgm_res.get("votes"):
            rk = f"，站内排名 #{bgm_res['rank']}" if bgm_res.get("rank") else ""
            b_lines.append(f"- 玩家评分：{bgm_res['score']} / 10（{bgm_res['votes']} 人评{rk}）")
        if bgm_res.get("infobox"):
            b_lines.append("- 核心制作信息：" + "；".join(bgm_res["infobox"]))
        if bgm_res.get("tags"):
            b_lines.append("- 高票社区标签：" + "、".join(bgm_res["tags"]))
        if bgm_res.get("summary"):
            b_lines.append(f"- 作品简介：{bgm_res['summary']}")
        sections.append("\n".join(b_lines))

    if zh_wiki:
        sources_used.append(f"中文维基百科({zh_wiki['title']})")
        w_lines = [f"【中文维基百科专业条目：{zh_wiki['title']}】"]
        if zh_wiki.get("lead"):
            w_lines.append(f"- 背景概述：{zh_wiki['lead']}")
        if zh_wiki.get("gameplay"):
            w_lines.append(f"- 核心玩法与战斗系统：{zh_wiki['gameplay']}")
        if zh_wiki.get("reception"):
            w_lines.append(f"- 专业媒体与业界评价：{zh_wiki['reception']}")
        sections.append("\n".join(w_lines))

    if en_wiki:
        sources_used.append(f"English Wikipedia({en_wiki['title']})")
        e_lines = [f"【English Wikipedia Critic & Gameplay Reference: {en_wiki['title']}】"]
        if en_wiki.get("gameplay") and (not zh_wiki.get("gameplay") or len(en_wiki["gameplay"]) > len(zh_wiki.get("gameplay", "")) + 200):
            e_lines.append(f"- Gameplay & Mechanics: {en_wiki['gameplay']}")
        if en_wiki.get("reception"):
            e_lines.append(f"- Professional Critic Reception (IGN/Famitsu/GameSpot/Metacritic etc.): {en_wiki['reception']}")
        elif en_wiki.get("lead") and not zh_wiki.get("lead"):
            e_lines.append(f"- Overview: {en_wiki['lead']}")
        if len(e_lines) > 1:
            sections.append("\n".join(e_lines))

    dossier_text = "\n\n".join(sections).strip()
    if dossier_text:
        cache[ckey] = {
            "fetched_at": time.time(),
            "game_name": cleaned,
            "dossier_text": dossier_text,
            "sources_used": sources_used,
        }
        _save_cache(cache)

    return {
        "dossier_text": dossier_text,
        "sources_used": sources_used,
        "cached": False,
    }
