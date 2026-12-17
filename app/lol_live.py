"""League of Legends match data collectors via Riot's official local read-only APIs.

1. Live Client Data API (127.0.0.1:2999):
   Riot's official read-only HTTPS endpoint during active matches
   (https://developer.riotgames.com/docs/lol#game-client-api).

2. League Client Update (LCU) Local API (127.0.0.1:<port> via lockfile):
   Riot's official local client lobby HTTPS REST API used by Blitz / OP.GG /
   Porofessor / WeGame helpers to fetch recent match history & full 10-player
   scoreboards + match timelines.

Security & Anti-Cheat Guarantee (Vanguard & Tencent ACE / WeGame 100% Safe):
- Strictly read-only local HTTPS GET requests to Riot's own local APIs.
- ZERO memory reading, ZERO DLL injection, ZERO hooking, ZERO client file edits,
  ZERO handles opened to `League of Legends.exe`.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app import config

LIVE_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
DDRAGON_CACHE_PATH = config.DATA_DIR / "lol_ddragon_cache.json"

_KEEP_EVENTS = {
    "FirstBlood", "ChampionKill", "Multikill", "Ace", "DragonKill", "HeraldKill",
    "BaronKill", "HordeKill", "AtakhanKill", "TurretKilled", "InhibKilled", "FirstBrick", "GameEnd",
}

_QUEUE_NAMES_ZH: dict[int, str] = {
    400: "匹配模式(征召)",
    420: "单双排位",
    430: "匹配模式(自选)",
    440: "灵活组排",
    450: "极地大乱斗",
    490: "快速匹配",
    700: "冠军杯赛",
    720: "极地杯赛",
    830: "人机入门",
    840: "人机新手",
    850: "人机一般",
    870: "人机入门",
    880: "人机新手",
    890: "人机一般",
    900: "无限火力",
    1020: "克隆大作战",
    1300: "极限闪击",
    1400: "终极魔典",
    1700: "斗魂竞技场",
    1710: "斗魂竞技场",
    1900: "无限乱斗",
    2000: "新手教程",
}

_POS_ZH: dict[str, str] = {
    "TOP": "上单",
    "JUNGLE": "打野",
    "MIDDLE": "中单",
    "MID": "中单",
    "BOTTOM": "下路",
    "ADC": "下路",
    "CARRY": "下路",
    "UTILITY": "辅助",
    "SUPPORT": "辅助",
    "NONE": "",
    "INVALID": "",
}


def _player_name(p: dict[str, Any]) -> str:
    return str(p.get("riotIdGameName") or p.get("summonerName") or p.get("riotId") or "").split("#")[0].strip()


def _trim_player(p: dict[str, Any]) -> dict[str, Any]:
    sc = p.get("scores") or {}
    spells = p.get("summonerSpells") or {}
    return {
        "name": _player_name(p),
        "champion": str(p.get("championName") or p.get("rawChampionName") or ""),
        "team": str(p.get("team") or ""),
        "position": str(p.get("position") or ""),
        "level": int(p.get("level") or 0),
        "kills": int(sc.get("kills") or 0),
        "deaths": int(sc.get("deaths") or 0),
        "assists": int(sc.get("assists") or 0),
        "cs": int(sc.get("creepScore") or 0),
        "ward_score": round(float(sc.get("wardScore") or 0), 1),
        "items": [str(i.get("displayName") or "") for i in (p.get("items") or []) if i.get("displayName")][:7],
        "spells": [str((spells.get(k) or {}).get("displayName") or "") for k in ("summonerSpellOne", "summonerSpellTwo") if spells.get(k)],
    }


def _trim_event(e: dict[str, Any]) -> dict[str, Any]:
    out = {"name": e.get("EventName"), "t": int(float(e.get("EventTime") or 0))}
    for k in ("KillerName", "VictimName", "Assisters", "DragonType", "Stolen", "TurretKilled", "InhibKilled", "KillStreak", "Result", "AcingTeam"):
        if k in e and e[k] not in (None, "", []):
            out[k] = e[k]
    return out


class LolLiveCollector:
    """Background poller for the official Riot Live Client Data API during one tracked session."""

    def __init__(self, interval: float = 15.0) -> None:
        self.interval = max(5.0, float(interval))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._matches: list[dict[str, Any]] = []
        self._cur: dict[str, Any] | None = None
        self._last_game_time = 0.0

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="LolLiveData", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=4)
        # Fast final attempt to capture the scoreboard right as the game ends (short timeout avoids 2s Windows loopback RST stall)
        self._poll_once(timeout=0.6)
        with self._lock:
            if self._cur:
                self._matches.append(self._cur)
                self._cur = None

    def matches(self) -> list[dict[str, Any]]:
        with self._lock:
            out = list(self._matches)
            if self._cur:
                out.append(self._cur)
            return out

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            self._poll_once()

    def _poll_once(self, timeout: float = 2.5) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with httpx.Client(verify=False, trust_env=False, timeout=timeout) as c:
                    r = c.get(LIVE_URL)
            if r.status_code != 200:
                return
            data = r.json() or {}
        except Exception:
            return
        gd = data.get("gameData") or {}
        game_time = float(gd.get("gameTime") or 0)
        if game_time <= 0:
            return
        active = data.get("activePlayer") or {}
        me_name = str(active.get("riotIdGameName") or active.get("summonerName") or active.get("riotId") or "").split("#")[0].strip()
        players = [_trim_player(p) for p in (data.get("allPlayers") or [])]
        me = next((p for p in players if p["name"] and p["name"] == me_name), None)
        my_team = me["team"] if me else ""
        events = [_trim_event(e) for e in ((data.get("events") or {}).get("Events") or []) if e.get("EventName") in _KEEP_EVENTS]
        result = next((str(e.get("Result")) for e in events if e.get("name") == "GameEnd" and e.get("Result")), "")

        with self._lock:
            if self._cur and game_time + 30 < self._last_game_time:
                self._matches.append(self._cur)
                self._cur = None
            self._last_game_time = game_time
            prev_started = (self._cur or {}).get("started_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._cur = {
                "source": "live",
                "started_at": prev_started,
                "game_mode": str(gd.get("gameMode") or ""),
                "map": str(gd.get("mapName") or ""),
                "duration_sec": int(game_time),
                "result": result,
                "me": me or {"name": me_name, "level": int(active.get("level") or 0)},
                "my_team": [p for p in players if p["team"] == my_team],
                "enemy_team": [p for p in players if my_team and p["team"] != my_team],
                "events": events[-160:],
            }


def is_live_in_match() -> bool:
    """Quick read-only check whether Riot Live Client Data API (port 2999) is active."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with httpx.Client(verify=False, trust_env=False, timeout=1.0) as c:
                r = c.get(LIVE_URL)
        return r.status_code == 200
    except Exception:
        return False


