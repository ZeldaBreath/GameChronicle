"""Game reputation aggregation: multi-source ratings -> GC composite score (0-100) -> rarity tier.

Sources (each stored with its own fetched_at timestamp in `game_ratings`):
- steam        Steam user reviews (official appreviews endpoint, SteamSpy fallback), SteamDB-style formula
- mc_critic    Metacritic Metascore (Steam appdetails / Steam store search / metacritic.com JSON-LD)
- opencritic   OpenCritic Top Critic Average (optional RapidAPI key)
- igdb_critic  IGDB aggregated critic rating (optional Twitch app credentials)
- igdb_user    IGDB user rating
- bangumi      Bangumi community score
- xbox_store   Microsoft Store / Xbox star rating (public displaycatalog API)
- ps_store     PlayStation Store star rating (AI grounded web search or manual only - no stable public API)
- ai_web       AI grounded web-search supplement (only when primary sources are missing)

Formula is primary; AI only fills gaps, writes a one-line interpretation and may adjust the final score by at most ±3.
Manual entries (is_manual=1) always win and are never overwritten by automatic refresh.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable

import httpx

from app import db, platform_sync

UA_BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# source -> (label, base_weight, n_full (sample size for full weight), bayes_m (prior strength, 0 = none), reliability)
SOURCE_META: dict[str, dict[str, Any]] = {
    "steam":       {"label": "Steam 用户评测", "w": 30, "n_full": 1000, "m": 0,   "rel": 1.0},
    "mc_critic":   {"label": "Metacritic 媒体", "w": 30, "n_full": 20,   "m": 0,   "rel": 1.0},
    "opencritic":  {"label": "OpenCritic",      "w": 8,  "n_full": 20,   "m": 0,   "rel": 1.0},
    "igdb_critic": {"label": "IGDB 媒体",        "w": 7,  "n_full": 8,    "m": 0,   "rel": 1.0},
    "bangumi":     {"label": "Bangumi",         "w": 6,  "n_full": 300,  "m": 50,  "rel": 1.0},
    "xbox_store":  {"label": "Xbox 商店",        "w": 5,  "n_full": 500,  "m": 150, "rel": 1.0},
    "ps_store":    {"label": "PS 商店",          "w": 5,  "n_full": 2000, "m": 300, "rel": 1.0},
    "igdb_user":   {"label": "IGDB 玩家",        "w": 4,  "n_full": 50,   "m": 20,  "rel": 1.0},
    "ai_web":      {"label": "AI 检索补充",      "w": 3,  "n_full": 1,    "m": 0,   "rel": 1.0},
}
# Reliability multiplier by how the value was obtained
METHOD_REL = {"api": 1.0, "scrape": 0.85, "ai": 0.6, "manual": 1.0}
PRIOR = 70.0
RARITY_ORDER = ["UR", "SSR", "SR", "R", "N"]


# =============================================================================
# Scoring engine
# =============================================================================

def steamdb_rating(positive: int, total: int) -> float:
    """SteamDB rating: shrinks the positive ratio toward 50% when the review count is small."""
    if total <= 0:
        return 0.0
    avg = positive / total
    return round((avg - (avg - 0.5) * 2 ** (-math.log10(total + 1))) * 100, 1)


def _adjusted_score(source: str, score100: float, count: int) -> float:
    meta = SOURCE_META.get(source, {})
    m = float(meta.get("m") or 0)
    if m > 0 and count > 0:
        return (count * score100 + m * PRIOR) / (count + m)
    return score100


def compute_composite(ratings: list[dict[str, Any]], ai_adjust: float = 0.0) -> dict[str, Any]:
    """Weighted composite of all available sources (missing ones drop out, weights renormalize)."""
    parts: list[dict[str, Any]] = []
    has_primary = any(r["source"] in ("steam", "mc_critic", "opencritic", "igdb_critic") and r.get("score100") is not None for r in ratings)
    for r in ratings:
        src = r["source"]
        meta = SOURCE_META.get(src)
        if not meta or r.get("score100") is None:
            continue
        if src == "ai_web" and has_primary:
            continue  # AI supplement only kicks in when real primary data is absent
        cnt = int(r.get("count") or 0)
        # Unknown sample size: assume half strength rather than zero
        frac = min(1.0, cnt / meta["n_full"]) if cnt > 0 else 0.5
        method = "manual" if r.get("is_manual") else (r.get("method") or "api")
        w_eff = meta["w"] * METHOD_REL.get(method, 1.0) * math.sqrt(max(0.05, frac))
        s = _adjusted_score(src, float(r["score100"]), cnt)
        parts.append({"source": src, "score": round(s, 1), "weight": round(w_eff, 2), "frac": frac if cnt > 0 else 0.0})
    if not parts:
        return {"score": None, "confidence": "", "rarity": "", "parts": []}
    tot_w = sum(p["weight"] for p in parts)
    base = sum(p["score"] * p["weight"] for p in parts) / tot_w
    adj = max(-3.0, min(3.0, float(ai_adjust or 0)))
    score = round(max(0.0, min(100.0, base + adj)), 1)
    # High confidence = a core source (Steam / Metacritic) with a solid sample plus at least one corroborating source
    core_solid = any(p["source"] in ("steam", "mc_critic") and p["frac"] >= 0.5 for p in parts)
    confidence = "high" if (core_solid and tot_w >= 25 and len(parts) >= 2) else ("medium" if tot_w >= 15 else "low")
    for p in parts:
        p.pop("frac", None)
    return {"score": score, "confidence": confidence, "rarity": rarity_for(score, confidence), "parts": parts, "base": round(base, 1), "ai_adjust": adj}


def rarity_for(score: float | None, confidence: str) -> str:
    if score is None:
        return ""
    if score >= 92:
        return "UR" if confidence == "high" else "SSR"
    if score >= 85:
        return "SSR"
    if score >= 75:
        return "SR"
    if score >= 60:
        return "R"
    return "N"


def recompute_game(game_id: int) -> dict[str, Any]:
    ratings = db.list_game_ratings(game_id)
    g = db.get_game(game_id) or {}
    comp = compute_composite(ratings, ai_adjust=float(g.get("gc_ai_adjust") or 0))
    db.update_game_reputation(game_id, comp["score"], comp["rarity"], comp["confidence"])
    return comp


# =============================================================================
# HTTP helpers
# =============================================================================

def _client(timeout: float = 9.0, connect_timeout: float = 3.5) -> httpx.Client:
    c = platform_sync._build_client(timeout=timeout)
    c.timeout = httpx.Timeout(timeout, connect=connect_timeout)
    c.headers["User-Agent"] = UA_BROWSER
    return c


_HOST_LOCK = threading.Lock()
_HOST_FAILS: dict[str, list[float]] = {}  # host -> [consecutive_fail_count, blocked_until]


def _host_blocked(host: str) -> bool:
    with _HOST_LOCK:
        st = _HOST_FAILS.get(host)
        return bool(st and time.time() < st[1])


def _host_mark(host: str, ok: bool) -> None:
    with _HOST_LOCK:
        st = _HOST_FAILS.setdefault(host, [0, 0.0])
        if ok:
            st[0] = 0
        else:
            st[0] += 1
            if st[0] >= 2:
                st[1] = time.time() + 600


def _get_json(client: httpx.Client, url: str, retries: int = 1, **kw: Any) -> Any:
    """GET JSON with retries + a thread-safe per-host circuit breaker (unreachable hosts are skipped for 10 min)."""
    host = httpx.URL(url).host
    if _host_blocked(host):
        return None
    last: Exception | None = None
    for i in range(retries + 1):
        try:
            r = client.get(url, **kw)
            _host_mark(host, True)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (403, 404):
                return None
            if r.status_code == 429:
                time.sleep(1.2 * (i + 1))
                continue
        except Exception as exc:
            last = exc
        if i < retries:
            time.sleep(0.5 * (i + 1))
    if last:
        _host_mark(host, False)
        raise last
    return None


def _canon(s: str) -> str:
    return platform_sync._canon_key(re.sub(r"\(\d{4}\)", "", s or ""))


def _names_match(a: str, b: str) -> bool:
    ca, cb = _canon(a), _canon(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    # tolerate edition suffixes like "GOTY Edition" / "Definitive Edition" on the store side
    for suf in ("gotyedition", "gameoftheyearedition", "definitiveedition", "deluxeedition", "standardedition", "completeedition", "remastered", "directorscut"):
        if cb.endswith(suf) and cb[: -len(suf)] == ca:
            return True
    return False


def _slugify(name: str) -> str:
    s = (name or "").lower().replace("&", "and")
    s = re.sub(r"[™®©':’.,!?]", "", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


# =============================================================================
# Source fetchers -> each returns dict or None
# =============================================================================

_STEAMSPY_LOCK = threading.Lock()
_STEAMSPY_LAST = [0.0]
_STEAMSPY_GAP = [0.55]  # polite default; widens automatically on HTTP 429


def steam_review_label(pct: float, total: int) -> str:
    """Reproduce Steam's own review summary wording from positive ratio and review count."""
    if total < 10:
        return f"{total} 篇用户评测"
    if pct >= 80:
        if total >= 500 and pct >= 95:
            return "好评如潮"
        return "特别好评" if total >= 50 else "好评"
    if pct >= 70:
        return "多半好评"
    if pct >= 40:
        return "褒贬不一"
    if pct >= 20:
        return "多半差评"
    if total >= 500:
        return "差评如潮"
    return "特别差评" if total >= 50 else "差评"


