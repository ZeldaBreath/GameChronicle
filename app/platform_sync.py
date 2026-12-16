"""Multi-Platform Game Data Calibration Engine (Scheme B: Local + Cloud APIs).

Calibrates authoritative playtime, achievements/trophies (including rare & platinum),
release years, genres, and last-played timestamps WITHOUT fabricating fake daily sessions:

Local Zero-Config Connectors:
1. `steam_local`  — Real-time Steam `userdata/<uid>/config/localconfig.vdf` (exact minutes & last played).
2. `gog_local`    — Read-only GOG Galaxy 2.0 `galaxy-2.0.db` (GOG/Steam/PSN/Epic/Xbox/Ubisoft/EA
                    metadata: release year, genres, achievements, rarity & non-Steam playtimes).
3. `steam_meta`   — Free Steam Store `appdetails` metadata enricher (fills missing release years & genres).

Online Real-Time Connectors (credentials stored strictly in local SQLite):
4. `steam_api`    — Official Steam Web API (cloud playtime + live achievements + global rarity).
5. `psn`          — Official PlayStation Network API via `npsso` cookie (PS4/PS5 exact playtime + trophies + Platinum).
6. `xbox`         — Xbox Live / PC Game Pass via OpenXBL (`xbl.io`) API Key (achievements + playtime stats).
7. `exophase`     — Public Exophase multi-platform aggregator profile (PSN / Xbox / Steam / GOG / Epic / Switch).
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sqlite3
import tempfile
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from app import db, steam_import
from app.config import DATA_DIR, is_non_game_or_launcher

STEAM_META_CACHE_FILE = DATA_DIR / "steam_meta_cache.json"
GOG_GALAXY_DB_PATH = Path(r"C:\ProgramData\GOG.com\Galaxy\storage\galaxy-2.0.db")
_STEAMID64_BASE = 76561197960265728
_UA = "GameChronicle/1.0 (https://github.com/ZeldaBreath/GameChronicle)"

_GOG_PLATFORM_MAP = {
    "steam": "Steam",
    "psn": "PlayStation",
    "epic": "Epic Games",
    "gog": "GOG",
    "uplay": "Ubisoft",
    "xboxone": "Xbox / XGP",
    "origin": "EA App",
    "battlenet": "Battle.net",
}

_GENRE_MAP_RULES: list[tuple[tuple[str, ...], str]] = [
    (("rpg", "role-playing", "角色扮演", "jrpg", "arpg"), "角色扮演"),
    (("open world", "sandbox", "开放世界", "沙盒"), "开放世界"),
    (("moba", "esports", "competitive", "竞技", "战术竞技"), "MOBA / 电竞"),
    (("shooter", "fps", "tps", "射击", "第一人称射击"), "刷宝射击"),
    (("fighting", "beat 'em up", "格斗", "清版动作"), "格斗竞技"),
    (("roguelike", "roguelite", "card", "deckbuild", "肉鸽", "卡牌"), "肉鸽卡牌"),
    (("strategy", "tactical", "turn-based", "rts", "4x", "策略", "战棋", "即时战略"), "策略战棋"),
    (("simulation", "management", "city builder", "farming", "模拟", "经营", "建造"), "模拟经营"),
    (("racing", "sports", "竞速", "体育", "赛车"), "竞速体育"),
    (("indie", "puzzle", "platform", "point-and-click", "visual novel", "独立", "解谜", "休闲"), "独立解谜"),
    (("action", "adventure", "hack and slash", "souls", "动作", "冒险"), "动作冒险"),
]


def _platform_family(plat: str) -> str:
    p = (plat or "").strip().lower()
    if "playstation" in p or "ps" in p:
        return "psn"
    if "switch" in p or "ns" in p:
        return "nintendo"
    if "xbox" in p or "xgp" in p:
        return "xbox"
    if "steam" in p:
        return "steam"
    if "gog" in p:
        return "gog"
    if "epic" in p:
        return "epic"
    if "ubisoft" in p or "uplay" in p:
        return "ubisoft"
    return "pc"


def _canon_key(name: str) -> str:
    s = (name or "").strip().lower()
    s = s.replace("™", "").replace("®", "").replace("©", "")
    return re.sub(r"[\s_\-:：·'’\".,!?()\[\]【】（）/\\]+", "", s)


def _map_genres(raw_list: list[str]) -> list[str]:
    out: list[str] = []
    for raw in raw_list or []:
        rl = str(raw or "").strip().lower()
        if not rl:
            continue
        for kws, preset in _GENRE_MAP_RULES:
            if any(k in rl for k in kws):
                if preset not in out:
                    out.append(preset)
                break
    return out[:4]


def _build_client(timeout: float = 12.0) -> httpx.Client:
    proxy = str(db.get_all_settings().get("ai_proxy") or "").strip() or None
    kw: dict[str, Any] = {
        "timeout": timeout,
        "follow_redirects": True,
        "headers": {"User-Agent": _UA},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


# --- Valve KeyValues (VDF) Stack Parser ---

_VDF_TOK_RE = re.compile(r'"((?:\\.|[^"\\])*)"|(\{)|(\})')


def _parse_vdf(text: str) -> dict[str, Any]:
    root: dict[str, Any] = {}
    stack: list[dict[str, Any]] = [root]
    pending_key: str | None = None
    for m in _VDF_TOK_RE.finditer(text):
        q, lb, rb = m.groups()
        if q is not None:
            val = q.replace('\\"', '"').replace("\\\\", "\\")
            if pending_key is None:
                pending_key = val
            else:
                stack[-1][pending_key] = val
                pending_key = None
        elif lb is not None:
            new_obj: dict[str, Any] = {}
            if pending_key is not None:
                # Merge if duplicate key appears
                cur = stack[-1].get(pending_key)
                if isinstance(cur, dict):
                    new_obj = cur
                else:
                    stack[-1][pending_key] = new_obj
                pending_key = None
            stack.append(new_obj)
        elif rb is not None:
            pending_key = None
            if len(stack) > 1:
                stack.pop()
    return root


def _find_vdf_case_insensitive(d: dict[str, Any], *keys: str) -> Any:
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        kl = k.lower()
        hit = None
        for ck, cv in cur.items():
            if str(ck).lower() == kl:
                hit = cv
                break
        if hit is None:
            return None
        cur = hit
    return cur


def _find_steam_localconfigs() -> list[tuple[str, Path]]:
    sp = steam_import.find_steam_path()
    if not sp:
        return []
    ud = sp / "userdata"
    if not ud.exists():
        return []
    out: list[tuple[str, Path]] = []
    for entry in ud.iterdir():
        if entry.is_dir() and entry.name.isdigit():
            vdf = entry / "config" / "localconfig.vdf"
            if vdf.exists():
                out.append((entry.name, vdf))
    out.sort(key=lambda x: x[1].stat().st_mtime, reverse=True)
    return out


def _detect_steam_id64() -> str:
    cfgs = _find_steam_localconfigs()
    if cfgs:
        try:
            return str(_STEAMID64_BASE + int(cfgs[0][0]))
        except Exception:
            pass
    return ""


def _parse_iso8601_duration(dur_str: str) -> int:
    """Parse PSN playDuration like 'PT45H30M12S' or 'PT120H5M' into integer seconds."""
    if not dur_str:
        return 0
    m = re.match(
        r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
        str(dur_str).strip(),
        re.IGNORECASE,
    )
    if not m:
        return 0
    days = int(m.group(1) or 0)
    hrs = int(m.group(2) or 0)
    mins = int(m.group(3) or 0)
    secs = float(m.group(4) or 0.0)
    return int(round(days * 86400 + hrs * 3600 + mins * 60 + secs))


def _unix_to_iso(ts: int | float | None) -> str:
    if not ts or ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _iso_utc_to_local(s: str | None) -> str:
    if not s:
        return ""
    raw = str(s).strip()
    try:
        if raw.endswith("Z"):
            dt = datetime.fromisoformat(raw[:-1]).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        dt = datetime.fromisoformat(raw[:19])
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return raw[:19].replace("T", " ")


# --- Status Discovery for UI ---

def get_sync_sources_status() -> dict[str, Any]:
    """Report availability & freshness of all local and cloud calibration sources."""
    settings = db.get_all_settings()
    steam_cfgs = _find_steam_localconfigs()
    auto_sid64 = _detect_steam_id64()

    steam_local_info: dict[str, Any] = {"available": False, "games_with_playtime": 0, "updated_at": "", "path": ""}
    if steam_cfgs:
        uid, vdf_path = steam_cfgs[0]
        try:
            txt = vdf_path.read_text(encoding="utf-8", errors="ignore")
            cnt = len(re.findall(r'"Playtime"\s*"[1-9]\d*"', txt, re.IGNORECASE))
            steam_local_info = {
                "available": True,
                "games_with_playtime": cnt,
                "updated_at": datetime.fromtimestamp(vdf_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "path": str(vdf_path),
                "account_id": uid,
            }
        except Exception:
            pass

    gog_info: dict[str, Any] = {"available": False, "total_games": 0, "updated_at": "", "path": ""}
    if GOG_GALAXY_DB_PATH.exists():
        try:
            conn = sqlite3.connect(f"file:{GOG_GALAXY_DB_PATH}?mode=ro", uri=True, timeout=3)
            cnt = conn.execute("SELECT COUNT(*) FROM LibraryReleases").fetchone()[0]
            conn.close()
            gog_info = {
                "available": True,
                "total_games": int(cnt),
                "updated_at": datetime.fromtimestamp(GOG_GALAXY_DB_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "path": str(GOG_GALAXY_DB_PATH),
            }
        except Exception:
            gog_info = {
                "available": True,
                "total_games": 0,
                "updated_at": datetime.fromtimestamp(GOG_GALAXY_DB_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "path": str(GOG_GALAXY_DB_PATH),
            }

    return {
        "steam_local": steam_local_info,
        "gog_local": gog_info,
        "steam_api": {
            "configured": bool(str(settings.get("sync_steam_api_key") or "").strip())
            and bool(str(settings.get("sync_steam_id") or auto_sid64).strip()),
            "detected_steam_id": auto_sid64,
        },
        "psn": {
            "configured": bool(str(settings.get("sync_psn_npsso") or "").strip()),
        },
        "xbox": {
            "configured": bool(str(settings.get("sync_xbox_api_key") or "").strip()),
        },
        "exophase": {
            "configured": bool(str(settings.get("sync_exophase_username") or "").strip()),
            "username": str(settings.get("sync_exophase_username") or "").strip(),
        },
    }


# --- Individual Platform Connectors ---

def _load_steam_appid_names() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for g in db.list_games():
        if g.get("steam_appid"):
            mapping[str(g["steam_appid"]).strip()] = g["name"]
    sp = steam_import.find_steam_path()
    if sp:
        for lib in steam_import.get_steam_library_folders(sp):
            sapps = lib / "steamapps"
            if not sapps.exists():
                continue
            for acf in sapps.glob("appmanifest_*.acf"):
                try:
                    kv = steam_import._parse_acf_kv(acf.read_text(encoding="utf-8", errors="ignore"))
                    if kv.get("appid") and kv.get("name"):
                        mapping.setdefault(kv["appid"].strip(), kv["name"].strip())
                except Exception:
                    continue
    cache_file = DATA_DIR / "steam_appid_cache.json"
    if cache_file.exists():
        try:
            for k, v in json.loads(cache_file.read_text(encoding="utf-8")).items():
                if v:
                    mapping.setdefault(str(k), str(v))
        except Exception:
            pass
    return mapping


def _collect_steam_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cfgs = _find_steam_localconfigs()
    if not cfgs:
        return [], {"ok": False, "source": "Steam 本地", "message": "未找到 Steam localconfig.vdf"}

    names_map = _load_steam_appid_names()
    records: list[dict[str, Any]] = []
    seen_appids: set[str] = set()

    for _uid, vdf_path in cfgs:
        try:
            raw = vdf_path.read_text(encoding="utf-8", errors="ignore")
            parsed = _parse_vdf(raw)
            apps = _find_vdf_case_insensitive(parsed, "UserLocalConfigStore", "Software", "Valve", "Steam", "apps")
            if not isinstance(apps, dict):
                continue
            for aid, info in apps.items():
                if not str(aid).isdigit() or not isinstance(info, dict):
                    continue
                aid_s = str(aid)
                if aid_s in seen_appids:
                    continue
                pt_min = 0
                lp_ts = 0
                for k, v in info.items():
                    kl = str(k).lower()
                    if kl == "playtime" and str(v).isdigit():
                        pt_min = max(pt_min, int(v))
                    elif kl == "lastplayed" and str(v).isdigit():
                        lp_ts = max(lp_ts, int(v))
                if pt_min <= 0 and lp_ts <= 0:
                    continue
                seen_appids.add(aid_s)
                records.append(
                    {
                        "name": names_map.get(aid_s, ""),
                        "platform": "Steam",
                        "steam_appid": aid_s,
                        "external_id": f"steam_{aid_s}",
                        "playtime_seconds": pt_min * 60,
                        "playtime_source": "Steam 本地",
                        "source_rank": 9,
                        "last_played": _unix_to_iso(lp_ts),
                        "achievements_unlocked": 0,
                        "achievements_total": 0,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": "",
                        "is_platinum": False,
                    }
                )
        except Exception:
            continue

    return records, {
        "ok": True,
        "source": "Steam 本地",
        "records": len(records),
        "message": f"从本地 localconfig.vdf 读取 {len(records)} 款 Steam 游玩记录",
    }


def _open_gog_db_readonly() -> tuple[sqlite3.Connection, Path | None]:
    """Open GOG Galaxy DB read-only; if locked by running client, copy to temp file cleanly."""
    try:
        conn = sqlite3.connect(f"file:{GOG_GALAXY_DB_PATH}?mode=ro", uri=True, timeout=3)
        conn.execute("SELECT 1 FROM LibraryReleases LIMIT 1").fetchone()
        return conn, None
    except Exception:
        td = Path(tempfile.mkdtemp(prefix="gc_gog_"))
        tmp_db = td / "galaxy.db"
        shutil.copy2(GOG_GALAXY_DB_PATH, tmp_db)
        conn = sqlite3.connect(str(tmp_db), timeout=5)
        return conn, td


def _collect_gog_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not GOG_GALAXY_DB_PATH.exists():
        return [], {"ok": False, "source": "GOG Galaxy 本地库", "message": "未检测到 GOG Galaxy 2.0 数据库"}

    conn = None
    tmp_dir = None
    try:
        conn, tmp_dir = _open_gog_db_readonly()
        conn.row_factory = sqlite3.Row

        # Map piece type names dynamically (schema IDs can differ across GOG Galaxy versions)
        type_map = {str(r["type"]): int(r["id"]) for r in conn.execute("SELECT id, type FROM GamePieceTypes").fetchall()}
        title_ids = [type_map[k] for k in ("title", "originalTitle") if k in type_map]
        meta_ids = [type_map[k] for k in ("meta", "originalMeta") if k in type_map]

        titles: dict[str, str] = {}
        if title_ids:
            ph = ",".join("?" for _ in title_ids)
            for r in conn.execute(f"SELECT releaseKey, gamePieceTypeId, value FROM GamePieces WHERE gamePieceTypeId IN ({ph})", title_ids).fetchall():
                rk = str(r["releaseKey"])
                try:
                    val = json.loads(r["value"] or "{}")
                    t = str(val.get("title") or "").strip()
                    if t and (rk not in titles or r["gamePieceTypeId"] == type_map.get("title")):
                        titles[rk] = t
                except Exception:
                    continue

        meta_map: dict[str, dict[str, Any]] = {}
        if meta_ids:
            ph = ",".join("?" for _ in meta_ids)
            for r in conn.execute(f"SELECT releaseKey, gamePieceTypeId, value FROM GamePieces WHERE gamePieceTypeId IN ({ph})", meta_ids).fetchall():
                rk = str(r["releaseKey"])
                try:
                    val = json.loads(r["value"] or "{}")
                    if isinstance(val, dict) and (rk not in meta_map or r["gamePieceTypeId"] == type_map.get("meta")):
                        meta_map[rk] = val
                except Exception:
                    continue

        times_map: dict[str, int] = {}
        for r in conn.execute("SELECT releaseKey, MAX(minutesInGame) AS m FROM GameTimes GROUP BY releaseKey").fetchall():
            if r["m"] and int(r["m"]) > 0:
                times_map[str(r["releaseKey"])] = int(r["m"])

        lp_map: dict[str, str] = {}
        for r in conn.execute("SELECT gameReleaseKey, MAX(lastPlayedDate) AS d FROM LastPlayedDates GROUP BY gameReleaseKey").fetchall():
            if r["d"]:
                lp_map[str(r["gameReleaseKey"])] = str(r["d"])[:19].replace("T", " ")

        # Achievements total + unlocked + rare (rarity <= 10.0%)
        ach_total_map: dict[str, int] = {}
        for r in conn.execute("SELECT gameReleaseKey, COUNT(*) AS c FROM Achievements GROUP BY gameReleaseKey").fetchall():
            ach_total_map[str(r["gameReleaseKey"])] = int(r["c"] or 0)

        ach_unlocked_map: dict[str, tuple[int, int]] = {}
        for r in conn.execute(
            """
            SELECT ua.gameReleaseKey AS rk,
                   COUNT(*) AS unlocked,
                   SUM(CASE WHEN a.rarity IS NOT NULL AND a.rarity > 0 AND a.rarity <= 10.0 THEN 1 ELSE 0 END) AS rare
            FROM UserAchievements ua
            LEFT JOIN Achievements a
              ON a.gameReleaseKey = ua.gameReleaseKey AND a.apikey = ua.apikey
            WHERE ua.isUnlocked = 1
            GROUP BY ua.gameReleaseKey
            """
        ).fetchall():
            ach_unlocked_map[str(r["rk"])] = (int(r["unlocked"] or 0), int(r["rare"] or 0))

        # Union all releaseKeys across LibraryReleases, GameTimes & UserAchievements
        rel_keys: set[str] = set()
        for r in conn.execute("SELECT DISTINCT releaseKey FROM LibraryReleases").fetchall():
            rel_keys.add(str(r["releaseKey"]))
        rel_keys.update(times_map.keys())
        rel_keys.update(ach_unlocked_map.keys())

        records: list[dict[str, Any]] = []
        for rk in rel_keys:
            if "_" not in rk:
                continue
            prefix, raw_id = rk.split("_", 1)
            plat = _GOG_PLATFORM_MAP.get(prefix.lower(), prefix.upper())
            name = titles.get(rk, "")
            if not name and prefix.lower() != "steam":
                continue

            mm = meta_map.get(rk) or {}
            rel_year = None
            rd = mm.get("releaseDate")
            if isinstance(rd, (int, float)) and rd > 0:
                try:
                    y = datetime.fromtimestamp(float(rd)).year
                    if 1975 <= y <= 2035:
                        rel_year = y
                except Exception:
                    pass

            raw_genres = list(mm.get("genres") or []) + list(mm.get("themes") or [])
            genres = _map_genres(raw_genres)

            mins = times_map.get(rk, 0)
            ach_u, ach_r = ach_unlocked_map.get(rk, (0, 0))
            ach_t = ach_total_map.get(rk, 0)
            if ach_u > ach_t:
                ach_t = ach_u

            records.append(
                {
                    "name": name,
                    "platform": plat,
                    "steam_appid": raw_id if (prefix.lower() == "steam" and raw_id.isdigit()) else "",
                    "external_id": rk,
                    "playtime_seconds": mins * 60,
                    "playtime_source": f"GOG Galaxy ({plat})" if plat != "GOG" else "GOG Galaxy",
                    "source_rank": 5,  # Lower rank than live Steam Local / Cloud APIs so fresher data wins playtime
                    "last_played": lp_map.get(rk, ""),
                    "achievements_unlocked": ach_u,
                    "achievements_total": ach_t,
                    "rare_achievements": ach_r,
                    "release_year": rel_year,
                    "genres": genres,
                    "cover_url": "",
                    "is_platinum": False,
                }
            )
        return records, {
            "ok": True,
            "source": "GOG Galaxy 本地库",
            "records": len(records),
            "message": f"从 GOG Galaxy 数据库读取 {len(records)} 条跨平台元数据与时长",
        }
    except Exception as exc:
        return [], {"ok": False, "source": "GOG Galaxy 本地库", "message": f"读取失败：{exc}"}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def _collect_steam_api(
    api_key: str,
    steam_id: str,
    matched_appids_hint: set[str],
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    key = (api_key or "").strip()
    sid = (steam_id or _detect_steam_id64()).strip()
    if not key or not sid:
        return [], {"ok": False, "source": "Steam Web API", "message": "未配置 Steam Web API Key 或 SteamID64"}

    records: list[dict[str, Any]] = []
    with _build_client(timeout=14.0) as client:
        r = client.get(
            "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/",
            params={
                "key": key,
                "steamid": sid,
                "include_appinfo": "1",
                "include_played_free_games": "1",
                "format": "json",
            },
        )
        if r.status_code != 200:
            return [], {"ok": False, "source": "Steam Web API", "message": f"HTTP {r.status_code}（请检查 API Key 与资料公开设置）"}
        games_raw = ((r.json() or {}).get("response") or {}).get("games") or []
        if not games_raw:
            return [], {"ok": False, "source": "Steam Web API", "message": "返回空库（请确认 Steam 隐私设置中「游戏详情」为公开）"}

        for it in games_raw:
            aid = str(it.get("appid") or "")
            if not aid:
                continue
            pt_min = int(it.get("playtime_forever") or 0)
            lp = int(it.get("rtime_last_played") or 0)
            records.append(
                {
                    "name": str(it.get("name") or "").strip(),
                    "platform": "Steam",
                    "steam_appid": aid,
                    "external_id": f"steam_{aid}",
                    "playtime_seconds": pt_min * 60,
                    "playtime_source": "Steam API",
                    "source_rank": 10,
                    "last_played": _unix_to_iso(lp),
                    "achievements_unlocked": 0,
                    "achievements_total": 0,
                    "rare_achievements": 0,
                    "release_year": None,
                    "genres": [],
                    "cover_url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/library_600x900.jpg",
                    "is_platinum": False,
                }
            )

        # Fetch live achievements & global rarity for played games in user's library (cap at 45 per sync to stay fast)
        ach_targets = [
            rec for rec in records
            if rec["playtime_seconds"] > 0 and (rec["steam_appid"] in matched_appids_hint or not matched_appids_hint)
        ]
        ach_targets.sort(key=lambda x: x["playtime_seconds"], reverse=True)
        ach_targets = ach_targets[:45]

        def _fetch_one_ach(rec: dict[str, Any]) -> None:
            aid = rec["steam_appid"]
            try:
                ra = client.get(
                    "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/",
                    params={"key": key, "steamid": sid, "appid": aid},
                    timeout=6.0,
                )
                if ra.status_code != 200:
                    return
                achs = ((ra.json() or {}).get("playerstats") or {}).get("achievements") or []
                if not achs:
                    return
                unlocked_names = {a.get("apiname") for a in achs if int(a.get("achieved") or 0) == 1}
                rec["achievements_total"] = len(achs)
                rec["achievements_unlocked"] = len(unlocked_names)
                if unlocked_names:
                    rg = client.get(
                        "https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
                        params={"gameid": aid},
                        timeout=6.0,
                    )
                    if rg.status_code == 200:
                        g_achs = ((rg.json() or {}).get("achievementpercentages") or {}).get("achievements") or []
                        rare = sum(
                            1
                            for ga in g_achs
                            if ga.get("name") in unlocked_names and float(ga.get("percent") or 100.0) <= 10.0
                        )
                        rec["rare_achievements"] = rare
            except Exception:
                pass

        if ach_targets:
            if progress_cb:
                progress_cb(f"Steam API 已拉取 {len(records)} 款游戏，正在同步 {len(ach_targets)} 款最新成就与稀有度...")
            with ThreadPoolExecutor(max_workers=6) as pool:
                futs = [pool.submit(_fetch_one_ach, rec) for rec in ach_targets]
                for f in as_completed(futs):
                    try:
                        f.result()
                    except Exception:
                        pass

    return records, {
        "ok": True,
        "source": "Steam Web API",
        "records": len(records),
        "message": f"云端同步 {len(records)} 款 Steam 游戏时长与 {len(ach_targets)} 款实时成就",
    }


def _collect_psn(npsso: str, progress_cb: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    token = (npsso or "").strip()
    if not token:
        return [], {"ok": False, "source": "PlayStation", "message": "未配置 PSN npsso Cookie"}

    try:
        with _build_client(timeout=15.0) as client:
            if progress_cb:
                progress_cb("正在通过 PSN npsso 换取访问令牌...")
            # Step 1: OAuth authorize redirect -> grab access code
            auth_resp = client.get(
                "https://ca.account.sony.com/api/authz/v3/oauth/authorize",
                params={
                    "access_type": "offline",
                    "client_id": "09515159-7237-4370-9b40-3806e67c0891",
                    "redirect_uri": "com.scee.psxandroid.redirect://redirect",
                    "response_type": "code",
                    "scope": "psn:mobile.v2.core psn:clientapp",
                },
                headers={"Cookie": f"npsso={token}"},
                follow_redirects=False,
            )
            loc = auth_resp.headers.get("location") or ""
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
            code = (qs.get("code") or [""])[0]
            if not code:
                return [], {
                    "ok": False,
                    "source": "PlayStation",
                    "message": "PSN npsso 已过期或无效，请在浏览器重新登录 PlayStation 后复制新的 npsso",
                }

            # Step 2: Exchange code for access_token
            basic = base64.b64encode(b"09515159-7237-4370-9b40-3806e67c0891:ucBHIAUuTtiD3BZu").decode("ascii")
            tok_resp = client.post(
                "https://ca.account.sony.com/api/authz/v3/oauth/token",
                headers={
                    "Authorization": f"Basic {basic}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "code": code,
                    "redirect_uri": "com.scee.psxandroid.redirect://redirect",
                    "grant_type": "authorization_code",
                    "token_format": "jwt",
                },
            )
            if tok_resp.status_code != 200:
                return [], {"ok": False, "source": "PlayStation", "message": f"PSN 令牌换取失败 (HTTP {tok_resp.status_code})"}
            access_token = (tok_resp.json() or {}).get("access_token") or ""
            if not access_token:
                return [], {"ok": False, "source": "PlayStation", "message": "未获得 PSN access_token"}

            auth_h = {"Authorization": f"Bearer {access_token}", "Accept-Language": "zh-CN,en-US;q=0.9"}

            # Step 3: Fetch PS4/PS5 game list with exact playDuration!
            if progress_cb:
                progress_cb("正在拉取 PS4 / PS5 真实游玩时长...")
            titles_by_key: dict[str, dict[str, Any]] = {}
            offset = 0
            for _ in range(5):  # up to 1000 titles
                gl_resp = client.get(
                    "https://m.np.playstation.com/api/gamelist/v2/users/me/titles",
                    params={"limit": 200, "offset": offset, "categories": "ps4_game,ps5_native_game"},
                    headers=auth_h,
                )
                if gl_resp.status_code != 200:
                    break
                data = gl_resp.json() or {}
                items = data.get("titles") or []
                for it in items:
                    nm = str(it.get("name") or "").strip()
                    tid = str(it.get("titleId") or "").strip()
                    if not nm:
                        continue
                    sec = _parse_iso8601_duration(str(it.get("playDuration") or ""))
                    rec = {
                        "name": nm,
                        "platform": "PlayStation",
                        "steam_appid": "",
                        "external_id": f"psn_{tid}" if tid else "",
                        "playtime_seconds": sec,
                        "playtime_source": "PlayStation",
                        "source_rank": 10,
                        "last_played": _iso_utc_to_local(it.get("lastPlayedDateTime")),
                        "achievements_unlocked": 0,
                        "achievements_total": 0,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": str(it.get("imageUrl") or "").strip(),
                        "is_platinum": False,
                    }
                    ck = _canon_key(nm)
                    if ck in titles_by_key:
                        titles_by_key[ck]["playtime_seconds"] += sec
                        titles_by_key[ck]["last_played"] = max(titles_by_key[ck]["last_played"], rec["last_played"])
                    else:
                        titles_by_key[ck] = rec
                nxt = data.get("nextOffset")
                if not nxt or len(items) < 200:
                    break
                offset = int(nxt)

            # Step 4: Fetch trophies (earned/total + Platinum detection!)
            if progress_cb:
                progress_cb("正在拉取 PlayStation 奖杯与白金进度...")
            t_off = 0
            for _ in range(5):
                tr_resp = client.get(
                    "https://m.np.playstation.com/api/trophy/v1/users/me/trophyTitles",
                    params={"limit": 200, "offset": t_off},
                    headers=auth_h,
                )
                if tr_resp.status_code != 200:
                    break
                tdata = tr_resp.json() or {}
                t_items = tdata.get("trophyTitles") or []
                for it in t_items:
                    nm = str(it.get("trophyTitleName") or "").strip()
                    if not nm:
                        continue
                    def_t = it.get("definedTrophies") or {}
                    earn_t = it.get("earnedTrophies") or {}
                    tot = sum(int(def_t.get(k) or 0) for k in ("bronze", "silver", "gold", "platinum"))
                    earned = sum(int(earn_t.get(k) or 0) for k in ("bronze", "silver", "gold", "platinum"))
                    has_plat = int(earn_t.get("platinum") or 0) > 0
                    # Gold + Platinum trophies serve as high-rarity highlight trophies
                    rare_t = int(earn_t.get("gold") or 0) + int(earn_t.get("platinum") or 0)
                    ck = _canon_key(nm)
                    if ck in titles_by_key:
                        rec = titles_by_key[ck]
                        rec["achievements_unlocked"] = max(rec["achievements_unlocked"], earned)
                        rec["achievements_total"] = max(rec["achievements_total"], tot)
                        rec["rare_achievements"] = max(rec["rare_achievements"], rare_t)
                        rec["is_platinum"] = rec["is_platinum"] or has_plat
                    else:
                        titles_by_key[ck] = {
                            "name": nm,
                            "platform": "PlayStation",
                            "steam_appid": "",
                            "external_id": f"psn_{it.get('npCommunicationId') or ''}",
                            "playtime_seconds": 0,
                            "playtime_source": "PlayStation",
                            "source_rank": 10,
                            "last_played": _iso_utc_to_local(it.get("lastUpdatedDateTime")),
                            "achievements_unlocked": earned,
                            "achievements_total": tot,
                            "rare_achievements": rare_t,
                            "release_year": None,
                            "genres": [],
                            "cover_url": str(it.get("trophyTitleIconUrl") or "").strip(),
                            "is_platinum": has_plat,
                        }
                nxt = tdata.get("nextOffset")
                if not nxt or len(t_items) < 200:
                    break
                t_off = int(nxt)

            recs = list(titles_by_key.values())
            return recs, {
                "ok": True,
                "source": "PlayStation",
                "records": len(recs),
                "message": f"已拉取 {len(recs)} 款 PS4/PS5 游戏时长与奖杯记录",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "PlayStation", "message": f"PSN 同步异常：{exc}"}


def _collect_xbox(api_key: str, progress_cb: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    key = (api_key or "").strip()
    if not key:
        return [], {"ok": False, "source": "Xbox / XGP", "message": "未配置 OpenXBL API Key"}

    try:
        with _build_client(timeout=15.0) as client:
            if progress_cb:
                progress_cb("正在通过 OpenXBL 拉取 Xbox / PC Game Pass 游戏成就与时长...")
            r = client.get(
                "https://xbl.io/api/v2/achievements",
                headers={"X-Authorization": key, "Accept": "application/json", "Accept-Language": "zh-CN,en-US;q=0.9"},
            )
            if r.status_code != 200:
                return [], {"ok": False, "source": "Xbox / XGP", "message": f"OpenXBL 返回 HTTP {r.status_code}（请检查 API Key）"}
            titles = (r.json() or {}).get("titles") or []
            records: list[dict[str, Any]] = []
            for it in titles:
                nm = str(it.get("name") or "").strip()
                tid = str(it.get("titleId") or "").strip()
                if not nm:
                    continue
                ach = it.get("achievement") or {}
                th = it.get("titleHistory") or {}
                unlocked = int(ach.get("currentAchievements") or 0)
                tot = int(ach.get("totalAchievements") or 0)
                if tot == 0 and int(ach.get("totalGamerscore") or 0) > 0 and int(ach.get("currentGamerscore") or 0) >= int(ach.get("totalGamerscore") or 0):
                    tot = max(unlocked, 1)
                records.append(
                    {
                        "name": nm,
                        "platform": "Xbox / XGP",
                        "steam_appid": "",
                        "external_id": f"xbox_{tid}" if tid else "",
                        "playtime_seconds": 0,
                        "playtime_source": "Xbox Live",
                        "source_rank": 10,
                        "last_played": _iso_utc_to_local(th.get("lastTimePlayed")),
                        "achievements_unlocked": unlocked,
                        "achievements_total": tot,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": str(it.get("displayImage") or "").strip(),
                        "is_platinum": (tot >= 5 and unlocked >= tot),
                    }
                )

            # Try fetching MinutesPlayed stat batch via OpenXBL player title stats (best effort)
            if records:
                try:
                    tids = [rec["external_id"].replace("xbox_", "") for rec in records[:60] if rec["external_id"]]
                    st_r = client.post(
                        "https://xbl.io/api/v2/achievements/stats/batch",
                        headers={"X-Authorization": key, "Content-Type": "application/json"},
                        json={"titleIds": tids},
                        timeout=8.0,
                    )
                    if st_r.status_code == 200:
                        st_map = {}
                        for st_item in ((st_r.json() or {}).get("statlistscollection") or []):
                            for s in st_item.get("stats") or []:
                                if str(s.get("name") or "").lower() == "minutesplayed" and str(s.get("value") or "").isdigit():
                                    st_map[str(s.get("titleid") or "")] = int(s["value"])
                        for rec in records:
                            tid = rec["external_id"].replace("xbox_", "")
                            if tid in st_map and st_map[tid] > 0:
                                rec["playtime_seconds"] = st_map[tid] * 60
                except Exception:
                    pass

            return records, {
                "ok": True,
                "source": "Xbox / XGP",
                "records": len(records),
                "message": f"已同步 {len(records)} 款 Xbox / XGP 游戏成就与记录",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "Xbox / XGP", "message": f"Xbox 同步异常：{exc}"}


def _collect_exophase(username: str, progress_cb: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = (username or "").strip().rstrip("/")
    if not raw:
        return [], {"ok": False, "source": "Exophase", "message": "未配置 Exophase 用户名"}
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    url = f"https://www.exophase.com/user/{urllib.parse.quote(raw)}/"
    try:
        with _build_client(timeout=15.0) as client:
            if progress_cb:
                progress_cb(f"正在抓取 Exophase 公开主页 ({raw})...")
            r = client.get(url)
            if r.status_code != 200:
                return [], {"ok": False, "source": "Exophase", "message": f"无法访问 Exophase 主页 (HTTP {r.status_code})"}
            html = r.text
            records: list[dict[str, Any]] = []
            # Parse Exophase game rows cleanly (works on Exophase public profile game list blocks)
            blocks = re.findall(r'<li[^>]*class="[^"]*game[^"]*"[^>]*>([\s\S]*?)</li>', html, re.IGNORECASE)
            plat_map = {
                "psn": "PlayStation",
                "ps5": "PlayStation",
                "ps4": "PlayStation",
                "xbox": "Xbox / XGP",
                "steam": "Steam",
                "gog": "GOG",
                "epic": "Epic Games",
                "nintendo": "Switch / NS2",
                "switch": "Switch / NS2",
                "ubisoft": "Ubisoft",
                "ea": "EA App",
            }
            for blk in blocks:
                tm = re.search(r'<h3[^>]*>[\s\S]*?<a[^>]*>([^<]+)</a>', blk, re.IGNORECASE)
                if not tm:
                    continue
                name = re.sub(r"\s+", " ", tm.group(1)).strip()
                if not name:
                    continue
                plat = "Windows"
                pm = re.search(r'class="[^"]*\b(psn|ps5|ps4|xbox|steam|gog|epic|nintendo|switch|ubisoft|ea)\b', blk, re.IGNORECASE)
                if pm:
                    plat = plat_map.get(pm.group(1).lower(), "Windows")
                sec = 0
                hm = re.search(r'(\d+(?:\.\d+)?)\s*h(?:ours?)?(?:\s*(\d+)\s*m)?', blk, re.IGNORECASE)
                if hm:
                    sec = int(round(float(hm.group(1)) * 3600 + int(hm.group(2) or 0) * 60))
                else:
                    mm = re.search(r'(\d+)\s*m(?:ins?)?\b', blk, re.IGNORECASE)
                    if mm:
                        sec = int(mm.group(1)) * 60
                ach_u, ach_t = 0, 0
                am = re.search(r'(\d+)\s*/\s*(\d+)', blk)
                if am:
                    ach_u, ach_t = int(am.group(1)), int(am.group(2))
                records.append(
                    {
                        "name": name,
                        "platform": plat,
                        "steam_appid": "",
                        "external_id": "",
                        "playtime_seconds": sec,
                        "playtime_source": "Exophase",
                        "source_rank": 7,
                        "last_played": "",
                        "achievements_unlocked": ach_u,
                        "achievements_total": ach_t,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": "",
                        "is_platinum": (ach_t >= 5 and ach_u >= ach_t),
                    }
                )
            if not records:
                return [], {"ok": False, "source": "Exophase", "message": "未能从该 Exophase 主页解析到公开游戏列表（可能设置了隐私或触发反爬）"}
            return records, {
                "ok": True,
                "source": "Exophase",
                "records": len(records),
                "message": f"从 Exophase 公开主页解析 {len(records)} 款跨平台游戏",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "Exophase", "message": f"Exophase 同步异常：{exc}"}


def _enrich_steam_store_metadata(
    games: list[dict[str, Any]],
    progress_cb: Callable[[str], None] | None = None,
    max_lookups: int = 35,
) -> int:
    """Fill missing release_year & genres for Steam games via free Steam Store appdetails (disk cached)."""
    cache: dict[str, dict[str, Any]] = {}
    if STEAM_META_CACHE_FILE.exists():
        try:
            cache = json.loads(STEAM_META_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    need_games = [
        g for g in games
        if g.get("steam_appid") and str(g["steam_appid"]).isdigit()
        and (not g.get("release_year") or not (g.get("genres") or []))
    ]
    if not need_games:
        return 0

    updated_cnt = 0
    to_fetch: list[dict[str, Any]] = []
    for g in need_games:
        aid = str(g["steam_appid"])
        if aid in cache:
            cm = cache[aid]
            patch: dict[str, Any] = {}
            if not g.get("release_year") and cm.get("release_year"):
                patch["release_year"] = cm["release_year"]
            if not (g.get("genres") or []) and cm.get("genres"):
                patch["genres"] = cm["genres"]
            if patch:
                db.update_game(g["id"], patch)
                updated_cnt += 1
        else:
            to_fetch.append(g)

    if not to_fetch:
        return updated_cnt

    batch = to_fetch[:max_lookups]
    if progress_cb:
        progress_cb(f"正在通过 Steam 商店补全 {len(batch)} 款游戏的发行年份与类型标签...")

    cache_dirty = False
    with _build_client(timeout=7.0) as client:
        for g in batch:
            aid = str(g["steam_appid"])
            try:
                r = client.get(
                    "https://store.steampowered.com/api/appdetails",
                    params={"appids": aid, "l": "schinese"},
                    timeout=6.0,
                )
                if r.status_code != 200:
                    continue
                entry = (r.json() or {}).get(aid) or {}
                if not entry.get("success") or not isinstance(entry.get("data"), dict):
                    cache[aid] = {"release_year": None, "genres": []}
                    cache_dirty = True
                    continue
                d = entry["data"]
                rel_date = str((d.get("release_date") or {}).get("date") or "")
                ym = re.search(r"(19\d{2}|20\d{2})", rel_date)
                ry = int(ym.group(1)) if ym else None
                raw_g = [str(x.get("description") or "") for x in (d.get("genres") or []) if isinstance(x, dict)]
                mapped_g = _map_genres(raw_g)
                cache[aid] = {"release_year": ry, "genres": mapped_g}
                cache_dirty = True

                patch = {}
                if not g.get("release_year") and ry:
                    patch["release_year"] = ry
                if not (g.get("genres") or []) and mapped_g:
                    patch["genres"] = mapped_g
                if patch:
                    db.update_game(g["id"], patch)
                    updated_cnt += 1
            except Exception:
                continue

    if cache_dirty:
        try:
            STEAM_META_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return updated_cnt


# --- Main Orchestrator ---

def run_platform_sync(
    sources: list[str] | None = None,
    existing_only: bool = True,
    min_import_hours: float = 1.0,
    enrich_steam_meta: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Run multi-platform playtime, achievement & metadata calibration cleanly without polluting heatmaps."""
    def _rep(pct: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    settings = db.get_all_settings()
    if not sources:
        sources = ["steam_local", "gog_local"]
        if settings.get("sync_steam_api_key"):
            sources.append("steam_api")
        if settings.get("sync_psn_npsso"):
            sources.append("psn")
        if settings.get("sync_xbox_api_key"):
            sources.append("xbox")
        if settings.get("sync_exophase_username"):
            sources.append("exophase")

    existing_games = db.list_games()
    by_appid = {str(g["steam_appid"]).strip(): g for g in existing_games if g.get("steam_appid")}
    by_ext = {str(g["external_id"]).strip().lower(): g for g in existing_games if g.get("external_id")}
    by_canon_plat: dict[tuple[str, str], dict[str, Any]] = {}
    by_canon_all: dict[str, list[dict[str, Any]]] = {}
    for g in existing_games:
        ck_g = _canon_key(g["name"])
        if ck_g:
            by_canon_plat[(ck_g, _platform_family(g.get("platform") or ""))] = g
            by_canon_all.setdefault(ck_g, []).append(g)

    all_records: list[dict[str, Any]] = []
    source_reports: list[dict[str, Any]] = []
    n_src = max(1, len(sources))

    for idx, src_key in enumerate(sources):
        base_pct = int(5 + idx * 65 / n_src)
        _rep(base_pct, f"正在读取同步源：{src_key}...")
        if src_key == "steam_local":
            recs, rep = _collect_steam_local()
        elif src_key == "gog_local":
            recs, rep = _collect_gog_local()
        elif src_key == "steam_api":
            recs, rep = _collect_steam_api(
                str(settings.get("sync_steam_api_key") or ""),
                str(settings.get("sync_steam_id") or ""),
                matched_appids_hint=set(by_appid.keys()),
                progress_cb=lambda m, p=base_pct: _rep(p + 3, m),
            )
        elif src_key == "psn":
            recs, rep = _collect_psn(
                str(settings.get("sync_psn_npsso") or ""),
                progress_cb=lambda m, p=base_pct: _rep(p + 3, m),
            )
        elif src_key == "xbox":
            recs, rep = _collect_xbox(
                str(settings.get("sync_xbox_api_key") or ""),
                progress_cb=lambda m, p=base_pct: _rep(p + 3, m),
            )
        elif src_key == "exophase":
            recs, rep = _collect_exophase(
                str(settings.get("sync_exophase_username") or ""),
                progress_cb=lambda m, p=base_pct: _rep(p + 3, m),
            )
        else:
            continue
        all_records.extend(recs)
        source_reports.append(rep)

    _rep(72, f"已收集 {len(all_records)} 条平台记录，正在合并匹配并校准游戏库...")

    # Merge multi-source records per (game + platform_family) so Steam & PlayStation editions of the same title stay distinct
    merged_map: dict[str, dict[str, Any]] = {}
    for rec in all_records:
        aid = str(rec.get("steam_appid") or "").strip()
        ck = _canon_key(rec.get("name") or "")
        ext = str(rec.get("external_id") or "").strip().lower()
        pfam = _platform_family(rec.get("platform") or "")
        key = f"steam:{aid}" if aid else (f"name:{ck}:{pfam}" if ck else f"ext:{ext}")
        if not key or key.endswith(":"):
            continue

        prev = merged_map.get(key)
        if prev is None:
            merged_map[key] = dict(rec)
            continue

        # Playtime: higher source_rank wins when non-zero; same rank takes max
        r_pt = int(rec.get("playtime_seconds") or 0)
        p_pt = int(prev.get("playtime_seconds") or 0)
        if r_pt > 0:
            if p_pt == 0 or rec["source_rank"] > prev["source_rank"] or (rec["source_rank"] == prev["source_rank"] and r_pt > p_pt):
                prev["playtime_seconds"] = r_pt
                prev["playtime_source"] = rec["playtime_source"]
                prev["source_rank"] = rec["source_rank"]

        if not prev["name"] and rec["name"]:
            prev["name"] = rec["name"]
        if not prev["steam_appid"] and aid:
            prev["steam_appid"] = aid
        if not prev["external_id"] and rec["external_id"]:
            prev["external_id"] = rec["external_id"]
        if rec["last_played"] > prev["last_played"]:
            prev["last_played"] = rec["last_played"]
        prev["achievements_unlocked"] = max(prev["achievements_unlocked"], rec["achievements_unlocked"])
        prev["achievements_total"] = max(prev["achievements_total"], rec["achievements_total"])
        prev["rare_achievements"] = max(prev["rare_achievements"], rec["rare_achievements"])
        prev["is_platinum"] = bool(prev["is_platinum"] or rec["is_platinum"])
        if not prev["release_year"] and rec["release_year"]:
            prev["release_year"] = rec["release_year"]
        if not prev["genres"] and rec["genres"]:
            prev["genres"] = rec["genres"]
        if not prev["cover_url"] and rec["cover_url"]:
            prev["cover_url"] = rec["cover_url"]

    now_ts = db.now_iso()
    games_calibrated = 0
    playtime_updated = 0
    achievements_updated = 0
    metadata_updated = 0
    games_imported = 0
    min_sec_import = max(0, int(round(float(min_import_hours) * 3600)))

    for rec in merged_map.values():
        aid = str(rec.get("steam_appid") or "").strip()
        ext = str(rec.get("external_id") or "").strip().lower()
        ck = _canon_key(rec.get("name") or "")
        pfam = _platform_family(rec.get("platform") or "")

        target = (
            (by_appid.get(aid) if aid else None)
            or (by_ext.get(ext) if ext else None)
            or (by_canon_plat.get((ck, pfam)) if ck else None)
        )
        if not target and ck:
            cands = by_canon_all.get(ck) or []
            # Only fall back to cross-platform name match when there is a single unambiguous DB entry
            if len(cands) == 1:
                target = cands[0]

        if target:
            patch: dict[str, Any] = {}
            new_pt = int(rec.get("playtime_seconds") or 0)
            old_pt = int(target.get("platform_playtime_seconds") or 0)
            # Respect user's manual override if they pinned playtime_source == '手动校准'
            if new_pt > 0 and target.get("playtime_source") != "手动校准":
                if new_pt != old_pt and (new_pt > old_pt or rec["source_rank"] >= 9):
                    patch["platform_playtime_seconds"] = new_pt
                    patch["playtime_source"] = rec["playtime_source"]
                    patch["playtime_synced_at"] = now_ts
                    playtime_updated += 1
            if rec.get("last_played") and rec["last_played"] > str(target.get("platform_last_played") or ""):
                patch["platform_last_played"] = rec["last_played"]

            ach_u = max(int(target.get("achievements_unlocked") or 0), int(rec.get("achievements_unlocked") or 0))
            ach_t = max(int(target.get("achievements_total") or 0), int(rec.get("achievements_total") or 0))
            ach_r = max(int(target.get("rare_achievements") or 0), int(rec.get("rare_achievements") or 0))
            if (
                ach_u > int(target.get("achievements_unlocked") or 0)
                or ach_t > int(target.get("achievements_total") or 0)
                or ach_r > int(target.get("rare_achievements") or 0)
            ):
                patch["achievements_unlocked"] = ach_u
                patch["achievements_total"] = ach_t
                patch["rare_achievements"] = ach_r
                achievements_updated += 1

            # Auto-promote to 'perfect' if Platinum or 100% achievements (>= 3 achievements)
            if (rec.get("is_platinum") or (ach_t >= 3 and ach_u >= ach_t)) and target.get("status") != "perfect":
                patch["status"] = "perfect"

            meta_changed = False
            if not target.get("release_year") and rec.get("release_year"):
                patch["release_year"] = rec["release_year"]
                meta_changed = True
            if not (target.get("genres") or []) and rec.get("genres"):
                patch["genres"] = rec["genres"]
                meta_changed = True
            if aid and not target.get("steam_appid"):
                patch["steam_appid"] = aid
                meta_changed = True
            if meta_changed:
                metadata_updated += 1

            if patch:
                updated = db.update_game(target["id"], patch)
                if updated:
                    games_calibrated += 1
                    if aid:
                        by_appid[aid] = updated
                    if ext:
                        by_ext[ext] = updated
                    if ck:
                        by_canon_plat[(ck, _platform_family(updated.get("platform") or ""))] = updated
        elif not existing_only:
            nm = (rec.get("name") or "").strip()
            pt_sec = int(rec.get("playtime_seconds") or 0)
            if not nm or nm.startswith("Steam App ") or pt_sec < min_sec_import:
                continue
            if is_non_game_or_launcher(name=nm, steam_appid=aid):
                continue
            status = "perfect" if (rec.get("is_platinum") or (rec["achievements_total"] >= 3 and rec["achievements_unlocked"] >= rec["achievements_total"])) else "playing"
            created = db.create_game(
                {
                    "name": nm,
                    "platform": rec["platform"] or "Windows",
                    "genres": rec["genres"],
                    "release_year": rec["release_year"],
                    "status": status,
                    "auto_capture": False,
                    "steam_appid": aid,
                    "external_id": rec["external_id"],
                    "achievements_unlocked": rec["achievements_unlocked"],
                    "achievements_total": rec["achievements_total"],
                    "rare_achievements": rec["rare_achievements"],
                    "notes": f"由平台同步导入（{rec['playtime_source']}）",
                }
            )
            db.update_game(
                created["id"],
                {
                    "platform_playtime_seconds": pt_sec,
                    "playtime_source": rec["playtime_source"],
                    "playtime_synced_at": now_ts,
                    "platform_last_played": rec["last_played"],
                },
            )
            games_imported += 1
            if aid:
                by_appid[aid] = created
            if ext:
                by_ext[ext] = created
            if ck:
                by_canon_plat[(ck, _platform_family(created.get("platform") or ""))] = created
                by_canon_all.setdefault(ck, []).append(created)

    steam_meta_enriched = 0
    if enrich_steam_meta:
        _rep(86, "正在补充缺失的 Steam 发行年份与游戏类型...")
        steam_meta_enriched = _enrich_steam_store_metadata(
            db.list_games(),
            progress_cb=lambda m: _rep(90, m),
            max_lookups=35,
        )
        metadata_updated += steam_meta_enriched

    _rep(100, f"同步校准完成：校准 {games_calibrated} 款（时长 {playtime_updated} · 成就 {achievements_updated} · 年份/类型 {metadata_updated}）")
    imp_txt = f" · 新导入 {games_imported} 款" if games_imported else ""
    return {
        "ok": True,
        "games_calibrated": games_calibrated,
        "playtime_updated": playtime_updated,
        "achievements_updated": achievements_updated,
        "metadata_updated": metadata_updated,
        "games_imported": games_imported,
        "source_reports": source_reports,
        "summary_text": f"平台校准完成：{games_calibrated} 款游戏已更新（时长 {playtime_updated} / 成就 {achievements_updated} / 元数据 {metadata_updated}{imp_txt}）",
    }
