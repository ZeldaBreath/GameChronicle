"""Multi-period Game Analytics & Steam Replay Strip computation engine.

Supports: week (近7天), month (本月), quarter (本季度), year (今年), all (全部), custom (自定义起止日期).
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from app import db
from app.ai_service import _fallback_quote
from app.config import is_demo_or_trial_game


def resolve_period_bounds(
    period_type: str = "year",
    start_date: str | None = None,
    end_date: str | None = None,
    src_where: str = "1=1",
    src_params: list[Any] | None = None,
) -> tuple[str, str, str, str, str]:
    """Return (normalized_type, start_iso, end_iso, title_label, subtitle_range)."""
    today = date.today()
    pt = (period_type or "year").strip().lower()

    if pt == "custom" and start_date and end_date:
        try:
            s = date.fromisoformat(start_date[:10])
            e = date.fromisoformat(end_date[:10])
        except ValueError:
            s = today - timedelta(days=29)
            e = today
        if e < s:
            s, e = e, s
        return (
            "custom",
            s.isoformat(),
            e.isoformat(),
            f"{s.strftime('%Y.%m.%d')} - {e.strftime('%m.%d')} 游戏回顾",
            f"{s.isoformat()} 至 {e.isoformat()}",
        )

    if pt == "week":
        s = today - timedelta(days=6)
        e = today
        return (
            "week",
            s.isoformat(),
            e.isoformat(),
            "近 7 天游戏回顾",
            f"{s.isoformat()} 至 {e.isoformat()}",
        )

    if pt == "month":
        s = today.replace(day=1)
        last_day = calendar.monthrange(today.year, today.month)[1]
        e = today.replace(day=last_day)
        return (
            "month",
            s.isoformat(),
            e.isoformat(),
            f"{today.year} 年 {today.month} 月游戏回顾",
            f"{s.isoformat()} 至 {e.isoformat()}",
        )

    if pt == "quarter":
        q = (today.month - 1) // 3 + 1
        sm = (q - 1) * 3 + 1
        em = sm + 2
        s = date(today.year, sm, 1)
        e = date(today.year, em, calendar.monthrange(today.year, em)[1])
        return (
            "quarter",
            s.isoformat(),
            e.isoformat(),
            f"{today.year} 年 Q{q} 游戏回顾",
            f"{s.isoformat()} 至 {e.isoformat()}",
        )

    if pt == "all":
        with db.get_db() as conn:
            row = conn.execute(
                f"SELECT MIN(started_at) AS mn, MAX(started_at) AS mx FROM sessions WHERE {src_where}",
                src_params or [],
            ).fetchone()
        mn = (row["mn"] or today.isoformat())[:10]
        mx = (row["mx"] or today.isoformat())[:10]
        return (
            "all",
            mn,
            max(mx, today.isoformat()),
            "全历程游戏回顾",
            f"{mn} 至今",
        )

    # Default: year
    yr = int(start_date[:4]) if (start_date and len(start_date) >= 4 and start_date[:4].isdigit()) else today.year
    s = date(yr, 1, 1)
    e = date(yr, 12, 31)
    return (
        "year",
        s.isoformat(),
        e.isoformat(),
        f"{yr} 年游戏历程回顾",
        f"{s.isoformat()} 至 {e.isoformat()}",
    )


def _prev_bounds(period_type: str, s_str: str, e_str: str) -> tuple[str, str] | None:
    if period_type == "all":
        return None
    s = date.fromisoformat(s_str)
    e = date.fromisoformat(e_str)
    if period_type == "year":
        return (date(s.year - 1, 1, 1).isoformat(), date(s.year - 1, 12, 31).isoformat())
    span = (e - s).days + 1
    pe = s - timedelta(days=1)
    ps = pe - timedelta(days=span - 1)
    return (ps.isoformat(), pe.isoformat())


def _build_time_buckets(
    period_type: str,
    start_str: str,
    end_str: str,
    sessions: list[dict[str, Any]],
    game_map: dict[int, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Build bar chart buckets + favorite game per bucket."""
    s_dt = date.fromisoformat(start_str)
    e_dt = date.fromisoformat(end_str)
    span_days = (e_dt - s_dt).days + 1

    # Choose bucket granularity
    if period_type == "year":
        mode = "month"
        title = "每月游戏时间"
        keys = [f"{s_dt.year}-{m:02d}" for m in range(1, 13)]
        labels = {f"{s_dt.year}-{m:02d}": f"{m}月" for m in range(1, 13)}
    elif period_type == "week" or span_days <= 14:
        mode = "day"
        title = "每日游戏时间"
        keys = [(s_dt + timedelta(days=i)).isoformat() for i in range(span_days)]
        labels = {k: k[5:].replace("-", "/") for k in keys}
    elif period_type == "month" or span_days <= 45:
        mode = "week_slice"
        title = "每周游戏时间"
        keys = []
        labels = {}
        cur = s_dt
        idx = 1
        while cur <= e_dt:
            nxt = min(e_dt, cur + timedelta(days=6))
            k = f"W{idx}"
            keys.append(k)
            labels[k] = f"{cur.strftime('%m/%d')}"
            cur = nxt + timedelta(days=1)
            idx += 1
    elif period_type == "quarter" or span_days <= 140:
        mode = "month"
        title = "每月游戏时间"
        keys = []
        labels = {}
        cur_y, cur_m = s_dt.year, s_dt.month
        while (cur_y, cur_m) <= (e_dt.year, e_dt.month):
            k = f"{cur_y}-{cur_m:02d}"
            keys.append(k)
            labels[k] = f"{cur_m}月"
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1
    elif span_days > 550:
        # Multi-year all-time / custom span (> 18 months): aggregate cleanly by Year so history isn't truncated!
        mode = "year"
        title = "每年游戏时间"
        keys = [str(y) for y in range(s_dt.year, e_dt.year + 1)]
        labels = {str(y): f"{y}年" for y in range(s_dt.year, e_dt.year + 1)}
    else:
        # Multi-month custom (<= 18 months) -> calendar months
        mode = "month"
        title = "每月游戏时间"
        keys = []
        labels = {}
        cur_y, cur_m = s_dt.year, s_dt.month
        while (cur_y, cur_m) <= (e_dt.year, e_dt.month):
            k = f"{cur_y}-{cur_m:02d}"
            keys.append(k)
            labels[k] = f"{cur_m}月" if s_dt.year == e_dt.year else f"{str(cur_y)[2:]}/{cur_m}"
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1
        if len(keys) > 12:
            keys = keys[-12:]

    bucket_secs: dict[str, int] = {k: 0 for k in keys}
    bucket_game_secs: dict[str, dict[int, int]] = {k: defaultdict(int) for k in keys}

    for sess in sessions:
        d_str = (sess["started_at"] or "")[:10]
        if len(d_str) < 10:
            continue
        dur = int(sess["duration_seconds"] or 0)
        gid = sess["game_id"]
        if mode == "day":
            k = d_str
        elif mode == "year":
            k = d_str[:4]
        elif mode == "month":
            k = d_str[:7]
        else:
            sd = date.fromisoformat(d_str)
            w_idx = (sd - s_dt).days // 7 + 1
            k = f"W{w_idx}"
        if k in bucket_secs:
            bucket_secs[k] += dur
            bucket_game_secs[k][gid] += dur

    total_bucket_secs = sum(bucket_secs.values())
    buckets: list[dict[str, Any]] = []
    for k in keys:
        sec = bucket_secs[k]
        hours = round(sec / 3600.0, 1)
        share_pct = round((sec / total_bucket_secs * 100.0), 1) if total_bucket_secs > 0 else 0.0
        top_game_name = ""
        top_game_share = 0.0
        if bucket_game_secs[k]:
            top_gid, top_sec = max(bucket_game_secs[k].items(), key=lambda kv: kv[1])
            top_game_name = game_map.get(top_gid, {}).get("name", "")
            top_game_share = round((top_sec / sec * 100.0), 1) if sec > 0 else 0.0
        buckets.append(
            {
                "key": k,
                "label": labels[k],
                "seconds": sec,
                "hours": hours,
                "share_pct": share_pct,
                "top_game_name": top_game_name,
                "top_game_share": top_game_share,
                "is_peak": False,
            }
        )

    if buckets and total_bucket_secs > 0:
        peak = max(buckets, key=lambda b: b["seconds"])
        peak["is_peak"] = True

    return title, buckets