def fetch_steam(client: httpx.Client, appid: str) -> dict[str, Any] | None:
    if not appid or not str(appid).isdigit():
        return None
    pos = tot = 0
    steam_tags: dict[str, Any] = {}
    try:  # SteamSpy first: public, stable from CN networks (store.steampowered.com often resets TLS).
        with _STEAMSPY_LOCK:
            wait = _STEAMSPY_GAP[0] - (time.time() - _STEAMSPY_LAST[0])
            if wait > 0:
                time.sleep(wait)
            _STEAMSPY_LAST[0] = time.time()
        d = _get_json(client, "https://steamspy.com/api.php", retries=1, params={"request": "appdetails", "appid": appid})
        pos, neg = int((d or {}).get("positive") or 0), int((d or {}).get("negative") or 0)
        tot = pos + neg
        steam_tags = (d or {}).get("tags") if isinstance((d or {}).get("tags"), dict) else {}
    except Exception:
        pass
    if tot <= 0 and not _host_blocked("store.steampowered.com"):
        try:
            d = _get_json(client, f"https://store.steampowered.com/appreviews/{appid}", retries=0,
                          params={"json": 1, "language": "all", "purchase_type": "all", "num_per_page": 0})
            qs = (d or {}).get("query_summary") or {}
            pos, tot = int(qs.get("total_positive") or 0), int(qs.get("total_reviews") or 0)
        except Exception:
            return None
    if tot <= 0:
        return None
    pct = round(pos / tot * 100, 1)
    return {
        "source": "steam", "score100": steamdb_rating(pos, tot), "count": tot, "method": "api",
        "raw": f"{pct}%", "label": steam_review_label(pct, tot),
        "url": f"https://store.steampowered.com/app/{appid}/",
        "extra": {"positive": pos, "total": tot, "positive_pct": pct},
        "_tags": steam_tags,
    }