# ==============================================================================
# Riot Official Data Dragon zh_CN Dictionary (Cached Locally for 14 Days)
# ==============================================================================
_DDRAGON_MEM: dict[str, Any] | None = None
_DDRAGON_LOCK = threading.Lock()


def _load_ddragon_zh_maps() -> dict[str, dict[str, str]]:
    """Fetch & cache Riot official zh_CN champion, item, and summoner spell names."""
    global _DDRAGON_MEM
    with _DDRAGON_LOCK:
        if _DDRAGON_MEM is not None:
            return _DDRAGON_MEM

        cached: dict[str, Any] = {}
        if DDRAGON_CACHE_PATH.exists():
            try:
                cached = json.loads(DDRAGON_CACHE_PATH.read_text(encoding="utf-8"))
                fetched_ts = float(cached.get("fetched_at") or 0)
                if time.time() - fetched_ts < 14 * 86400 and cached.get("champions"):
                    _DDRAGON_MEM = {
                        "champions": dict(cached.get("champions") or {}),
                        "items": dict(cached.get("items") or {}),
                        "spells": dict(cached.get("spells") or {}),
                    }
                    return _DDRAGON_MEM
            except Exception:
                cached = {}

        # Refresh from official Riot Data Dragon CDN
        try:
            with httpx.Client(timeout=8.0, follow_redirects=True) as c:
                vr = c.get("https://ddragon.leagueoflegends.com/api/versions.json")
                vr.raise_for_status()
                versions = vr.json() or []
                ver = str(versions[0]) if versions else "15.1.1"
                base = f"https://ddragon.leagueoflegends.com/cdn/{ver}/data/zh_CN"

                ch_r = c.get(f"{base}/champion.json")
                it_r = c.get(f"{base}/item.json")
                sp_r = c.get(f"{base}/summoner.json")

                champions: dict[str, str] = {}
                if ch_r.status_code == 200:
                    for info in (ch_r.json().get("data") or {}).values():
                        key = str(info.get("key") or "").strip()
                        nm = str(info.get("name") or info.get("id") or "").strip()
                        title = str(info.get("title") or "").strip()
                        if key and nm:
                            champions[key] = f"{nm}" if not title else f"{nm}·{title}"

                items: dict[str, str] = {}
                if it_r.status_code == 200:
                    for k, info in (it_r.json().get("data") or {}).items():
                        nm = re.sub(r"<[^>]+>", "", str(info.get("name") or "")).strip()
                        if nm:
                            items[str(k)] = nm

                spells: dict[str, str] = {}
                if sp_r.status_code == 200:
                    for info in (sp_r.json().get("data") or {}).values():
                        key = str(info.get("key") or "").strip()
                        nm = str(info.get("name") or "").strip()
                        if key and nm:
                            spells[key] = nm

                if champions:
                    payload = {
                        "version": ver,
                        "fetched_at": time.time(),
                        "champions": champions,
                        "items": items,
                        "spells": spells,
                    }
                    try:
                        DDRAGON_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
                        tmp_f = DDRAGON_CACHE_PATH.with_name(
                            f".{DDRAGON_CACHE_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp"
                        )
                        try:
                            tmp_f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                            os.replace(tmp_f, DDRAGON_CACHE_PATH)
                        finally:
                            if tmp_f.exists():
                                try:
                                    tmp_f.unlink()
                                except Exception:
                                    pass
                    except Exception:
                        pass
                    _DDRAGON_MEM = {"champions": champions, "items": items, "spells": spells}
                    return _DDRAGON_MEM
        except Exception:
            pass

        # Fallback to stale cache if network failed
        if cached.get("champions"):
            _DDRAGON_MEM = {
                "champions": dict(cached.get("champions") or {}),
                "items": dict(cached.get("items") or {}),
                "spells": dict(cached.get("spells") or {}),
            }
            return _DDRAGON_MEM
        return {"champions": {}, "items": {}, "spells": {}}


