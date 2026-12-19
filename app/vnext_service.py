"""vNext feature services:
1. Spoiler-Free Commemorative Ticket / 35mm Film Postcard payload builder.
2. Backlog Rescue (反电子阳痿 · 周末轻通关计划) recommender & Weekly Flag progress/stamp tracker.
3. Cross-Decades Game Galaxy (跨年代游戏人生星河) analytics, Time-Travel Catchups & Taste Evolution.
4. Rinne Passive Companion context helpers (100% read-only, zero memory access).
"""
from __future__ import annotations

import datetime as _dt
import random
import re
import threading
import urllib.parse
from collections import Counter, defaultdict
from typing import Any

from app import config, db, guild_system

_FLAG_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# 1. Commemorative Ticket / 35mm Film Postcard payload
# ---------------------------------------------------------------------------

def _encode_cover_path(raw: str) -> str:
    chosen = str(raw or "").strip()
    if not chosen:
        return ""
    if chosen.startswith(("http://", "https://", "/media/", "/static/", "/api/")):
        return chosen
    # Reject raw Windows drive paths (not web-servable)
    if re.match(r"^[A-Za-z]:[\\/]", chosen):
        return ""
    norm = chosen.replace("\\", "/")
    if "/covers/" in norm:
        fname = norm.split("/covers/", 1)[1].lstrip("/")
    else:
        fname = norm.rsplit("/", 1)[-1]
    return "/media/covers/" + urllib.parse.quote(fname, safe="/")


def _cover_url_for_game(g: dict[str, Any], cover_priority: list[str] | None = None) -> str:
    """Resolve game cover URL matching frontend `resolveGameCoverUrl` priority + screenshot fallback."""
    cov = str(g.get("cover_path") or "").strip()
    ocov = str(g.get("online_cover_path") or "").strip()
    cov_src = str(g.get("cover_source") or "").strip()

    if cov_src == "manual" and cov:
        u = _encode_cover_path(cov)
        if u:
            return u

    prio = cover_priority if (isinstance(cover_priority, list) and cover_priority) else ["local", "online", "screenshot"]
    for slot in prio:
        if slot == "local" and cov and cov_src != "online":
            u = _encode_cover_path(cov)
            if u:
                return u
        elif slot == "online" and ocov:
            u = _encode_cover_path(ocov)
            if u:
                return u
        elif slot == "screenshot":
            fb_id = g.get("fallback_shot_id")
            if fb_id:
                return f"/api/media/shot/{int(fb_id)}?w=480"

    # Last-resort fallback if cover_source was "online" or priority omitted an available slot
    for cand in (cov, ocov):
        u = _encode_cover_path(cand)
        if u:
            return u
    return ""


def _shot_url_for_row(sh: dict[str, Any]) -> str:
    sid = sh.get("id")
    if sid:
        return f"/api/media/shot/{int(sid)}"
    fp = str(sh.get("file_path") or "").replace("\\", "/")
    if "/screenshots/" in fp:
        rel = fp.split("/screenshots/", 1)[1].lstrip("/")
        return "/media/screenshots/" + "/".join(urllib.parse.quote(p, safe="") for p in rel.split("/"))
    return ""