def fetch_mc_via_steam(client: httpx.Client, appid: str, name: str) -> dict[str, Any] | None:
    if _host_blocked("store.steampowered.com"):
        return None
    try:
        if appid and str(appid).isdigit():
            d = _get_json(client, "https://store.steampowered.com/api/appdetails", retries=0, params={"appids": appid, "filters": "metacritic"})
            mc = (((d or {}).get(str(appid)) or {}).get("data") or {}).get("metacritic") if isinstance(d, dict) else None
            if mc and mc.get("score"):
                return {"source": "mc_critic", "score100": float(mc["score"]), "count": 0, "method": "api",
                        "raw": str(mc["score"]), "label": "Metascore", "url": str(mc.get("url") or "").split("?")[0]}
        if name and re.search(r"[A-Za-z]", name) and not _host_blocked("store.steampowered.com"):
            d = _get_json(client, "https://store.steampowered.com/api/storesearch/", retries=0, params={"term": name, "l": "english", "cc": "US"})
            for it in (d or {}).get("items") or []:
                ms = str(it.get("metascore") or "").strip()
                if ms.isdigit() and _names_match(name, str(it.get("name") or "")):
                    return {"source": "mc_critic", "score100": float(ms), "count": 0, "method": "api",
                            "raw": ms, "label": "Metascore", "url": ""}
    except Exception:
        return None
    return None


def fetch_mc_page(client: httpx.Client, en_name: str) -> dict[str, Any] | None:
    """metacritic.com JSON-LD aggregateRating (critic Metascore + review count). Fragile: page may change."""
    slug = _slugify(en_name)
    if not slug:
        return None
    try:
        r = client.get(f"https://www.metacritic.com/game/{slug}/", headers={"Accept-Language": "en-US,en;q=0.9"})
        if r.status_code != 200:
            return None
        for blob in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', r.text, re.S):
            try:
                j = json.loads(blob)
            except Exception:
                continue
            ag = j.get("aggregateRating") if isinstance(j, dict) else None
            if ag and ag.get("ratingValue") is not None:
                page_name = str(j.get("name") or "")
                if page_name and not _names_match(en_name, page_name) and _canon(en_name) not in _canon(page_name):
                    return None
                return {"source": "mc_critic", "score100": float(ag["ratingValue"]), "count": int(ag.get("reviewCount") or 0),
                        "method": "scrape", "raw": str(ag["ratingValue"]), "label": "Metascore",
                        "url": f"https://www.metacritic.com/game/{slug}/"}
    except Exception:
        return None
    return None


