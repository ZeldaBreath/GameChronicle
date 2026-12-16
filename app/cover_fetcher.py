"""Game Cover Search & Downloader with dedicated Retro/Emulator + Modern PC/Console pipelines.

Zero API key required.
- Retro / Emulator games (`platform == "模拟器"` or non-empty `sub_platform`):
  1. Local Pegasus Frontend G authentic boxart index (`data/pegasus_catalog.json`, offline & instant!)
  2. Official Libretro Thumbnails CDN (`raw.githubusercontent.com/libretro-thumbnails/.../Named_Boxarts/`)
     covering PS1/PS2/PS3/PSP/PSV/SS/DC/MD/FC/SFC/GB/GBC/GBA/NDS/3DS/N64/NGC/Wii/Wii U/Xbox/Arcade
  3. Bangumi v0 Game DB (`POST api.bgm.tv/v0/search/subjects`, type=4) with strict title validation
  (Never polls unrelated Steam/GOG PC shovelware onto 1990s retro console games!)
- Modern PC / Console games (`Steam`, `Epic`, `GOG`, `Xbox`, `PlayStation`, `Switch / NS2`, `Windows`):
  Steam Store CDN (portrait 600x900) + Bangumi v0 + GOG Catalog with strict relevance scoring.
"""
from __future__ import annotations

import io
import json
import re
import secrets
import urllib.parse
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable

import httpx
from PIL import Image

from app import db
from app.config import COVERS_DIR, DATA_DIR

_UA = "GameChronicle/1.0 (https://github.com/ZeldaBreath/GameChronicle)"
_PEGASUS_CATALOG_FILE = DATA_DIR / "pegasus_catalog.json"

# Map GameChronicle canonical sub_platform -> official libretro-thumbnails GitHub repo names
_LIBRETRO_REPOS: dict[str, list[str]] = {
    "PS1": ["Sony_-_PlayStation"],
    "PS2": ["Sony_-_PlayStation_2"],
    "PS3": ["Sony_-_PlayStation_3"],
    "PSP": ["Sony_-_PlayStation_Portable"],
    "PSV": ["Sony_-_PlayStation_Vita"],
    "SS": ["Sega_-_Saturn"],
    "DC": ["Sega_-_Dreamcast"],
    "MD": ["Sega_-_Mega_Drive_-_Genesis", "Sega_-_32X"],
    "FC": ["Nintendo_-_Nintendo_Entertainment_System", "Nintendo_-_Family_Computer_Disk_System"],
    "SFC": ["Nintendo_-_Super_Nintendo_Entertainment_System"],
    "GB / GBC": ["Nintendo_-_Game_Boy_Color", "Nintendo_-_Game_Boy"],
    "GBA": ["Nintendo_-_Game_Boy_Advance"],
    "NDS": ["Nintendo_-_Nintendo_DS"],
    "3DS": ["Nintendo_-_Nintendo_3DS"],
    "N64": ["Nintendo_-_Nintendo_64"],
    "NGC": ["Nintendo_-_GameCube"],
    "Wii": ["Nintendo_-_Wii", "Nintendo_-_GameCube"],
    "Wii U": ["Nintendo_-_Wii_U"],
    "Xbox / 360": ["Microsoft_-_Xbox_360", "Microsoft_-_Xbox"],
    "街机 Arcade": ["FBNeo_-_Arcade_Games", "MAME"],
    "Atari / 其它": ["Atari_-_2600", "Atari_-_5200", "Atari_-_7800", "Atari_-_Lynx"],
}

_PEGASUS_INDEX_CACHE: tuple[float, list[dict[str, Any]]] | None = None