def _build_source_clause(
    source_ids: list[int] | None,
    all_sources: list[dict[str, Any]],
    alias: str = "",
) -> tuple[str, list[Any], list[int], list[str]]:
    """Build SQL filter clause matching selected screenshot directory sources."""
    builtin = next((s for s in all_sources if s.get("is_builtin")), None)
    builtin_id = builtin["id"] if builtin else None

    if source_ids is None:
        chosen = [s for s in all_sources if s.get("enabled")]
    else:
        wanted = set(source_ids)
        chosen = [s for s in all_sources if s["id"] in wanted]

    chosen_ids = [s["id"] for s in chosen]
    chosen_labels = [s["label"] for s in chosen]
    inc_builtin = builtin_id in chosen_ids if builtin_id is not None else (source_ids is None)
    custom_ids = [sid for sid in chosen_ids if sid != builtin_id]

    col = f"{alias}source_id"
    if inc_builtin and custom_ids:
        ph = ",".join("?" for _ in custom_ids)
        return (f"({col} IS NULL OR {col} IN ({ph}))", list(custom_ids), chosen_ids, chosen_labels)
    if inc_builtin:
        return (f"({col} IS NULL)", [], chosen_ids, chosen_labels)
    if custom_ids:
        ph = ",".join("?" for _ in custom_ids)
        return (f"({col} IN ({ph}))", list(custom_ids), chosen_ids, chosen_labels)
    return ("1=0", [], [], [])