def fetch_xbox(client: httpx.Client, en_name: str) -> dict[str, Any] | None:
    if not en_name or not re.search(r"[A-Za-z]", en_name):
        return None
    try:
        d = _get_json(client, "https://displaycatalog.mp.microsoft.com/v7.0/productFamilies/autosuggest",
                      params={"market": "US", "languages": "en-US", "query": en_name, "productFamilyNames": "Games"})
        cands: list[tuple[str, str]] = []
        for rs in (d or {}).get("Results") or []:
            for p in rs.get("Products") or []:
                if p.get("ProductId") and _names_match(en_name, str(p.get("Title") or "")):
                    cands.append((p["ProductId"], str(p.get("Title") or "")))
        if not cands:
            return None
        cands.sort(key=lambda x: (0 if "standard" in x[1].lower() else 1, len(x[1])))
        pid = cands[0][0]
        d2 = _get_json(client, "https://displaycatalog.mp.microsoft.com/v7.0/products", params={"bigIds": pid, "market": "US", "languages": "en-US"})
        mp = ((((d2 or {}).get("Products") or [{}])[0].get("MarketProperties")) or [{}])[0]
        best = None
        for u in mp.get("UsageData") or []:
            if u.get("AggregateTimeSpan") == "AllTime":
                best = u
        if not best or not best.get("RatingCount"):
            return None
        avg, cnt = float(best.get("AverageRating") or 0), int(best.get("RatingCount") or 0)
        return {"source": "xbox_store", "score100": round(avg * 20, 1), "count": cnt, "method": "api",
                "raw": f"★{avg:.1f}", "label": f"{cnt:,} 人评分", "url": f"https://www.xbox.com/en-US/games/store/p/{pid}"}
    except Exception:
        return None


