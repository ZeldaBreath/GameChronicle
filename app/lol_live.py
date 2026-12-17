"""League of Legends match data collector via Riot's official Live Client Data API.

Riot exposes a read-only HTTPS endpoint on 127.0.0.1:2999 while a match is running
(https://developer.riotgames.com/docs/lol#game-client-api). It is designed for
third-party tools: no injection, no memory reading, no client modification.

We poll it every ~15s during a tracked LoL session and keep the latest snapshot
per match (scoreboard, items, KDA, CS, ward score, events, win/lose result),
which then feeds the AI post-game review.
"""
from __future__ import annotations

import threading
import time
import warnings
from datetime import datetime
from typing import Any

import httpx

LIVE_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"

_KEEP_EVENTS = {
    "FirstBlood", "ChampionKill", "Multikill", "Ace", "DragonKill", "HeraldKill",
    "BaronKill", "HordeKill", "AtakhanKill", "TurretKilled", "InhibKilled", "FirstBrick", "GameEnd",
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
        # One last attempt to capture the final scoreboard right as the game ends
        self._poll_once()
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

    def _poll_once(self) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                # trust_env=False: never route localhost through a system proxy; verify=False: Riot uses a self-signed cert
                with httpx.Client(verify=False, trust_env=False, timeout=2.5) as c:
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
            # A drop in game time means a new match started within the same tracked session
            if self._cur and game_time + 30 < self._last_game_time:
                self._matches.append(self._cur)
                self._cur = None
            self._last_game_time = game_time
            prev_started = (self._cur or {}).get("started_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._cur = {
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


def _mmss(sec: int) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def format_matches_for_prompt(matches: list[dict[str, Any]]) -> str:
    """Render captured matches into compact Chinese text for the AI review prompt."""
    if not matches:
        return ""
    lines: list[str] = []
    for idx, m in enumerate(matches, 1):
        me = m.get("me") or {}
        res_map = {"Win": "胜利", "Lose": "失败"}
        lines.append(
            f"【第 {idx} 局】模式 {m.get('game_mode') or '?'} · 时长 {_mmss(m.get('duration_sec') or 0)} · 结果 {res_map.get(m.get('result') or '', '未知')}"
        )
        if me.get("champion"):
            mins = max(1.0, (m.get("duration_sec") or 60) / 60.0)
            lines.append(
                f"- 我：{me['champion']}（{me.get('position') or '位置未知'}）Lv{me.get('level')} · KDA {me.get('kills')}/{me.get('deaths')}/{me.get('assists')}"
                f" · 补刀 {me.get('cs')}（{me.get('cs', 0) / mins:.1f}/分）· 视野分 {me.get('ward_score')} · 出装 {', '.join(me.get('items') or []) or '无'}"
            )
        fmt_p = lambda p: f"{p['champion']}({p.get('position') or '-'}) {p['kills']}/{p['deaths']}/{p['assists']} 刀{p['cs']}"
        mates = [p for p in (m.get("my_team") or []) if p.get("name") != me.get("name")]
        if mates:
            lines.append("- 我方：" + "；".join(fmt_p(p) for p in mates))
        if m.get("enemy_team"):
            lines.append("- 敌方：" + "；".join(fmt_p(p) for p in m["enemy_team"]))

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
                side = "我方" if killer in my_names else "敌方"
                label = {"DragonKill": f"{e.get('DragonType') or ''}小龙", "BaronKill": "大龙", "HeraldKill": "峡谷先锋", "HordeKill": "虚空巢虫", "AtakhanKill": "阿塔坎"}[nm]
                timeline.append(f"{t} {side}拿下{label}" + ("（抢龙）" if str(e.get("Stolen")).lower() == "true" else ""))
            elif nm in ("TurretKilled", "InhibKilled"):
                side = "我方" if killer in my_names else "敌方"
                timeline.append(f"{t} {side}推掉{'防御塔' if nm == 'TurretKilled' else '水晶'}")
            elif nm == "Multikill" and killer == me_name:
                timeline.append(f"{t} 我完成 {e.get('KillStreak')} 连杀")
        if timeline:
            lines.append("- 关键时间线：" + "；".join(timeline[:60]))
        lines.append("")
    return "\n".join(lines).strip()
