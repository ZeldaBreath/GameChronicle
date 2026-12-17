"""Game reputation aggregation: multi-source ratings -> GC composite score (0-100) -> rarity tier.

Sources (each stored with its own fetched_at timestamp in `game_ratings`):
- mc_critic    Metacritic Metascore (Steam appdetails / Steam store search / metacritic.com JSON-LD + Nuxt / AI search)
- opencritic   OpenCritic Top Critic Average + Critics Recommend % (RapidAPI or AI grounded search)
- steam        Steam user reviews (SteamSpy / official appreviews), SteamDB-style formula
- ign          IGN review score (0-10 -> 0-100)
- gamespot     GameSpot review score (0-10 -> 0-100)
- famitsu      Famitsu / Fami通 review score (0-40 -> 0-100, e.g. 40/40 Platinum)
- edge         Edge Magazine review score (0-10 -> 0-100)
- igdb_critic  IGDB aggregated critic rating (optional Twitch app credentials)
- mc_user      Metacritic User Score (0-10 -> 0-100, scraped from Metacritic page or AI)
- backloggd    Backloggd gamer community 5-star rating
- bangumi      Bangumi community score (0-10)
- douban       Douban / 豆瓣游戏 community score (0-10)
- gamersky     游民星空 score (0-10)
- gcores       机核 score (0-10)
- launchbox    LaunchBox retro/arcade community score (0-5)
- xbox_store   Microsoft Store / Xbox star rating (public displaycatalog API)
- ps_store     PlayStation Store star rating (AI grounded web search or manual)
- nintendo     Nintendo eShop / player star rating (AI grounded web search or manual)
- igdb_user    IGDB user rating
- ai_web       AI grounded web-search supplement (fallback only when primary sources are missing)

Formula is primary; AI enriches missing authoritative critic/media/community sources, writes a one-line
interpretation and may adjust the final score by at most ±3.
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

# source -> (label, base_weight, n_full (sample size for full weight), bayes_m (prior strength, 0 = none), reliability, cat)
SOURCE_META: dict[str, dict[str, Any]] = {
    "mc_critic":   {"label": "Metacritic 媒体", "w": 30, "n_full": 20,   "m": 0,   "rel": 1.0, "cat": "critic_agg"},
    "opencritic":  {"label": "OpenCritic",      "w": 16, "n_full": 20,   "m": 0,   "rel": 1.0, "cat": "critic_agg"},
    "steam":       {"label": "Steam 用户评测",  "w": 30, "n_full": 1000, "m": 0,   "rel": 1.0, "cat": "user_major"},
    "igdb_critic": {"label": "IGDB 媒体",       "w": 8,  "n_full": 8,    "m": 0,   "rel": 1.0, "cat": "critic_agg"},
    "famitsu":     {"label": "Fami通",          "w": 7,  "n_full": 1,    "m": 0,   "rel": 1.0, "cat": "critic_media"},
    "ign":         {"label": "IGN",             "w": 7,  "n_full": 1,    "m": 0,   "rel": 1.0, "cat": "critic_media"},
    "edge":        {"label": "Edge",            "w": 7,  "n_full": 1,    "m": 0,   "rel": 1.0, "cat": "critic_media"},
    "gamespot":    {"label": "GameSpot",        "w": 6,  "n_full": 1,    "m": 0,   "rel": 1.0, "cat": "critic_media"},
    "backloggd":   {"label": "Backloggd 玩家",  "w": 7,  "n_full": 500,  "m": 40,  "rel": 1.0, "cat": "user_comm"},
    "bangumi":     {"label": "Bangumi",         "w": 6,  "n_full": 200,  "m": 35,  "rel": 1.0, "cat": "user_comm"},
    "mc_user":     {"label": "Metacritic 玩家", "w": 5,  "n_full": 500,  "m": 80,  "rel": 1.0, "cat": "user_comm"},
    "douban":      {"label": "豆瓣游戏",        "w": 5,  "n_full": 500,  "m": 60,  "rel": 1.0, "cat": "user_comm"},
    "launchbox":   {"label": "LaunchBox 复古库", "w": 6, "n_full": 40,   "m": 15,  "rel": 1.0, "cat": "user_comm"},
    "xbox_store":  {"label": "Xbox 商店",       "w": 5,  "n_full": 500,  "m": 150, "rel": 1.0, "cat": "store"},
    "ps_store":    {"label": "PS 商店",         "w": 5,  "n_full": 2000, "m": 300, "rel": 1.0, "cat": "store"},
    "nintendo":    {"label": "Nintendo 玩家",   "w": 4,  "n_full": 500,  "m": 100, "rel": 1.0, "cat": "store"},
    "gamersky":    {"label": "游民星空",        "w": 4,  "n_full": 500,  "m": 80,  "rel": 1.0, "cat": "user_comm"},
    "gcores":      {"label": "机核",            "w": 4,  "n_full": 100,  "m": 30,  "rel": 1.0, "cat": "user_comm"},
    "igdb_user":   {"label": "IGDB 玩家",       "w": 4,  "n_full": 50,   "m": 20,  "rel": 1.0, "cat": "user_comm"},
    "ai_web":      {"label": "AI 检索补充",     "w": 3,  "n_full": 1,    "m": 0,   "rel": 1.0, "cat": "fallback"},
}
CRITIC_AGG_SOURCES = frozenset({"mc_critic", "opencritic", "igdb_critic"})
CRITIC_MEDIA_SOURCES = frozenset({"ign", "gamespot", "famitsu", "edge"})
CRITIC_SOURCES = CRITIC_AGG_SOURCES | CRITIC_MEDIA_SOURCES
AUTHORITATIVE_ENRICH_SOURCES = ("opencritic", "ign", "gamespot", "famitsu", "edge")
SECONDARY_USER_SOURCES = frozenset({
    "bangumi", "xbox_store", "ps_store", "nintendo", "mc_user",
    "douban", "gamersky", "gcores", "backloggd", "launchbox", "igdb_user",
})

# Reliability multiplier by how the value was obtained
METHOD_REL = {"api": 1.0, "scrape": 0.90, "ai": 0.78, "manual": 1.0}
PRIOR = 68.0
RARITY_ORDER = ["UR", "SSR", "SR", "R", "N", "C", "D"]

# Piecewise anchor curves aligning inflated/strict third-party scales onto Metacritic's 0-100 scale:
# - Xbox / PS / Nintendo 5-star ratings inflate mediocre titles (★3.7*20=74 -> ~61.6; ★4.5 -> 83; ★4.8 -> 91)
# - Steam binary positive% runs ~+6 pts higher than critics (96% -> 93.5, 85% -> 80, 75% -> 69, 65% -> 58)
# - Bangumi 10-pt community scale runs ~-8 pts stricter than critics (8.5 -> 91.5, 8.0 -> 86, 7.0 -> 73)
# - Famitsu /40 tends to cluster 34-37 generously while 39-40/40 marks all-time Platinum legends
# - Edge /10 is notoriously strict (only ~25 games in history have received 10/10 -> 99)
_STORE_STAR_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (1.0, 10.0), (2.5, 35.0), (3.5, 56.0),
    (4.0, 70.0), (4.5, 83.0), (4.8, 91.0), (5.0, 96.0),
)
_STEAM_PCT_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (30.0, 26.0), (50.0, 44.0), (65.0, 58.0),
    (75.0, 69.0), (85.0, 80.0), (92.0, 88.0), (96.0, 93.5),
    (98.5, 97.0), (100.0, 98.5),
)
_BANGUMI_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (40.0, 36.0), (50.0, 48.0), (60.0, 60.0),
    (70.0, 73.0), (75.0, 80.0), (80.0, 86.0), (85.0, 91.5),
    (90.0, 96.0), (100.0, 99.0),
)
_COMMUNITY_5STAR_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (1.5, 22.0), (2.5, 48.0), (3.0, 62.0),
    (3.5, 73.0), (4.0, 84.0), (4.35, 90.5), (4.6, 95.0), (5.0, 98.5),
)
_FAMITSU_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (50.0, 48.0), (70.0, 66.0), (75.0, 71.0),
    (80.0, 76.0), (85.0, 81.5), (90.0, 87.0), (92.5, 90.0),
    (95.0, 93.0), (97.5, 95.5), (100.0, 98.0),
)
_MEDIA_10_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (50.0, 50.0), (60.0, 60.0), (70.0, 71.0),
    (80.0, 81.5), (85.0, 86.5), (90.0, 91.5), (95.0, 95.5), (100.0, 98.0),
)
_EDGE_10_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (50.0, 56.0), (60.0, 68.0), (70.0, 78.0),
    (80.0, 86.0), (90.0, 93.0), (100.0, 99.0),
)
_USER_10_CURVE: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (40.0, 40.0), (60.0, 61.0), (70.0, 72.0),
    (80.0, 82.0), (85.0, 87.5), (90.0, 93.0), (95.0, 97.0), (100.0, 99.0),
)


def famitsu_tier_label(score40: float) -> str:
    """Official Famitsu Hall of Fame tier (白金/黄金/白银殿堂)."""
    if score40 >= 40:
        return "满分白金殿堂"
    if score40 >= 35:
        return "白金殿堂"
    if score40 >= 32:
        return "黄金殿堂"
    if score40 >= 30:
        return "白银殿堂"
    return "Fami通评分"


def _piecewise_map(val: float, curve: tuple[tuple[float, float], ...]) -> float:
    x = max(curve[0][0], min(curve[-1][0], float(val)))
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if x <= x1:
            return y0 + (x - x0) / max(1e-9, (x1 - x0)) * (y1 - y0)
    return curve[-1][1]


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
    s = float(score100)
    if source in ("xbox_store", "ps_store", "nintendo"):
        s = _piecewise_map(s / 20.0, _STORE_STAR_CURVE)
    elif source in ("backloggd", "launchbox"):
        s = _piecewise_map(s / 20.0, _COMMUNITY_5STAR_CURVE)
    elif source == "steam":
        s = _piecewise_map(s, _STEAM_PCT_CURVE)
    elif source == "bangumi":
        s = _piecewise_map(s, _BANGUMI_CURVE)
    elif source == "famitsu":
        s = _piecewise_map(s, _FAMITSU_CURVE)
    elif source in ("ign", "gamespot"):
        s = _piecewise_map(s, _MEDIA_10_CURVE)
    elif source == "edge":
        s = _piecewise_map(s, _EDGE_10_CURVE)
    elif source in ("mc_user", "douban", "gamersky", "gcores"):
        s = _piecewise_map(s, _USER_10_CURVE)
    meta = SOURCE_META.get(source, {})
    m = float(meta.get("m") or 0)
    if m > 0 and count > 0:
        s = (count * s + m * PRIOR) / (count + m)
    return s


def compute_composite(ratings: list[dict[str, Any]], ai_adjust: float = 0.0) -> dict[str, Any]:
    """Weighted composite of all available sources (calibrated onto Metacritic 0-100 scale).

    Includes critic-consensus outlier damping so a single noisy store/community outlier
    cannot drag an acclaimed 92+ critic-consensus masterpiece below UR (传世神作).
    """
    raw_parts: list[dict[str, Any]] = []
    has_primary = any(
        r["source"] in ({"steam"} | CRITIC_SOURCES) and r.get("score100") is not None
        for r in ratings
    )
    has_critic = any(
        r["source"] in CRITIC_SOURCES and r.get("score100") is not None
        for r in ratings
    )
    for r in ratings:
        src = r["source"]
        meta = SOURCE_META.get(src)
        if not meta or r.get("score100") is None:
            continue
        if src == "ai_web" and has_primary:
            continue  # AI supplement only kicks in when real primary data is absent
        cnt = int(r.get("count") or 0)
        method = "manual" if r.get("is_manual") else (r.get("method") or "api")
        if meta["n_full"] <= 1:
            frac = 1.0
        elif cnt > 0:
            frac = min(1.0, cnt / meta["n_full"])
        else:
            # Official API / manual Metacritic or OpenCritic scores already require multiple critic reviews
            frac = 0.65 if (src in CRITIC_AGG_SOURCES and method in ("api", "manual")) else 0.5
        w_eff = meta["w"] * METHOD_REL.get(method, 1.0) * math.sqrt(max(0.05, frac))
        s = _adjusted_score(src, float(r["score100"]), cnt)
        raw_parts.append({
            "source": src,
            "score": round(s, 1),
            "weight": w_eff,
            "cnt": cnt,
            "frac": frac,
            "method": method,
            "cat": meta.get("cat", ""),
        })
    if not raw_parts:
        return {"score": None, "confidence": "", "rarity": "", "parts": []}

    # Critic-consensus outlier damping: protect elite critic consensus (MC/OC/IGN/GS/Famitsu/Edge >= 88)
    # from being unfairly dragged down by a single noisy secondary store/community outlier or review bomb.
    critic_parts = [p for p in raw_parts if p["source"] in CRITIC_SOURCES]
    critic_w = sum(p["weight"] for p in critic_parts)
    if critic_parts and critic_w >= 16.0:
        critic_avg = sum(p["score"] * p["weight"] for p in critic_parts) / critic_w
        if critic_avg >= 88.0:
            for p in raw_parts:
                if p["source"] in SECONDARY_USER_SOURCES:
                    gap = critic_avg - p["score"]
                    if gap > 8.0:
                        p["weight"] *= max(0.25, 1.0 - (gap - 8.0) / 18.0)

    tot_w = sum(p["weight"] for p in raw_parts)
    base = sum(p["score"] * p["weight"] for p in raw_parts) / tot_w
    adj = max(-3.0, min(3.0, float(ai_adjust or 0)))
    score = round(max(0.0, min(100.0, base + adj)), 1)

    # High confidence when:
    # 1) A major critic aggregator (MC/OC) alone has >= 20 real reviews (or >= 25 AI-grounded reviews), OR
    # 2) Solid core source (Steam >= 500, MC/OC >= 10 or official API/manual, or >= 3 flagship media outlets)
    #    combined with >= 2 sources and total effective weight >= 24.
    media_cnt = sum(1 for p in raw_parts if p["cat"] == "critic_media")
    has_agg = any(p["source"] in ("mc_critic", "opencritic") for p in raw_parts)
    solid_agg = any(
        p["source"] in ("mc_critic", "opencritic")
        and (
            (p["cnt"] >= 20 and p["method"] in ("api", "scrape", "manual"))
            or (p["cnt"] >= 25 and p["method"] == "ai")
        )
        for p in raw_parts
    ) or (has_agg and media_cnt >= 2 and tot_w >= 24.0)
    core_solid = any(
        (p["source"] == "steam" and p["cnt"] >= 500)
        or (
            p["source"] in ("mc_critic", "opencritic")
            and (p["cnt"] >= 10 or (p["cnt"] == 0 and p["method"] in ("api", "manual")))
        )
        for p in raw_parts
    ) or media_cnt >= 3

    if solid_agg or (core_solid and tot_w >= 24.0 and len(raw_parts) >= 2):
        confidence = "high"
    elif tot_w >= 15.0:
        confidence = "medium"
    else:
        confidence = "low"

    parts = [
        {"source": p["source"], "score": p["score"], "weight": round(p["weight"], 2)}
        for p in raw_parts
    ]
    return {
        "score": score,
        "confidence": confidence,
        "rarity": rarity_for(score, confidence, has_critic=has_critic),
        "parts": parts,
        "base": round(base, 1),
        "ai_adjust": adj,
    }


def rarity_for(score: float | None, confidence: str, has_critic: bool = True) -> str:
    """7-tier strict reputation ladder: UR / SSR / SR / R / N / C / D.

    Uses rounded integer score so the displayed score badge (e.g. 71) always matches its tier cutoff.
    """
    if score is None:
        return ""
    s = int(round(float(score)))
    if s >= 92:
        return "UR" if (confidence == "high" and has_critic) else "SSR"
    if s >= 86:
        return "SSR"
    if s >= 79:
        return "SR"
    if s >= 71:
        return "R"
    if s >= 60:
        return "N"
    if s >= 48:
        return "C"
    return "D"


def recompute_game(game_id: int) -> dict[str, Any]:
    ratings = db.list_game_ratings(game_id)
    g = db.get_game(game_id) or {}
    comp = compute_composite(ratings, ai_adjust=float(g.get("gc_ai_adjust") or 0))
    db.update_game_reputation(game_id, comp["score"], comp["rarity"], comp["confidence"])
    return comp


def recompute_all_games() -> dict[str, Any]:
    """Instant offline recalculation of all rated games from stored `game_ratings` (preserves timestamps)."""
    by_g: dict[int, list[dict[str, Any]]] = {}
    with db.get_db() as conn:
        for r in conn.execute("SELECT * FROM game_ratings").fetchall():
            by_g.setdefault(int(r["game_id"]), []).append(dict(r))
        adj_map = {
            int(r["id"]): float(r["gc_ai_adjust"] or 0.0)
            for r in conn.execute("SELECT id, gc_ai_adjust FROM games").fetchall()
        }
        counts: dict[str, int] = {k: 0 for k in RARITY_ORDER}
        updated = 0
        for gid, rs in by_g.items():
            if gid not in adj_map:
                continue
            comp = compute_composite(rs, ai_adjust=adj_map[gid])
            conn.execute(
                "UPDATE games SET gc_score = ?, gc_rarity = ?, gc_confidence = ? WHERE id = ?",
                (comp["score"], comp["rarity"] or "", comp["confidence"] or "", gid),
            )
            if comp["rarity"] in counts:
                counts[comp["rarity"]] += 1
            updated += 1
    return {"ok": True, "recomputed": updated, "counts": counts}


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
        if not st:
            return False
        if time.time() < st[1]:
            return True
        # Cooldown expired: reset consecutive failure count so one transient blip doesn't immediately re-ban
        if st[1] > 0.0:
            st[0] = 0
            st[1] = 0.0
        return False


def _host_mark(host: str, ok: bool) -> None:
    with _HOST_LOCK:
        st = _HOST_FAILS.setdefault(host, [0, 0.0])
        if ok:
            st[0] = 0
            st[1] = 0.0
        else:
            st[0] += 1
            if st[0] >= 3:
                st[1] = time.time() + 600


def _get_json(client: httpx.Client, url: str, retries: int = 1, **kw: Any) -> Any:
    """GET JSON with retries + a thread-safe per-host circuit breaker (unreachable hosts are skipped for 10 min)."""
    host = httpx.URL(url).host
    if _host_blocked(host):
        return None
    last: Exception | None = None
    transport_failed = False
    for i in range(retries + 1):
        try:
            r = client.get(url, **kw)
            _host_mark(host, True)
            if r.status_code == 200:
                if "steamspy.com" in host:
                    with _STEAMSPY_LOCK:
                        _STEAMSPY_GAP[0] = max(0.28, _STEAMSPY_GAP[0] - 0.05)
                try:
                    return r.json()
                except ValueError:
                    # Malformed JSON / HTML interstitial on HTTP 200 must NOT trip the host network circuit breaker
                    return None
            if r.status_code in (403, 404):
                return None
            if r.status_code == 429:
                if "steamspy.com" in host:
                    with _STEAMSPY_LOCK:
                        _STEAMSPY_GAP[0] = min(1.2, _STEAMSPY_GAP[0] + 0.3)
                time.sleep(1.2 * (i + 1))
                continue
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last = exc
            transport_failed = True
        except Exception as exc:
            last = exc
        if i < retries:
            time.sleep(0.5 * (i + 1))
    if last:
        if transport_failed:
            _host_mark(host, False)
        raise last
    return None


_EDITION_SUFFIX_RE = re.compile(
    r"""(?:\s*[-–—:|/]\s*|\s+)(?:
        nintendo\s+switch\s*2\s+edition
        | switch\s*2\s+edition
        | nintendo\s+switch\s+edition
        | switch\s+edition
        | ps5\s+edition
        | xbox\s+series\s+x(?:\|s)?\s+edition
        | game\s+of\s+the\s+year\s+edition
        | goty\s+edition
        | definitive\s+edition
        | enhanced\s+edition
        | complete\s+edition
        | ultimate\s+edition
        | deluxe\s+edition
        | special\s+edition
        | standard\s+edition
        | tarnished\s+edition
        | the\s+old\s+hunters\s+edition
        | director'?s\s+cut
        | remastered
        | hd
        | 完全版 | 决定版 | 高清版 | 终极版 | 年度版
    )\s*$""",
    re.I | re.X,
)


def _clean_title_chars(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\u3000", " ").replace("™", "").replace("®", "").replace("©", "")).strip()


def _strip_edition_suffix(s: str) -> str:
    cur = _clean_title_chars(s)
    for _ in range(2):
        nxt = _EDITION_SUFFIX_RE.sub("", cur).strip(" -–—:|/")
        if not nxt or nxt == cur:
            break
        cur = nxt
    return cur


def _canon(s: str) -> str:
    return platform_sync._canon_key(re.sub(r"\(\d{4}\)", "", _clean_title_chars(s)))


_TOLERATED_CANON_SUFFIXES: tuple[str, ...] = (
    "nintendoswitch2edition", "switch2edition", "nintendoswitchedition", "switchedition",
    "gotyedition", "gameoftheyearedition", "definitiveedition", "enhancededition",
    "deluxeedition", "standardedition", "completeedition", "specialedition", "ultimateedition",
    "tarnishededition", "remastered", "directorscut", "hd",
)


def _names_match(a: str, b: str) -> bool:
    ca, cb = _canon(a), _canon(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    for suf in _TOLERATED_CANON_SUFFIXES:
        if cb.endswith(suf) and cb[: -len(suf)] == ca:
            return True
        if ca.endswith(suf) and ca[: -len(suf)] == cb:
            return True
    return False


def _slugify(name: str) -> str:
    s = _clean_title_chars(name).lower().replace("&", "and")
    s = re.sub(r"[':’.,!?]", "", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


# =============================================================================
# Source fetchers -> each returns dict or None
# =============================================================================

_STEAMSPY_LOCK = threading.Lock()
_STEAMSPY_LAST = [0.0]
_STEAMSPY_GAP = [0.28]  # fast polite default; widens automatically on HTTP 429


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
        # Reserve next rate-limit slot under lock, then sleep OUTSIDE lock so other threads don't stall on mutex
        with _STEAMSPY_LOCK:
            now_s = time.monotonic()
            next_slot = max(now_s, _STEAMSPY_LAST[0] + _STEAMSPY_GAP[0])
            wait = next_slot - now_s
            _STEAMSPY_LAST[0] = next_slot
        if wait > 0:
            time.sleep(wait)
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


def fetch_mc_bundle(client: httpx.Client, en_name: str) -> list[dict[str, Any]]:
    """Fetch Metacritic critic Metascore AND user score from metacritic.com in a single request.

    Tries exact slug first, then falls back to edition-stripped base title (e.g. Nintendo Switch 2 Edition -> base game)
    when Metacritic hosts the title under its canonical slug.
    """
    cands: list[tuple[str, str]] = []
    exact_slug = _slugify(en_name)
    if exact_slug:
        cands.append((en_name, exact_slug))
    base_name = _strip_edition_suffix(en_name)
    base_slug = _slugify(base_name) if base_name and base_name != en_name else ""
    if base_slug and len(base_slug) >= 4 and base_slug != exact_slug:
        cands.append((base_name, base_slug))

    if _host_blocked("www.metacritic.com"):
        return []
    for cand_name, slug in cands:
        url = f"https://www.metacritic.com/game/{slug}/"
        try:
            r = client.get(url, headers={"Accept-Language": "en-US,en;q=0.9"})
            _host_mark("www.metacritic.com", True)
            if r.status_code != 200:
                continue
            out: list[dict[str, Any]] = []
            title_ok = False
            for blob in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', r.text, re.S):
                try:
                    j = json.loads(blob)
                except Exception:
                    continue
                if not isinstance(j, dict):
                    continue
                page_name = str(j.get("name") or "")
                if page_name and (_names_match(cand_name, page_name) or _names_match(en_name, page_name)):
                    title_ok = True
                ag = j.get("aggregateRating")
                if ag and ag.get("ratingValue") is not None:
                    if page_name and not (_names_match(cand_name, page_name) or _names_match(en_name, page_name)):
                        return []
                    title_ok = True
                    sc = float(ag["ratingValue"])
                    if 1 <= sc <= 100:
                        out.append({
                            "source": "mc_critic",
                            "score100": sc,
                            "count": int(ag.get("reviewCount") or 0),
                            "method": "scrape",
                            "raw": str(int(round(sc))),
                            "label": "Metascore",
                            "url": url,
                        })
                        break

            # Parse __NUXT_DATA__ for Metacritic User Score (and critic fallback if JSON-LD omitted it)
            m_nuxt = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
            if m_nuxt:
                try:
                    arr = json.loads(m_nuxt.group(1))
                    user_prefix = f"/game/{slug}/user-reviews/"
                    critic_prefix = f"/game/{slug}/critic-reviews/"

                    def _res_val(val: Any) -> Any:
                        return arr[val] if isinstance(val, int) and 0 <= val < len(arr) else val

                    # Verify slug title if JSON-LD didn't already confirm it
                    if not title_ok:
                        for item in arr[:120]:
                            if isinstance(item, dict) and item.get("slug") is not None and item.get("title") is not None:
                                if str(_res_val(item["slug"]) or "") == slug:
                                    t_str = str(_res_val(item["title"]) or "")
                                    if _names_match(cand_name, t_str) or _names_match(en_name, t_str):
                                        title_ok = True
                                        break

                    if title_ok:
                        has_critic = any(x["source"] == "mc_critic" for x in out)
                        has_user = False
                        for item in arr:
                            if not isinstance(item, dict) or "reviewCount" not in item or "max" not in item:
                                continue
                            u_str = str(_res_val(item.get("url")) or "")
                            mx = _res_val(item.get("max"))
                            sc_v = _res_val(item.get("score"))
                            rc_v = _res_val(item.get("reviewCount"))
                            if not isinstance(sc_v, (int, float)) or not isinstance(rc_v, (int, float)):
                                continue
                            if not has_critic and mx == 100 and u_str.startswith(critic_prefix) and 1 <= float(sc_v) <= 100:
                                out.append({
                                    "source": "mc_critic",
                                    "score100": float(sc_v),
                                    "count": int(rc_v),
                                    "method": "scrape",
                                    "raw": str(int(round(float(sc_v)))),
                                    "label": "Metascore",
                                    "url": url,
                                })
                                has_critic = True
                            elif not has_user and mx == 10 and u_str.startswith(user_prefix) and 0.5 <= float(sc_v) <= 10.0 and int(rc_v) >= 10:
                                out.append({
                                    "source": "mc_user",
                                    "score100": round(float(sc_v) * 10.0, 1),
                                    "count": int(rc_v),
                                    "method": "scrape",
                                    "raw": f"{float(sc_v):.1f}",
                                    "label": f"{int(rc_v):,} 人评分",
                                    "url": f"https://www.metacritic.com{user_prefix}",
                                })
                                has_user = True
                            if has_critic and has_user:
                                break
                except Exception:
                    pass
            if out:
                return out
        except (httpx.TransportError, httpx.TimeoutException):
            _host_mark("www.metacritic.com", False)
            if _host_blocked("www.metacritic.com"):
                return []
            continue
        except Exception:
            continue
    return []


def fetch_mc_page(client: httpx.Client, en_name: str) -> dict[str, Any] | None:
    """metacritic.com critic Metascore + review count (backward-compatible single-dict wrapper)."""
    for rec in fetch_mc_bundle(client, en_name):
        if rec.get("source") == "mc_critic":
            return rec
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


def fetch_bangumi(client: httpx.Client, names: list[str], min_votes: int = 3) -> dict[str, Any] | None:
    expanded: list[str] = []
    for raw_n in names:
        clean = _clean_title_chars(str(raw_n or ""))
        if not clean:
            continue
        if clean not in expanded:
            expanded.append(clean)
        stripped = _strip_edition_suffix(clean)
        if stripped and stripped != clean and len(stripped) >= 2 and stripped not in expanded:
            expanded.append(stripped)
    dedup_kw = expanded[:6]
    for kw in dedup_kw:
        try:
            r = client.post("https://api.bgm.tv/v0/search/subjects?limit=6", json={"keyword": kw, "filter": {"type": [4]}},
                            headers={"User-Agent": "ZeldaBreath/GameChronicle (https://github.com/ZeldaBreath/GameChronicle)"})
            if r.status_code != 200:
                continue
            for it in (r.json() or {}).get("data") or []:
                rt = it.get("rating") or {}
                if not rt.get("score") or int(rt.get("total") or 0) < min_votes:
                    continue
                if any(_names_match(n, str(it.get(k) or "")) for n in dedup_kw if n for k in ("name", "name_cn")):
                    sc, tot = float(rt["score"]), int(rt["total"])
                    orig = str(it.get("name") or "").strip()
                    bgm_en = orig if (orig and re.search(r"[A-Za-z]", orig) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", orig)) else ""
                    return {"source": "bangumi", "score100": round(sc * 10, 1), "count": tot, "method": "api",
                            "raw": f"{sc:.1f}", "label": f"{tot:,} 人评分", "url": f"https://bgm.tv/subject/{it.get('id')}",
                            "_tags": it.get("tags") if isinstance(it.get("tags"), list) else [], "_en_name": bgm_en,
                            "_summary": str(it.get("summary") or "").strip(),
                            "_aliases": [x for x in (orig, str(it.get("name_cn") or "").strip()) if x]}
        except Exception:
            continue
    return None


def fetch_backloggd(client: httpx.Client, en_name: str) -> dict[str, Any] | None:
    """Backloggd (IGDB-backed gamer community) 5-star rating — great coverage for retro, arcade & modern titles."""
    cands: list[tuple[str, str]] = []
    exact_slug = _slugify(en_name)
    if exact_slug and len(exact_slug) >= 2:
        cands.append((en_name, exact_slug))
    base_name = _strip_edition_suffix(en_name)
    base_slug = _slugify(base_name) if base_name and base_name != en_name else ""
    if base_slug and len(base_slug) >= 4 and base_slug != exact_slug:
        cands.append((base_name, base_slug))

    if _host_blocked("www.backloggd.com"):
        return None
    for cand_name, slug in cands:
        url = f"https://www.backloggd.com/games/{slug}/"
        try:
            r = client.get(url, headers={"Accept-Language": "en-US,en;q=0.9"})
            _host_mark("www.backloggd.com", True)
            if r.status_code != 200:
                continue
            m_title = re.search(r"<h1[^>]*class=\"[^\"]*game-title[^\"]*\"[^>]*>(.*?)</h1>", r.text, re.I | re.S)
            if not m_title:
                m_title = re.search(r"<title>\s*(.*?)\s*(?:\||-|\u2014)\s*Backloggd", r.text, re.I | re.S)
            page_title = re.sub(r"<[^>]+>", "", m_title.group(1)).strip() if m_title else ""
            if page_title and not (_names_match(cand_name, page_title) or _names_match(en_name, page_title)) and _canon(cand_name) not in _canon(page_title):
                continue
            m_sc = re.search(r'"ratingValue"\s*:\s*"?([\d.]+)"?', r.text) or re.search(r'id="score"[^>]*>\s*([\d.]+)', r.text)
            if not m_sc:
                continue
            stars = float(m_sc.group(1))
            if not (0.5 <= stars <= 5.0):
                continue
            m_cnt = re.search(r'"ratingCount"\s*:\s*"?(\d+)"?', r.text) or re.search(r'([\d,]+)\s*ratings', r.text, re.I)
            cnt = int(m_cnt.group(1).replace(",", "")) if m_cnt else 0
            if cnt < 5:
                continue
            return {
                "source": "backloggd",
                "score100": round(stars * 20.0, 1),
                "count": cnt,
                "method": "scrape",
                "raw": f"★{stars:.2f}",
                "label": f"{cnt:,} 位玩家",
                "url": url,
            }
        except (httpx.TransportError, httpx.TimeoutException):
            _host_mark("www.backloggd.com", False)
            if _host_blocked("www.backloggd.com"):
                return None
            continue
        except Exception:
            continue
    return None


_LB_PLAT_HINTS: dict[str, tuple[str, ...]] = {
    "SS": ("saturn",), "DC": ("dreamcast",), "PS1": ("playstation",), "PS2": ("playstation 2",),
    "PS3": ("playstation 3",), "PSP": ("psp",), "PSV": ("playstation vita", "vita"),
    "N64": ("nintendo 64",), "NGC": ("gamecube",),
    "WII": ("wii",), "WII U": ("wii u",), "SFC": ("super nintendo", "snes"), "FC": ("nintendo entertainment", "nes"),
    "MD": ("genesis", "mega drive"), "GBA": ("game boy advance",), "GB / GBC": ("game boy",),
    "NDS": ("nintendo ds",), "3DS": ("3ds",), "街机 ARCADE": ("arcade",),
    "XBOX / 360": ("xbox 360", "xbox"), "XBOX 360": ("xbox 360",),
}


def _is_retro_platform(platform: str, sub_platform: str = "") -> bool:
    """True only for genuine retro emulators / handhelds / legacy hardware (NOT modern PS5/PS4/XSX/NS2 sub-platforms)."""
    return platform in ("模拟器", "掌机实机") or (sub_platform.strip().upper() in _LB_PLAT_HINTS)


def fetch_launchbox(client: httpx.Client, en_name: str, sub_platform: str = "") -> dict[str, Any] | None:
    """LaunchBox GamesDB — authoritative retro console/arcade database with community ratings & box-back overviews."""
    q = (en_name or "").strip()
    if not q or not re.search(r"[A-Za-z]", q):
        return None
    # Strip parenthetical region tags or long subtitle prefixes for cleaner search
    clean_q = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", q).strip()
    if " - " in clean_q and len(clean_q) > 26:
        # e.g. "Senkutsu Katsuryu Taisen - Chaos Seed" -> try both full & subtitle
        queries = [clean_q, clean_q.split(" - ", 1)[1].strip()]
    else:
        queries = [clean_q]

    import urllib.parse as _up
    sub_u = (sub_platform or "").upper()
    plat_hints = _LB_PLAT_HINTS.get(sub_u, ())

    for cand_q in queries:
        if len(cand_q) < 2:
            continue
        try:
            r = client.get(f"https://gamesdb.launchbox-app.com/games/results/{_up.quote(cand_q)}")
            if r.status_code != 200:
                continue
            links = list(dict.fromkeys(re.findall(r'href="(/games/details/\d+-[^"]+)"', r.text)))
            if not links:
                continue
            # Inspect top 3 candidate detail pages to match title & platform
            best_hit: dict[str, Any] | None = None
            for lk in links[:3]:
                url = "https://gamesdb.launchbox-app.com" + lk
                rd = client.get(url)
                if rd.status_code != 200:
                    continue
                m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', rd.text, re.S)
                if not m:
                    continue
                arr = json.loads(m.group(1))
                obj = next((x for x in arr[:45] if isinstance(x, dict) and ("communityRating" in x or "overview" in x)), None)
                if not obj:
                    continue

                def _rv(key: str) -> Any:
                    v = obj.get(key)
                    return arr[v] if isinstance(v, int) and 0 <= v < len(arr) else v

                gname = str(_rv("name") or "").strip()
                if not gname:
                    continue
                if not (_names_match(cand_q, gname) or _names_match(clean_q, gname) or _canon(cand_q) in _canon(gname) or _canon(gname) in _canon(clean_q)):
                    continue
                plat_obj = _rv("platform")
                plat_name = ""
                if isinstance(plat_obj, dict):
                    pn_idx = plat_obj.get("name")
                    plat_name = str(arr[pn_idx] if isinstance(pn_idx, int) and pn_idx < len(arr) else (pn_idx or "")).strip()
                stars_raw = _rv("communityRating")
                votes_raw = _rv("totalVotes")
                overview = str(_rv("overview") or "").strip()
                stars = float(stars_raw) if isinstance(stars_raw, (int, float)) else 0.0
                votes = int(votes_raw) if isinstance(votes_raw, (int, float)) else 0
                plat_match = bool(plat_hints and any(h in plat_name.lower() for h in plat_hints))
                rec = {
                    "source": "launchbox",
                    "score100": round(stars * 20.0, 1) if (0.5 <= stars <= 5.0 and votes >= 2) else None,
                    "count": votes,
                    "method": "scrape",
                    "raw": f"★{stars:.2f}" if stars else "",
                    "label": f"{votes} 人评分{(' · ' + plat_name) if plat_name else ''}",
                    "url": url,
                    "_overview": overview,
                    "_plat_match": plat_match,
                }
                if best_hit is None or (plat_match and not best_hit.get("_plat_match")) or (votes > best_hit.get("count", 0) and not best_hit.get("_plat_match")):
                    best_hit = rec
                if plat_match and rec["score100"] is not None:
                    break
            if best_hit and (best_hit["score100"] is not None or best_hit.get("_overview")):
                return best_hit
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
# AI: identity resolution + authoritative media enrichment + interpretation
# =============================================================================

def _parse_frac_score(val: Any, max_scale: float) -> float | None:
    """Parse numeric score or fraction string like '40/40', '10/10', '9.5/10', '96' into [0, max_scale]."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if (0 < f <= max_scale) else None
    s = str(val).strip()
    if not s:
        return None
    m = re.match(r"^[★☆]?\s*([\d.]+)\s*(?:/\s*([\d.]+))?", s)
    if not m:
        return None
    num = float(m.group(1))
    den = float(m.group(2)) if m.group(2) else None
    if den and den > 0:
        if abs(den - max_scale) < 0.01:
            return num if 0 < num <= max_scale else None
        scaled = num / den * max_scale
        return scaled if 0 < scaled <= max_scale else None
    return num if 0 < num <= max_scale else None


