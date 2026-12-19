"""Detailed Achievement & Trophy Browser Backend (Steam + PlayStation + Xbox + GOG Galaxy Local).

Fetches per-game achievement/trophy lists (name, description, icon, unlock timestamp,
rarity %, Bronze/Silver/Gold/Platinum or Gamerscore) and caches them in SQLite `game_achievements`.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import httpx

from app import db, platform_sync

_PSN_LOCK = threading.Lock()
_PSN_TOKEN_CACHE: dict[str, Any] = {"token": "", "npsso": "", "expires": 0.0}
_PSN_TITLES_CACHE: dict[str, Any] = {"items": [], "by_np": {}, "by_ck": {}, "expires": 0.0}

_XBOX_LOCK = threading.Lock()
_XBOX_AUTH_CACHE: dict[str, Any] = {"uhs": "", "xsts": "", "xuid": "", "ref": "", "expires": 0.0}
_XBOX_TITLES_CACHE: dict[str, Any] = {"xuid": "", "by_ck": {}, "expires": 0.0}


def _ts_to_iso(ts_val: Any) -> str:
    try:
        iv = int(ts_val or 0)
        if iv <= 0:
            return ""
        return datetime.fromtimestamp(iv).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _fetch_steam_achievements(
    appid: str, api_key: str, steam_id: str, client: httpx.Client | None = None
) -> tuple[list[dict[str, Any]], str]:
    key = (api_key or "").strip()
    sid = (steam_id or platform_sync._detect_steam_id64()).strip()
    if not appid or not appid.isdigit():
        return [], "缺少有效 Steam AppID"
    if not key or not sid:
        return [], "未配置 Steam Web API Key 或 SteamID64（可在「设置 → 多平台校准」中填写）"

    own = client is None
    cli = client or platform_sync._build_client(timeout=12.0)
    try:
        # 1. Player unlock status FIRST -> fast-fail when game has no achievements ("Requested app has no stats")
        r_pl = cli.get(
            "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/",
            params={"key": key, "steamid": sid, "appid": appid, "l": "schinese"},
        )
        if r_pl.status_code == 400 and "no stats" in (r_pl.text or "").lower():
            return [], "该 Steam 游戏无成就"
        pl_list = ((r_pl.json() or {}).get("playerstats") or {}).get("achievements") or [] if r_pl.status_code == 200 else []

        # 2. Schema (Chinese titles, descriptions, icons)
        schema_map: dict[str, dict[str, Any]] = {}
        try:
            r_sch = cli.get(
                "https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/",
                params={"key": key, "appid": appid, "l": "schinese"},
            )
            if r_sch.status_code == 200:
                achs = (((r_sch.json() or {}).get("game") or {}).get("availableGameStats") or {}).get("achievements") or []
                for a in achs:
                    nm = str(a.get("name") or "").strip()
                    if nm:
                        schema_map[nm] = a
        except Exception:
            pass

        if not pl_list and not schema_map:
            return [], f"Steam API 返回 HTTP {r_pl.status_code}（该游戏可能无成就或资料未公开）"

        # 3. Global rarity percentages
        pct_map: dict[str, float] = {}
        try:
            r_pct = cli.get(
                "https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
                params={"gameid": appid},
            )
            if r_pct.status_code == 200:
                for p in ((r_pct.json() or {}).get("achievementpercentages") or {}).get("achievements") or []:
                    nm = str(p.get("name") or "").strip()
                    try:
                        pct_map[nm] = round(float(p.get("percent")), 2)
                    except Exception:
                        pass
        except Exception:
            pass

        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for pa in pl_list:
            api_nm = str(pa.get("apiname") or "").strip()
            if not api_nm:
                continue
            seen.add(api_nm)
            sc = schema_map.get(api_nm) or {}
            items.append(
                {
                    "api_name": api_nm,
                    "title": str(pa.get("name") or sc.get("displayName") or api_nm).strip(),
                    "description": str(pa.get("description") or sc.get("description") or "").strip(),
                    "icon_url": str(sc.get("icon") or "").strip(),
                    "icon_gray_url": str(sc.get("icongray") or "").strip(),
                    "rarity_pct": pct_map.get(api_nm),
                    "trophy_type": "",
                    "gamerscore": 0,
                    "unlocked": bool(int(pa.get("achieved") or 0)),
                    "unlocked_at": _ts_to_iso(pa.get("unlocktime")),
                    "hidden": bool(int(sc.get("hidden") or 0)),
                }
            )
        # Include any schema achievements missing from player response
        for api_nm, sc in schema_map.items():
            if api_nm in seen:
                continue
            items.append(
                {
                    "api_name": api_nm,
                    "title": str(sc.get("displayName") or api_nm).strip(),
                    "description": str(sc.get("description") or "").strip(),
                    "icon_url": str(sc.get("icon") or "").strip(),
                    "icon_gray_url": str(sc.get("icongray") or "").strip(),
                    "rarity_pct": pct_map.get(api_nm),
                    "trophy_type": "",
                    "gamerscore": 0,
                    "unlocked": False,
                    "unlocked_at": "",
                    "hidden": bool(int(sc.get("hidden") or 0)),
                }
            )
        if not items:
            return [], "该 Steam 游戏暂未查询到成就条目"
        return items, f"已从 Steam 同步 {len(items)} 项成就"
    except Exception as exc:
        return [], f"Steam 成就拉取异常：{exc}"
    finally:
        if own:
            cli.close()


def _get_psn_access_token(npsso: str) -> tuple[str, str]:
    tok = (npsso or "").strip()
    if not tok:
        return "", "未配置 PlayStation npsso Cookie"
    with _PSN_LOCK:
        now = time.time()
        if _PSN_TOKEN_CACHE["token"] and _PSN_TOKEN_CACHE["npsso"] == tok and now < _PSN_TOKEN_CACHE["expires"]:
            return _PSN_TOKEN_CACHE["token"], ""
        psn_redir = "com.scee.psxandroid.scecompcall://redirect"
        try:
            with platform_sync._build_client(timeout=15.0) as client:
                auth_resp = client.get(
                    "https://ca.account.sony.com/api/authz/v3/oauth/authorize",
                    params={
                        "access_type": "offline",
                        "client_id": "09515159-7237-4370-9b40-3806e67c0891",
                        "redirect_uri": psn_redir,
                        "response_type": "code",
                        "scope": "psn:mobile.v2.core psn:clientapp",
                    },
                    cookies={"npsso": tok},
                    follow_redirects=False,
                )
                loc = auth_resp.headers.get("location") or ""
                import urllib.parse
                parsed = urllib.parse.urlparse(loc)
                code = (urllib.parse.parse_qs(parsed.query).get("code") or [""])[0]
                if not code:
                    return "", "PSN npsso 已过期或无效，请在「多平台校准」更新 npsso"
                basic = "MDk1MTUxNTktNzIzNy00MzcwLTliNDAtMzgwNmU2N2MwODkxOnVjUGprYTV0bnRCMktxc1A="
                tok_resp = client.post(
                    "https://ca.account.sony.com/api/authz/v3/oauth/token",
                    headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
                    data={"code": code, "redirect_uri": psn_redir, "grant_type": "authorization_code", "token_format": "jwt"},
                )
                if tok_resp.status_code != 200:
                    return "", f"PSN 令牌交换失败 (HTTP {tok_resp.status_code})"
                access_token = (tok_resp.json() or {}).get("access_token") or ""
                if not access_token:
                    return "", "未获取到 PSN access_token"
                _PSN_TOKEN_CACHE.update({"token": access_token, "npsso": tok, "expires": now + 2400})
                return access_token, ""
        except Exception as exc:
            return "", f"PSN 认证连接异常：{exc}"


def _ensure_psn_titles(access_token: str, npsso: str = "") -> dict[str, Any]:
    with _PSN_LOCK:
        now = time.time()
        acct_key = (npsso or access_token)[:32]
        if _PSN_TITLES_CACHE["items"] and _PSN_TITLES_CACHE.get("acct") == acct_key and now < _PSN_TITLES_CACHE["expires"]:
            return _PSN_TITLES_CACHE
        auth_h = {"Authorization": f"Bearer {access_token}", "Accept-Language": "zh-Hans,zh-Hant;q=0.9,en-US;q=0.8"}
        all_t: list[dict[str, Any]] = []
        try:
            with platform_sync._build_client(timeout=15.0) as client:
                off = 0
                for _ in range(15):
                    r = client.get(
                        "https://m.np.playstation.com/api/trophy/v1/users/me/trophyTitles",
                        params={"limit": 200, "offset": off},
                        headers=auth_h,
                    )
                    if r.status_code != 200:
                        break
                    d = r.json() or {}
                    batch = d.get("trophyTitles") or []
                    all_t.extend(batch)
                    nxt = d.get("nextOffset")
                    if not nxt or len(batch) < 200:
                        break
                    off = int(nxt)
        except Exception:
            pass
        by_np = {str(t.get("npCommunicationId") or "").upper(): t for t in all_t if t.get("npCommunicationId")}
        by_ck: dict[str, Any] = {}
        for t in all_t:
            tnm = str(t.get("trophyTitleName") or "")
            ck = platform_sync._canon_key(tnm)
            if ck and ck not in by_ck:
                by_ck[ck] = t
            lk = platform_sync._strip_trophy_edition_key(tnm)
            if lk and len(lk) >= 3 and lk not in by_ck:
                by_ck[lk] = t
        _PSN_TITLES_CACHE.update({"acct": acct_key, "items": all_t, "by_np": by_np, "by_ck": by_ck, "expires": now + 900})
        return _PSN_TITLES_CACHE


def _fetch_psn_trophies(
    game_name: str,
    external_id: str,
    npsso: str,
    client: httpx.Client | None = None,
    alt_names: list[str] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    access_token, err = _get_psn_access_token(npsso)
    if err:
        return [], err
    cache = _ensure_psn_titles(access_token, npsso=npsso)
    ext_clean = re.sub(r"^psn_", "", str(external_id or "").strip(), flags=re.IGNORECASE).upper()
    matched = cache["by_np"].get(ext_clean) if ext_clean else None
    if not matched:
        for nm in [game_name, *(alt_names or [])]:
            if not nm:
                continue
            matched = cache["by_ck"].get(platform_sync._canon_key(nm)) or cache["by_ck"].get(platform_sync._strip_trophy_edition_key(nm))
            if matched:
                break
    if not matched:
        return [], f"在你的 PSN 奖杯列表中未找到《{game_name}》"

    auth_h = {"Authorization": f"Bearer {access_token}", "Accept-Language": "zh-Hans,zh-Hant;q=0.9,en-US;q=0.8"}
    own = client is None
    cli = client or platform_sync._build_client(timeout=15.0)
    try:
        np_comm_id = str(matched.get("npCommunicationId") or "")
        np_svc = str(matched.get("npServiceName") or "trophy")
        params = {"npServiceName": np_svc} if np_svc != "trophy2" else {}

        r_def = cli.get(
            f"https://m.np.playstation.com/api/trophy/v1/npCommunicationIds/{np_comm_id}/trophyGroups/all/trophies",
            params=params,
            headers=auth_h,
        )
        r_earn = cli.get(
            f"https://m.np.playstation.com/api/trophy/v1/users/me/npCommunicationIds/{np_comm_id}/trophyGroups/all/trophies",
            params=params,
            headers=auth_h,
        )
        if r_def.status_code != 200 and r_earn.status_code != 200:
            return [], f"PSN 奖杯详情拉取失败 (HTTP {r_def.status_code}/{r_earn.status_code})"

        defs = {int(x["trophyId"]): x for x in ((r_def.json() or {}).get("trophies") or []) if "trophyId" in x} if r_def.status_code == 200 else {}
        earns = {int(x["trophyId"]): x for x in ((r_earn.json() or {}).get("trophies") or []) if "trophyId" in x} if r_earn.status_code == 200 else {}

        all_ids = sorted(set(defs.keys()) | set(earns.keys()))
        items: list[dict[str, Any]] = []
        for tid in all_ids:
            df = defs.get(tid) or {}
            er = earns.get(tid) or {}
            rare_raw = er.get("trophyEarnedRate")
            try:
                rare_val = round(float(rare_raw), 2) if rare_raw is not None else None
            except Exception:
                rare_val = None
            items.append(
                {
                    "api_name": f"{np_comm_id}_{tid}",
                    "title": str(df.get("trophyName") or f"奖杯 #{tid}").strip(),
                    "description": str(df.get("trophyDetail") or "").strip(),
                    "icon_url": str(df.get("trophyIconUrl") or "").strip(),
                    "icon_gray_url": "",
                    "rarity_pct": rare_val,
                    "trophy_type": str(df.get("trophyType") or er.get("trophyType") or "bronze").lower(),
                    "gamerscore": 0,
                    "unlocked": bool(er.get("earned")),
                    "unlocked_at": platform_sync._iso_utc_to_local(er.get("earnedDateTime")) if er.get("earned") else "",
                    "hidden": bool(df.get("trophyHidden")),
                }
            )
        return items, f"已从 PlayStation 同步 {len(items)} 枚奖杯"
    except Exception as exc:
        return [], f"PSN 奖杯同步异常：{exc}"
    finally:
        if own:
            cli.close()


def _parse_xbox_ach_items(raw_list: list[dict[str, Any]], tid: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for a in raw_list or []:
        aid = str(a.get("id") or "").strip()
        if not aid:
            continue
        state_str = str(a.get("progressState") or "").lower()
        unlocked = state_str == "achieved"
        prog = a.get("progression") or {}
        utime = platform_sync._iso_utc_to_local(prog.get("timeUnlocked")) if unlocked else ""
        rarity_obj = a.get("rarity") or {}
        try:
            rpct = round(float(rarity_obj.get("currentPercentage")), 2) if rarity_obj.get("currentPercentage") is not None else None
        except Exception:
            rpct = None
        gs = 0
        for rew in (a.get("rewards") or []):
            if str(rew.get("type") or "").lower() == "gamerscore":
                try:
                    gs = int(rew.get("value") or 0)
                except Exception:
                    pass
        icon_url = ""
        for ma in (a.get("mediaAssets") or []):
            if ma.get("url"):
                icon_url = str(ma["url"])
                break
        items.append(
            {
                "api_name": f"xbox_{tid}_{aid}",
                "title": str(a.get("name") or f"成就 #{aid}").strip(),
                "description": str((a.get("description") if unlocked else a.get("lockedDescription")) or a.get("description") or "").strip(),
                "icon_url": icon_url,
                "icon_gray_url": "",
                "rarity_pct": rpct,
                "trophy_type": "xbox",
                "gamerscore": gs,
                "unlocked": unlocked,
                "unlocked_at": utime,
                "hidden": bool(a.get("isSecret")),
            }
        )
    return items


def _extract_xbox_title_id(external_id: str) -> str:
    m = re.match(r"^xbox(?:one)?_(\d+)$", str(external_id or "").strip(), flags=re.IGNORECASE)
    return m.group(1) if m else ""


def _parse_gog_date_unlocked(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    if not s or s == "0":
        return ""
    if s.isdigit():
        return _ts_to_iso(int(s))
    return platform_sync._iso_utc_to_local(s) or s[:19].replace("T", " ")


def _get_xbox_auth(refresh_token: str) -> tuple[str, str, str, str]:
    ref_in = (refresh_token or "").strip()
    if not ref_in:
        return "", "", "", "未配置 Xbox 微软官方授权"
    with _XBOX_LOCK:
        now = time.time()
        # Match against BOTH pre-rotation and post-rotation refresh token so worker threads hit cache after token rotation!
        if (
            _XBOX_AUTH_CACHE["xsts"]
            and now < _XBOX_AUTH_CACHE["expires"]
            and ref_in in (_XBOX_AUTH_CACHE.get("ref"), _XBOX_AUTH_CACHE.get("prev_ref"))
        ):
            return _XBOX_AUTH_CACHE["uhs"], _XBOX_AUTH_CACHE["xsts"], _XBOX_AUTH_CACHE["xuid"], ""
        ref = ref_in
        try:
            with platform_sync._build_client(timeout=15.0) as client:
                tr = client.post(
                    "https://login.live.com/oauth20_token.srf",
                    data={
                        "grant_type": "refresh_token",
                        "client_id": platform_sync._XBOX_CLIENT_ID,
                        "refresh_token": ref,
                        "redirect_uri": platform_sync._XBOX_REDIRECT_URI,
                        "scope": platform_sync._XBOX_SCOPE,
                    },
                    headers={"Accept": "application/json"},
                    timeout=14.0,
                )
                if tr.status_code != 200:
                    return "", "", "", "Xbox 微软官方授权已过期，请在「多平台校准」重新授权"
                td = tr.json() or {}
                ms_acc = str(td.get("access_token") or "").strip()
                new_ref = str(td.get("refresh_token") or "").strip()
                if new_ref and new_ref != ref:
                    db.update_settings({"sync_xbox_refresh_token": new_ref})
                    ref = new_ref
                uhs, xsts_tok, xuid, _ = platform_sync._xbox_xsts_auth(client, ms_acc)
                _XBOX_AUTH_CACHE.update({
                    "uhs": uhs, "xsts": xsts_tok, "xuid": xuid,
                    "ref": ref, "prev_ref": ref_in, "expires": now + 1500,
                })
                return uhs, xsts_tok, xuid, ""
        except Exception as exc:
            return "", "", "", f"Xbox Live 认证连接异常：{exc}"


def _ensure_xbox_titles(uhs: str, xsts_tok: str, xuid: str) -> dict[str, str]:
    with _XBOX_LOCK:
        now = time.time()
        if _XBOX_TITLES_CACHE["xuid"] == xuid and _XBOX_TITLES_CACHE["by_ck"] and now < _XBOX_TITLES_CACHE["expires"]:
            return _XBOX_TITLES_CACHE["by_ck"]
        by_ck: dict[str, str] = {}
        try:
            with platform_sync._build_client(timeout=15.0) as client:
                r_th = client.get(
                    f"https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/achievement",
                    headers={
                        "Authorization": f"XBL3.0 x={uhs};{xsts_tok}",
                        "x-xbl-contract-version": "2",
                        "Accept": "application/json",
                        "Accept-Language": "zh-CN,en-US;q=0.9",
                    },
                )
                if r_th.status_code == 200:
                    for t in (r_th.json() or {}).get("titles") or []:
                        ck = platform_sync._canon_key(str(t.get("name") or ""))
                        if ck and t.get("titleId"):
                            by_ck[ck] = str(t["titleId"])
        except Exception:
            pass
        _XBOX_TITLES_CACHE.update({"xuid": xuid, "by_ck": by_ck, "expires": now + 900})
        return by_ck


def _fetch_xbox_direct_achievements(
    game_name: str,
    external_id: str,
    refresh_token: str,
    client: httpx.Client | None = None,
    alt_names: list[str] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    ref = (refresh_token or "").strip()
    if not ref:
        return [], ""
    try:
        uhs, xsts_tok, xuid, err = _get_xbox_auth(ref)
        if err:
            return [], err
        tid = _extract_xbox_title_id(external_id)
        if not tid:
            by_ck = _ensure_xbox_titles(uhs, xsts_tok, xuid)
            for nm in [game_name, *(alt_names or [])]:
                if not nm:
                    continue
                tid = by_ck.get(platform_sync._canon_key(nm), "")
                if tid:
                    break
        if not tid:
            return [], f"在你的 Xbox Live 记录中未找到《{game_name}》的 TitleID"
        hdrs = {
            "Authorization": f"XBL3.0 x={uhs};{xsts_tok}",
            "x-xbl-contract-version": "4",
            "Accept": "application/json",
            "Accept-Language": "zh-CN,en-US;q=0.9",
        }
        own = client is None
        cli = client or platform_sync._build_client(timeout=14.0)
        try:
            all_raw: list[dict[str, Any]] = []
            cont = ""
            for _ in range(8):
                params: dict[str, Any] = {"titleId": tid, "maxItems": 200}
                if cont:
                    params["continuationToken"] = cont
                r = cli.get(
                    f"https://achievements.xboxlive.com/users/xuid({xuid})/achievements",
                    params=params,
                    headers=hdrs,
                )
                if r.status_code != 200:
                    if not all_raw:
                        return [], f"Xbox Live Achievements API 返回 HTTP {r.status_code}"
                    break
                jd = r.json() or {}
                batch = jd.get("achievements") or []
                all_raw.extend(batch)
                cont = str((jd.get("pagingInfo") or {}).get("continuationToken") or "").strip()
                if not cont or not batch:
                    break
            items = _parse_xbox_ach_items(all_raw, tid)
            return items, f"已从 Xbox Live 官方直连同步 {len(items)} 项成就"
        finally:
            if own:
                cli.close()
    except Exception as exc:
        return [], f"Xbox Live 成就同步失败：{exc}"


def _fetch_xbox_achievements(
    game_name: str,
    external_id: str,
    api_key: str,
    alt_names: list[str] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    key = (api_key or "").strip()
    if not key:
        return [], "未配置 OpenXBL API Key"
    tid = _extract_xbox_title_id(external_id)
    with platform_sync._build_client(timeout=15.0) as client:
        hdrs = {"X-Authorization": key, "Accept": "application/json", "Accept-Language": "zh-CN,en-US;q=0.9"}
        if not tid:
            r_all = client.get("https://xbl.io/api/v2/achievements", headers=hdrs)
            if r_all.status_code == 200:
                cks = {platform_sync._canon_key(nm) for nm in [game_name, *(alt_names or [])] if nm}
                for t in (r_all.json() or {}).get("titles") or []:
                    if platform_sync._canon_key(str(t.get("name") or "")) in cks:
                        tid = str(t.get("titleId") or "")
                        break
        if not tid:
            return [], f"在你的 Xbox 成就记录中未找到《{game_name}》的 TitleID"
        r = client.get(f"https://xbl.io/api/v2/achievements/title/{tid}", headers=hdrs)
        if r.status_code != 200:
            return [], f"OpenXBL 返回 HTTP {r.status_code}"
        items = _parse_xbox_ach_items((r.json() or {}).get("achievements") or [], tid)
        return items, f"已从 Xbox 同步 {len(items)} 项成就"


def _fetch_gog_local_achievements(game: dict[str, Any]) -> tuple[list[dict[str, Any]], str, str]:
    """Zero-config local fallback: read detailed achievements directly from GOG Galaxy 2.0 SQLite."""
    db_path = platform_sync.GOG_GALAXY_DB_PATH
    if not db_path.exists():
        return [], "", ""
    tmp_dir = Path(tempfile.mkdtemp(prefix="gc_gog_ach_"))
    conn = None
    try:
        dst = tmp_dir / "galaxy.db"
        shutil.copy2(db_path, dst)
        for ext in ("-wal", "-shm"):
            s = Path(str(db_path) + ext)
            if s.exists():
                shutil.copy2(s, Path(str(dst) + ext))
        conn = sqlite3.connect(str(dst), timeout=10)
        conn.row_factory = sqlite3.Row

        # Locate matching gameReleaseKey via external_id or steam_appid or title
        cand_keys: list[str] = []
        if game.get("steam_appid"):
            cand_keys.append(f"steam_{game['steam_appid']}")
        if game.get("external_id") and "_" in str(game["external_id"]):
            cand_keys.append(str(game["external_id"]))

        rk = ""
        for ck in cand_keys:
            hit = conn.execute("SELECT 1 FROM Achievements WHERE gameReleaseKey = ? LIMIT 1", (ck,)).fetchone()
            if hit:
                rk = ck
                break
        if not rk:
            # Match by canonical title inside GamePieces
            t_row = conn.execute("SELECT id FROM GamePieceTypes WHERE type = 'title' LIMIT 1").fetchone()
            if t_row:
                import json
                target_ck = platform_sync._canon_key(game.get("name") or "")
                for r in conn.execute("SELECT releaseKey, value FROM GamePieces WHERE gamePieceTypeId = ?", (t_row["id"],)).fetchall():
                    try:
                        val = json.loads(r["value"] or "{}")
                        if platform_sync._canon_key(str(val.get("title") or "")) == target_ck:
                            has_a = conn.execute("SELECT 1 FROM Achievements WHERE gameReleaseKey = ? LIMIT 1", (r["releaseKey"],)).fetchone()
                            if has_a:
                                rk = str(r["releaseKey"])
                                break
                    except Exception:
                        continue
        if not rk:
            return [], "", ""

        rows = conn.execute(
            """
            SELECT a.apikey, a.name, a.description, a.imageUrlUnlocked, a.imageUrlLocked, a.rarity, a.visible,
                   ua.isUnlocked, ua.dateUnlocked
            FROM Achievements a
            LEFT JOIN UserAchievements ua
              ON ua.gameReleaseKey = a.gameReleaseKey AND ua.apikey = a.apikey
            WHERE a.gameReleaseKey = ?
            """,
            (rk,),
        ).fetchall()
        if not rows:
            return [], "", ""
        prefix = rk.split("_", 1)[0].lower()
        plat = platform_sync._GOG_PLATFORM_MAP.get(prefix, game.get("platform") or "GOG")
        items: list[dict[str, Any]] = []
        for r in rows:
            items.append(
                {
                    "api_name": str(r["apikey"] or ""),
                    "title": str(r["name"] or r["apikey"] or "").strip(),
                    "description": str(r["description"] or "").strip(),
                    "icon_url": str(r["imageUrlUnlocked"] or "").strip(),
                    "icon_gray_url": str(r["imageUrlLocked"] or "").strip(),
                    "rarity_pct": round(float(r["rarity"]), 2) if r["rarity"] is not None else None,
                    "trophy_type": "",
                    "gamerscore": 0,
                    "unlocked": bool(r["isUnlocked"]),
                    "unlocked_at": _parse_gog_date_unlocked(r["dateUnlocked"]),
                    "hidden": not bool(r["visible"]) if r["visible"] is not None else False,
                }
            )
        return items, plat, f"已从本机 GOG Galaxy 同步 {len(items)} 项成就"
    except Exception:
        return [], "", ""
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass
        shutil.rmtree(tmp_dir, ignore_errors=True)


def sync_game_achievements(game_id: int) -> dict[str, Any]:
    """Sync detailed achievements/trophies for all supported platforms linked to a game."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("游戏不存在")
    settings = db.get_all_settings()
    steam_key = str(settings.get("sync_steam_api_key") or "").strip()
    steam_id = str(settings.get("sync_steam_id") or "").strip()
    psn_npsso = str(settings.get("sync_psn_npsso") or "").strip()
    xbox_key = str(settings.get("sync_xbox_api_key") or "").strip()

    plats_present = {str(g.get("platform") or "")} | {str(e.get("platform") or "") for e in (g.get("editions") or [])}
    messages: list[str] = []
    total_synced = 0

    # 1. Steam
    if g.get("steam_appid"):
        items, msg = _fetch_steam_achievements(str(g["steam_appid"]), steam_key, steam_id)
        if items:
            db.upsert_game_achievements(game_id, "Steam", items)
            total_synced += len(items)
        if msg:
            messages.append(msg)

    # 2. PlayStation
    alt_names = [str(g.get("en_name") or ""), *(str(x) for x in (g.get("aliases") or []) if x)]
    if "PlayStation" in plats_present or str(g.get("external_id") or "").lower().startswith("psn_"):
        if psn_npsso:
            items, msg = _fetch_psn_trophies(g["name"], str(g.get("external_id") or ""), psn_npsso, alt_names=alt_names)
            if items:
                db.upsert_game_achievements(game_id, "PlayStation", items)
                total_synced += len(items)
            if msg:
                messages.append(msg)
        else:
            messages.append("PlayStation 奖杯明细需在「多平台校准」填写 npsso")

    # 3. Xbox (Official Microsoft OAuth Direct first, then OpenXBL fallback)
    if ({"Xbox / XGP", "Xbox 主机"} & plats_present) or bool(_extract_xbox_title_id(str(g.get("external_id") or ""))):
        xb_ref = str(settings.get("sync_xbox_refresh_token") or "").strip()
        if xb_ref:
            items, msg = _fetch_xbox_direct_achievements(g["name"], str(g.get("external_id") or ""), xb_ref, alt_names=alt_names)
            if items:
                db.upsert_game_achievements(game_id, "Xbox / XGP", items)
                total_synced += len(items)
            if msg:
                messages.append(msg)
        elif xbox_key:
            items, msg = _fetch_xbox_achievements(g["name"], str(g.get("external_id") or ""), xbox_key, alt_names=alt_names)
            if items:
                db.upsert_game_achievements(game_id, "Xbox / XGP", items)
                total_synced += len(items)
            if msg:
                messages.append(msg)
        else:
            messages.append("Xbox 成就明细需先在「多平台校准」完成微软账号官方授权")

    # 4. Zero-config local GOG Galaxy DB fallback if nothing fetched from cloud yet
    if total_synced == 0:
        g_items, g_plat, g_msg = _fetch_gog_local_achievements(g)
        if g_items:
            db.upsert_game_achievements(game_id, g_plat, g_items)
            total_synced += len(g_items)
            messages.append(g_msg)

    cached = db.list_game_achievements(game_id=game_id)
    return {
        "ok": True,
        "synced_count": total_synced,
        "messages": messages,
        "achievements": cached,
        "game": db.get_game(game_id),
    }