# ==============================================================================
# Anti-Cheat-Safe Official LCU Local Client Discovery & Match History Fetcher
# ==============================================================================
def _parse_lockfile(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file():
            return None
        raw = path.read_text(encoding="utf-8", errors="ignore").strip()
        parts = raw.split(":")
        if len(parts) < 5:
            return None
        port = int(parts[2])
        token = parts[3].strip()
        proto = parts[4].strip() or "https"
        if port <= 0 or not token:
            return None
        return {"port": port, "token": token, "protocol": proto, "source": f"lockfile:{path}"}
    except Exception:
        return None


def _discover_lockfile_candidates(install_dir: str = "") -> list[Path]:
    paths: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            paths.append(p)

    if install_dir:
        base = Path(install_dir)
        for cand in (
            base / "lockfile",
            base / "LeagueClient" / "lockfile",
            base.parent / "lockfile",
            base.parent / "LeagueClient" / "lockfile",
        ):
            _add(cand)

    # Common CN WeGame + Global Riot Client install directories across drives C-H
    for drive in ("C", "D", "E", "F", "G", "H"):
        root = Path(f"{drive}:\\")
        if not root.exists():
            continue
        for rel in (
            r"Riot Games\League of Legends\lockfile",
            r"WeGameApps\英雄联盟\LeagueClient\lockfile",
            r"WeGameApps\英雄联盟\lockfile",
            r"Program Files\WeGameApps\英雄联盟\LeagueClient\lockfile",
            r"Program Files (x86)\WeGameApps\英雄联盟\LeagueClient\lockfile",
            r"Tencent Games\英雄联盟\LeagueClient\lockfile",
            r"Games\League of Legends\lockfile",
            r"Games\英雄联盟\LeagueClient\lockfile",
        ):
            _add(root / rel)
    return paths


def _discover_lcu_from_process_cmdline() -> list[dict[str, Any]]:
    """Read-only WMI query of LeagueClientUx.exe lobby command line (never touches game exe)."""
    if os.name != "nt":
        return []
    out: list[dict[str, Any]] = []
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cmd = [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "$OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
            "[Console]::OutputEncoding=$OutputEncoding;"
            "Get-CimInstance Win32_Process -Filter \"Name='LeagueClientUx.exe'\" | Select-Object -ExpandProperty CommandLine",
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=4.5,
            creationflags=flags,
        )
        text = res.stdout or ""
        for line in text.splitlines():
            m_port = re.search(r"--app-port=(\d+)", line)
            m_tok = re.search(r"--remoting-auth-token=([A-Za-z0-9_\-]+)", line)
            if m_port and m_tok:
                out.append({
                    "port": int(m_port.group(1)),
                    "token": m_tok.group(1),
                    "protocol": "https",
                    "source": "LeagueClientUx",
                })
    except Exception:
        pass
    return out


def _lcu_get(client: httpx.Client, path: str) -> Any:
    r = client.get(path)
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except Exception:
        return None


def find_lcu_credentials(install_dir: str = "") -> tuple[dict[str, Any], dict[str, Any]] | tuple[None, None]:
    """Locate a live LCU lobby endpoint and return (creds, current_summoner)."""
    candidates: list[dict[str, Any]] = []
    seen_ports: set[int] = set()

    for lf in _discover_lockfile_candidates(install_dir):
        c = _parse_lockfile(lf)
        if c and c["port"] not in seen_ports:
            seen_ports.add(c["port"])
            candidates.append(c)

    # Also check running LeagueClientUx.exe process (covers custom install folders)
    for c in _discover_lcu_from_process_cmdline():
        if c["port"] not in seen_ports:
            seen_ports.add(c["port"])
            candidates.append(c)

    for cred in candidates:
        base_url = f"https://127.0.0.1:{cred['port']}"
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with httpx.Client(
                    base_url=base_url,
                    auth=("riot", cred["token"]),
                    verify=False,
                    trust_env=False,
                    timeout=2.2,
                ) as hc:
                    summ = _lcu_get(hc, "/lol-summoner/v1/current-summoner")
                    if isinstance(summ, dict) and (summ.get("puuid") or summ.get("summonerId") or summ.get("displayName") or summ.get("gameName")):
                        return cred, summ
        except Exception:
            continue
    return None, None


def get_lcu_status(install_dir: str = "") -> dict[str, Any]:
    """Check whether LoL lobby client (LCU) or live match API (2999) is currently reachable."""
    live = is_live_in_match()
    cred, summ = find_lcu_credentials(install_dir)
    if not cred or not summ:
        return {
            "ok": True,
            "lcu_connected": False,
            "live_in_match": live,
            "summoner_name": "",
            "tag_line": "",
            "summoner_level": 0,
            "message": (
                "检测到正在对局中（2999 实时接口已就绪），但未发现客户端大厅 LCU；打完后回到大厅即可一键拉取近期完整战绩。"
                if live
                else "未检测到运行中的《英雄联盟》客户端大厅（支持国服 WeGame 与国际服 Riot 客户端）。请先打开游戏大厅再点击拉取。"
            ),
        }
    gname = str(summ.get("gameName") or summ.get("displayName") or summ.get("internalName") or "").strip()
    tag = str(summ.get("tagLine") or "").strip()
    full_name = f"{gname}#{tag}" if (gname and tag) else gname
    return {
        "ok": True,
        "lcu_connected": True,
        "live_in_match": live,
        "summoner_name": full_name,
        "game_name": gname,
        "tag_line": tag,
        "summoner_level": int(summ.get("summonerLevel") or 0),
        "puuid": str(summ.get("puuid") or ""),
        "port": cred["port"],
        "source": cred["source"],
        "message": f"已安全连接官方客户端大厅：{full_name}（Lv.{int(summ.get('summonerLevel') or 0)}）",
    }


def _norm_pos(lane: str, role: str) -> str:
    l = str(lane or "").upper().strip()
    r = str(role or "").upper().strip()
    if l in ("BOTTOM", "BOT"):
        return "辅助" if "SUPPORT" in r else "下路"
    if l in _POS_ZH and _POS_ZH[l]:
        return _POS_ZH[l]
    if r in _POS_ZH and _POS_ZH[r]:
        return _POS_ZH[r]
    return ""


def _parse_lcu_match(
    game_obj: dict[str, Any],
    summoner: dict[str, Any],
    dd: dict[str, dict[str, str]],
    timeline_obj: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    game_id = game_obj.get("gameId")
    if not game_id:
        return None
    dur_sec = int(game_obj.get("gameDuration") or 0)
    creation_ms = int(game_obj.get("gameCreation") or 0)
    if creation_ms > 0:
        dt_start = datetime.fromtimestamp(creation_ms / 1000.0)
    else:
        dt_start = datetime.now()
    dt_end = dt_start + timedelta(seconds=max(0, dur_sec))

    queue_id = int(game_obj.get("queueId") or 0)
    raw_mode = str(game_obj.get("gameMode") or "")
    game_mode = _QUEUE_NAMES_ZH.get(queue_id) or (
        {"CLASSIC": "召唤师峡谷", "ARAM": "极地大乱斗", "CHERRY": "斗魂竞技场", "URF": "无限火力"}.get(raw_mode.upper(), raw_mode or "经典模式")
    )

    # Map participantId -> identity info
    id_map: dict[int, dict[str, Any]] = {}
    for pi in (game_obj.get("participantIdentities") or []):
        pid = int(pi.get("participantId") or 0)
        pl = pi.get("player") or {}
        if pid:
            id_map[pid] = pl

    my_puuid = str(summoner.get("puuid") or "").strip().lower()
    my_sid = str(summoner.get("summonerId") or "").strip()
    my_aid = str(summoner.get("accountId") or "").strip()
    my_name_low = str(summoner.get("gameName") or summoner.get("displayName") or "").strip().lower()

    ch_map = dd.get("champions") or {}
    it_map = dd.get("items") or {}
    sp_map = dd.get("spells") or {}

    participants = game_obj.get("participants") or []
    if not participants:
        return None

    # Compute per-team totals first for Kill Participation & Damage Share
    team_kills: dict[int, int] = {}
    team_dmg: dict[int, int] = {}
    for p in participants:
        tid = int(p.get("teamId") or 0)
        st = p.get("stats") or {}
        team_kills[tid] = team_kills.get(tid, 0) + int(st.get("kills") or 0)
        team_dmg[tid] = team_dmg.get(tid, 0) + int(st.get("totalDamageDealtToChampions") or 0)

    me_pid = 0
    me_team_id = 0
    parsed_players: list[tuple[int, int, dict[str, Any]]] = []  # (pid, teamId, player_dict)
    pid_to_label: dict[int, str] = {}

    for p in participants:
        pid = int(p.get("participantId") or 0)
        tid = int(p.get("teamId") or 0)
        st = p.get("stats") or {}
        tl = p.get("timeline") or {}
        ident = id_map.get(pid) or {}

        p_name = str(
            ident.get("gameName")
            or ident.get("summonerName")
            or p.get("riotIdGameName")
            or p.get("summonerName")
            or f"玩家{pid}"
        ).strip()

        cid = str(p.get("championId") or "")
        champ_full = ch_map.get(cid) or f"英雄#{cid}"
        champ_short = champ_full

        kills = int(st.get("kills") or 0)
        deaths = int(st.get("deaths") or 0)
        assists = int(st.get("assists") or 0)
        cs = int(st.get("totalMinionsKilled") or 0) + int(st.get("neutralMinionsKilled") or 0)
        gold = int(st.get("goldEarned") or 0)
        dmg = int(st.get("totalDamageDealtToChampions") or 0)
        taken = int(st.get("totalDamageTaken") or 0)
        v_score = round(float(st.get("visionScore") or 0), 1)
        w_placed = int(st.get("wardsPlaced") or 0)
        w_killed = int(st.get("wardsKilled") or 0)
        tk = max(1, team_kills.get(tid, 1))
        td = max(1, team_dmg.get(tid, 1))
        kp = min(100, round((kills + assists) * 100.0 / tk))
        dmg_share = min(100, round(dmg * 100.0 / td))

        items: list[str] = []
        for idx in range(7):
            iid = int(st.get(f"item{idx}") or 0)
            if iid > 0:
                items.append(it_map.get(str(iid)) or f"装备#{iid}")

        spells: list[str] = []
        for sk in ("spell1Id", "spell2Id"):
            sid = int(p.get(sk) or 0)
            if sid > 0:
                spells.append(sp_map.get(str(sid)) or str(sid))

        multi = ""
        if int(st.get("pentaKills") or 0) > 0:
            multi = "五杀"
        elif int(st.get("quadraKills") or 0) > 0:
            multi = "四杀"
        elif int(st.get("tripleKills") or 0) > 0:
            multi = "三杀"
        elif int(st.get("doubleKills") or 0) > 0:
            multi = "双杀"

        pos = _norm_pos(tl.get("lane") or p.get("teamPosition") or "", tl.get("role") or "")
        pdata = {
            "name": p_name,
            "champion": champ_short,
            "champion_full": champ_full,
            "champion_id": int(p.get("championId") or 0),
            "team": "ORDER" if tid == 100 else "CHAOS",
            "position": pos,
            "level": int(st.get("champLevel") or 0),
            "kills": kills,
            "deaths": deaths,
            "assists": assists,
            "cs": cs,
            "gold": gold,
            "damage_to_champions": dmg,
            "damage_taken": taken,
            "ward_score": v_score,
            "wards_placed": w_placed,
            "wards_killed": w_killed,
            "kill_participation": kp,
            "damage_share": dmg_share,
            "items": items[:7],
            "spells": spells[:2],
            "multi_kill": multi,
            "win": bool(st.get("win")),
        }
        parsed_players.append((pid, tid, pdata))
        pid_to_label[pid] = f"{champ_short}({p_name})" if p_name else champ_short

        # Match current summoner by puuid / summonerId / accountId / name
        p_puuid = str(ident.get("puuid") or "").strip().lower()
        p_sid = str(ident.get("summonerId") or "").strip()
        p_aid = str(ident.get("accountId") or "").strip()
        if (
            (my_puuid and p_puuid == my_puuid)
            or (my_sid and p_sid == my_sid)
            or (my_aid and p_aid == my_aid)
            or (my_name_low and p_name.lower() == my_name_low)
        ):
            me_pid = pid
            me_team_id = tid

    if not me_pid:
        # In single-player summary payload from LCU, participants has only 1 entry (me)
        me_pid, me_team_id, _ = parsed_players[0]

    me_dict = next((pd for pid, _, pd in parsed_players if pid == me_pid), parsed_players[0][2])
    my_team = [pd for _, tid, pd in parsed_players if tid == me_team_id]
    enemy_team = [pd for _, tid, pd in parsed_players if tid != me_team_id]

    if dur_sec < 240:
        result = "Remake"
    else:
        result = "Win" if me_dict.get("win") else "Lose"

    # Team objectives from teams[]
    team_objectives: dict[str, int] = {}
    for tm in (game_obj.get("teams") or []):
        tid = int(tm.get("teamId") or 0)
        prefix = "my" if tid == me_team_id else "enemy"
        team_objectives[f"{prefix}_kills"] = team_kills.get(tid, 0)
        team_objectives[f"{prefix}_towers"] = int(tm.get("towerKills") or 0)
        team_objectives[f"{prefix}_inhibs"] = int(tm.get("inhibitorKills") or 0)
        team_objectives[f"{prefix}_dragons"] = int(tm.get("dragonKills") or 0)
        team_objectives[f"{prefix}_barons"] = int(tm.get("baronKills") or 0)
        team_objectives[f"{prefix}_heralds"] = int(tm.get("riftHeraldKills") or 0)

    # Extract concise key timeline events if timeline_obj provided
    events: list[dict[str, Any]] = []
    if isinstance(timeline_obj, dict):
        my_pids = {pid for pid, tid, _ in parsed_players if tid == me_team_id}
        me_name = me_dict["name"]
        for fr in (timeline_obj.get("frames") or []):
            for ev in (fr.get("events") or []):
                etype = str(ev.get("type") or "")
                ts_sec = int(int(ev.get("timestamp") or 0) / 1000)
                if etype == "CHAMPION_KILL":
                    kpid = int(ev.get("killerId") or 0)
                    vpid = int(ev.get("victimId") or 0)
                    apids = [int(x) for x in (ev.get("assistingParticipantIds") or [])]
                    if me_pid in (kpid, vpid) or me_pid in apids:
                        events.append({
                            "name": "ChampionKill",
                            "t": ts_sec,
                            "KillerName": me_name if kpid == me_pid else pid_to_label.get(kpid, "防御塔/野怪"),
                            "VictimName": me_name if vpid == me_pid else pid_to_label.get(vpid, "未知"),
                            "Assisters": [me_name if a == me_pid else pid_to_label.get(a, "") for a in apids if a],
                        })
                elif etype == "ELITE_MONSTER_KILL":
                    kpid = int(ev.get("killerId") or 0)
                    mtype = str(ev.get("monsterType") or "")
                    msub = str(ev.get("monsterSubType") or "")
                    nm_map = {
                        "DRAGON": "DragonKill",
                        "BARON_NASHOR": "BaronKill",
                        "RIFTHERALD": "HeraldKill",
                        "HORDE": "HordeKill",
                        "ATAKHAN": "AtakhanKill",
                    }
                    mapped = nm_map.get(mtype)
                    if mapped:
                        side_name = me_name if kpid in my_pids else "敌方"
                        item = {"name": mapped, "t": ts_sec, "KillerName": side_name}
                        if msub:
                            item["DragonType"] = msub.replace("_DRAGON", "")
                        events.append(item)
                elif etype == "BUILDING_KILL":
                    btype = str(ev.get("buildingType") or "")
                    kpid = int(ev.get("killerId") or 0)
                    btid = int(ev.get("teamId") or 0)  # team that LOST the building
                    killer_is_my = (btid != me_team_id) if btid else (kpid in my_pids)
                    events.append({
                        "name": "InhibKilled" if "INHIBITOR" in btype else "TurretKilled",
                        "t": ts_sec,
                        "KillerName": me_name if killer_is_my else "敌方",
                    })

    return {
        "match_id": f"lcu_{game_id}",
        "game_id": int(game_id),
        "source": "lcu",
        "started_at": dt_start.strftime("%Y-%m-%d %H:%M:%S"),
        "ended_at": dt_end.strftime("%Y-%m-%d %H:%M:%S"),
        "queue_id": queue_id,
        "game_mode": game_mode,
        "duration_sec": dur_sec,
        "result": result,
        "me": me_dict,
        "my_team": my_team,
        "enemy_team": enemy_team,
        "team_objectives": team_objectives,
        "events": events[:140],
    }


def fetch_lcu_recent_matches(limit: int = 15, install_dir: str = "") -> dict[str, Any]:
    """Fetch recent LoL matches safely from Riot's official local LCU REST API."""
    limit = max(1, min(20, int(limit or 15)))
    cred, summ = find_lcu_credentials(install_dir)
    if not cred or not summ:
        raise RuntimeError(
            "未检测到运行中的《英雄联盟》客户端大厅。请先打开英雄联盟客户端（支持国服 WeGame 与国际服 Riot 客户端），无需进对局，在客户端大厅即可安全拉取近期战绩。"
        )

    dd = _load_ddragon_zh_maps()
    base_url = f"https://127.0.0.1:{cred['port']}"
    puuid = str(summ.get("puuid") or "").strip()
    gname = str(summ.get("gameName") or summ.get("displayName") or "").strip()
    tag = str(summ.get("tagLine") or "").strip()
    summoner_label = f"{gname}#{tag}" if (gname and tag) else gname

    raw_games: list[dict[str, Any]] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with httpx.Client(
            base_url=base_url,
            auth=("riot", cred["token"]),
            verify=False,
            trust_env=False,
            timeout=6.0,
        ) as hc:
            endpoints = [
                f"/lol-match-history/v1/products/lol/current-summoner/matches?begIndex=0&endIndex={limit - 1}",
            ]
            if puuid:
                endpoints.append(f"/lol-match-history/v1/products/lol/{puuid}/matches?begIndex=0&endIndex={limit - 1}")
            for ep in endpoints:
                data = _lcu_get(hc, ep)
                if isinstance(data, dict):
                    glist = ((data.get("games") or {}).get("games")) or data.get("games") or []
                    if isinstance(glist, list) and glist:
                        raw_games = glist[:limit]
                        break

            parsed: list[dict[str, Any]] = []
            for g_summary in raw_games:
                gid = g_summary.get("gameId")
                full_obj = None
                tl_obj = None
                if gid:
                    full_obj = _lcu_get(hc, f"/lol-match-history/v1/games/{gid}")
                    # Timeline enriches AI death/dragon/baron review — fetch best-effort
                    tl_obj = _lcu_get(hc, f"/lol-match-history/v1/game-timelines/{gid}")
                m = _parse_lcu_match(full_obj if isinstance(full_obj, dict) else g_summary, summ, dd, tl_obj)
                if m:
                    parsed.append(m)

    return {
        "ok": True,
        "summoner_name": summoner_label,
        "summoner_level": int(summ.get("summonerLevel") or 0),
        "count": len(parsed),
        "matches": parsed,
    }


def _parse_ts(s: str) -> datetime | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:19], fmt)
        except Exception:
            pass
    return None