def _parse_ai_rating_records(
    ai: dict[str, Any],
    protected: set[str],
    allow_ps: bool = True,
    allow_nintendo: bool = True,
) -> list[dict[str, Any]]:
    """Normalize AI-returned authoritative review scores into `game_ratings` rows.

    Accepts both rich dict payloads (from `_ai_enrich`) and compact scalar payloads (from `_ai_enrich_batch`),
    and promotes recognized outlets inside `other_media` (IGN, GameSpot, Famitsu, Edge, Douban, 游民星空, 机核).
    """
    out: dict[str, dict[str, Any]] = {}

    def _can_add(src: str) -> bool:
        return src in SOURCE_META and src not in protected and src not in out

    def _as_dict(v: Any, key: str = "score") -> dict[str, Any]:
        if isinstance(v, dict):
            return v
        if isinstance(v, (int, float, str)):
            return {key: v}
        return {}

    # 1. Metacritic Critic (0-100)
    mc = _as_dict(ai.get("mc_critic"))
    if _can_add("mc_critic"):
        sc = _parse_frac_score(mc.get("score"), 100.0)
        if sc is not None and sc >= 1:
            cnt = int(mc.get("count") or 0) if str(mc.get("count") or "").isdigit() else 0
            out["mc_critic"] = {
                "source": "mc_critic",
                "score100": round(sc, 1),
                "count": cnt,
                "method": "ai",
                "raw": str(int(round(sc))),
                "label": f"{cnt} 家媒体（AI）" if cnt else "Metascore（AI 检索）",
                "url": str(mc.get("url") or ""),
            }

    # 2. Metacritic User (0-10)
    mcu = _as_dict(ai.get("mc_user"))
    if _can_add("mc_user"):
        sc = _parse_frac_score(mcu.get("score"), 10.0)
        if sc is not None and sc >= 0.5:
            cnt = int(mcu.get("count") or 0) if str(mcu.get("count") or "").isdigit() else 0
            out["mc_user"] = {
                "source": "mc_user",
                "score100": round(sc * 10.0, 1),
                "count": cnt,
                "method": "ai",
                "raw": f"{sc:.1f}",
                "label": f"{cnt:,} 人评分（AI）" if cnt else "玩家评分（AI）",
                "url": str(mcu.get("url") or ""),
            }

    # 3. OpenCritic (0-100 + optional recommend_pct + tier)
    oc = _as_dict(ai.get("opencritic"))
    if _can_add("opencritic"):
        sc = _parse_frac_score(oc.get("score"), 100.0)
        if sc is not None and sc >= 1:
            cnt = int(oc.get("count") or 0) if str(oc.get("count") or "").isdigit() else 0
            rec_pct = _parse_frac_score(oc.get("recommend_pct"), 100.0)
            tier = str(oc.get("tier") or "").strip()
            lbl_parts: list[str] = []
            if rec_pct is not None:
                lbl_parts.append(f"{int(round(rec_pct))}% 推荐")
            if tier:
                lbl_parts.append(tier)
            elif not lbl_parts:
                lbl_parts.append("Top Critic（AI）")
            extra: dict[str, Any] = {}
            if rec_pct is not None:
                extra["recommend_pct"] = round(rec_pct, 1)
            if tier:
                extra["tier"] = tier
            out["opencritic"] = {
                "source": "opencritic",
                "score100": round(sc, 1),
                "count": cnt,
                "method": "ai",
                "raw": str(int(round(sc))),
                "label": " · ".join(lbl_parts),
                "url": str(oc.get("url") or ""),
                "extra": extra,
            }

    # 4. Flagship 10-point media: IGN, GameSpot, Edge
    for src_key, default_lbl in (
        ("ign", "IGN 媒体评测"),
        ("gamespot", "GameSpot 媒体评测"),
        ("edge", "Edge 杂志评测"),
    ):
        md = _as_dict(ai.get(src_key))
        if _can_add(src_key):
            sc = _parse_frac_score(md.get("score"), 10.0)
            if sc is not None and sc >= 0.5:
                raw_str = f"{sc:g}/10"
                out[src_key] = {
                    "source": src_key,
                    "score100": round(sc * 10.0, 1),
                    "count": 1,
                    "method": "ai",
                    "raw": raw_str,
                    "label": str(md.get("label") or default_lbl)[:60],
                    "url": str(md.get("url") or ""),
                }

    # 5. Famitsu / Fami通 (0-40)
    fam = _as_dict(ai.get("famitsu"))
    if _can_add("famitsu"):
        sc40 = _parse_frac_score(fam.get("score") if fam.get("score") is not None else fam.get("raw"), 40.0)
        if sc40 is not None and sc40 >= 10:
            out["famitsu"] = {
                "source": "famitsu",
                "score100": round(sc40 / 40.0 * 100.0, 1),
                "count": 1,
                "method": "ai",
                "raw": f"{int(round(sc40))}/40",
                "label": famitsu_tier_label(sc40),
                "url": str(fam.get("url") or ""),
                "extra": {"score40": int(round(sc40))},
            }

    # 6. Store star ratings: PS Store & Nintendo
    if allow_ps and _can_add("ps_store"):
        ps = _as_dict(ai.get("ps_store"), key="stars")
        st = _parse_frac_score(ps.get("stars") if ps.get("stars") is not None else ps.get("score"), 5.0)
        if st is not None and st >= 0.5:
            cnt = int(ps.get("count") or 0) if str(ps.get("count") or "").isdigit() else 0
            out["ps_store"] = {
                "source": "ps_store",
                "score100": round(st * 20.0, 1),
                "count": cnt,
                "method": "ai",
                "raw": f"★{st:.1f}",
                "label": f"{cnt:,} 人评分（AI）" if cnt else "PS 商店（AI）",
                "url": str(ps.get("url") or ""),
            }
    if allow_nintendo and _can_add("nintendo"):
        ni = _as_dict(ai.get("nintendo"), key="stars")
        st = _parse_frac_score(ni.get("stars") if ni.get("stars") is not None else ni.get("score"), 5.0)
        if st is not None and st >= 0.5:
            cnt = int(ni.get("count") or 0) if str(ni.get("count") or "").isdigit() else 0
            out["nintendo"] = {
                "source": "nintendo",
                "score100": round(st * 20.0, 1),
                "count": cnt,
                "method": "ai",
                "raw": f"★{st:.1f}",
                "label": f"{cnt:,} 人评分（AI）" if cnt else "Nintendo 玩家（AI）",
                "url": str(ni.get("url") or ""),
            }

    # 7. Chinese / community 10-point ratings: Douban, Gamersky, Gcores
    for src_key, default_lbl in (
        ("douban", "豆瓣游戏（AI）"),
        ("gamersky", "游民星空（AI）"),
        ("gcores", "机核（AI）"),
    ):
        cd = _as_dict(ai.get(src_key))
        if _can_add(src_key):
            sc = _parse_frac_score(cd.get("score"), 10.0)
            if sc is not None and sc >= 1.0:
                cnt = int(cd.get("count") or 0) if str(cd.get("count") or "").isdigit() else 0
                out[src_key] = {
                    "source": src_key,
                    "score100": round(sc * 10.0, 1),
                    "count": cnt,
                    "method": "ai",
                    "raw": f"{sc:.1f}",
                    "label": f"{cnt:,} 人评分（AI）" if cnt else default_lbl,
                    "url": str(cd.get("url") or ""),
                }

    # 8. Promote recognized outlets if the model tucked them inside `other_media`
    other_leftovers: list[str] = []
    for item in ai.get("other_media") or []:
        if not isinstance(item, dict):
            continue
        mname = str(item.get("name") or "").strip()
        mraw = item.get("score")
        ml = mname.lower()
        if not mname or mraw is None:
            continue
        if ("famitsu" in ml or "fami" in ml or "法米通" in mname or "fami通" in ml) and _can_add("famitsu"):
            sc40 = _parse_frac_score(mraw, 40.0)
            if sc40 is not None and sc40 >= 10:
                out["famitsu"] = {
                    "source": "famitsu", "score100": round(sc40 / 40.0 * 100.0, 1), "count": 1,
                    "method": "ai", "raw": f"{int(round(sc40))}/40", "label": famitsu_tier_label(sc40),
                    "url": str(item.get("url") or ""), "extra": {"score40": int(round(sc40))},
                }
                continue
        elif ml == "ign" or ml.startswith("ign "):
            if _can_add("ign"):
                sc10 = _parse_frac_score(mraw, 10.0)
                if sc10 is not None:
                    out["ign"] = {
                        "source": "ign", "score100": round(sc10 * 10.0, 1), "count": 1,
                        "method": "ai", "raw": f"{sc10:g}/10", "label": "IGN 媒体评测",
                        "url": str(item.get("url") or ""),
                    }
                    continue
        elif "gamespot" in ml and _can_add("gamespot"):
            sc10 = _parse_frac_score(mraw, 10.0)
            if sc10 is not None:
                out["gamespot"] = {
                    "source": "gamespot", "score100": round(sc10 * 10.0, 1), "count": 1,
                    "method": "ai", "raw": f"{sc10:g}/10", "label": "GameSpot 媒体评测",
                    "url": str(item.get("url") or ""),
                }
                continue
        elif (ml == "edge" or ml.startswith("edge ")) and _can_add("edge"):
            sc10 = _parse_frac_score(mraw, 10.0)
            if sc10 is not None:
                out["edge"] = {
                    "source": "edge", "score100": round(sc10 * 10.0, 1), "count": 1,
                    "method": "ai", "raw": f"{sc10:g}/10", "label": "Edge 杂志评测",
                    "url": str(item.get("url") or ""),
                }
                continue
        elif ("豆瓣" in mname or "douban" in ml) and _can_add("douban"):
            sc10 = _parse_frac_score(mraw, 10.0)
            if sc10 is not None:
                out["douban"] = {
                    "source": "douban", "score100": round(sc10 * 10.0, 1), "count": 0,
                    "method": "ai", "raw": f"{sc10:.1f}", "label": "豆瓣游戏（AI）",
                    "url": str(item.get("url") or ""),
                }
                continue
        elif ("游民" in mname or "gamersky" in ml) and _can_add("gamersky"):
            sc10 = _parse_frac_score(mraw, 10.0)
            if sc10 is not None:
                out["gamersky"] = {
                    "source": "gamersky", "score100": round(sc10 * 10.0, 1), "count": 0,
                    "method": "ai", "raw": f"{sc10:.1f}", "label": "游民星空（AI）",
                    "url": str(item.get("url") or ""),
                }
                continue
        elif ("机核" in mname or "gcores" in ml) and _can_add("gcores"):
            sc10 = _parse_frac_score(mraw, 10.0)
            if sc10 is not None:
                out["gcores"] = {
                    "source": "gcores", "score100": round(sc10 * 10.0, 1), "count": 0,
                    "method": "ai", "raw": f"{sc10:.1f}", "label": "机核（AI）",
                    "url": str(item.get("url") or ""),
                }
                continue
        other_leftovers.append(f"{mname} {mraw}")

    # 9. Fallback web_score
    ws = _parse_frac_score(ai.get("web_score"), 100.0)
    if ws is not None and ws >= 1 and _can_add("ai_web"):
        out["ai_web"] = {
            "source": "ai_web",
            "score100": round(ws, 1),
            "count": 0,
            "method": "ai",
            "raw": str(int(round(ws))),
            "label": "、".join(other_leftovers)[:120] or "权威媒体综合",
        }
    return list(out.values())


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
        f"已从公开接口获取的评分：{have}\n"
        + (
            "请联网检索并补充**缺失**的权威媒体与玩家评分：\n"
            "- Metacritic 媒体分（mc_critic：Metascore 及媒体评测数）与玩家分（mc_user：0-10 及人数）\n"
            "- OpenCritic（opencritic：Top Critic Average、评测数、媒体推荐率 recommend_pct 0-100、评级 tier）\n"
            "- 国际权威单项媒体：IGN（ign：0-10）、GameSpot（gamespot：0-10）、Fami通（famitsu：0-40，对任天堂/日式/主机大作尤为重要）、Edge（edge：0-10）\n"
            "- 商店与中文社区（如适用且查得到）：PlayStation 商店（ps_store：0-5星，仅PS游戏）、Nintendo 玩家评分（nintendo：0-5星，仅NS/NS2）、豆瓣游戏（douban：0-10）、游民星空（gamersky：0-10）、机核（gcores：0-10）。\n"
            "原则：只填写你在网页检索中明确确认的真实数字，查不到就填 null，严禁估算或编造！\n"
            if want_fill else "已有数据足够，不需要补充评分，只需完成下面的解读。\n"
        )
        + "版本说明：完全重制版（Remake）与原版必须区分；对于 Switch 2 Edition / 高清强化版等，若该版有独立 Metascore/OpenCritic 优先填该版，若 IGN/GameSpot/Fami通/Edge 仅评测过原版则可填原版对应权威分。\n"
        "最后基于全部数据给出一句 40 字内的口碑解读，并给出对综合分的修正值 adjust（-3 到 3 之间的整数，仅在存在评论轰炸、口碑反转、版本差异等公式无法体现的情况时才非 0）。\n"
        "返回严格 JSON：\n"
        '{"en_name": "官方英文名", "aliases": ["官方中文名", "日文原名", "常见简称"], '
        '"mc_critic": {"score": 0-100或null, "count": 整数或null, "url": ""}, '
        '"mc_user": {"score": 0-10或null, "count": 整数或null, "url": ""}, '
        '"opencritic": {"score": 0-100或null, "count": 整数或null, "recommend_pct": 0-100或null, "tier": "Mighty/Strong/Fair/Weak或空", "url": ""}, '
        '"ign": {"score": 0-10或null, "url": ""}, '
        '"gamespot": {"score": 0-10或null, "url": ""}, '
        '"famitsu": {"score": 0-40或null, "url": ""}, '
        '"edge": {"score": 0-10或null, "url": ""}, '
        '"ps_store": {"stars": 0-5或null, "count": 整数或null, "url": ""}, '
        '"nintendo": {"stars": 0-5或null, "count": 整数或null, "url": ""}, '
        '"douban": {"score": 0-10或null, "count": 整数或null, "url": ""}, '
        '"gamersky": {"score": 0-10或null, "count": 整数或null, "url": ""}, '
        '"gcores": {"score": 0-10或null, "count": 整数或null, "url": ""}, '
        '"other_media": [], "web_score": 0-100或null（仅当以上主流分全缺失时填写）, '
        '"note": "口碑解读", "adjust": 0}'
    )
    try:
        res = ai_service._call_llm(fast_cfg, [{"type": "text", "text": prompt}], expect_json=True, temperature=0.2,
                                   use_google_search=bool(want_fill and fast_cfg.get("provider") == "gemini"))
        return ai_service._extract_json(res.get("text") or "") or {}
    except Exception:
        return {}