def get_global_achievements_overview() -> dict[str, Any]:
    """Return global multi-platform achievements/trophies summary & recent unlocks."""
    from app.config import is_demo_or_trial_game

    hide_demos = bool(db.get_all_settings().get("hide_demo_games", True))
    all_games = db.list_games(slim=True)
    games = [g for g in all_games if not (hide_demos and is_demo_or_trial_game(str(g.get("name") or "")))]
    with_ach = [g for g in games if int(g.get("achievements_unlocked") or 0) > 0 or int(g.get("achievements_total") or 0) > 0]
    with_ach.sort(key=lambda g: (-int(g.get("achievements_unlocked") or 0), -int(g.get("rare_achievements") or 0)))
    recent_detailed = db.list_game_achievements(unlocked_only=True, limit=60)
    with db.get_db() as conn:
        det_total = conn.execute("SELECT COUNT(*) FROM game_achievements").fetchone()[0]
        det_unlocked = conn.execute("SELECT COUNT(*) FROM game_achievements WHERE unlocked = 1").fetchone()[0]
        det_games = conn.execute("SELECT COUNT(DISTINCT game_id) FROM game_achievements").fetchone()[0]
    return {
        "total_unlocked": sum(int(g.get("achievements_unlocked") or 0) for g in games),
        "total_available": sum(int(g.get("achievements_total") or 0) for g in games),
        "total_rare": sum(int(g.get("rare_achievements") or 0) for g in games),
        "perfect_games": sum(1 for g in games if g.get("status") == "perfect"),
        "detailed_cached_total": int(det_total or 0),
        "detailed_cached_unlocked": int(det_unlocked or 0),
        "detailed_cached_games": int(det_games or 0),
        "recent_unlocked": recent_detailed,
        "top_games": [
            {
                "id": g["id"],
                "name": g["name"],
                "platform": g["platform"],
                "cover_path": g.get("cover_path") or "",
                "online_cover_path": g.get("online_cover_path") or "",
                "achievements_unlocked": int(g.get("achievements_unlocked") or 0),
                "achievements_total": int(g.get("achievements_total") or 0),
                "rare_achievements": int(g.get("rare_achievements") or 0),
                "status": g.get("status") or "playing",
            }
            for g in with_ach[:80]
        ],
    }



