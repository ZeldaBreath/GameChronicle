"""Detailed Achievement & Trophy Browser Backend (Steam + PlayStation + Xbox + GOG Galaxy Local).

Fetches per-game achievement/trophy lists (name, description, icon, unlock timestamp,
rarity %, Bronze/Silver/Gold/Platinum or Gamerscore) and caches them in SQLite `game_achievements`.
"""
from __future__ import annotations

import shutil
import sqlite3
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from app import db, platform_sync

_PSN_TOKEN_CACHE: dict[str, Any] = {"token": "", "npsso": "", "expires": 0.0}
_PSN_TITLES_CACHE: dict[str, Any] = {"items": [], "expires": 0.0}


def _ts_to_iso(ts_val: Any) -> str:
    try:
        iv = int(ts_val or 0)
        if iv <= 0:
            return ""
        return datetime.fromtimestamp(iv).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _fetch_steam_achievements(appid: str, api_key: str, steam_id: str) -> tuple[list[dict[str, Any]], str]:
    key = (api_key or "").strip()
    sid = (steam_id or platform_sync._detect_steam_id64()).strip()
    if not appid or not appid.isdigit():
        return [], "缺少有效 Steam AppID"
    if not key or not sid:
        return [], "未配置 Steam Web API Key 或 SteamID64（可在「设置 → 多平台校准」中填写）"

    with platform_sync._build_client(timeout=14.0) as client:
        # 1. Schema (Chinese titles, descriptions, icons)
        schema_map: dict[str, dict[str, Any]] = {}
        try:
            r_sch = client.get(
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

        # 2. Global rarity percentages
        pct_map: dict[str, float] = {}
        try:
            r_pct = client.get(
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

        # 3. Player unlock status
        r_pl = client.get(
            "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/",
            params={"key": key, "steamid": sid, "appid": appid, "l": "schinese"},
        )
        if r_pl.status_code != 200:
            if not schema_map:
                return [], f"Steam API 返回 HTTP {r_pl.status_code}（该游戏可能无成就或资料未公开）"
            pl_list = []
        else:
            pstats = (r_pl.json() or {}).get("playerstats") or {}
            pl_list = pstats.get("achievements") or []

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


def _get_psn_access_token(npsso: str) -> tuple[str, str]:
    tok = (npsso or "").strip()
    if not tok:
        return "", "未配置 PlayStation npsso Cookie"
    now = time.time()
    if _PSN_TOKEN_CACHE["token"] and _PSN_TOKEN_CACHE["npsso"] == tok and now < _PSN_TOKEN_CACHE["expires"]:
        return _PSN_TOKEN_CACHE["token"], ""
    psn_redir = "com.scee.psxandroid.scecompcall://redirect"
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


def _fetch_psn_trophies(game_name: str, external_id: str, npsso: str) -> tuple[list[dict[str, Any]], str]:
    access_token, err = _get_psn_access_token(npsso)
    if err:
        return [], err
    auth_h = {"Authorization": f"Bearer {access_token}", "Accept-Language": "zh-Hans,zh-Hant;q=0.9,en-US;q=0.8"}
    with platform_sync._build_client(timeout=15.0) as client:
        # Load cached trophyTitles list
        now = time.time()
        if not _PSN_TITLES_CACHE["items"] or now >= _PSN_TITLES_CACHE["expires"]:
            all_t: list[dict[str, Any]] = []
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
            _PSN_TITLES_CACHE.update({"items": all_t, "expires": now + 900})

        ext_clean = (external_id or "").replace("psn_", "").strip()
        target_ck = platform_sync._canon_key(game_name)
        matched = None
        for t in _PSN_TITLES_CACHE["items"]:
            np_id = str(t.get("npCommunicationId") or "")
            if ext_clean and np_id and np_id == ext_clean:
                matched = t
                break
        if not matched:
            for t in _PSN_TITLES_CACHE["items"]:
                if platform_sync._canon_key(str(t.get("trophyTitleName") or "")) == target_ck:
                    matched = t
                    break
        if not matched:
            return [], f"在你的 PSN 奖杯列表中未找到《{game_name}》"

        np_comm_id = str(matched.get("npCommunicationId") or "")
        np_svc = str(matched.get("npServiceName") or "trophy")
        params = {"npServiceName": np_svc} if np_svc != "trophy2" else {}

        r_def = client.get(
            f"https://m.np.playstation.com/api/trophy/v1/npCommunicationIds/{np_comm_id}/trophyGroups/all/trophies",
            params=params,
            headers=auth_h,
        )
        r_earn = client.get(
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


def _fetch_xbox_direct_achievements(game_name: str, external_id: str, refresh_token: str) -> tuple[list[dict[str, Any]], str]:
    ref = (refresh_token or "").strip()
    if not ref:
        return [], ""
    tid = (external_id or "").replace("xbox_", "").strip()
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
                return [], "Xbox 微软官方授权已过期，请在「多平台校准」重新授权"
            td = tr.json() or {}
            ms_acc = str(td.get("access_token") or "").strip()
            new_ref = str(td.get("refresh_token") or "").strip()
            if new_ref and new_ref != ref:
                db.update_settings({"sync_xbox_refresh_token": new_ref})
            uhs, xsts_tok, xuid, _ = platform_sync._xbox_xsts_auth(client, ms_acc)
            hdrs = {
                "Authorization": f"XBL3.0 x={uhs};{xsts_tok}",
                "x-xbl-contract-version": "4",
                "Accept": "application/json",
                "Accept-Language": "zh-CN,en-US;q=0.9",
            }
            if not tid:
                r_th = client.get(
                    f"https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/achievement",
                    headers={**hdrs, "x-xbl-contract-version": "2"},
                )
                if r_th.status_code == 200:
                    ck = platform_sync._canon_key(game_name)
                    for t in (r_th.json() or {}).get("titles") or []:
                        if platform_sync._canon_key(str(t.get("name") or "")) == ck:
                            tid = str(t.get("titleId") or "")
                            break
            if not tid:
                return [], f"在你的 Xbox Live 记录中未找到《{game_name}》的 TitleID"
            r = client.get(
                f"https://achievements.xboxlive.com/users/xuid({xuid})/achievements",
                params={"titleId": tid, "maxItems": 200},
                headers=hdrs,
            )
            if r.status_code != 200:
                return [], f"Xbox Live Achievements API 返回 HTTP {r.status_code}"
            items = _parse_xbox_ach_items((r.json() or {}).get("achievements") or [], tid)
            return items, f"已从 Xbox Live 官方直连同步 {len(items)} 项成就"
    except Exception as exc:
        return [], f"Xbox Live 成就同步失败：{exc}"


def _fetch_xbox_achievements(game_name: str, external_id: str, api_key: str) -> tuple[list[dict[str, Any]], str]:
    key = (api_key or "").strip()
    if not key:
        return [], "未配置 OpenXBL API Key"
    tid = (external_id or "").replace("xbox_", "").strip()
    with platform_sync._build_client(timeout=15.0) as client:
        hdrs = {"X-Authorization": key, "Accept": "application/json", "Accept-Language": "zh-CN,en-US;q=0.9"}
        if not tid:
            r_all = client.get("https://xbl.io/api/v2/achievements", headers=hdrs)
            if r_all.status_code == 200:
                ck = platform_sync._canon_key(game_name)
                for t in (r_all.json() or {}).get("titles") or []:
                    if platform_sync._canon_key(str(t.get("name") or "")) == ck:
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
                    "unlocked_at": str(r["dateUnlocked"] or "")[:19].replace("T", " "),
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
    if "PlayStation" in plats_present or str(g.get("external_id") or "").startswith("psn_"):
        if psn_npsso:
            items, msg = _fetch_psn_trophies(g["name"], str(g.get("external_id") or ""), psn_npsso)
            if items:
                db.upsert_game_achievements(game_id, "PlayStation", items)
                total_synced += len(items)
            if msg:
                messages.append(msg)
        else:
            messages.append("PlayStation 奖杯明细需在「多平台校准」填写 npsso")

    # 3. Xbox (Official Microsoft OAuth Direct first, then OpenXBL fallback)
    if "Xbox / XGP" in plats_present or str(g.get("external_id") or "").startswith("xbox_"):
        xb_ref = str(settings.get("sync_xbox_refresh_token") or "").strip()
        if xb_ref:
            items, msg = _fetch_xbox_direct_achievements(g["name"], str(g.get("external_id") or ""), xb_ref)
            if items:
                db.upsert_game_achievements(game_id, "Xbox / XGP", items)
                total_synced += len(items)
            if msg:
                messages.append(msg)
        elif xbox_key:
            items, msg = _fetch_xbox_achievements(g["name"], str(g.get("external_id") or ""), xbox_key)
            if items:
                db.upsert_game_achievements(game_id, "Xbox / XGP", items)
                total_synced += len(items)
            if msg:
                messages.append(msg)
        else:
            messages.append("Xbox 成就明细需在「多平台校准」授权微软账号或填写 OpenXBL Key")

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
    games = db.list_games()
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