fetch_ai_ratings = _ai_enrich


# =============================================================================
# Orchestration
# =============================================================================

def refresh_game_ratings(
    game_id: int,
    use_ai: bool = True,
    client: httpx.Client | None = None,
    settings: dict[str, Any] | None = None,
    parallel_sources: bool | None = None,
    cancel_event: Any = None,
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
                # Prefer official api/scrape over AI, and preserve richer review count/URL when merging same-source hits
                cur = found.get(rec["source"])
                if cur:
                    if cur.get("method") in ("api", "scrape") and rec.get("method") == "ai":
                        return
                    if cur.get("method") in ("api", "scrape") and rec.get("method") in ("api", "scrape"):
                        cur_cnt = int(cur.get("count") or 0)
                        new_cnt = int(rec.get("count") or 0)
                        if cur_cnt > new_cnt:
                            if not cur.get("url") and rec.get("url"):
                                cur["url"] = rec["url"]
                            return
                        if not rec.get("url") and cur.get("url"):
                            rec = {**rec, "url": cur["url"]}
                found[rec["source"]] = rec

        appid = str(g.get("steam_appid") or "")
        name = str(g.get("name") or "")
        aliases_existing = [str(a).strip() for a in (g.get("aliases") or []) if str(a).strip()]
        en_name = str(g.get("en_name") or "") or (name if re.search(r"[A-Za-z]", name) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", name) else "")
        if not en_name:
            en_alias = next((a for a in aliases_existing if re.search(r"[A-Za-z]", a) and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", a)), "")
            if en_alias:
                en_name = en_alias

        plat_str = str(g.get("platform") or "")
        sub_plat = str(g.get("sub_platform") or "")
        all_plats = set(g.get("all_platforms") or [plat_str])
        is_retro = _is_retro_platform(plat_str, sub_plat) or (int(g.get("release_year") or 2025) <= 2012)
        allow_xbox = plat_str not in ("模拟器", "掌机实机")
        allow_ps = ("PlayStation" in all_plats) or (plat_str == "PlayStation")
        allow_nintendo = ("Switch / NS2" in all_plats) or (plat_str == "Switch / NS2")

        def _fetch_en_sources(en: str) -> None:
            jobs: list[Callable[[], Any]] = []
            if "mc_critic" not in found:
                jobs.append(lambda: fetch_mc_bundle(client, en) or ([r] if (r := fetch_mc_via_steam(client, "", en)) else []))
            if "backloggd" not in found:
                jobs.append(lambda: fetch_backloggd(client, en))
            if is_retro and "launchbox" not in found:
                jobs.append(lambda: fetch_launchbox(client, en, sub_plat))
            if allow_xbox and "xbox_store" not in found:
                jobs.append(lambda: fetch_xbox(client, en))
            if settings.get("igdb_client_id") and settings.get("igdb_client_secret"):
                jobs.append(lambda: fetch_igdb(client, settings, en, g.get("release_year")))
            if settings.get("opencritic_rapidapi_key") and "opencritic" not in found:
                jobs.append(lambda: fetch_opencritic(client, settings, en))
            if parallel_sources and len(jobs) > 1:
                with ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix="gc-rt-src") as sex:
                    for f in [sex.submit(fn) for fn in jobs]:
                        try:
                            res = f.result()
                        except Exception:
                            continue
                        if isinstance(res, list):
                            for r in res:
                                put(r)
                        else:
                            put(res)
            else:
                for fn in jobs:
                    if cancel_event and cancel_event.is_set():
                        return
                    try:
                        res = fn()
                    except Exception:
                        continue
                    if isinstance(res, list):
                        for r in res:
                            put(r)
                    else:
                        put(res)

        # Phase 1: ALL fast public sources FIRST (Steam + Metacritic Critic & User + Bangumi + Backloggd + LaunchBox + Xbox/IGDB/OC)
        phase1_jobs: list[Callable[[], Any]] = []
        if appid and appid.isdigit():
            phase1_jobs.append(lambda: fetch_steam(client, appid))
            phase1_jobs.append(lambda: fetch_mc_via_steam(client, appid, en_name or name))
        phase1_jobs.append(lambda: fetch_bangumi(client, [name, en_name, *aliases_existing]))
        if en_name:
            phase1_jobs.append(lambda: fetch_mc_bundle(client, en_name))
            phase1_jobs.append(lambda: fetch_backloggd(client, en_name))
            if is_retro:
                phase1_jobs.append(lambda: fetch_launchbox(client, en_name, sub_plat))
            if allow_xbox:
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
                if cancel_event and cancel_event.is_set():
                    break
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

        if cancel_event and cancel_event.is_set():
            return {"ok": False, "game_id": game_id, "fetched": [], "cancelled": True}

        # Free English title discovered from Bangumi -> fetch English public sources before AI!
        if bgm_en and not en_name:
            en_name = bgm_en[:120]
            db.update_game_rating_meta(game_id, {"en_name": en_name})
            _fetch_en_sources(en_name)

        # Phase 2: AI grounded enrichment for missing primary scores, missing authoritative media (OC/IGN/GS/Famitsu/Edge), or missing en_name
        known_sources = set(found.keys()) | set(existing.keys()) | manual
        missing_primary = ("steam" not in found) and ("mc_critic" not in found) and ("mc_critic" not in manual)
        have_auth_media = sum(1 for k in AUTHORITATIVE_ENRICH_SOURCES if k in known_sources)
        missing_media = have_auth_media < 2
        want_fill = missing_primary or missing_media
        ai: dict[str, Any] = {}
        if use_ai and (not en_name or want_fill or not g.get("gc_score_note")):
            ai = _ai_enrich(g, found, want_fill=want_fill, settings=settings)
            cand = str(ai.get("en_name") or "").strip()
            ai_aliases = [str(x).strip() for x in (ai.get("aliases") or []) if str(x).strip()]
            if cand and re.search(r"[A-Za-z]", cand) and not en_name:
                en_name = cand[:120]
                db.update_game_rating_meta(game_id, {"en_name": en_name})
                _fetch_en_sources(en_name)
            elif cand and re.search(r"[A-Za-z]", cand) and "mc_critic" not in found:
                # Try public MC / Backloggd with AI-resolved canonical English title before accepting AI score
                for r in fetch_mc_bundle(client, cand):
                    put(r)
                if "backloggd" not in found:
                    put(fetch_backloggd(client, cand))
            if "bangumi" not in found and (ai_aliases or cand):
                put(fetch_bangumi(client, [cand, *ai_aliases, _strip_edition_suffix(name)]))

        # AI-sourced authoritative numbers (only for sources not already obtained via api/scrape/manual)
        if ai:
            protected_ai = set(found.keys()) | manual | {
                k for k, v in existing.items() if v.get("method") in ("api", "scrape")
            }
            for rec in _parse_ai_rating_records(ai, protected=protected_ai, allow_ps=allow_ps, allow_nintendo=allow_nintendo):
                put(rec)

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
        if "adjust" in ai and ai["adjust"] is not None:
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


def _ai_enrich_batch(
    batch: list[dict[str, Any]],
    settings: dict[str, Any],
    cancel_event: Any = None,
) -> dict[int, dict[str, Any]]:
    """Fast batched AI rating/alias enrichment (15 games per LLM call) for bulk batch_refresh."""
    from app import ai_service

    cfg = ai_service._resolve_provider(settings, tier="vision")
    if cfg.get("requires_key", True) and not cfg.get("api_key"):
        cfg = ai_service._resolve_provider(settings, tier="writer")
    if cfg.get("requires_key", True) and not cfg.get("api_key"):
        return {}
    fast_cfg = dict(cfg)
    if fast_cfg.get("provider") == "gemini" and str(fast_cfg.get("thinking_level") or "").upper() not in ("MINIMAL", "LOW"):
        fast_cfg["thinking_level"] = "LOW"

    lines = [
        f"- id={g['id']} | 《{g['name']}》 | 平台:{g.get('platform')}{('/' + g['sub_platform']) if g.get('sub_platform') else ''} | 发售年:{g.get('release_year') or '未知'} | 已有:{g.get('_have') or '无'}"
        for g in batch
    ]
    prompt = (
        "你是严谨的游戏资料编辑。请为以下每款游戏补充缺失的英文名与权威评分：\n"
        "1. en_name：官方英文名（如已是英文可复述）；aliases：1~3 个其它语言译名或简称（中/英/日）。\n"
        "2. 仅填写你确信的真实权威评分，不确定务必填 null，严禁瞎编：\n"
        "   - mc_critic (0-100 整数，Metacritic 媒体分)\n"
        "   - opencritic (0-100 整数，OpenCritic Top Critic 分)\n"
        "   - ign (0-10 数字，IGN 媒体评分)\n"
        "   - gamespot (0-10 数字，GameSpot 媒体评分)\n"
        "   - famitsu (0-40 整数，Fami通总分，日式/任天堂/主机作品重要)\n"
        "   - edge (0-10 整数，Edge 杂志评分)\n"
        "   - ps_store (0-5 小数，仅 PlayStation 游戏)\n"
        "   - douban (0-10 小数，豆瓣游戏评分)\n"
        "   - web_score (0-100 整数，仅当无 Steam/MC/OC 时综合权威口碑给出，不认识填 null)\n"
        "3. note：25 字内口碑一句话解读（不认识填 \"\"）；adjust：-3 到 3 整数（通常为 0）。\n\n"
        "【待补充游戏】\n" + "\n".join(lines) + "\n\n"
        "返回严格 JSON：\n"
        '{"items": [{"id": 123, "en_name": "Elden Ring", "aliases": ["艾尔登法环", "老头环"], '
        '"mc_critic": 96, "opencritic": 95, "ign": 10, "gamespot": 10, "famitsu": 39, "edge": 10, '
        '"ps_store": null, "douban": 9.4, "web_score": null, "note": "开放世界魂系巅峰", "adjust": 0}]}'
    )
    for attempt in range(2):
        if cancel_event and cancel_event.is_set():
            return {}
        try:
            res = ai_service._call_llm(
                fast_cfg,
                [{"type": "text", "text": prompt}],
                expect_json=True,
                temperature=0.15,
                use_google_search=False,
                cancel_event=cancel_event,
            )
            parsed = ai_service._extract_json(res.get("text") or "") or {}
            out: dict[int, dict[str, Any]] = {}
            for it in (parsed.get("items") or []):
                if isinstance(it, dict) and str(it.get("id") or "").isdigit():
                    out[int(it["id"])] = it
            return out
        except Exception as exc:
            if "鉴权失败" in str(exc) or "401" in str(exc) or "403" in str(exc):
                return {}
            if attempt == 0:
                if cancel_event is not None and hasattr(cancel_event, "wait"):
                    if cancel_event.wait(1.2):
                        return {}
                else:
                    time.sleep(1.2)
    return {}


def batch_refresh(
    game_ids: list[int] | None = None,
    stale_days: int = 30,
    use_ai: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
    workers: int = 12,
    include_untagged: bool = False,
    ai_only: bool = False,
) -> dict[str, Any]:
    """Two-stage high-throughput batch refresh:
    Stage 1: Pure public APIs at full concurrency (12-way, ~4-6 games/sec, zero AI stalls).
    Stage 2: Batched AI enrichment (15 games/call, up to 8-way concurrent) for games missing Steam/MC, en_name, or multi-source critic corroboration.
    """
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
            if ai_only:
                if stale_days > 0 and g.get("gc_rarity") and g.get("gc_score") is not None:
                    continue
                pool.append(g)
                continue
            want_tags = include_untagged and g.get("steam_appid") and not (g.get("auto_tags") or []) \
                and str(g.get("tag_source") or "") in ("", "auto")
            try:
                if ts and not want_tags and datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").timestamp() > cutoff:
                    continue
            except Exception:
                pass
            pool.append(g)
        pool.sort(key=lambda g: -int(g.get("total_seconds") or 0))
    total = len(pool)
    if not total:
        return {"ok": True, "total": 0, "updated": 0, "summary_text": "所有游戏评分都在有效期内，无需刷新"}

    eff_workers = max(1, min(16, int(workers or 12), total))
    if progress_cb:
        progress_cb(1, f"公开评分 ({eff_workers}路并发) 准备刷新 {total} 款游戏...")

    tls = threading.local()
    all_clients: list[httpx.Client] = []
    clients_lock = threading.Lock()

    def _get_cli() -> httpx.Client:
        c = getattr(tls, "client", None)
        if c is None:
            c = _client(timeout=8.5, connect_timeout=3.5)
            tls.client = c
            with clients_lock:
                all_clients.append(c)
        return c

    def _stage1_worker(gid: int) -> dict[str, Any]:
        if cancel_event and cancel_event.is_set():
            return {}
        return refresh_game_ratings(
            gid,
            use_ai=False,
            client=_get_cli(),
            settings=settings,
            parallel_sources=False,
            cancel_event=cancel_event,
        )

    done = ok = 0
    stage1_split = 2 if ai_only else (65 if use_ai else 100)
    need_ai_list: list[dict[str, Any]] = []
    abort_exc: BaseException | None = None

    try:
        # -------- Stage 1: Public APIs at full concurrency (skipped in ai_only mode) --------
        if ai_only:
            use_ai = True
            for g in pool:
                gid = int(g["id"])
                rs_list = db.list_game_ratings(gid)
                srcs = {r["source"] for r in rs_list}
                has_en = bool(g.get("en_name")) or (
                    bool(re.search(r"[A-Za-z]", str(g.get("name") or "")))
                    and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", str(g.get("name") or ""))
                )
                have_auth = sum(1 for k in AUTHORITATIVE_ENRICH_SOURCES if k in srcs)
                if stale_days == 0 or (not has_en) or ("steam" not in srcs and "mc_critic" not in srcs) or (len(rs_list) <= 1 and have_auth == 0):
                    have_txt = "、".join(f"{r['source']}:{r['raw']}" for r in rs_list)
                    need_ai_list.append({**g, "_have": have_txt})
            total = len(need_ai_list)
            if not total:
                return {"ok": True, "total": 0, "updated": 0, "summary_text": "所有待补全游戏均已有权威评分"}
        else:
            ex = ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="gc-ratings-p1")
            futs = {ex.submit(_stage1_worker, int(g["id"])): g for g in pool}
            try:
                for fut in as_completed(futs):
                    g = futs[fut]
                    done += 1
                    try:
                        res = fut.result() or {}
                        fetched = res.get("fetched") or []
                        if fetched:
                            ok += 1
                        if use_ai:
                            fresh = res.get("game") or g
                            rs_list = res.get("ratings") or []
                            srcs = {r["source"] for r in rs_list}
                            has_en = bool(fresh.get("en_name")) or (
                                bool(re.search(r"[A-Za-z]", str(fresh.get("name") or "")))
                                and not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", str(fresh.get("name") or ""))
                            )
                            single_high_mc = (
                                len(rs_list) <= 1
                                and any(r["source"] == "mc_critic" and float(r.get("score100") or 0) >= 85 for r in rs_list)
                            )
                            if (not has_en) or ("steam" not in srcs and "mc_critic" not in srcs) or single_high_mc:
                                have_txt = "、".join(f"{r['source']}:{r['raw']}" for r in rs_list)
                                need_ai_list.append({**fresh, "_have": have_txt})
                    except Exception:
                        pass
                    try:
                        if cancel_event and cancel_event.is_set():
                            from app.task_manager import TaskCancelledError
                            raise TaskCancelledError("任务已被用户撤销")
                        if progress_cb:
                            progress_cb(
                                int(done / total * stage1_split),
                                f"公开评分 ({eff_workers}路并发) [{done}/{total}] 已命中 {ok} · 《{g['name'][:18]}》",
                            )
                    except BaseException as exc:
                        abort_exc = exc
                        for f in futs:
                            f.cancel()
                        break
            finally:
                ex.shutdown(wait=(abort_exc is None), cancel_futures=(abort_exc is not None))

        # -------- Stage 2: Batched AI Enrichment (15 games/call, up to 8-way concurrent) --------
        if abort_exc is None and use_ai and need_ai_list:
            chunk_size = 15
            chunks = [need_ai_list[i : i + chunk_size] for i in range(0, len(need_ai_list), chunk_size)]
            ai_workers = max(1, min(8, eff_workers, len(chunks)))
            if progress_cb:
                progress_cb(stage1_split, f"AI 批量补全 ({ai_workers}路并发)：共 {len(need_ai_list)} 款缺省游戏，分 {len(chunks)} 批...")

            def _stage2_chunk(batch: list[dict[str, Any]]) -> int:
                if cancel_event and cancel_event.is_set():
                    return 0
                cli = _get_cli()
                ai_map = _ai_enrich_batch(batch, settings, cancel_event=cancel_event)
                hits = 0
                for g_item in batch:
                    if cancel_event and cancel_event.is_set():
                        break
                    gid = int(g_item["id"])
                    ai = ai_map.get(gid)
                    if not ai:
                        continue
                    existing = {r["source"]: r for r in db.list_game_ratings(gid)}
                    manual = {k for k, v in existing.items() if v.get("is_manual")}
                    en = str(ai.get("en_name") or "").strip()
                    aliases = [str(x).strip() for x in (ai.get("aliases") or []) if str(x).strip()]
                    if en and re.search(r"[A-Za-z]", en) and not g_item.get("en_name"):
                        db.update_game_rating_meta(gid, {"en_name": en[:120]})
                        aliases.append(en[:120])
                    if aliases:
                        try:
                            db.add_game_aliases(gid, aliases)
                        except Exception:
                            pass

                    got_new = False
                    # If AI gave us an English title or JP/CN aliases, try REAL public sources (MC / Backloggd / LaunchBox / Bangumi) first!
                    if en and ("mc_critic" not in existing or existing["mc_critic"].get("method") == "ai") and "mc_critic" not in manual:
                        for mc_real in fetch_mc_bundle(cli, en):
                            src_k = mc_real.get("source")
                            if src_k and src_k not in manual and mc_real.get("score100") is not None:
                                db.upsert_game_rating(gid, {k: v for k, v in mc_real.items() if not k.startswith("_")})
                                existing[src_k] = mc_real
                                got_new = True
                    if en and "backloggd" not in existing and "backloggd" not in manual:
                        bl_real = fetch_backloggd(cli, en)
                        if bl_real and bl_real.get("score100") is not None:
                            db.upsert_game_rating(gid, {k: v for k, v in bl_real.items() if not k.startswith("_")})
                            existing["backloggd"] = bl_real
                            got_new = True
                    is_r_item = _is_retro_platform(str(g_item.get("platform") or ""), str(g_item.get("sub_platform") or ""))
                    if en and is_r_item and "launchbox" not in existing and "launchbox" not in manual:
                        lb_real = fetch_launchbox(cli, en, str(g_item.get("sub_platform") or ""))
                        if lb_real and lb_real.get("score100") is not None:
                            db.upsert_game_rating(gid, {k: v for k, v in lb_real.items() if not k.startswith("_")})
                            existing["launchbox"] = lb_real
                            got_new = True
                    if (aliases or en) and "bangumi" not in existing and "bangumi" not in manual:
                        bgm_real = fetch_bangumi(cli, [*aliases, en, _strip_edition_suffix(str(g_item.get("name") or ""))])
                        if bgm_real and bgm_real.get("score100") is not None:
                            db.upsert_game_rating(gid, {k: v for k, v in bgm_real.items() if not k.startswith("_")})
                            existing["bangumi"] = bgm_real
                            got_new = True

                    plat_i = str(g_item.get("platform") or "")
                    all_p_i = set(g_item.get("all_platforms") or [plat_i])
                    protected_i = set(existing.keys()) | manual
                    for rec in _parse_ai_rating_records(
                        ai,
                        protected=protected_i,
                        allow_ps=("PlayStation" in all_p_i or plat_i == "PlayStation"),
                        allow_nintendo=("Switch / NS2" in all_p_i or plat_i == "Switch / NS2"),
                    ):
                        db.upsert_game_rating(gid, rec)
                        existing[rec["source"]] = rec
                        got_new = True

                    patch: dict[str, Any] = {}
                    if ai.get("note"):
                        patch["gc_score_note"] = str(ai["note"]).strip()[:120]
                    if "adjust" in ai and ai["adjust"] is not None:
                        try:
                            patch["gc_ai_adjust"] = max(-3, min(3, int(round(float(ai["adjust"])))))
                        except Exception:
                            pass
                    if patch:
                        db.update_game_rating_meta(gid, patch)
                    if got_new or patch:
                        recompute_game(gid)
                        if got_new:
                            hits += 1
                return hits

            done_c = 0
            aex = ThreadPoolExecutor(max_workers=ai_workers, thread_name_prefix="gc-ratings-ai")
            afuts = {aex.submit(_stage2_chunk, ch): idx for idx, ch in enumerate(chunks, 1)}
            try:
                for fut in as_completed(afuts):
                    done_c += 1
                    try:
                        ok += int(fut.result() or 0)
                    except Exception:
                        pass
                    try:
                        if cancel_event and cancel_event.is_set():
                            from app.task_manager import TaskCancelledError
                            raise TaskCancelledError("任务已被用户撤销")
                        if progress_cb:
                            pct = stage1_split + int(done_c / max(1, len(chunks)) * (100 - stage1_split))
                            progress_cb(pct, f"AI 批量补全 ({ai_workers}路并发) [{done_c}/{len(chunks)}批 · 总命中 {ok}/{total}]")
                    except BaseException as exc:
                        abort_exc = exc
                        for f in afuts:
                            f.cancel()
                        break
            finally:
                aex.shutdown(wait=(abort_exc is None), cancel_futures=(abort_exc is not None))
    finally:
        if abort_exc is None:
            with clients_lock:
                for c in all_clients:
                    try:
                        c.close()
                    except Exception:
                        pass
    if abort_exc is not None:
        from app.task_manager import TaskCancelledError
        if isinstance(abort_exc, TaskCancelledError) or (cancel_event and cancel_event.is_set()):
            raise abort_exc if isinstance(abort_exc, TaskCancelledError) else TaskCancelledError("任务已被用户撤销")
        raise abort_exc
    return {
        "ok": True,
        "total": total,
        "updated": min(total, ok),
        "workers": eff_workers,
        "summary_text": f"评分刷新完成（{eff_workers}路并发）：{min(total, ok)}/{total} 款游戏获取到评分",
    }