def _spread_period_events(
    gid: int,
    delta_sec: int,
    fp_date: str,
    lp_date: str,
    s_str: str,
    e_str: str,
) -> list[dict[str, Any]]:
    """Build synthetic bucket events for a 100%-period-contained game across its [first_played, last_played] span."""
    if delta_sec <= 0 or len(lp_date) < 10:
        return []
    try:
        ed = min(date.fromisoformat(lp_date[:10]), date.fromisoformat(e_str))
        sd = date.fromisoformat(fp_date[:10]) if len(fp_date) >= 10 else ed
        sd = max(sd, date.fromisoformat(s_str))
        if sd > ed:
            sd = ed
    except Exception:
        return [{"game_id": gid, "started_at": f"{lp_date[:10]} 12:00:00", "duration_seconds": delta_sec}]

    if sd.year == ed.year and sd.month == ed.month:
        return [{"game_id": gid, "started_at": f"{ed.isoformat()} 12:00:00", "duration_seconds": delta_sec}]

    # Spread proportionally across spanned calendar months by overlap days
    month_weights: list[tuple[str, int]] = []
    cy, cm = sd.year, sd.month
    while (cy, cm) <= (ed.year, ed.month):
        m_start = max(sd, date(cy, cm, 1))
        m_end = min(ed, date(cy, cm, calendar.monthrange(cy, cm)[1]))
        days_in = max(1, (m_end - m_start).days + 1)
        mid = m_start + timedelta(days=days_in // 2)
        month_weights.append((mid.isoformat(), days_in))
        cm += 1
        if cm > 12:
            cm = 1
            cy += 1

    tot_w = sum(w for _, w in month_weights) or 1
    out: list[dict[str, Any]] = []
    rem = delta_sec
    for idx, (d_iso, w) in enumerate(month_weights):
        part = rem if idx == len(month_weights) - 1 else int(round(delta_sec * w / tot_w))
        part = max(0, min(rem, part))
        rem -= part
        if part > 0:
            out.append({"game_id": gid, "started_at": f"{d_iso} 12:00:00", "duration_seconds": part})
    return out


def compute_recap(
    period_type: str = "year",
    start_date: str | None = None,
    end_date: str | None = None,
    source_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Compute complete Steam-Replay-Strip analytics for any chosen date window & directory sources."""
    settings = db.get_all_settings()
    all_games = db.list_games()
    game_map = {g["id"]: g for g in all_games}
    all_sources = db.list_screenshot_sources()
    src_where, src_params, active_src_ids, active_src_labels = _build_source_clause(source_ids, all_sources)
    sc_where, sc_params, _, _ = _build_source_clause(source_ids, all_sources, alias="sc.")

    pt, s_str, e_str, label, range_text = resolve_period_bounds(
        period_type, start_date, end_date, src_where=src_where, src_params=src_params
    )
    start_ts = f"{s_str} 00:00:00"
    end_ts = f"{e_str} 23:59:59"

    with db.get_db() as conn:
        sess_rows = conn.execute(
            f"""
            SELECT * FROM sessions
            WHERE started_at >= ? AND started_at <= ? AND {src_where}
            ORDER BY started_at ASC
            """,
            [start_ts, end_ts, *src_params],
        ).fetchall()
        hide_demos = bool(settings.get("hide_demo_games", True))
        sessions = [
            dict(r)
            for r in sess_rows
            if not (hide_demos and is_demo_or_trial_game(str(game_map.get(r["game_id"], {}).get("name") or "")))
        ]

        # First ever played timestamp per game (to detect "首次玩")
        first_rows = conn.execute(
            f"SELECT game_id, MIN(started_at) AS first_at FROM sessions WHERE {src_where} GROUP BY game_id",
            src_params,
        ).fetchall()
        first_play_map = {r["game_id"]: r["first_at"] for r in first_rows}

        shot_stats = conn.execute(
            f"""
            SELECT COUNT(*) AS total_shots,
                   SUM(CASE WHEN is_highlight = 1 THEN 1 ELSE 0 END) AS total_highlights,
                   SUM(CASE WHEN is_ai_picked = 1 THEN 1 ELSE 0 END) AS total_ai_picked
            FROM screenshots
            WHERE captured_at >= ? AND captured_at <= ? AND {src_where}
            """,
            [start_ts, end_ts, *src_params],
        ).fetchone()

        top_shots = conn.execute(
            f"""
            SELECT sc.*, g.name AS game_name
            FROM screenshots sc JOIN games g ON g.id = sc.game_id
            WHERE sc.captured_at >= ? AND sc.captured_at <= ? AND {sc_where}
            ORDER BY sc.is_highlight DESC, sc.is_ai_picked DESC, sc.captured_at DESC
            LIMIT 12
            """,
            [start_ts, end_ts, *sc_params],
        ).fetchall()

        # Best fallback screenshot per game (so games from historical folders also show real covers!)
        game_shot_rows = conn.execute(
            f"""
            SELECT sc.id, sc.game_id, sc.file_path, sc.external_path
            FROM screenshots sc
            WHERE sc.captured_at >= ? AND sc.captured_at <= ? AND {sc_where}
            ORDER BY sc.is_highlight DESC, sc.is_ai_picked DESC, sc.captured_at DESC
            """,
            [start_ts, end_ts, *sc_params],
        ).fetchall()
        fallback_shot_map: dict[int, dict[str, Any]] = {}
        for r in game_shot_rows:
            if r["game_id"] not in fallback_shot_map:
                fallback_shot_map[r["game_id"]] = dict(r)

        rev_count = conn.execute(
            "SELECT COUNT(*) FROM reviews WHERE created_at >= ? AND created_at <= ?",
            (start_ts, end_ts),
        ).fetchone()[0]

        # Previous period delta
        prev = _prev_bounds(pt, s_str, e_str)
        prev_games_count = 0
        prev_hours = 0.0
        if prev:
            p_row = conn.execute(
                f"""
                SELECT COUNT(DISTINCT game_id) AS gc, COALESCE(SUM(duration_seconds), 0) AS sec
                FROM sessions WHERE started_at >= ? AND started_at <= ? AND {src_where}
                """,
                [f"{prev[0]} 00:00:00", f"{prev[1]} 23:59:59", *src_params],
            ).fetchone()
            prev_games_count = int(p_row["gc"] or 0)
            prev_hours = round((p_row["sec"] or 0) / 3600.0, 1)

    # Per-game aggregation: local sessions + authentic daily platform logs + 100%-contained multi-platform games
    per_game_sec: dict[int, int] = defaultdict(int)
    per_game_sess: dict[int, int] = defaultdict(int)
    local_day_sec: dict[tuple[int, str], int] = defaultdict(int)
    bucket_events: list[dict[str, Any]] = list(sessions)

    for s in sessions:
        gid = int(s["game_id"])
        dur = int(s["duration_seconds"] or 0)
        per_game_sec[gid] += dur
        per_game_sess[gid] += 1
        d_str = (s.get("started_at") or "")[:10]
        if len(d_str) == 10:
            local_day_sec[(gid, d_str)] += dur

    # 1. Merge authentic per-day platform logs (Nintendo recentPlayHistories, Pegasus stats.db, cross-sync deltas)
    daily_rows = db.list_platform_daily_plays(s_str, e_str)
    daily_agg: dict[tuple[int, str], int] = defaultdict(int)
    for dr in daily_rows:
        gid = int(dr["game_id"])
        g = game_map.get(gid)
        if not g:
            continue
        if hide_demos and is_demo_or_trial_game(str(g.get("name") or "")):
            continue
        daily_agg[(gid, dr["play_date"][:10])] += int(dr["seconds"] or 0)

    for (gid, d_str), d_sec in daily_agg.items():
        # Avoid double-counting when local capture already recorded that day
        extra = max(0, d_sec - local_day_sec.get((gid, d_str), 0))
        if extra > 0:
            per_game_sec[gid] += extra
            bucket_events.append({"game_id": gid, "started_at": f"{d_str} 12:00:00", "duration_seconds": extra})

    # 2. Multi-platform calibration for all-time ('all') and 100%-period-contained games (exact first_played..last_played)
    cross_period_active_gids: set[int] = set()
    first_in_period_gids: set[int] = set()
    start_year = int(s_str[:4])

    for g in all_games:
        gid = int(g["id"])
        if hide_demos and is_demo_or_trial_game(str(g.get("name") or "")):
            continue
        eff_tot = int(g.get("total_seconds") or 0)
        if eff_tot < 60:
            continue

        if pt == "all":
            if eff_tot > per_game_sec[gid]:
                per_game_sec[gid] = eff_tot
            continue

        lp_date = str(g.get("platform_last_played") or g.get("last_played_at") or "")[:10]
        if not (len(lp_date) == 10 and s_str <= lp_date <= e_str):
            continue

        # Gather earliest known first_played across game & editions
        fp_candidates = [str(g.get("platform_first_played") or "")[:10]]
        for ed in (g.get("editions") or []):
            efp = str(ed.get("first_played") or "")[:10]
            if len(efp) == 10:
                fp_candidates.append(efp)
        fp_candidates = [x for x in fp_candidates if len(x) == 10]
        fp_date = min(fp_candidates) if fp_candidates else ""

        ry = g.get("release_year")
        released_in_window = isinstance(ry, int) and ry >= start_year and pt in ("year", "custom")

        if (fp_date and s_str <= fp_date <= e_str) or (not fp_date and released_in_window):
            # 100% of this game's official playtime occurred inside [s_str, e_str] — mathematically exact!
            first_in_period_gids.add(gid)
            existing_sec = per_game_sec[gid]
            if eff_tot > existing_sec:
                delta = eff_tot - existing_sec
                per_game_sec[gid] = eff_tot
                bucket_events.extend(_spread_period_events(gid, delta, fp_date, lp_date, s_str, e_str))
        else:
            # Cross-period game: started earlier (or unknown pre-window release) and played again in this period.
            # Count it as played in this period WITHOUT misattributing pre-period lifetime hours!
            cross_period_active_gids.add(gid)

    total_seconds = sum(per_game_sec.values())
    total_hours = round(total_seconds / 3600.0, 1)
    total_sessions = len(sessions)
    ai_logs_count = sum(1 for s in sessions if s.get("ai_status") == "done" and s.get("ai_summary"))
    longest_session_sec = max((int(s["duration_seconds"] or 0) for s in sessions), default=0)

    played_gids = sorted(set(per_game_sec.keys()) | cross_period_active_gids)
    games_played = len(played_gids)
    first_time_games = sum(
        1 for gid in played_gids
        if gid in first_in_period_gids or (first_play_map.get(gid, "") >= start_ts and gid not in cross_period_active_gids)
    )
    completed_count = sum(
        1 for gid in played_gids if game_map.get(gid, {}).get("status") in ("completed", "perfect")
    )
    perfect_count = sum(
        1 for gid in played_gids if game_map.get(gid, {}).get("status") == "perfect"
    )
    achievements_unlocked = sum(
        int(game_map.get(gid, {}).get("achievements_unlocked") or 0) for gid in played_gids
    )
    rare_achievements = sum(
        int(game_map.get(gid, {}).get("rare_achievements") or 0) for gid in played_gids
    )

    # Top games ranking (honoring user's cover_priority: local > online > screenshot)
    cov_prio = settings.get("cover_priority")
    if not isinstance(cov_prio, list) or not cov_prio:
        cov_prio = ["local", "online", "screenshot"]
    top_games: list[dict[str, Any]] = []
    for gid, sec in sorted(per_game_sec.items(), key=lambda kv: kv[1], reverse=True):
        g = game_map.get(gid)
        if not g:
            continue
        fb = fallback_shot_map.get(gid)
        cov_path = ""
        cov_shot_id = None
        if g.get("cover_source") == "manual" and g.get("cover_path"):
            cov_path = g["cover_path"]
        else:
            for slot in cov_prio:
                if slot == "local" and g.get("cover_path") and g.get("cover_source") != "online":
                    cov_path = g["cover_path"]
                    break
                if slot == "online" and g.get("online_cover_path"):
                    cov_path = g["online_cover_path"]
                    break
                if slot == "screenshot" and fb:
                    cov_shot_id = fb["id"]
                    cov_path = str(db.resolve_screenshot_path(fb))
                    break
        top_games.append(
            {
                "id": gid,
                "name": g["name"],
                "cover_path": cov_path,
                "cover_shot_id": cov_shot_id,
                "platform": g["platform"],
                "genres": g["genres"],
                "status": g["status"],
                "release_year": g["release_year"],
                "rating": g["rating"],
                "seconds": sec,
                "hours": round(sec / 3600.0, 1),
                "sessions": per_game_sess[gid],
                "share_pct": round((sec / total_seconds * 100.0), 1) if total_seconds > 0 else 0.0,
                "is_first_time": gid in first_in_period_gids or (first_play_map.get(gid, "") >= start_ts and gid not in cross_period_active_gids),
            }
        )

    # Platform breakdown (derived from per_game_sec so 'all' calibrated shares always sum to 100%)
    plat_sec: dict[str, int] = defaultdict(int)
    plat_sess: dict[str, int] = defaultdict(int)
    plat_games: dict[str, set[int]] = defaultdict(set)
    for gid, sec in per_game_sec.items():
        g = game_map.get(gid)
        plat = (g.get("platform") if g else None) or "Windows"
        plat_sec[plat] += sec
        plat_sess[plat] += per_game_sess[gid]
        plat_games[plat].add(gid)

    platforms = []
    for plat, sec in sorted(plat_sec.items(), key=lambda kv: kv[1], reverse=True):
        platforms.append(
            {
                "platform": plat,
                "games": len(plat_games[plat]),
                "sessions": plat_sess[plat],
                "hours": round(sec / 3600.0, 1),
                "share_pct": round((sec / total_seconds * 100.0), 2) if total_seconds > 0 else 0.0,
            }
        )

    # 6-Axis Genre Radar ("玩出真我")
    genre_sec: dict[str, float] = defaultdict(float)
    for gid, sec in per_game_sec.items():
        g = game_map.get(gid)
        if not g:
            continue
        gs = g.get("genres") or ["综合冒险"]
        weight = sec / float(len(gs))
        for tag in gs:
            genre_sec[tag] += weight

    sorted_genres = sorted(genre_sec.items(), key=lambda kv: kv[1], reverse=True)
    top6 = sorted_genres[:6]
    # Pad to 6 axes for balanced hexagon visual when < 6 genres
    pad_pool = ["角色扮演", "动作冒险", "开放世界", "模拟经营", "策略战棋", "复古掌机"]
    existing_names = {k for k, _ in top6}
    for p in pad_pool:
        if len(top6) >= 6:
            break
        if p not in existing_names:
            top6.append((p, 0.0))
            existing_names.add(p)

    max_g_sec = max((v for _, v in top6), default=1.0) or 1.0
    genre_radar = [
        {
            "genre": name,
            "hours": round(sec / 3600.0, 1),
            "score": round((sec / max_g_sec) * 100.0, 1) if sec > 0 else 0.0,
        }
        for name, sec in top6
    ]

    # Release Era Donut ("游戏发行年代")
    ref_year = date.fromisoformat(e_str).year
    era_sec = {"new": 0, "recent": 0, "classic": 0}
    for gid, sec in per_game_sec.items():
        ry = game_map.get(gid, {}).get("release_year")
        if ry is None:
            era_sec["recent"] += sec
        elif ry >= ref_year - 1:
            era_sec["new"] += sec
        elif ry >= ref_year - 7:
            era_sec["recent"] += sec
        else:
            era_sec["classic"] += sec

    era_tot = sum(era_sec.values())
    if era_tot > 0:
        new_p = int(round(era_sec["new"] / era_tot * 100))
        rec_p = int(round(era_sec["recent"] / era_tot * 100))
        cls_p = max(0, 100 - new_p - rec_p)
    else:
        new_p = rec_p = cls_p = 0

    release_eras = {
        "new_pct": new_p,
        "recent_pct": rec_p,
        "classic_pct": cls_p,
        "new_hours": round(era_sec["new"] / 3600.0, 1),
        "recent_hours": round(era_sec["recent"] / 3600.0, 1),
        "classic_hours": round(era_sec["classic"] / 3600.0, 1),
        "ref_year": ref_year,
    }

    # Time buckets (months / weeks / days)
    bucket_title, buckets = _build_time_buckets(pt, s_str, e_str, bucket_events, game_map)
    peak_bucket = next((b for b in buckets if b["is_peak"]), None)

    result = {
        "period_type": pt,
        "start_date": s_str,
        "end_date": e_str,
        "label": label,
        "range_text": range_text,
        "user_nickname": settings.get("user_nickname") or "玩家",
        "user_avatar": settings.get("user_avatar") or "",
        "total_seconds": total_seconds,
        "total_hours": total_hours,
        "total_sessions": total_sessions,
        "games_played": games_played,
        "cross_period_active_count": len(cross_period_active_gids - set(per_game_sec.keys())),
        "games_delta": games_played - prev_games_count if prev else 0,
        "hours_delta": round(total_hours - prev_hours, 1) if prev else 0.0,
        "has_prev": prev is not None,
        "first_time_games": first_time_games,
        "completed_count": completed_count,
        "perfect_count": perfect_count,
        "achievements_unlocked": achievements_unlocked,
        "rare_achievements": rare_achievements,
        "screenshots_count": int(shot_stats["total_shots"] or 0),
        "highlights_count": int(shot_stats["total_highlights"] or 0),
        "ai_picked_count": int(shot_stats["total_ai_picked"] or 0),
        "ai_logs_count": ai_logs_count,
        "reviews_count": int(rev_count or 0),
        "longest_session_hours": round(longest_session_sec / 3600.0, 1),
        "top_games": top_games[:10],
        "platforms": platforms,
        "genre_radar": genre_radar,
        "release_eras": release_eras,
        "bucket_title": bucket_title,
        "buckets": buckets,
        "peak_bucket": peak_bucket,
        "highlight_shots": [dict(s) for s in top_shots],
        "active_source_ids": active_src_ids,
        "active_source_labels": active_src_labels,
    }
    result["default_quote"] = _fallback_quote(result)
    return result


def get_year_heatmap(year: int | None = None) -> dict[str, Any]:
    """Daily playtime seconds for a full year (GitHub-style dashboard heatmap)."""
    yr = year or date.today().year
    start_ts = f"{yr}-01-01 00:00:00"
    end_ts = f"{yr}-12-31 23:59:59"
    with db.get_db() as conn:
        rows = conn.execute(
            """
            SELECT substr(started_at, 1, 10) AS day,
                   COALESCE(SUM(duration_seconds), 0) AS seconds,
                   COUNT(*) AS sessions
            FROM sessions
            WHERE started_at >= ? AND started_at <= ?
            GROUP BY day
            """,
            (start_ts, end_ts),
        ).fetchall()
        pdp_rows = conn.execute(
            """
            SELECT play_date AS day, COALESCE(SUM(seconds), 0) AS seconds, COUNT(*) AS entries
            FROM platform_daily_plays
            WHERE play_date >= ? AND play_date <= ?
            GROUP BY play_date
            """,
            (f"{yr}-01-01", f"{yr}-12-31"),
        ).fetchall()
        yr_rows = conn.execute(
            "SELECT DISTINCT CAST(substr(started_at, 1, 4) AS INTEGER) AS y FROM sessions WHERE length(started_at) >= 4 ORDER BY y DESC"
        ).fetchall()
    days: dict[str, dict[str, int]] = {r["day"]: {"seconds": int(r["seconds"]), "sessions": int(r["sessions"])} for r in rows}
    for pr in pdp_rows:
        d = pr["day"]
        psec = int(pr["seconds"] or 0)
        if psec <= 0:
            continue
        if d in days:
            days[d]["seconds"] = max(days[d]["seconds"], psec)
        else:
            days[d] = {"seconds": psec, "sessions": int(pr["entries"] or 1)}
    cur_yr = date.today().year
    avail_years = sorted({cur_yr, cur_yr - 1, cur_yr - 2, *[int(r["y"]) for r in yr_rows if r["y"]]}, reverse=True)
    return {
        "year": yr,
        "years": avail_years,
        "days": days,
        "active_days": len(days),
        "total_hours": round(sum(v["seconds"] for v in days.values()) / 3600.0, 1),
    }