def get_ticket_card_payload(game_id: int) -> dict[str, Any]:
    """Assemble all metadata, play date span, suggested reflection & curated screenshots for Ticket Studio."""
    g = db.get_game(int(game_id))
    if not g:
        raise ValueError("游戏不存在")

    with db.get_db() as conn:
        sess_rows = conn.execute(
            "SELECT id, started_at, ended_at, duration_seconds FROM sessions WHERE game_id = ? ORDER BY started_at ASC",
            (int(game_id),),
        ).fetchall()
        shot_rows = conn.execute(
            """
            SELECT id, file_path, is_highlight, captured_at, width, height
            FROM screenshots
            WHERE game_id = ?
            ORDER BY is_highlight DESC, captured_at DESC
            LIMIT 48
            """,
            (int(game_id),),
        ).fetchall()
        rev_rows = conn.execute(
            "SELECT id, title, content, created_at FROM reviews WHERE game_id = ? ORDER BY created_at DESC LIMIT 3",
            (int(game_id),),
        ).fetchall()

    # Date span across sessions + platform timestamps + editions
    date_candidates: list[str] = []
    def _push_date(v: Any) -> None:
        s = str(v or "").strip()
        if len(s) >= 10 and s[:4].isdigit() and 1990 <= int(s[:4]) <= 2035:
            date_candidates.append(s[:10])
    for k in ("platform_first_played", "platform_last_played", "first_played_at", "last_played_at"):
        _push_date(g.get(k))
    for sr in sess_rows:
        _push_date(sr["started_at"])
        _push_date(sr["ended_at"])
    for ed in (g.get("editions") or []):
        _push_date(ed.get("first_played"))
        _push_date(ed.get("last_played"))
    first_date = min(date_candidates) if date_candidates else ""
    last_date = max(date_candidates) if date_candidates else ""

    # Pick up to 12 diverse screenshots (highlights first, then evenly spaced)
    shots_all = [dict(r) for r in shot_rows]
    highlights = [s for s in shots_all if s.get("is_highlight")]
    normals = [s for s in shots_all if not s.get("is_highlight")]
    picked_shots: list[dict[str, Any]] = []
    for s in highlights[:8]:
        picked_shots.append(s)
    rem = 12 - len(picked_shots)
    if rem > 0 and normals:
        step = max(1, len(normals) // rem)
        for s in normals[::step][:rem]:
            picked_shots.append(s)

    screenshots_out = [
        {
            "id": int(s["id"]),
            "url": _shot_url_for_row(s),
            "thumb_url": f"/api/media/shot/{int(s['id'])}?w=480",
            "is_highlight": bool(s.get("is_highlight")),
            "captured_at": str(s.get("captured_at") or "")[:16],
        }
        for s in picked_shots
    ]

    # Suggested spoiler-free reflection quote
    suggested_quote = ""
    if rev_rows:
        rv = dict(rev_rows[0])
        title = str(rv.get("title") or "").strip()
        body = re.sub(r"[#*`>\[\]]+", "", str(rv.get("content") or "")).strip()
        first_sent = re.split(r"[。！？\n]", body)[0].strip() if body else ""
        if first_sent and 8 <= len(first_sent) <= 68:
            suggested_quote = first_sent + ("。" if not first_sent.endswith(("。", "!", "！", "?", "？")) else "")
        elif title and len(title) <= 50:
            suggested_quote = title
    if not suggested_quote:
        notes_s = str(g.get("notes") or "").strip().splitlines()[0].strip() if str(g.get("notes") or "").strip() else ""
        if notes_s and not notes_s.startswith(("由", "自动", "云端", "同步")) and len(notes_s) <= 68:
            suggested_quote = notes_s
    if not suggested_quote:
        suggested_quote = str(g.get("gc_score_note") or "").strip()
    if not suggested_quote:
        st = str(g.get("status") or "")
        if st == "perfect":
            suggested_quote = "所有奖杯与回忆都已封存，这场旅途圆满无憾。"
        elif st == "completed":
            suggested_quote = "终点之后仍有余温，把这一程光影收进编年史。"
        else:
            suggested_quote = "在光影交错的世界里，又添一页值得珍藏的记录。"

    ach_u = int(g.get("achievements_unlocked") or 0)
    ach_t = int(g.get("achievements_total") or 0)
    is_platinum = (str(g.get("status") or "") == "perfect") or (ach_t >= 5 and ach_u >= ach_t)
    is_cleared = is_platinum or (str(g.get("status") or "") == "completed")

    settings = db.get_all_settings()
    cov_prio = settings.get("cover_priority")
    cov_url = _cover_url_for_game(g, cov_prio) or (screenshots_out[0]["thumb_url"] if screenshots_out else "")

    return {
        "ok": True,
        "game": {
            "id": int(g["id"]),
            "name": str(g.get("name") or ""),
            "en_name": str(g.get("en_name") or ""),
            "platform": str(g.get("platform") or ""),
            "sub_platform": str(g.get("sub_platform") or ""),
            "status": str(g.get("status") or "playing"),
            "release_year": g.get("release_year"),
            "rating": g.get("rating"),
            "gc_score": g.get("gc_score"),
            "gc_rarity": str(g.get("gc_rarity") or ""),
            "gc_score_note": str(g.get("gc_score_note") or ""),
            "total_seconds": int(g.get("total_seconds") or 0),
            "session_count": int(g.get("session_count") or 0),
            "achievements_unlocked": ach_u,
            "achievements_total": ach_t,
            "genres": list(g.get("genres") or [])[:4],
            "cover_url": cov_url,
            "first_date": first_date,
            "last_date": last_date,
            "is_platinum": is_platinum,
            "is_cleared": is_cleared,
        },
        "suggested_quote": suggested_quote[:80],
        "screenshots": screenshots_out,
    }


# ---------------------------------------------------------------------------
# 2. Backlog Rescue (反电子阳痿 · 周末轻通关计划) & Weekly Flag
# ---------------------------------------------------------------------------

_SHORT_FRIENDLY_TAGS = {
    "独立", "平台跳跃", "银河恶魔城", "银河城", "解谜", "叙事", "视觉小说", "文字冒险",
    "动作冒险", "清版动作", "横版", "像素", "射击", "弹幕", "肉鸽", "roguelike", "roguelite",
    "恐怖", "悬疑", "节奏", "音游", "休闲", "治愈", "益智", "复古", "街机", "格斗",
    "indie", "platformer", "metroidvania", "puzzle", "adventure", "visual novel",
    "shoot 'em up", "beat 'em up", "arcade", "action", "short", "story rich", "narrative",
}

_LONG_HEAVY_TAGS = {
    "mmo", "mmorpg", "大型多人在线", "大战略", "策略模拟", "沙盒建造", "竞技网游",
    "moba", "大逃杀", "实时服务", "服务型", "grand strategy", "4x", "simulation",
    "survival", "open world rpg", "gacha", "抽卡", "赛季制",
}

_RETRO_SUBS = {
    "FC", "SFC", "MD", "PCE", "GB / GBC", "GBA", "NDS", "3DS", "N64", "NGC",
    "PS1", "PS2", "PSP", "PSV", "SS", "DC", "街机 Arcade", "NEOGEO", "Wii", "Wii U",
}


def _current_iso_week_label() -> str:
    today = _dt.date.today()
    iso_y, iso_w, _ = today.isocalendar()
    return f"{iso_y}-W{iso_w:02d}"


def _estimate_run_bucket(g: dict[str, Any]) -> tuple[str, int]:
    """Return `(est_hours_label, lightness_bonus)` based on platform, genres, tags, and era."""
    plat = str(g.get("platform") or "")
    sub = str(g.get("sub_platform") or "")
    yr = int(g.get("release_year") or 0)
    tokens = {
        str(t).strip().lower()
        for t in [*(g.get("genres") or []), *(g.get("auto_tags") or []), *(g.get("custom_tags") or [])]
        if str(t).strip()
    }
    if plat == "模拟器" or sub in _RETRO_SUBS or (0 < yr <= 2002):
        if sub in ("街机 Arcade", "FC", "MD", "NEOGEO", "GB / GBC"):
            return "约 1–3 小时（一口气爽玩）", 26
        return "约 4–10 小时（经典节奏）", 18
    heavy_hits = sum(1 for k in _LONG_HEAVY_TAGS if any(k in t for t in tokens))
    short_hits = sum(1 for k in _SHORT_FRIENDLY_TAGS if any(k in t for t in tokens))
    if heavy_hits >= 1 and short_hits == 0:
        return "约 30–60+ 小时（长线大作）", -28
    if short_hits >= 2:
        return "约 4–8 小时（周末正好通关）", 24
    if short_hits >= 1:
        return "约 6–12 小时（轻快主线）", 14
    if any("rpg" in t or "角色扮演" in t or "开放世界" in t for t in tokens):
        return "约 20–40 小时（沉浸主线）", -10
    return "约 8–15 小时（中等体量）", 4


def _build_rinne_pitch(g: dict[str, Any], est_label: str, mood: str) -> str:
    """Compose a concise, warm Rinne recommendation line anchored on real library facts."""
    sc = g.get("gc_score")
    rar = str(g.get("gc_rarity") or "")
    note = str(g.get("gc_score_note") or "").strip()
    yr = g.get("release_year")
    plat = str(g.get("sub_platform") or g.get("platform") or "")
    hrs = round(int(g.get("total_seconds") or 0) / 3600.0, 1)

    parts: list[str] = []
    if mood == "finish_soon" and hrs > 0:
        parts.append(f"你已经推进了 {hrs} 小时，趁手感还在，这周末正好收个尾。")
    elif mood == "retro_night":
        parts.append(f"{yr or '经典年代'} 的 {plat or '复古'} 佳作，{est_label.split('（')[0]}就能畅快打通一轮。")
    else:
        if sc is not None and float(sc) >= 85:
            parts.append(f"综合口碑高达 {round(float(sc))} 分（{rar or '高分'}），却还在库里静静等你翻牌。")
        elif sc is not None:
            parts.append(f"{round(float(sc))} 分口碑良作，体量{est_label.split('（')[0]}，打开完全没心理负担。")
        else:
            parts.append(f"体量轻巧（{est_label.split('（')[0]}），很适合用来打破选游焦虑。")

    if note:
        clean_note = note.rstrip("。！？")
        parts.append(f"「{clean_note}」——要不这周末就和它定个雪窗之约？")
    else:
        parts.append("先玩半小时试试手感，不合适随时换，毫无压力哦。")
    return "".join(parts)


_NON_GAME_RESCUE_RE = re.compile(
    r"(?:\btmodloader\b|\bsoundtrack\b|\bost\b|\bdedicated\s+server\b|\bsdk\b|\bbenchmark\b|"
    r"\bartbook\b|\bdigital\s+artworks?\b|\bdigital\s+secret\s+file\b|\btest\s+branch\b|"
    r"\bexperimental\s+server\b|\bunstable\b|\bpublic\s+test\b|\bserver\s+tool\b|"
    r"\bnintendo\s+classics\b|^ニコニコ$|^niconico$|^其他$|^definitive\s+edition$|"
    r"原声带|原声集|数字设定集|设定集|测试服|编辑器|工具包|已删除的游戏|已删除的应用)",
    re.I,
)


def suggest_backlog_rescue(
    mood: str = "weekend",
    platform: str = "",
    exclude_ids: list[int] | None = None,
    count: int = 3,
) -> dict[str, Any]:
    """Curate 3 high-confidence, low-friction games to cure choice paralysis (反电子阳痿)."""
    excl = {int(x) for x in (exclude_ids or []) if str(x).isdigit()}
    settings = db.get_all_settings()
    cov_prio = settings.get("cover_priority")
    hide_demo = bool(settings.get("hide_demo_games", True))
    active_flag = settings.get("gc_weekly_flag") or {}
    if isinstance(active_flag, dict) and active_flag.get("game_id"):
        excl.add(int(active_flag["game_id"]))

    all_games = db.list_games(slim=True)
    scored: list[tuple[float, dict[str, Any], str]] = []

    for g in all_games:
        gid = int(g["id"])
        if gid in excl:
            continue
        nm = str(g.get("name") or "")
        if hide_demo and config.is_demo_or_trial_game(nm):
            continue
        if _NON_GAME_RESCUE_RE.search(nm):
            continue
        st = str(g.get("status") or "")
        if st in ("completed", "perfect", "dropped"):
            continue
        if platform and platform not in (g.get("all_platforms") or [str(g.get("platform") or "")]):
            continue

        secs = int(g.get("total_seconds") or 0)
        sc = float(g["gc_score"]) if g.get("gc_score") is not None else None
        est_label, light_bonus = _estimate_run_bucket(g)
        plat = str(g.get("platform") or "")
        sub = str(g.get("sub_platform") or "")
        yr = int(g.get("release_year") or 0)

        if mood == "retro_night":
            is_retro = (plat == "模拟器") or (sub in _RETRO_SUBS) or (0 < yr <= 2006)
            if not is_retro or secs >= 5400:
                continue
            auto_toks = [
                (t.get("tag") if isinstance(t, dict) else t)
                for t in (g.get("auto_tags") or [])
            ]
            tokens_low = {
                str(t).lower()
                for t in [*(g.get("genres") or []), *(g.get("custom_tags") or []), *auto_toks]
                if t
            }
            long_retro_pen = -24.0 if any(k in t for t in tokens_low for k in ("开放世界", "open world", "jrpg", "角色扮演", "rpg", "沙盒")) else 0.0
            short_sys_bonus = 12.0 if sub in ("街机 Arcade", "FC", "SFC", "MD", "GB / GBC", "GBA", "NEOGEO", "SS", "DC") else 0.0
            base = (sc if sc is not None else 75.0) + light_bonus + short_sys_bonus + long_retro_pen
        elif mood == "hidden_gems":
            if secs >= 5400 or sc is None or sc < 81.0:
                continue
            base = sc + (light_bonus * 0.4) + (6.0 if secs == 0 else 0.0)
        elif mood == "finish_soon":
            if secs < 1800 or secs > 45000:
                continue
            base = (sc if sc is not None else 76.0) + 12.0 - abs((secs / 3600.0) - 6.0) * 1.2
        else:  # "weekend" default
            if secs >= 5400:
                continue
            if sc is not None and sc < 74.0:
                continue
            base = (sc if sc is not None else 76.0) + light_bonus + (8.0 if st == "wishlist" else 0.0)
            if sc is not None and sc >= 84.0:
                base += 10.0

        # Prefer games with covers so cards look inviting
        if g.get("cover_path") or g.get("online_cover_path"):
            base += 6.0
        # Slight jitter for fresh "换一批" variety while keeping top tier on top
        jitter = random.uniform(-7.5, 7.5)
        scored.append((base + jitter, g, est_label))

    scored.sort(key=lambda x: x[0], reverse=True)
    # Pick diverse platforms/genres among top candidates
    picks: list[dict[str, Any]] = []
    used_plats: Counter[str] = Counter()
    for _score, g, est_label in scored:
        p_key = str(g.get("sub_platform") or g.get("platform") or "")
        if len(scored) > count * 3 and used_plats[p_key] >= 2:
            continue
        used_plats[p_key] += 1
        picks.append({
            "id": int(g["id"]),
            "name": str(g.get("name") or ""),
            "en_name": str(g.get("en_name") or ""),
            "platform": str(g.get("platform") or ""),
            "sub_platform": str(g.get("sub_platform") or ""),
            "release_year": g.get("release_year"),
            "status": str(g.get("status") or ""),
            "total_seconds": int(g.get("total_seconds") or 0),
            "gc_score": g.get("gc_score"),
            "gc_rarity": str(g.get("gc_rarity") or ""),
            "gc_score_note": str(g.get("gc_score_note") or ""),
            "genres": list(g.get("genres") or [])[:3],
            "cover_url": _cover_url_for_game(g, cov_prio),
            "est_hours_label": est_label,
            "rinne_pitch": _build_rinne_pitch(g, est_label, mood),
        })
        if len(picks) >= max(1, min(6, int(count or 3))):
            break

    return {
        "ok": True,
        "mood": mood,
        "pool_total": len(scored),
        "week_label": _current_iso_week_label(),
        "picks": picks,
    }


def _enrich_weekly_flag(flag: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(flag, dict) or not flag.get("game_id"):
        return None
    gid = int(flag["game_id"])
    g = db.get_game(gid)
    if not g:
        return None

    goal_type = str(flag.get("goal_type") or "play_2h")
    start_sec = int(flag.get("start_seconds") or 0)
    cur_sec = int(g.get("total_seconds") or 0)
    delta_sec = max(0, cur_sec - start_sec)

    start_ach = int(flag.get("start_ach_unlocked") or 0)
    cur_ach = int(g.get("achievements_unlocked") or 0)
    delta_ach = max(0, cur_ach - start_ach)

    target_sec = int(flag.get("target_seconds") or 7200)
    target_ach = int(flag.get("target_ach") or 3)
    status = str(g.get("status") or "")

    if goal_type == "complete":
        goal_met = status in ("completed", "perfect")
        progress_pct = 100 if goal_met else min(90, int(round((delta_sec / max(1, 10800)) * 90)))
        progress_text = "已达成通关！" if goal_met else f"已推进 {delta_sec / 3600:.1f}h · 距通关一步之遥"
        goal_label = "本周通关"
    elif goal_type == "ach_3":
        goal_met = delta_ach >= target_ach or status == "perfect"
        progress_pct = 100 if goal_met else min(99, int(round((delta_ach / max(1, target_ach)) * 100)))
        progress_text = f"已新解锁 {delta_ach} / {target_ach} 个成就"
        goal_label = f"解锁 {target_ach} 个成就"
    else:
        goal_met = delta_sec >= target_sec or status in ("completed", "perfect")
        progress_pct = 100 if goal_met else min(99, int(round((delta_sec / max(1, target_sec)) * 100)))
        hrs_target = round(target_sec / 3600.0, 1)
        progress_text = f"已推进 {delta_sec / 3600:.1f}h / {hrs_target:g}h"
        goal_label = f"推进 {hrs_target:g} 小时"

    cov_prio = db.get_all_settings().get("cover_priority")
    return {
        **flag,
        "game_id": gid,
        "game_name": str(g.get("name") or ""),
        "platform": str(g.get("platform") or ""),
        "sub_platform": str(g.get("sub_platform") or ""),
        "status": status,
        "cover_url": _cover_url_for_game(g, cov_prio),
        "gc_score": g.get("gc_score"),
        "gc_rarity": str(g.get("gc_rarity") or ""),
        "current_seconds": cur_sec,
        "delta_seconds": delta_sec,
        "delta_ach": delta_ach,
        "goal_label": goal_label,
        "progress_pct": progress_pct,
        "progress_text": progress_text,
        "goal_met": goal_met,
    }


def get_weekly_flag_state() -> dict[str, Any]:
    settings = db.get_all_settings()
    raw_flag = settings.get("gc_weekly_flag")
    history = settings.get("gc_weekly_flag_history") or []
    if not isinstance(history, list):
        history = []

    active = _enrich_weekly_flag(raw_flag if isinstance(raw_flag, dict) else None)
    # Count distinct ISO weeks completed for streak info
    weeks_done = sorted({str(h.get("week_label") or "") for h in history if h.get("week_label")}, reverse=True)
    return {
        "ok": True,
        "week_label": _current_iso_week_label(),
        "active": active,
        "history": history[:24],
        "completed_total": len(history),
        "completed_weeks": len(weeks_done),
    }


def claim_weekly_flag(
    game_id: int,
    goal_type: str = "play_2h",
    target_hours: float = 2.0,
    note: str = "",
) -> dict[str, Any]:
    with _FLAG_LOCK:
        g = db.get_game(int(game_id))
        if not g:
            raise ValueError("游戏不存在")
        gt = goal_type if goal_type in ("play_2h", "play_5h", "complete", "ach_3") else "play_2h"
        if gt == "play_5h":
            t_sec = 5 * 3600
        elif gt == "play_2h":
            t_sec = max(1800, int(round(float(target_hours or 2.0) * 3600)))
        else:
            t_sec = 2 * 3600

        flag = {
            "game_id": int(g["id"]),
            "game_name": str(g.get("name") or ""),
            "goal_type": gt,
            "target_seconds": t_sec,
            "target_ach": 3,
            "start_seconds": int(g.get("total_seconds") or 0),
            "start_ach_unlocked": int(g.get("achievements_unlocked") or 0),
            "week_label": _current_iso_week_label(),
            "claimed_at": db.now_iso(),
            "note": str(note or "").strip()[:100],
        }
        db.update_settings({"gc_weekly_flag": flag})
        return get_weekly_flag_state()


def complete_weekly_flag() -> dict[str, Any]:
    with _FLAG_LOCK:
        state = get_weekly_flag_state()
        active = state.get("active")
        if not active:
            raise ValueError("当前没有进行中的「本周 Flag」")

        settings = db.get_all_settings()
        history = settings.get("gc_weekly_flag_history") or []
        if not isinstance(history, list):
            history = []

        medal = {
            "game_id": int(active["game_id"]),
            "game_name": str(active["game_name"]),
            "platform": str(active.get("platform") or ""),
            "cover_url": str(active.get("cover_url") or ""),
            "goal_type": str(active.get("goal_type") or "play_2h"),
            "goal_label": str(active.get("goal_label") or ""),
            "week_label": str(active.get("week_label") or _current_iso_week_label()),
            "delta_seconds": int(active.get("delta_seconds") or 0),
            "completed_at": db.now_iso(),
            "stamp": "❄️",
            "exp_awarded": 150,
        }
        history = [medal, *history][:60]
        db.update_settings({"gc_weekly_flag": {}, "gc_weekly_flag_history": history})

    guild_res = None
    try:
        guild_res = guild_system.record_interaction_event("weekly_flags_done", 1)
    except Exception:
        guild_res = None

    out = get_weekly_flag_state()
    out["stamped_medal"] = medal
    out["guild_newly_unlocked"] = (guild_res or {}).get("newly_unlocked") or []
    return out


def abandon_weekly_flag() -> dict[str, Any]:
    with _FLAG_LOCK:
        db.update_settings({"gc_weekly_flag": {}})
        return get_weekly_flag_state()


# ---------------------------------------------------------------------------
# 3. Cross-Decades Game Galaxy (跨年代游戏人生星河)
# ---------------------------------------------------------------------------

_ERA_CHAPTERS = [
    {"decade": 1980, "label": "1980s", "title": "像素黎明", "subtitle": "FC / 街机 / 早期掌机的黄金启蒙", "accent": "#f59e0b"},
    {"decade": 1990, "label": "1990s", "title": "黄金纪元", "subtitle": "SFC / PS1 / SS / N64 / 街机全盛时代", "accent": "#ec4899"},
    {"decade": 2000, "label": "2000s", "title": "3D 浪潮", "subtitle": "PS2 / DC / GBA / NGC / Wii / Xbox 360", "accent": "#06b6d4"},
    {"decade": 2010, "label": "2010s", "title": "叙事巅峰", "subtitle": "高清开放世界、PS4、Switch 与独立游戏爆发", "accent": "#8b5cf6"},
    {"decade": 2020, "label": "2020s", "title": "次世代星河", "subtitle": "PS5 / XSX / Switch 2 与跨平台互联纪元", "accent": "#c8a45c"},
]


def _platform_camp(plat: str, sub: str) -> str:
    p = str(plat or "")
    s = str(sub or "")
    if p == "模拟器" or s in _RETRO_SUBS:
        return "复古模拟器"
    if p in ("Switch / NS2", "任天堂", "Nintendo"):
        return "任天堂阵营"
    if p == "PlayStation":
        return "索尼阵营"
    if p in ("Xbox / XGP", "Xbox 主机"):
        return "Xbox 阵营"
    return "PC / Steam"


def _extract_last_played_year(g: dict[str, Any]) -> int | None:
    best = ""
    for k in ("last_played_at", "platform_last_played"):
        v = str(g.get(k) or "").strip()
        if len(v) >= 4 and v[:4].isdigit() and v > best:
            best = v
    for ed in (g.get("editions") or []):
        v = str(ed.get("last_played") or "").strip()
        if len(v) >= 4 and v[:4].isdigit() and v > best:
            best = v
    if len(best) >= 4 and best[:4].isdigit():
        yr = int(best[:4])
        if 1995 <= yr <= 2035:
            return yr
    return None


def get_cross_decades_galaxy(played_only: bool = False) -> dict[str, Any]:
    """Build complete Cross-Decades Game Galaxy dataset (era chapters, time-travel catchups, taste evolution)."""
    settings = db.get_all_settings()
    cov_prio = settings.get("cover_priority")
    hide_demo = bool(settings.get("hide_demo_games", True))
    all_games = db.list_games(slim=True)

    buckets: dict[int, list[dict[str, Any]]] = {c["decade"]: [] for c in _ERA_CHAPTERS}
    exact_years: list[tuple[int, dict[str, Any]]] = []
    time_travel_raw: list[tuple[float, dict[str, Any]]] = []
    global_genre_counter: Counter[str] = Counter()
    unknown_year_count = 0

    for g in all_games:
        nm = str(g.get("name") or "")
        if hide_demo and config.is_demo_or_trial_game(nm):
            continue
        if _NON_GAME_RESCUE_RE.search(nm):
            continue
        secs = int(g.get("total_seconds") or 0)
        st = str(g.get("status") or "")
        is_played = secs > 0 or st in ("completed", "perfect")
        if played_only and not is_played:
            continue

        raw_yr = g.get("release_year")
        exact_yr = int(raw_yr) if (raw_yr and str(raw_yr).isdigit() and 1975 <= int(raw_yr) <= 2030) else None
        inferred = (exact_yr // 10) * 10 if exact_yr else guild_system._infer_era_decade(g)
        if not inferred or inferred < 1970:
            unknown_year_count += 1
            continue
        dec = max(1980, min(2020, inferred))
        buckets[dec].append(g)

        if exact_yr is not None:
            exact_years.append((exact_yr, g))
            lp_yr = _extract_last_played_year(g)
            if lp_yr and (lp_yr - exact_yr) >= 10 and (secs >= 600 or st in ("completed", "perfect")):
                span = lp_yr - exact_yr
                hrs = secs / 3600.0
                weight = span * 0.8 + min(30.0, hrs) + (18.0 if st in ("completed", "perfect") else 0.0)
                if g.get("gc_score"):
                    weight += max(0.0, (float(g["gc_score"]) - 75.0) * 0.4)
                time_travel_raw.append((weight, {
                    "id": int(g["id"]),
                    "name": str(g.get("name") or ""),
                    "platform": str(g.get("platform") or ""),
                    "sub_platform": str(g.get("sub_platform") or ""),
                    "release_year": exact_yr,
                    "played_year": lp_yr,
                    "span_years": span,
                    "hours": round(hrs, 1),
                    "status": st,
                    "gc_score": g.get("gc_score"),
                    "gc_rarity": str(g.get("gc_rarity") or ""),
                    "cover_url": _cover_url_for_game(g, cov_prio),
                }))

        for gn in (g.get("genres") or [])[:2]:
            gs = str(gn or "").strip()
            if gs:
                global_genre_counter[gs] += 1

    top_global_genres = [k for k, _ in global_genre_counter.most_common(6)]
    camp_order = ["任天堂阵营", "索尼阵营", "PC / Steam", "Xbox 阵营", "复古模拟器"]

    eras_out: list[dict[str, Any]] = []
    platform_evolution: list[dict[str, Any]] = []
    genre_evolution: list[dict[str, Any]] = []

    for meta in _ERA_CHAPTERS:
        dec = meta["decade"]
        gs = buckets[dec]
        tot_sec = sum(int(x.get("total_seconds") or 0) for x in gs)
        played_cnt = sum(1 for x in gs if int(x.get("total_seconds") or 0) > 0 or str(x.get("status") or "") in ("completed", "perfect"))
        cleared_cnt = sum(1 for x in gs if str(x.get("status") or "") in ("completed", "perfect"))
        scores = [float(x["gc_score"]) for x in gs if x.get("gc_score") is not None]
        avg_sc = round(sum(scores) / len(scores), 1) if scores else None

        camp_counts: Counter[str] = Counter()
        genre_counts: Counter[str] = Counter()
        sub_counts: Counter[str] = Counter()
        for x in gs:
            bd = x.get("platform_breakdown") or []
            if len(bd) > 1:
                seen_camps_x: set[str] = set()
                seen_subs_x: set[str] = set()
                for b in bd:
                    bp = str(b.get("platform") or x.get("platform") or "")
                    bs = str(b.get("sub_platform") or "")
                    c_lbl = _platform_camp(bp, bs)
                    if c_lbl not in seen_camps_x:
                        seen_camps_x.add(c_lbl)
                        camp_counts[c_lbl] += 1
                    s_lbl = bs or bp or "其它"
                    if s_lbl not in seen_subs_x:
                        seen_subs_x.add(s_lbl)
                        sub_counts[s_lbl] += 1
            else:
                camp_counts[_platform_camp(x.get("platform"), x.get("sub_platform"))] += 1
                sub_lbl = str(x.get("sub_platform") or x.get("platform") or "其它")
                sub_counts[sub_lbl] += 1
            for gn in (x.get("genres") or [])[:2]:
                gn_s = str(gn or "").strip()
                if gn_s:
                    genre_counts[gn_s] += 1

        tot_c_hits = max(1, sum(camp_counts[c] for c in camp_order))
        platform_evolution.append({
            "decade": meta["label"],
            "total": len(gs),
            "shares": {c: round((camp_counts[c] / tot_c_hits) * 100.0, 1) for c in camp_order},
        })
        tot_g_hits = max(1, sum(genre_counts[g_k] for g_k in top_global_genres))
        genre_evolution.append({
            "decade": meta["label"],
            "counts": {g_k: int(genre_counts[g_k]) for g_k in top_global_genres},
            "shares": {g_k: round((genre_counts[g_k] / tot_g_hits) * 100.0, 1) for g_k in top_global_genres},
        })

        # Sort featured games by (played hours + score + cleared + cover)
        def _feat_key(x: dict[str, Any]) -> tuple[int, float, float]:
            has_cov = 1 if (x.get("cover_path") or x.get("online_cover_path")) else 0
            hrs = int(x.get("total_seconds") or 0) / 3600.0
            sc_v = float(x["gc_score"]) if x.get("gc_score") is not None else 68.0
            clr_b = 12.0 if str(x.get("status") or "") in ("completed", "perfect") else 0.0
            return (has_cov, min(80.0, hrs) * 1.4 + sc_v * 0.45 + clr_b, hrs)

        featured = sorted(gs, key=_feat_key, reverse=True)[:16]
        eras_out.append({
            **meta,
            "game_count": len(gs),
            "played_count": played_cnt,
            "completed_count": cleared_cnt,
            "total_hours": round(tot_sec / 3600.0, 1),
            "avg_score": avg_sc,
            "top_platforms": [{"name": k, "count": v} for k, v in sub_counts.most_common(4)],
            "top_genres": [{"name": k, "count": v} for k, v in genre_counts.most_common(4)],
            "featured_games": [
                {
                    "id": int(x["id"]),
                    "name": str(x.get("name") or ""),
                    "release_year": x.get("release_year"),
                    "platform": str(x.get("platform") or ""),
                    "sub_platform": str(x.get("sub_platform") or ""),
                    "hours": round(int(x.get("total_seconds") or 0) / 3600.0, 1),
                    "status": str(x.get("status") or ""),
                    "gc_score": x.get("gc_score"),
                    "gc_rarity": str(x.get("gc_rarity") or ""),
                    "cover_url": _cover_url_for_game(x, cov_prio),
                }
                for x in featured
            ],
        })

    time_travel_raw.sort(key=lambda pair: pair[0], reverse=True)
    time_travel_gems = [item for _, item in time_travel_raw[:16]]

    exact_years.sort(key=lambda pair: pair[0])
    min_year = exact_years[0][0] if exact_years else 0
    max_year = exact_years[-1][0] if exact_years else 0
    oldest_game = {"id": int(exact_years[0][1]["id"]), "name": exact_years[0][1]["name"], "year": exact_years[0][0]} if exact_years else None
    newest_game = {"id": int(exact_years[-1][1]["id"]), "name": exact_years[-1][1]["name"], "year": exact_years[-1][0]} if exact_years else None
    non_empty_eras = [e for e in eras_out if e["game_count"] > 0]
    fav_era = max(non_empty_eras, key=lambda e: (e["total_hours"], e["game_count"])) if non_empty_eras else None

    return {
        "ok": True,
        "played_only": played_only,
        "summary": {
            "total_games": sum(e["game_count"] for e in eras_out),
            "total_hours": round(sum(e["total_hours"] for e in eras_out), 1),
            "min_year": min_year,
            "max_year": max_year,
            "span_years": max(0, max_year - min_year),
            "time_travel_count": len(time_travel_raw),
            "oldest_game": oldest_game,
            "newest_game": newest_game,
            "favorite_decade": fav_era["label"] if fav_era else "",
            "favorite_decade_title": fav_era["title"] if fav_era else "",
            "unknown_year_count": unknown_year_count,
        },
        "eras": eras_out,
        "time_travel_gems": time_travel_gems,
        "taste_evolution": {
            "camps": camp_order,
            "platforms": platform_evolution,
            "top_genres": top_global_genres,
            "genres": genre_evolution,
        },
    }