def sync_lcu_matches_to_game(game_id: int, limit: int = 15) -> dict[str, Any]:
    """Pull recent LCU matches and deduplicated-attach/import them into the LoL game's sessions."""
    from app import db

    game = db.get_game(game_id)
    if not game:
        raise ValueError("未找到该游戏档案")

    fetched = fetch_lcu_recent_matches(limit=limit, install_dir=str(game.get("install_dir") or ""))
    matches = fetched.get("matches") or []
    existing_sessions = db.list_sessions(game_id=game_id, limit=300)

    # Index already-imported match_ids to guarantee strict idempotency
    known_match_ids: set[str] = set()
    for s in existing_sessions:
        for m in (s.get("matches") or []):
            mid = str(m.get("match_id") or "")
            if mid:
                known_match_ids.add(mid)

    imported = 0
    updated = 0
    skipped = 0
    synced_rows: list[dict[str, Any]] = []

    for m in matches:
        mid = str(m.get("match_id") or "")
        if mid and mid in known_match_ids:
            skipped += 1
            continue

        m_start = _parse_ts(str(m.get("started_at") or ""))
        m_end = _parse_ts(str(m.get("ended_at") or ""))
        # Try attaching to an existing screenshot/auto session overlapping this match (±20 min)
        attached_sess = None
        if m_start:
            for s in existing_sessions:
                if s.get("source") == "lcu_match":
                    continue
                s_start = _parse_ts(str(s.get("started_at") or ""))
                s_end = _parse_ts(str(s.get("ended_at") or "")) or (
                    s_start + timedelta(seconds=int(s.get("duration_seconds") or 1800)) if s_start else None
                )
                if not s_start or not s_end:
                    continue
                if (m_start <= s_end + timedelta(minutes=20)) and ((m_end or m_start) >= s_start - timedelta(minutes=20)):
                    attached_sess = s
                    break

        if attached_sess:
            cur_list = list(attached_sess.get("matches") or [])
            # Replace lower-detail live snapshot of same timeframe if present, else append
            cur_list = [x for x in cur_list if str(x.get("match_id") or "") != mid]
            cur_list.append(m)
            db.update_session(attached_sess["id"], {"match_data": cur_list})
            attached_sess["matches"] = cur_list
            known_match_ids.add(mid)
            updated += 1
            synced_rows.append({"session_id": attached_sess["id"], "match": m, "action": "updated"})
        else:
            sess = db.create_session(
                game_id=game_id,
                started_at=str(m.get("started_at") or ""),
                ended_at=str(m.get("ended_at") or ""),
                duration_seconds=int(m.get("duration_sec") or 0),
                source="lcu_match",
                user_note="",
            )
            db.update_session(sess["id"], {"match_data": [m]})
            known_match_ids.add(mid)
            imported += 1
            synced_rows.append({"session_id": sess["id"], "match": m, "action": "imported"})

    return {
        "ok": True,
        "summoner_name": fetched.get("summoner_name") or "",
        "summoner_level": fetched.get("summoner_level") or 0,
        "fetched": len(matches),
        "imported": imported,
        "updated": updated,
        "skipped": skipped,
        "synced": synced_rows,
    }