def fetch_bangumi(client: httpx.Client, names: list[str]) -> dict[str, Any] | None:
    for kw in [n for n in names if n][:2]:
        try:
            r = client.post("https://api.bgm.tv/v0/search/subjects?limit=5", json={"keyword": kw, "filter": {"type": [4]}},
                            headers={"User-Agent": "ZeldaBreath/GameChronicle (https://github.com/ZeldaBreath/GameChronicle)"})
            if r.status_code != 200:
                continue
            for it in (r.json() or {}).get("data") or []:
                rt = it.get("rating") or {}
                if not rt.get("score") or int(rt.get("total") or 0) < 10:
                    continue
                if any(_names_match(n, str(it.get(k) or "")) for n in names if n for k in ("name", "name_cn")):
                    sc, tot = float(rt["score"]), int(rt["total"])
                    orig = str(it.get("name") or "").strip()
                    bgm_en = orig if (orig and re.search(r"[A-Za-z]", orig) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", orig)) else ""
                    return {"source": "bangumi", "score100": round(sc * 10, 1), "count": tot, "method": "api",
                            "raw": f"{sc:.1f}", "label": f"{tot:,} 人评分", "url": f"https://bgm.tv/subject/{it.get('id')}",
                            "_tags": it.get("tags") if isinstance(it.get("tags"), list) else [], "_en_name": bgm_en,
                            "_aliases": [x for x in (orig, str(it.get("name_cn") or "").strip()) if x]}
        except Exception:
            continue
    return None


_IGDB_LOCK = threading.Lock()
_IGDB_TOKEN: dict[str, Any] = {"token": "", "exp": 0.0, "cid": ""}


def fetch_igdb(client: httpx.Client, settings: dict[str, Any], en_name: str, year: int | None) -> list[dict[str, Any]]:
    cid = str(settings.get("igdb_client_id") or "").strip()
    sec = str(settings.get("igdb_client_secret") or "").strip()
    if not cid or not sec or not en_name:
        return []
    try:
        with _IGDB_LOCK:
            if not _IGDB_TOKEN["token"] or _IGDB_TOKEN["cid"] != cid or time.time() > _IGDB_TOKEN["exp"]:
                r = client.post("https://id.twitch.tv/oauth2/token", params={"client_id": cid, "client_secret": sec, "grant_type": "client_credentials"})
                if r.status_code != 200:
                    return []
                j = r.json()
                _IGDB_TOKEN.update({"token": j.get("access_token", ""), "exp": time.time() + int(j.get("expires_in") or 3600) - 120, "cid": cid})
            tok = _IGDB_TOKEN["token"]
        q = f'search "{en_name.replace(chr(34), "")}"; fields name,slug,rating,rating_count,aggregated_rating,aggregated_rating_count,first_release_date; limit 6;'
        r = client.post("https://api.igdb.com/v4/games", content=q,
                        headers={"Client-ID": cid, "Authorization": f"Bearer {tok}", "Accept": "application/json"})
        if r.status_code != 200:
            return []
        for it in r.json() or []:
            if not _names_match(en_name, str(it.get("name") or "")):
                continue
            if year and it.get("first_release_date"):
                iy = datetime.fromtimestamp(int(it["first_release_date"])).year
                if abs(iy - int(year)) > 1:
                    continue
            url = f"https://www.igdb.com/games/{it.get('slug')}"
            out = []
            if it.get("aggregated_rating"):
                out.append({"source": "igdb_critic", "score100": round(float(it["aggregated_rating"]), 1), "count": int(it.get("aggregated_rating_count") or 0),
                            "method": "api", "raw": f"{float(it['aggregated_rating']):.0f}", "label": f"{int(it.get('aggregated_rating_count') or 0)} 家媒体", "url": url})
            if it.get("rating"):
                out.append({"source": "igdb_user", "score100": round(float(it["rating"]), 1), "count": int(it.get("rating_count") or 0),
                            "method": "api", "raw": f"{float(it['rating']):.0f}", "label": f"{int(it.get('rating_count') or 0)} 人评分", "url": url})
            return out
    except Exception:
        return []
    return []


def fetch_opencritic(client: httpx.Client, settings: dict[str, Any], en_name: str) -> dict[str, Any] | None:
    key = str(settings.get("opencritic_rapidapi_key") or "").strip()
    if not key or not en_name:
        return None
    hdr = {"X-RapidAPI-Key": key, "X-RapidAPI-Host": "opencritic-api.p.rapidapi.com"}
    try:
        r = client.get("https://opencritic-api.p.rapidapi.com/game/search", params={"criteria": en_name}, headers=hdr)
        if r.status_code != 200:
            return None
        hit = next((x for x in (r.json() or []) if _names_match(en_name, str(x.get("name") or ""))), None)
        if not hit:
            return None
        r2 = client.get(f"https://opencritic-api.p.rapidapi.com/game/{hit['id']}", headers=hdr)
        if r2.status_code != 200:
            return None
        j = r2.json() or {}
        sc = j.get("topCriticScore")
        if sc is None or float(sc) < 0:
            return None
        return {"source": "opencritic", "score100": round(float(sc), 1), "count": int(j.get("numTopCriticReviews") or 0), "method": "api",
                "raw": f"{float(sc):.0f}", "label": str(j.get("tier") or "Top Critic Average"),
                "url": f"https://opencritic.com/game/{hit['id']}/{j.get('url') or ''}".rstrip("/")}
    except Exception:
        return None


# =============================================================================
# AI: identity resolution + gap filling + interpretation (formula stays primary)
# =============================================================================

def _ai_enrich(game: dict[str, Any], found: dict[str, dict[str, Any]], want_fill: bool, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    from app import ai_service

    settings = settings or db.get_all_settings()
    # Use the fast tier (vision) with LOW thinking for quick factual lookup instead of flagship writer HIGH
    cfg = ai_service._resolve_provider(settings, tier="vision")
    if not cfg.get("api_key"):
        cfg = ai_service._resolve_provider(settings, tier="writer")
    if not cfg.get("api_key"):
        return {}
    fast_cfg = dict(cfg)
    if fast_cfg.get("provider") == "gemini" and str(fast_cfg.get("thinking_level") or "").upper() not in ("MINIMAL", "LOW"):
        fast_cfg["thinking_level"] = "LOW"
    have = "；".join(f"{SOURCE_META[k]['label']} {v.get('raw')}（{v.get('label') or ''}）" for k, v in found.items() if k in SOURCE_META) or "无"
    plat = f"{game.get('platform')}{('/' + game['sub_platform']) if game.get('sub_platform') else ''}"
    prompt = (
        f"你是严谨的游戏资料编辑。目标游戏：《{game['name']}》（平台：{plat}，发售年：{game.get('release_year') or '未知'}）。\n"
        f"已从官方接口获取的评分：{have}\n"
        + (
            "请联网检索并补充**缺失**的权威评分：Metacritic 媒体分（Metascore 及评测数）、OpenCritic、PlayStation 商店星级与评分人数，"
            "以及 Fami通等其它权威媒体分。只填写你在网页上明确看到的数字，找不到就填 null，严禁估算或编造。\n"
            if want_fill else "已有数据足够，不需要补充评分，只需完成下面的解读。\n"
        )
        + "注意：重制版 / 复刻版与原版是不同作品，必须对应当前这个版本。\n"
        "最后基于全部数据给出一句 40 字内的口碑解读，并给出对综合分的修正值 adjust（-3 到 3 之间的整数，仅在存在评论轰炸、口碑反转、版本差异等公式无法体现的情况时才非 0）。\n"
        "返回严格 JSON：\n"
        '{"en_name": "官方英文名", "aliases": ["官方中文名", "日文原名", "常见简称"], "mc_critic": {"score": 0-100 或 null, "count": 整数或 null, "url": ""}, '
        '"opencritic": {"score": null, "url": ""}, "ps_store": {"stars": 0-5 或 null, "count": 整数或 null, "url": ""}, '
        '"other_media": [{"name": "Famitsu", "score": "36/40"}], "web_score": 0-100 或 null（仅当以上都没有时，依据权威媒体给出的综合口碑分）, '
        '"note": "口碑解读", "adjust": 0}'
    )
    try:
        res = ai_service._call_llm(fast_cfg, [{"type": "text", "text": prompt}], expect_json=True, temperature=0.2,
                                   use_google_search=bool(want_fill and fast_cfg.get("provider") == "gemini"))
        return ai_service._extract_json(res.get("text") or "") or {}
    except Exception:
        return {}


# =============================================================================
# Orchestration
# =============================================================================

def refresh_game_ratings(
    game_id: int,
    use_ai: bool = True,
    client: httpx.Client | None = None,
    settings: dict[str, Any] | None = None,
    parallel_sources: bool | None = None,
) -> dict[str, Any]:
    g = db.get_game(game_id)
    if not g:
        raise ValueError("游戏不存在")
    settings = settings if settings is not None else db.get_all_settings()
    own = client is None
    if parallel_sources is None:
        parallel_sources = own  # standalone refresh runs hosts concurrently; batch refresh parallelizes across games
    client = client or _client()
    try:
        existing = {r["source"]: r for r in db.list_game_ratings(game_id)}
        manual = {k for k, v in existing.items() if v.get("is_manual")}
        found: dict[str, dict[str, Any]] = {}
        tag_bag: dict[str, Any] = {}
        alias_bag: list[str] = []

        def put(rec: dict[str, Any] | None) -> None:
            if not rec:
                return
            if rec.get("_tags"):
                tag_bag[rec["source"]] = rec["_tags"]
            if rec.get("_aliases"):
                alias_bag.extend(rec["_aliases"])
            if rec.get("score100") is not None and rec["source"] not in manual:
                found[rec["source"]] = rec

        appid = str(g.get("steam_appid") or "")
        name = str(g.get("name") or "")
        en_name = str(g.get("en_name") or "") or (name if re.search(r"[A-Za-z]", name) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", name) else "")

        def _fetch_en_sources(en: str) -> None:
            jobs: list[Callable[[], Any]] = []
            if "mc_critic" not in found:
                jobs.append(lambda: fetch_mc_page(client, en) or fetch_mc_via_steam(client, "", en))
            jobs.append(lambda: fetch_xbox(client, en))
            if settings.get("igdb_client_id") and settings.get("igdb_client_secret"):
                jobs.append(lambda: fetch_igdb(client, settings, en, g.get("release_year")))
            if settings.get("opencritic_rapidapi_key"):
                jobs.append(lambda: fetch_opencritic(client, settings, en))
            if parallel_sources and len(jobs) > 1:
                with ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix="gc-rt-src") as sex:
                    for res in [f.result() for f in [sex.submit(fn) for fn in jobs]]:
                        if isinstance(res, list):
                            for r in res:
                                put(r)
                        else:
                            put(res)
            else:
                for fn in jobs:
                    res = fn()
                    if isinstance(res, list):
                        for r in res:
                            put(r)
                    else:
                        put(res)

        # Phase 1: ALL fast public sources FIRST (before ever considering AI!)
        phase1_jobs: list[Callable[[], Any]] = []
        if appid and appid.isdigit():
            phase1_jobs.append(lambda: fetch_steam(client, appid))
            phase1_jobs.append(lambda: fetch_mc_via_steam(client, appid, en_name or name))
        phase1_jobs.append(lambda: fetch_bangumi(client, [name, en_name]))
        if en_name:
            phase1_jobs.append(lambda: fetch_mc_page(client, en_name))
            phase1_jobs.append(lambda: fetch_xbox(client, en_name))
            if settings.get("igdb_client_id") and settings.get("igdb_client_secret"):
                phase1_jobs.append(lambda: fetch_igdb(client, settings, en_name, g.get("release_year")))
            if settings.get("opencritic_rapidapi_key"):
                phase1_jobs.append(lambda: fetch_opencritic(client, settings, en_name))

        bgm_en = ""
        if parallel_sources and len(phase1_jobs) > 1:
            with ThreadPoolExecutor(max_workers=min(6, len(phase1_jobs)), thread_name_prefix="gc-rt-p1") as sex:
                futs = [sex.submit(fn) for fn in phase1_jobs]
                for f in futs:
                    try:
                        res = f.result()
                    except Exception:
                        continue
                    if isinstance(res, list):
                        for r in res:
                            put(r)
                    elif isinstance(res, dict):
                        if res.get("_en_name") and not en_name:
                            bgm_en = str(res["_en_name"])
                        put(res)
        else:
            for fn in phase1_jobs:
                try:
                    res = fn()
                except Exception:
                    continue
                if isinstance(res, list):
                    for r in res:
                        put(r)
                elif isinstance(res, dict):
                    if res.get("_en_name") and not en_name:
                        bgm_en = str(res["_en_name"])
                    put(res)

        # Free English title discovered from Bangumi -> fetch English public sources before AI!
        if bgm_en and not en_name:
            en_name = bgm_en[:120]
            db.update_game_rating_meta(game_id, {"en_name": en_name})
            _fetch_en_sources(en_name)

        # Phase 2: AI ONLY when still missing en_name OR still missing BOTH Steam and Metacritic
        need_fill = "steam" not in found and "mc_critic" not in found and "mc_critic" not in manual
        ai: dict[str, Any] = {}
        if use_ai and (not en_name or need_fill):
            ai = _ai_enrich(g, found, want_fill=need_fill, settings=settings)
            cand = str(ai.get("en_name") or "").strip()
            if cand and re.search(r"[A-Za-z]", cand) and not en_name:
                en_name = cand[:120]
                db.update_game_rating_meta(game_id, {"en_name": en_name})
                _fetch_en_sources(en_name)
                if "bangumi" not in found:
                    put(fetch_bangumi(client, [en_name]))

        # AI-sourced numbers (lower reliability), only for sources still missing
        if ai:
            mc = ai.get("mc_critic") or {}
            if "mc_critic" not in found and isinstance(mc, dict) and isinstance(mc.get("score"), (int, float)) and 1 <= mc["score"] <= 100:
                put({"source": "mc_critic", "score100": float(mc["score"]), "count": int(mc.get("count") or 0), "method": "ai",
                     "raw": str(int(mc["score"])), "label": "Metascore（AI 检索）", "url": str(mc.get("url") or "")})
            oc = ai.get("opencritic") or {}
            if "opencritic" not in found and isinstance(oc, dict) and isinstance(oc.get("score"), (int, float)) and 1 <= oc["score"] <= 100:
                put({"source": "opencritic", "score100": float(oc["score"]), "count": 0, "method": "ai",
                     "raw": str(int(oc["score"])), "label": "AI 检索", "url": str(oc.get("url") or "")})
            ps = ai.get("ps_store") or {}
            if "ps_store" not in found and isinstance(ps, dict) and isinstance(ps.get("stars"), (int, float)) and 0 < ps["stars"] <= 5:
                cnt = int(ps.get("count") or 0)
                put({"source": "ps_store", "score100": round(float(ps["stars"]) * 20, 1), "count": cnt, "method": "ai",
                     "raw": f"★{float(ps['stars']):.1f}", "label": f"{cnt:,} 人评分（AI 检索）" if cnt else "AI 检索", "url": str(ps.get("url") or "")})
            ws = ai.get("web_score")
            if isinstance(ws, (int, float)) and 1 <= ws <= 100:
                media = "、".join(f"{m.get('name')} {m.get('score')}" for m in (ai.get("other_media") or []) if isinstance(m, dict))[:120]
                put({"source": "ai_web", "score100": float(ws), "count": 0, "method": "ai", "raw": str(int(ws)), "label": media or "权威媒体综合"})

        for rec in found.values():
            db.upsert_game_rating(game_id, {k: v for k, v in rec.items() if not k.startswith("_")})

        # Non-AI classification from the same responses (Steam player-voted tags + Bangumi community tags)
        try:
            from app import game_tags
            auto = game_tags.build_auto_tags(tag_bag.get("steam"), tag_bag.get("bangumi"))
            if auto:
                game_tags.apply_auto_tags(game_id, auto)
        except Exception:
            pass

        patch: dict[str, Any] = {}
        if ai.get("note"):
            patch["gc_score_note"] = str(ai["note"]).strip()[:120]
        if "adjust" in ai:
            try:
                patch["gc_ai_adjust"] = max(-3, min(3, int(round(float(ai["adjust"])))))
            except Exception:
                pass
        if patch:
            db.update_game_rating_meta(game_id, patch)
        if ai.get("aliases") and isinstance(ai.get("aliases"), list):
            alias_bag.extend(str(x) for x in ai["aliases"] if x)
        if en_name:
            alias_bag.append(en_name)
        if alias_bag:
            try:
                db.add_game_aliases(game_id, alias_bag)
            except Exception:
                pass
        comp = recompute_game(game_id)
        return {"ok": True, "game_id": game_id, "fetched": sorted(found.keys()), "composite": comp,
                "ratings": db.list_game_ratings(game_id), "game": db.get_game(game_id)}
    finally:
        if own:
            client.close()


def batch_refresh(
    game_ids: list[int] | None = None,
    stale_days: int = 30,
    use_ai: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
    workers: int = 10,
    include_untagged: bool = False,
) -> dict[str, Any]:
    from app.config import is_demo_or_trial_game

    settings = db.get_all_settings()
    games = db.list_games()
    if game_ids:
        wanted = {int(x) for x in game_ids}
        pool = [g for g in games if int(g["id"]) in wanted]
    else:
        cutoff = time.time() - stale_days * 86400
        pool = []
        for g in games:
            if is_demo_or_trial_game(str(g.get("name") or "")):
                continue
            ts = str(g.get("rating_updated_at") or "")
            # Steam games that still lack vote-ranked platform tags are always worth one more pass
            want_tags = include_untagged and g.get("steam_appid") and not (g.get("auto_tags") or []) \
                and str(g.get("tag_source") or "") in ("", "auto")
            try:
                if ts and not want_tags and datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").timestamp() > cutoff:
                    continue
            except Exception:
                pass
            pool.append(g)
        # Played games first
        pool.sort(key=lambda g: -int(g.get("total_seconds") or 0))
    total = len(pool)
    done = ok = 0
    if not total:
        return {"ok": True, "total": 0, "updated": 0, "summary_text": "所有游戏评分都在有效期内，无需刷新"}

    eff_workers = max(1, min(16, int(workers or 10), total))
    if progress_cb:
        progress_cb(1, f"({eff_workers}路并发) 准备刷新 {total} 款游戏评分...")

    # Each worker thread gets its own persistent httpx.Client (no cross-thread pool contention)
    tls = threading.local()
    all_clients: list[httpx.Client] = []
    clients_lock = threading.Lock()

    def _worker(gid: int) -> dict[str, Any]:
        if cancel_event and cancel_event.is_set():
            return {}
        c = getattr(tls, "client", None)
        if c is None:
            c = _client(timeout=9.0, connect_timeout=3.5)
            tls.client = c
            with clients_lock:
                all_clients.append(c)
        return refresh_game_ratings(gid, use_ai=use_ai, client=c, settings=settings, parallel_sources=False)

    abort_exc: BaseException | None = None
    try:
        with ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="gc-ratings") as ex:
            futs = {ex.submit(_worker, int(g["id"])): g for g in pool}
            for fut in as_completed(futs):
                g = futs[fut]
                done += 1
                try:
                    if fut.result().get("fetched"):
                        ok += 1
                except Exception:
                    pass
                try:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("cancelled")
                    if progress_cb:
                        progress_cb(
                            int(done / total * 100),
                            f"({eff_workers}路并发) [{done}/{total}] 已命中 {ok} · 《{g['name'][:20]}》",
                        )
                except BaseException as exc:  # user cancelled -> drop all queued work immediately
                    abort_exc = exc
                    for f in futs:
                        f.cancel()
                    break
    finally:
        for c in all_clients:
            try:
                c.close()
            except Exception:
                pass
    if abort_exc is not None:
        from app.task_manager import TaskCancelledError
        raise abort_exc if isinstance(abort_exc, TaskCancelledError) else TaskCancelledError("任务已被用户撤销")
    return {
        "ok": True,
        "total": total,
        "updated": ok,
        "workers": eff_workers,
        "summary_text": f"评分刷新完成（{eff_workers}路并发）：{ok}/{total} 款游戏获取到评分",
    }