def _norm(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"[™®©:：·\-—–_.,!?()\[\]【】（）/'\"`〜～~]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _cjk_compact(s: str) -> str:
    """Compact CJK/alnum title ignoring punctuation and helper particles like 的/之."""
    s = _norm(s).replace(" ", "")
    return re.sub(r"[的之]", "", s)


def _clean_search_name(name: str) -> str:
    s = (name or "").strip()
    s = re.sub(r"\s*[-–—]\s*(?:Windows|Steam|GOG|Epic|PS5|PS4|Switch|NS2?|Xbox|UE)\b.*$", "", s, flags=re.IGNORECASE)
    if " _ " in s:
        s = s.split(" _ ", 1)[0].strip()
    if " / " in s and len(s) > 22:
        s = s.split(" / ", 1)[0].strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _match_score(query: str, candidate: str) -> float:
    """Strict, bilingual-aware similarity score in [0.0, 1.0]."""
    nq = _norm(query)
    nc = _norm(candidate)
    if not nq or not nc:
        return 0.0
    if nq == nc:
        return 1.0

    # Compact CJK comparison (handles "公主的皇冠" vs "公主皇冠", "恶魔城 月下夜想曲" vs "恶魔城X月下夜想曲")
    cq = _cjk_compact(nq)
    cc = _cjk_compact(nc)
    if cq and cc:
        if cq == cc:
            return 0.98
        if len(cq) >= 3 and (cq in cc or cc in cq):
            shorter = min(len(cq), len(cc))
            longer = max(len(cq), len(cc))
            if shorter / float(max(1, longer)) >= 0.45:
                return 0.72 + 0.24 * (shorter / float(longer))

    if nq in nc or nc in nq:
        shorter = min(len(nq), len(nc))
        longer = max(len(nq), len(nc))
        if shorter / float(max(1, longer)) >= 0.45:
            return 0.70 + 0.25 * (shorter / float(longer))

    # Character-set F1 guard for CJK queries (prevents "公主的皇冠" matching "重生长公主的日常"!)
    has_cjk_q = bool(re.search(r"[\u4e00-\u9fff]", cq))
    has_cjk_c = bool(re.search(r"[\u4e00-\u9fff]", cc))
    seq_ratio = SequenceMatcher(None, cq or nq, cc or nc).ratio()
    if has_cjk_q and has_cjk_c:
        # Also test matching against any space-separated sub-clause (e.g. "托尔传说2 精灵王纪传" vs "托尔 〜精灵王纪传〜")
        parts_q = [_cjk_compact(p) for p in nq.split() if len(_cjk_compact(p)) >= 3]
        for pq in parts_q:
            if pq in cc:
                return max(seq_ratio, 0.68 + 0.22 * (len(pq) / float(max(len(cc), len(pq)))))
        return seq_ratio

    # Token Jaccard blend for Latin/English titles
    tq = {w for w in nq.split() if len(w) >= 2 and w not in ("the", "of", "and", "to", "in")}
    tc = {w for w in nc.split() if len(w) >= 2 and w not in ("the", "of", "and", "to", "in")}
    if tq and tc:
        jacc = len(tq & tc) / float(len(tq | tc))
        return max(seq_ratio, 0.55 * jacc + 0.45 * seq_ratio)
    return seq_ratio


def _build_client(timeout: float = 10.0) -> httpx.Client:
    proxy = str(db.get_all_settings().get("ai_proxy") or "").strip() or None
    kw: dict[str, Any] = {
        "timeout": timeout,
        "follow_redirects": True,
        "headers": {"User-Agent": _UA},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


def _load_pegasus_index() -> list[dict[str, Any]]:
    global _PEGASUS_INDEX_CACHE
    if not _PEGASUS_CATALOG_FILE.exists():
        return []
    try:
        mt = _PEGASUS_CATALOG_FILE.stat().st_mtime
        if _PEGASUS_INDEX_CACHE is not None and _PEGASUS_INDEX_CACHE[0] == mt:
            return _PEGASUS_INDEX_CACHE[1]
        data = json.loads(_PEGASUS_CATALOG_FILE.read_text(encoding="utf-8"))
        items = [it for it in (data.get("items") or []) if it.get("cover_local_path")]
        _PEGASUS_INDEX_CACHE = (mt, items)
        return items
    except Exception:
        return []


def _search_pegasus_local(
    query: str,
    sub_platform: str = "",
    alt_queries: list[str] | None = None,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Search authentic local boxart covers from the indexed Pegasus G catalog (instant & offline)."""
    items = _load_pegasus_index()
    if not items:
        return []
    queries = [q for q in [query, *(alt_queries or [])] if q and q.strip()]
    if not queries:
        return []

    scored: list[dict[str, Any]] = []
    for it in items:
        it_sub = str(it.get("sub_platform") or "")
        # Prefer exact sub_platform; allow cross-platform only on very high match
        same_sub = bool(sub_platform and it_sub == sub_platform)
        if sub_platform and not same_sub:
            # Skip mismatched platforms unless both are closely related retro families
            if not (sub_platform in ("NGC", "Wii") and it_sub in ("NGC", "Wii")):
                continue

        cand_names = [it.get("title") or "", it.get("raw_title") or "", it.get("alt_title") or ""]
        best_sc = 0.0
        for q in queries:
            for cn in cand_names:
                if not cn:
                    continue
                s = _match_score(q, cn)
                if s > best_sc:
                    best_sc = s
        if best_sc < 0.72:
            continue
        cov_p = str(it.get("cover_local_path") or "")
        if not cov_p or not Path(cov_p).exists():
            continue
        # Slight bonus for exact sub_platform and non-Hack edition
        bonus = 0.04 if same_sub else 0.0
        if "hack" in (it.get("edition_label") or "").lower() or "hack" in (it.get("raw_title") or "").lower():
            bonus -= 0.03
        scored.append(
            {
                "title": f"{it.get('title') or ''} ({it_sub})" if it_sub else (it.get("title") or ""),
                "source": "天马本地盒绘",
                "url": f"/api/emulators/catalog-cover?path={urllib.parse.quote(cov_p)}",
                "local_path": cov_p,
                "steam_appid": "",
                "score": round(min(1.0, best_sc + bonus), 3),
            }
        )
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:limit]


def _libretro_sanitize(name: str) -> str:
    return re.sub(r'[&*/:`<>?\\|"]', "_", (name or "").strip())


def _extract_english_rom_candidates(query: str, editions: list[dict[str, Any]] | None = None) -> list[str]:
    """Build clean Redump/No-Intro candidate stems (e.g. 'MediEvil (USA)', 'Astal (USA)') from query & ROM paths."""
    raw_names: list[str] = []
    for ed in (editions or []):
        rp = str(ed.get("rom_path") or "").strip()
        if rp:
            p = Path(rp)
            # Parent dir often holds the Redump title (e.g. "...\ps1\MediEvil (USA)\MediEvil.cue")
            if p.parent.name and re.search(r"[A-Za-z]{3,}", p.parent.name) and p.parent.name.lower() not in ("roms", "games", "ps1", "ps2", "ss", "dc", "wii", "wiiu"):
                raw_names.append(p.parent.name)
            if p.stem and re.search(r"[A-Za-z]{3,}", p.stem):
                raw_names.append(p.stem)
    if re.search(r"[A-Za-z]{3,}", query or ""):
        raw_names.append(query)

    cands: list[str] = []
    seen: set[str] = set()

    def _add(s: str) -> None:
        ss = _libretro_sanitize(s)
        if ss and ss.lower() not in seen:
            seen.add(ss.lower())
            cands.append(ss)

    for rn in raw_names:
        # Remove Chinese brackets/tails like "[Japan][SLPS-25234]天诛 叁" or "[简][yzb]"
        s0 = re.sub(r"\[[^\]]*\]", " ", rn)
        s0 = re.sub(r"[\u4e00-\u9fff]+.*", "", s0).strip(" -_.")
        s0 = re.sub(r"\s+", " ", s0).strip()
        if not s0 or not re.search(r"[A-Za-z]{3,}", s0):
            continue
        # 1. Exact Redump name if it already has (USA)/(Japan)/(Europe)
        _add(s0)
        # 2. Strip extra trailing tags like "(3S)", "(2M)", "(v2.00)", "(EnFrDe)", "(Disc 1)" keeping region
        s_region = re.sub(r"\s*\((?:Disc\s*\d+|Disk\s*\d+|Rev\s*\w+|v[\d.]+|\d+[SM]|En[^)]*|Beta|Proto|Unl)\)", "", s0, flags=re.IGNORECASE).strip()
        _add(s_region)
        # 3. Base title without parentheses -> try (USA), (Japan), (Europe), (World)
        base = re.sub(r"\([^)]*\)", "", s0).strip(" -_.")
        base = re.sub(r"\s+", " ", base)
        if base and len(base) >= 3:
            bases = [base]
            if base.lower().startswith("the "):
                bases.append(f"{base[4:]}, The")
            for b in bases:
                for reg in ("(USA)", "(Japan)", "(Europe)", "(World)"):
                    _add(f"{b} {reg}")
    return cands[:12]


def _search_libretro(
    client: httpx.Client,
    query: str,
    sub_platform: str = "",
    editions: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Search official libretro-thumbnails GitHub CDN for authentic No-Intro / Redump console boxarts."""
    repos = _LIBRETRO_REPOS.get(sub_platform)
    if not repos:
        return []
    cand_stems = _extract_english_rom_candidates(query, editions=editions)
    if not cand_stems:
        return []

    out: list[dict[str, Any]] = []
    for repo in repos[:2]:
        for stem in cand_stems:
            url = f"https://raw.githubusercontent.com/libretro-thumbnails/{repo}/master/Named_Boxarts/{urllib.parse.quote(stem + '.png')}"
            try:
                r = client.head(url, timeout=4.0)
                if r.status_code == 200 and "image" in (r.headers.get("content-type") or "").lower():
                    out.append(
                        {
                            "title": stem,
                            "source": f"Libretro ({sub_platform})",
                            "url": url,
                            "steam_appid": "",
                            "score": 0.96,
                        }
                    )
                    return out  # Exact official boxart match found!
            except Exception:
                continue
    return out


def _steam_cdn_candidates_for_appid(appid: str, tiny_image: str = "") -> list[str]:
    urls: list[str] = [
        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg",
        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg",
        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg",
        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg",
    ]
    if tiny_image:
        base = tiny_image.split("?", 1)[0]
        if "capsule_231x87" in base:
            urls.insert(3, base.replace("capsule_231x87", "header"))
            urls.insert(0, base.replace("capsule_231x87", "library_600x900"))
        urls.append(base)
    return list(dict.fromkeys(urls))


def _pick_first_live_url(client: httpx.Client, urls: list[str]) -> str:
    for u in urls:
        try:
            r = client.head(u, timeout=4.5)
            if r.status_code == 200 and "image" in (r.headers.get("content-type") or "").lower():
                return u
        except Exception:
            continue
    return ""


def _search_steam(
    client: httpx.Client,
    query: str,
    steam_appid: str = "",
    strict: bool = False,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if steam_appid and steam_appid.isdigit():
        live = _pick_first_live_url(client, _steam_cdn_candidates_for_appid(steam_appid))
        if live:
            out.append(
                {
                    "title": query or f"Steam App {steam_appid}",
                    "source": "Steam",
                    "url": live,
                    "steam_appid": steam_appid,
                    "score": 1.0,
                }
            )
            return out

    if not query:
        return out
    try:
        r = client.get(
            "https://store.steampowered.com/api/storesearch/",
            params={"term": query, "l": "schinese", "cc": "US"},
            timeout=6.5,
        )
        if r.status_code != 200:
            return out
        items = (r.json() or {}).get("items") or []
        q_is_ascii = bool(re.match(r"^[\x00-\x7F]+$", query))
        for it in items[:4]:
            aid = str(it.get("id") or "")
            title = str(it.get("name") or "")
            tiny = str(it.get("tiny_image") or "")
            if not aid:
                continue
            sc = _match_score(query, title)
            # Only grant cross-language alias floor when an English query maps to Steam's official Chinese title
            # (e.g. "Yakuza Kiwami" -> "人中之龙 极"); NEVER boost mismatched CJK-to-random-game results!
            if not strict and it is items[0] and q_is_ascii and re.search(r"[\u4e00-\u9fff]", title) and sc < 0.55:
                sc = 0.64
            if strict and sc < 0.68:
                continue
            cands = _steam_cdn_candidates_for_appid(aid, tiny)
            live = _pick_first_live_url(client, cands[:4]) or (tiny.split("?", 1)[0] if tiny else "")
            if not live:
                continue
            out.append(
                {
                    "title": title,
                    "source": "Steam",
                    "url": live,
                    "steam_appid": aid,
                    "score": round(sc, 3),
                }
            )
    except Exception:
        pass
    return out


def _search_bangumi(client: httpx.Client, query: str) -> list[dict[str, Any]]:
    """Search Bangumi v0 Game DB (`type=4`) with smart Chinese particle normalization & strict scoring."""
    out: list[dict[str, Any]] = []
    if not query:
        return out

    # Build concise query variants (e.g. "公主的皇冠" -> also try "公主皇冠"; "托尔传说2 精灵王纪传" -> also try "精灵王纪传")
    variants = [query]
    no_de = re.sub(r"[的之]", "", query).strip()
    if no_de and no_de != query and len(no_de) >= 3:
        variants.append(no_de)
    if " " in query:
        parts = [p.strip() for p in query.split() if len(p.strip()) >= 3]
        if len(parts) >= 2 and parts[-1] not in variants:
            variants.append(parts[-1])

    seen_ids: set[int] = set()
    for qv in variants[:2]:
        try:
            r = client.post(
                "https://api.bgm.tv/v0/search/subjects?limit=6",
                json={"keyword": qv, "filter": {"type": [4]}},
                timeout=7.5,
            )
            if r.status_code != 200:
                continue
            items = (r.json() or {}).get("data") or []
            for it in items[:6]:
                sid = int(it.get("id") or 0)
                if sid and sid in seen_ids:
                    continue
                if sid:
                    seen_ids.add(sid)
                imgs = it.get("images") or {}
                img_url = str(imgs.get("large") or imgs.get("common") or "").strip()
                if not img_url:
                    continue
                if img_url.startswith("http://"):
                    img_url = "https://" + img_url[len("http://") :]
                cn = str(it.get("name_cn") or "").strip()
                orig = str(it.get("name") or "").strip()
                title = cn or orig
                sc = max(
                    _match_score(query, cn),
                    _match_score(query, orig),
                    _match_score(qv, cn),
                    _match_score(qv, orig),
                )
                # Strict threshold: reject unrelated anime games (no blind #1 score floor!)
                if sc < 0.42:
                    continue
                out.append(
                    {
                        "title": title,
                        "source": "Bangumi",
                        "url": img_url,
                        "steam_appid": "",
                        "score": round(sc, 3),
                    }
                )
        except Exception:
            continue
        if any(x["score"] >= 0.85 for x in out):
            break

    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:6]


def _search_gog(client: httpx.Client, query: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not query or not re.search(r"[A-Za-z0-9]", query):
        return out
    try:
        r = client.get(
            "https://catalog.gog.com/v1/catalog",
            params={"query": f"like:{query}", "limit": 4},
            timeout=6.5,
        )
        if r.status_code != 200:
            return out
        for it in ((r.json() or {}).get("products") or [])[:4]:
            title = str(it.get("title") or "").strip()
            img_url = str(it.get("coverVertical") or it.get("coverHorizontal") or "").strip()
            if not img_url:
                continue
            sc = _match_score(query, title)
            if sc < 0.40:
                continue
            out.append(
                {
                    "title": title,
                    "source": "GOG",
                    "url": img_url,
                    "steam_appid": "",
                    "score": round(sc, 3),
                }
            )
    except Exception:
        pass
    return out


def search_online_covers(
    query: str,
    steam_appid: str = "",
    platform: str = "",
    sub_platform: str = "",
    editions: list[dict[str, Any]] | None = None,
    limit: int = 8,
    batch_mode: bool = False,
) -> list[dict[str, Any]]:
    """Search authentic game covers using platform-aware source routing."""
    cleaned = _clean_search_name(query)
    if not cleaned and not steam_appid:
        return []

    is_retro = (platform == "模拟器") or bool(sub_platform)
    is_console_or_cn = (
        is_retro
        or platform in ("Switch / NS2", "PlayStation", "掌机实机")
        or bool(re.search(r"[\u4e00-\u9fff]", cleaned))
    )

    results: list[dict[str, Any]] = []

    # 1. For retro / emulator games: check authentic LOCAL Pegasus G boxarts FIRST (0ms offline!)
    if is_retro:
        alt_qs = [Path(str(e.get("rom_path") or "")).stem for e in (editions or []) if e.get("rom_path")]
        local_hits = _search_pegasus_local(cleaned, sub_platform=sub_platform, alt_queries=alt_qs, limit=4)
        results.extend(local_hits)
        if batch_mode and any(x["score"] >= 0.85 for x in local_hits):
            return local_hits[:limit]

    with _build_client(timeout=8.5) as client:
        if is_retro:
            # 2. Official Libretro Thumbnails CDN (authentic Redump/No-Intro console boxart!)
            lib_hits = _search_libretro(client, cleaned, sub_platform=sub_platform, editions=editions)
            results.extend(lib_hits)
            if batch_mode and lib_hits:
                return results[:limit]

            # 3. Bangumi v0 Game DB (excellent for Japanese/Chinese retro classics!)
            results.extend(_search_bangumi(client, cleaned))

            # 4. In manual picker only, allow strict-match Steam fallback (NEVER pollute batch retro fetch with Steam!)
            if not batch_mode:
                results.extend(_search_steam(client, cleaned, steam_appid="", strict=True))
        else:
            if steam_appid:
                results.extend(_search_steam(client, cleaned, steam_appid=steam_appid))
            if is_console_or_cn:
                results.extend(_search_bangumi(client, cleaned))
                if not steam_appid:
                    results.extend(_search_steam(client, cleaned, strict=batch_mode and platform in ("Switch / NS2", "PlayStation")))
                results.extend(_search_gog(client, cleaned))
            else:
                if not steam_appid:
                    results.extend(_search_steam(client, cleaned))
                results.extend(_search_gog(client, cleaned))
                results.extend(_search_bangumi(client, cleaned))

    seen_urls: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in results:
        u = item.get("url") or ""
        if not u or u in seen_urls:
            continue
        seen_urls.add(u)
        deduped.append(item)

    deduped.sort(key=lambda x: x.get("score", 0.0), reverse=True)
    return deduped[: max(1, int(limit))]


def _save_cover_from_local_file(game_id: int, src_path: Path, as_manual: bool = False) -> dict[str, Any]:
    if not src_path.exists() or not src_path.is_file():
        raise FileNotFoundError(f"本地封面不存在：{src_path}")
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as im:
        if im.mode in ("P", "LA", "RGBA"):
            im = im.convert("RGBA").convert("RGB")
        else:
            im = im.convert("RGB")
        im.thumbnail((900, 1200), Image.Resampling.LANCZOS)
        prefix = "manual" if as_manual else "emu"
        fname = f"{prefix}_{game_id}_{secrets.token_hex(3)}.webp"
        im.save(COVERS_DIR / fname, format="WEBP", quality=88)
    patch = {"cover_path": fname, "cover_source": "manual" if as_manual else "local"}
    updated = db.update_game(game_id, patch)
    return {"ok": True, "filename": fname, "game": updated}


def download_and_save_cover(
    game_id: int,
    image_url: str,
    as_manual: bool = False,
    steam_appid: str = "",
) -> dict[str, Any]:
    """Download an online cover URL (or copy a local Pegasus catalog cover) into data/covers/ as WebP."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("未找到该游戏")
    url = str(image_url or "").strip()

    # Handle local Pegasus catalog cover selected in Cover Picker modal
    if url.startswith("/api/emulators/catalog-cover?"):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        lp = (qs.get("path") or [""])[0]
        if lp and Path(lp).exists():
            return _save_cover_from_local_file(game_id, Path(lp), as_manual=as_manual)

    if not url.startswith(("http://", "https://")):
        raise ValueError("无效的封面图片链接")

    with _build_client(timeout=14.0) as client:
        resp = client.get(url)
        if resp.status_code != 200 or not resp.content:
            raise RuntimeError(f"下载封面失败 (HTTP {resp.status_code})")
        raw = resp.content

    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(raw)) as im:
        if im.mode in ("P", "LA", "RGBA"):
            im = im.convert("RGBA").convert("RGB")
        else:
            im = im.convert("RGB")
        if im.width < 80 or im.height < 60:
            raise RuntimeError("下载的图片尺寸过小，不是有效游戏封面")
        im.thumbnail((900, 1200), Image.Resampling.LANCZOS)
        prefix = "manual" if as_manual else "online"
        fname = f"{prefix}_{game_id}_{secrets.token_hex(3)}.webp"
        im.save(COVERS_DIR / fname, format="WEBP", quality=90)

    patch: dict[str, Any] = {}
    if as_manual:
        patch["cover_path"] = fname
        patch["cover_source"] = "manual"
    else:
        patch["online_cover_path"] = fname
    # Never stamp Steam AppID onto retro emulator games from fuzzy cover lookups
    if steam_appid and not g.get("steam_appid") and g.get("platform") != "模拟器":
        patch["steam_appid"] = str(steam_appid)

    updated = db.update_game(game_id, patch)
    return {"ok": True, "filename": fname, "game": updated}


def set_cover_from_screenshot(game_id: int, shot_id: int) -> dict[str, Any]:
    """Promote one of the game's screenshots as its explicit manual cover."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("未找到该游戏")
    sh = db.get_screenshot(shot_id)
    if not sh:
        raise ValueError("未找到该截图")
    src_path = db.resolve_screenshot_path(sh)
    if not src_path.exists():
        raise ValueError("原图文件不存在")

    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as im:
        im = im.convert("RGB")
        im.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
        fname = f"shotcov_{game_id}_{secrets.token_hex(3)}.webp"
        im.save(COVERS_DIR / fname, format="WEBP", quality=90)

    updated = db.update_game(game_id, {"cover_path": fname, "cover_source": "manual"})
    return {"ok": True, "filename": fname, "game": updated}


def batch_fetch_missing_covers(
    overwrite_online: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Batch-fetch authentic covers (local Pegasus -> Libretro CDN -> Bangumi v0 for retro; Steam/Bangumi/GOG for PC)."""
    games = db.list_games()
    targets: list[dict[str, Any]] = []
    for g in games:
        has_local = bool(g.get("cover_path")) and g.get("cover_source") in ("local", "manual", "")
        has_online = bool(g.get("online_cover_path"))
        if has_local:
            continue
        if has_online and not overwrite_online:
            continue
        nm = (g.get("name") or "").strip()
        if not nm or nm.startswith("Steam App ") or nm in ("历史截图集", "录像游玩记录"):
            continue
        targets.append(g)

    total = len(targets)
    if total == 0:
        if progress_cb:
            progress_cb(100, "所有游戏均已有现成封面或网络封面，无需补充")
        return {
            "ok": True,
            "total": 0,
            "fetched": 0,
            "skipped": 0,
            "summary_text": "所有游戏均已有封面，无需补全",
        }

    fetched = 0
    failed = 0
    local_hits = 0
    for idx, g in enumerate(targets, 1):
        pct = int((idx - 1) * 100 / max(1, total))
        if progress_cb:
            progress_cb(pct, f"[{idx}/{total}] 正在匹配封面：《{g['name'][:24]}》")
        try:
            cands = search_online_covers(
                query=g["name"],
                steam_appid=str(g.get("steam_appid") or ""),
                platform=str(g.get("platform") or ""),
                sub_platform=str(g.get("sub_platform") or ""),
                editions=g.get("editions") or [],
                limit=4,
                batch_mode=True,
            )
            min_score = 0.56 if (g.get("platform") == "模拟器" or g.get("sub_platform")) else 0.50
            best = next((c for c in cands if c.get("score", 0) >= min_score), None)
            if not best:
                failed += 1
                continue
            if best.get("local_path"):
                _save_cover_from_local_file(g["id"], Path(best["local_path"]), as_manual=False)
                local_hits += 1
            else:
                download_and_save_cover(
                    game_id=g["id"],
                    image_url=best["url"],
                    as_manual=False,
                    steam_appid=best.get("steam_appid") or "",
                )
            fetched += 1
        except Exception:
            failed += 1

    extra = f"（含 {local_hits} 款本地原版盒绘）" if local_hits else ""
    summary = f"封面补全完成：成功匹配 {fetched}/{total} 款{extra}，宁缺毋滥跳过 {failed} 款"
    if progress_cb:
        progress_cb(100, summary)
    return {
        "ok": True,
        "total": total,
        "fetched": fetched,
        "local_hits": local_hits,
        "failed": failed,
        "summary_text": summary,
    }