def _mmss(sec: int) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def format_matches_for_prompt(matches: list[dict[str, Any]]) -> str:
    """Render captured matches (Live 2999 or LCU full history) into rich Chinese text for AI review."""
    if not matches:
        return ""
    lines: list[str] = []
    for idx, m in enumerate(matches, 1):
        me = m.get("me") or {}
        res_map = {"Win": "胜利", "Lose": "失败", "Remake": "重开"}
        lines.append(
            f"【第 {idx} 局】模式 {m.get('game_mode') or '?'} · 时长 {_mmss(m.get('duration_sec') or 0)} · 结果 {res_map.get(m.get('result') or '', '未知')}"
        )
        if me.get("champion"):
            mins = max(1.0, (m.get("duration_sec") or 60) / 60.0)
            extra_stats: list[str] = []
            if me.get("gold"):
                extra_stats.append(f"经济 {int(me['gold']):,}（{int(me['gold'] / mins)}/分）")
            if me.get("damage_to_champions"):
                ds = f"（占比{me['damage_share']}%）" if me.get("damage_share") else ""
                extra_stats.append(f"对英雄伤害 {int(me['damage_to_champions']):,}{ds}")
            if me.get("damage_taken"):
                extra_stats.append(f"承伤 {int(me['damage_taken']):,}")
            if me.get("kill_participation"):
                extra_stats.append(f"参团率 {me['kill_participation']}%")
            if me.get("wards_placed") or me.get("wards_killed"):
                extra_stats.append(f"插眼 {me.get('wards_placed', 0)} / 排眼 {me.get('wards_killed', 0)}")
            if me.get("multi_kill"):
                extra_stats.append(f"高光 {me['multi_kill']}")
            extra_txt = (" · " + " · ".join(extra_stats)) if extra_stats else ""
            lines.append(
                f"- 我：{me['champion']}（{me.get('position') or '位置未知'}）Lv{me.get('level')} · KDA {me.get('kills')}/{me.get('deaths')}/{me.get('assists')}"
                f" · 补刀 {me.get('cs')}（{me.get('cs', 0) / mins:.1f}/分）· 视野分 {me.get('ward_score')}{extra_txt}"
                f" · 出装 {', '.join(me.get('items') or []) or '无'}"
            )
        objs = m.get("team_objectives") or {}
        if objs:
            lines.append(
                f"- 团队资源：我方 击杀{objs.get('my_kills', 0)}/推塔{objs.get('my_towers', 0)}/小龙{objs.get('my_dragons', 0)}/大龙{objs.get('my_barons', 0)}/先锋{objs.get('my_heralds', 0)}"
                f" vs 敌方 击杀{objs.get('enemy_kills', 0)}/推塔{objs.get('enemy_towers', 0)}/小龙{objs.get('enemy_dragons', 0)}/大龙{objs.get('enemy_barons', 0)}/先锋{objs.get('enemy_heralds', 0)}"
            )

        def _fmt_p(p: dict[str, Any]) -> str:
            dmg_s = f" 伤{int(p['damage_to_champions'] / 1000)}k" if p.get("damage_to_champions") else ""
            return f"{p['champion']}({p.get('position') or '-'}) {p['kills']}/{p['deaths']}/{p['assists']} 刀{p['cs']}{dmg_s}"

        mates = [p for p in (m.get("my_team") or []) if p.get("name") != me.get("name")]
        if mates:
            lines.append("- 我方：" + "；".join(_fmt_p(p) for p in mates))
        if m.get("enemy_team"):
            lines.append("- 敌方：" + "；".join(_fmt_p(p) for p in m["enemy_team"]))

        my_names = {p["name"] for p in (m.get("my_team") or [])}
        me_name = me.get("name") or ""
        timeline: list[str] = []
        for e in m.get("events") or []:
            nm, t = e.get("name"), _mmss(e.get("t") or 0)
            killer, victim = str(e.get("KillerName") or ""), str(e.get("VictimName") or "")
            if nm == "ChampionKill":
                if killer == me_name:
                    timeline.append(f"{t} 我击杀了 {victim}")
                elif victim == me_name:
                    timeline.append(f"{t} 我被 {killer} 击杀" + (f"（助攻：{', '.join(e.get('Assisters') or [])}）" if e.get("Assisters") else ""))
                elif me_name in (e.get("Assisters") or []):
                    timeline.append(f"{t} 我助攻击杀 {victim}")
            elif nm in ("DragonKill", "BaronKill", "HeraldKill", "HordeKill", "AtakhanKill"):
                side = "我方" if (killer == me_name or killer in my_names) else "敌方"
                label = {"DragonKill": f"{e.get('DragonType') or ''}小龙", "BaronKill": "大龙", "HeraldKill": "峡谷先锋", "HordeKill": "虚空巢虫", "AtakhanKill": "阿塔坎"}[nm]
                timeline.append(f"{t} {side}拿下{label}" + ("（抢龙）" if str(e.get("Stolen")).lower() == "true" else ""))
            elif nm in ("TurretKilled", "InhibKilled"):
                side = "我方" if (killer == me_name or killer in my_names) else "敌方"
                timeline.append(f"{t} {side}推掉{'防御塔' if nm == 'TurretKilled' else '水晶'}")
            elif nm == "Multikill" and killer == me_name:
                timeline.append(f"{t} 我完成 {e.get('KillStreak')} 连杀")
        if timeline:
            lines.append("- 关键时间线：" + "；".join(timeline[:60]))
        lines.append("")
    return "\n".join(lines).strip()