def _load_gog_local_index() -> tuple[dict[str, tuple[str, list[dict[str, Any]]]], dict[str, tuple[str, list[dict[str, Any]]]]]:
    """Read ALL GOG Galaxy 2.0 cached achievements in ONE pass (avoids copying the DB per game)."""
    by_rk: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    by_ck: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    db_path = platform_sync.GOG_GALAXY_DB_PATH
    if not db_path.exists():
        return by_rk, by_ck
    tmp_dir = Path(tempfile.mkdtemp(prefix="gc_gog_ach_bulk_"))
    conn = None
    try:
        dst = tmp_dir / "galaxy.db"
        shutil.copy2(db_path, dst)
        for ext in ("-wal", "-shm"):
            s = Path(str(db_path) + ext)
            if s.exists():
                shutil.copy2(s, Path(str(dst) + ext))
        conn = sqlite3.connect(str(dst), timeout=10)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT a.gameReleaseKey, a.apikey, a.name, a.description, a.imageUrlUnlocked, a.imageUrlLocked,
                   a.rarity, a.visible, ua.isUnlocked, ua.dateUnlocked
            FROM Achievements a
            LEFT JOIN UserAchievements ua
              ON ua.gameReleaseKey = a.gameReleaseKey AND ua.apikey = a.apikey
            """
        ).fetchall()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            rk = str(r["gameReleaseKey"] or "")
            if not rk:
                continue
            grouped.setdefault(rk, []).append(
                {
                    "api_name": str(r["apikey"] or ""),
                    "title": str(r["name"] or r["apikey"] or "").strip(),
                    "description": str(r["description"] or "").strip(),
                    "icon_url": str(r["imageUrlUnlocked"] or "").strip(),
                    "icon_gray_url": str(r["imageUrlLocked"] or "").strip(),
                    "rarity_pct": round(float(r["rarity"]), 2) if r["rarity"] is not None else None,
                    "trophy_type": "",
                    "gamerscore": 0,
                    "unlocked": bool(r["isUnlocked"]),
                    "unlocked_at": _parse_gog_date_unlocked(r["dateUnlocked"]),
                    "hidden": not bool(r["visible"]) if r["visible"] is not None else False,
                }
            )
        for rk, items in grouped.items():
            prefix = rk.split("_", 1)[0].lower()
            plat = platform_sync._GOG_PLATFORM_MAP.get(prefix, "GOG")
            by_rk[rk] = (plat, items)
        t_row = conn.execute("SELECT id FROM GamePieceTypes WHERE type = 'title' LIMIT 1").fetchone()
        if t_row:
            for r in conn.execute("SELECT releaseKey, value FROM GamePieces WHERE gamePieceTypeId = ?", (t_row["id"],)).fetchall():
                rk = str(r["releaseKey"] or "")
                if rk not in by_rk:
                    continue
                try:
                    val = json.loads(r["value"] or "{}")
                    ck = platform_sync._canon_key(str(val.get("title") or ""))
                    if ck and ck not in by_ck:
                        by_ck[ck] = by_rk[rk]
                except Exception:
                    continue
    except Exception:
        pass
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return by_rk, by_ck


def batch_sync_all_achievements(
    only_missing: bool = True,
    scope: str = "played",
    workers: int = 8,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
    platforms_filter: set[str] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    warn_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Concurrently sync detailed achievements & trophies across Steam, PlayStation, Xbox & local GOG.

    - scope='played': games with playtime >= 1 min or known achievements count (fast & relevant).
    - scope='all': every Steam / PS / Xbox / GOG game in the library.
    - only_missing=True: skip games that already have detailed achievements cached with up-to-date unlock counts.
    - platforms_filter: optional subset of {'steam', 'psn', 'xbox', 'gog'} (None = all configured platforms).
    """
    from app.config import is_demo_or_trial_game

    def _is_cancelled() -> bool:
        return bool((cancel_event and cancel_event.is_set()) or (cancel_check and cancel_check()))

    allowed_plats = set(platforms_filter) if platforms_filter is not None else {"steam", "psn", "xbox", "gog"}

    settings = db.get_all_settings()
    hide_demos = bool(settings.get("hide_demo_games", True))
    steam_key = str(settings.get("sync_steam_api_key") or "").strip()
    steam_id = (str(settings.get("sync_steam_id") or "").strip() or platform_sync._detect_steam_id64()).strip()
    psn_npsso = str(settings.get("sync_psn_npsso") or "").strip()
    xb_ref = str(settings.get("sync_xbox_refresh_token") or "").strip()
    xb_key = str(settings.get("sync_xbox_api_key") or "").strip()

    if progress_cb:
        progress_cb(2, "正在准备平台凭证与游戏列表...")

    # Pre-warm shared cloud tokens & title lists ONCE before spawning workers
    warnings: list[str] = []
    psn_ready = False
    if "psn" in allowed_plats and psn_npsso:
        tok, err = _get_psn_access_token(psn_npsso)
        if err:
            warnings.append(err)
            if warn_cb:
                warn_cb(f"PlayStation 奖杯明细: {err}")
        else:
            _ensure_psn_titles(tok, npsso=psn_npsso)
            psn_ready = True

    xbox_ready = False
    xbox_openxbl_only = False
    if "xbox" in allowed_plats and xb_ref:
        uhs, xsts, xuid, err = _get_xbox_auth(xb_ref)
        if err:
            warnings.append(err)
            if warn_cb:
                warn_cb(f"Xbox 成就明细: {err}")
        else:
            # Refresh rotated token so workers pass the latest value too
            xb_ref = str(db.get_all_settings().get("sync_xbox_refresh_token") or xb_ref).strip()
            _ensure_xbox_titles(uhs, xsts, xuid)
            xbox_ready = True
    elif "xbox" in allowed_plats and xb_key:
        xbox_ready = True
        xbox_openxbl_only = True

    steam_ready = ("steam" in allowed_plats) and bool(steam_key and steam_id)
    gog_by_rk, gog_by_ck = _load_gog_local_index() if ("gog" in allowed_plats) else ({}, {})

    # Cached counts keyed by (game_id, platform) so adding a second platform on a merged game isn't skipped!
    cached_by_plat: dict[tuple[int, str], tuple[int, int]] = {}
    with db.get_db() as conn:
        for r in conn.execute(
            "SELECT game_id, platform, COUNT(*) AS tot, SUM(CASE WHEN unlocked = 1 THEN 1 ELSE 0 END) AS unl FROM game_achievements GROUP BY game_id, platform"
        ).fetchall():
            cached_by_plat[(int(r["game_id"]), str(r["platform"] or ""))] = (int(r["tot"] or 0), int(r["unl"] or 0))

    all_games = db.list_games(slim=True)
    pool: list[tuple[dict[str, Any], set[str]]] = []
    for g in all_games:
        if hide_demos and is_demo_or_trial_game(str(g.get("name") or "")):
            continue
        gid = int(g["id"])
        plats = {str(g.get("platform") or "")} | {str(e.get("platform") or "") for e in (g.get("editions") or [])}
        ext_id = str(g.get("external_id") or "")
        can_steam = steam_ready and bool(g.get("steam_appid")) and str(g.get("steam_appid")).isdigit()
        can_psn = psn_ready and ("PlayStation" in plats or ext_id.lower().startswith("psn_"))
        can_xbox = xbox_ready and (bool({"Xbox / XGP", "Xbox 主机"} & plats) or bool(_extract_xbox_title_id(ext_id)))
        can_gog = bool(gog_by_rk) and (
            f"steam_{g.get('steam_appid')}" in gog_by_rk
            or ext_id in gog_by_rk
            or platform_sync._canon_key(g.get("name") or "") in gog_by_ck
        )
        if not (can_steam or can_psn or can_xbox or can_gog):
            continue
        has_known_ach = int(g.get("achievements_total") or 0) > 0 or int(g.get("achievements_unlocked") or 0) > 0
        if scope != "all" and not has_known_ach and int(g.get("total_seconds") or 0) < 60:
            continue
        known_unl = int(g.get("achievements_unlocked") or 0)

        def _needs_plat(plat_name: str) -> bool:
            if not only_missing:
                return True
            c_tot, c_unl = cached_by_plat.get((gid, plat_name), (0, 0))
            return not (c_tot > 0 and c_unl >= known_unl)

        targets: set[str] = set()
        if can_steam and _needs_plat("Steam"):
            targets.add("steam")
        if can_psn and _needs_plat("PlayStation"):
            targets.add("psn")
        if can_xbox and _needs_plat("Xbox / XGP"):
            targets.add("xbox")
        if can_gog and not any(k[0] == gid and cached_by_plat[k][0] > 0 for k in cached_by_plat):
            targets.add("gog")
        if not targets:
            continue
        pool.append((g, targets))

    # Prioritize games with unlocked achievements -> known achievements -> most played
    pool.sort(
        key=lambda pair: (
            -int(pair[0].get("achievements_unlocked") or 0),
            -int(pair[0].get("achievements_total") or 0),
            -int(pair[0].get("total_seconds") or 0),
        )
    )

    total = len(pool)
    if not total:
        msg = "所有符合条件的游戏成就/奖杯明细均已同步！" + (f"（提示：{'；'.join(warnings)}）" if warnings else "")
        if progress_cb:
            progress_cb(100, msg)
        return {"ok": True, "total": 0, "synced_games": 0, "synced_items": 0, "warnings": warnings, "summary_text": msg}

    eff_workers = max(1, min(12, int(workers or 8), total))
    if progress_cb:
        progress_cb(4, f"({eff_workers}路并发) 开始同步 {total} 款游戏的成就与奖杯...")

    tls = threading.local()
    all_clients: list[httpx.Client] = []
    clients_lock = threading.Lock()

    def _sync_one(g: dict[str, Any], targets: set[str]) -> int:
        if _is_cancelled():
            return 0
        cli = getattr(tls, "client", None)
        if cli is None:
            cli = platform_sync._build_client(timeout=12.0)
            tls.client = cli
            with clients_lock:
                all_clients.append(cli)
        gid = int(g["id"])
        got = 0
        if "steam" in targets and not _is_cancelled():
            items, _ = _fetch_steam_achievements(str(g["steam_appid"]), steam_key, steam_id, client=cli)
            if items:
                db.upsert_game_achievements(gid, "Steam", items)
                got += len(items)
        alt_names = [str(g.get("en_name") or ""), *(str(x) for x in (g.get("aliases") or []) if x)]
        if "psn" in targets and not _is_cancelled():
            items, _ = _fetch_psn_trophies(g["name"], str(g.get("external_id") or ""), psn_npsso, client=cli, alt_names=alt_names)
            if items:
                db.upsert_game_achievements(gid, "PlayStation", items)
                got += len(items)
        if "xbox" in targets and not _is_cancelled():
            if xbox_openxbl_only:
                items, _ = _fetch_xbox_achievements(g["name"], str(g.get("external_id") or ""), xb_key, alt_names=alt_names)
            else:
                items, _ = _fetch_xbox_direct_achievements(g["name"], str(g.get("external_id") or ""), xb_ref, client=cli, alt_names=alt_names)
            if items:
                db.upsert_game_achievements(gid, "Xbox / XGP", items)
                got += len(items)
        if got == 0 and "gog" in targets and not _is_cancelled():
            hit = (
                (gog_by_rk.get(f"steam_{g.get('steam_appid')}") if g.get("steam_appid") else None)
                or (gog_by_rk.get(str(g.get("external_id") or "")) if g.get("external_id") else None)
                or gog_by_ck.get(platform_sync._canon_key(g.get("name") or ""))
            )
            if hit:
                g_plat, g_items = hit
                if g_items:
                    db.upsert_game_achievements(gid, g_plat, g_items)
                    got += len(g_items)
        return got

    done = synced_games = synced_items = 0
    abort_exc: BaseException | None = None
    try:
        with ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="gc-ach-sync") as ex:
            futs = {ex.submit(_sync_one, g, targets): g for g, targets in pool}
            for fut in as_completed(futs):
                g = futs[fut]
                done += 1
                try:
                    n = int(fut.result() or 0)
                    if n > 0:
                        synced_games += 1
                        synced_items += n
                except Exception:
                    pass
                try:
                    if _is_cancelled():
                        raise RuntimeError("cancelled")
                    if progress_cb:
                        progress_cb(
                            4 + int(done / total * 95),
                            f"({eff_workers}路并发) [{done}/{total}] 已同步 {synced_games} 款 / {synced_items} 项 · 《{g['name'][:18]}》",
                        )
                except BaseException as exc:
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

    summary = f"成就/奖杯同步完成（{eff_workers}路并发）：{synced_games}/{total} 款游戏，共 {synced_items:,} 项明细" + (
        f"（提示：{'；'.join(warnings)}）" if warnings else ""
    )
    if progress_cb:
        progress_cb(100, summary)
    return {
        "ok": True,
        "total": total,
        "synced_games": synced_games,
        "synced_items": synced_items,
        "workers": eff_workers,
        "warnings": warnings,
        "summary_text": summary,
    }
