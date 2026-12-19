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
        today_iso = today.isoformat()
        cands_mn: list[str] = []
        cands_mx: list[str] = []
        hide_demos_all = bool(db.get_all_settings().get("hide_demo_games", True))
        with db.get_db() as conn:
            demo_ids_all: set[int] = set()
            if hide_demos_all:
                for gr in conn.execute("SELECT id, name FROM games").fetchall():
                    if is_demo_or_trial_game(str(gr["name"] or "")):
                        demo_ids_all.add(int(gr["id"]))
            for r in conn.execute(
                f"SELECT game_id, MIN(started_at) AS mn, MAX(started_at) AS mx FROM sessions WHERE {src_where} GROUP BY game_id",
                src_params or [],
            ).fetchall():
                if int(r["game_id"]) in demo_ids_all:
                    continue
                for col, bag in (("mn", cands_mn), ("mx", cands_mx)):
                    v = str(r[col] or "")[:10]
                    if len(v) == 10 and "2000-01-01" <= v <= today_iso:
                        bag.append(v)
            for pdp_r in conn.execute(
                "SELECT game_id, MIN(play_date) AS mn, MAX(play_date) AS mx FROM platform_daily_plays WHERE seconds > 0 GROUP BY game_id"
            ).fetchall():
                if int(pdp_r["game_id"]) in demo_ids_all:
                    continue
                for col, bag in (("mn", cands_mn), ("mx", cands_mx)):
                    v = str(pdp_r[col] or "")[:10]
                    if len(v) == 10 and "2000-01-01" <= v <= today_iso:
                        bag.append(v)
            # Include real multi-platform first/last played dates (Switch / PlayStation / Steam / Xbox)
            for gm_r in conn.execute(
                """
                SELECT id,
                       substr(platform_first_played, 1, 10) AS fp,
                       substr(platform_last_played, 1, 10) AS lp
                FROM games
                WHERE platform_playtime_seconds >= 60
                """
            ).fetchall():
                if int(gm_r["id"]) in demo_ids_all:
                    continue
                fp_v = str(gm_r["fp"] or "")
                lp_v = str(gm_r["lp"] or "")
                if len(fp_v) == 10 and "2000-01-01" <= fp_v <= today_iso:
                    cands_mn.append(fp_v)
                if len(lp_v) == 10 and "2000-01-01" <= lp_v <= today_iso:
                    cands_mn.append(lp_v)
                    cands_mx.append(lp_v)
        mn = min(cands_mn) if cands_mn else today_iso
        mx = max(cands_mx) if cands_mx else today_iso
        return (
            "all",
            mn,
            max(mx, today_iso),
            "全历程游戏回顾",
            f"{mn} 至今",
        )

    # Default: year
    yr = int(start_date[:4]) if (start_date and len(start_date) >= 4 and start_date[:4].isdigit()) else today.year
    yr = max(1970, min(2100, yr))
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
        py = max(1970, s.year - 1)
        return (date(py, 1, 1).isoformat(), date(py, 12, 31).isoformat())
    if period_type == "month":
        py, pm = (s.year - 1, 12) if s.month == 1 else (s.year, s.month - 1)
        return (date(py, pm, 1).isoformat(), date(py, pm, calendar.monthrange(py, pm)[1]).isoformat())
    if period_type == "quarter":
        q_start = ((s.month - 1) // 3) * 3 + 1
        if q_start == 1:
            py, pm_s, pm_e = s.year - 1, 10, 12
        else:
            py, pm_s, pm_e = s.year, q_start - 3, q_start - 1
        return (date(py, pm_s, 1).isoformat(), date(py, pm_e, calendar.monthrange(py, pm_e)[1]).isoformat())
    span = (e - s).days + 1
    pe = s - timedelta(days=1)
    ps = pe - timedelta(days=span - 1)
    return (ps.isoformat(), pe.isoformat())


def _resolve_game_cover(
    g: dict[str, Any] | None,
    fb: dict[str, Any] | None,
    cov_prio: list[str],
) -> tuple[str, int | None]:
    """Resolve cover path & optional fallback screenshot ID honoring manual override + cover_priority."""
    if not g:
        return ("", None)
    if g.get("cover_source") == "manual" and g.get("cover_path"):
        return (str(g["cover_path"]), None)
    for slot in cov_prio:
        if slot == "local" and g.get("cover_path") and g.get("cover_source") != "online":
            return (str(g["cover_path"]), None)
        if slot == "online" and g.get("online_cover_path"):
            return (str(g["online_cover_path"]), None)
        if slot == "screenshot" and fb:
            return (str(db.resolve_screenshot_path(fb)), int(fb["id"]))
    return ("", None)


def _build_time_buckets(
    period_type: str,
    start_str: str,
    end_str: str,
    sessions: list[dict[str, Any]],
    game_map: dict[int, dict[str, Any]],
    fallback_shot_map: dict[int, dict[str, Any]] | None = None,
    cov_prio: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Build bar chart buckets + favorite game & cover per bucket."""
    fb_map = fallback_shot_map or {}
    prio = cov_prio or ["local", "online", "screenshot"]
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
            try:
                sd = date.fromisoformat(d_str)
            except ValueError:
                continue
            w_idx = (sd - s_dt).days // 7 + 1
            k = f"W{w_idx}"
        if k in bucket_secs:
            bucket_secs[k] += dur
            bucket_game_secs[k][gid] += dur

    # Trim empty leading years in multi-year mode so we start at the first year with recorded playtime
    if mode == "year":
        while len(keys) > 1 and bucket_secs[keys[0]] == 0:
            keys.pop(0)

    total_bucket_secs = sum(bucket_secs[k] for k in keys)
    buckets: list[dict[str, Any]] = []
    for k in keys:
        sec = bucket_secs[k]
        hours = round(sec / 3600.0, 1)
        share_pct = round((sec / total_bucket_secs * 100.0), 1) if total_bucket_secs > 0 else 0.0
        top_game_id: int | None = None
        top_game_name = ""
        top_game_platform = ""
        top_game_hours = 0.0
        top_game_share = 0.0
        top_cov_path = ""
        top_cov_shot_id: int | None = None
        if bucket_game_secs[k]:
            top_gid, top_sec = max(bucket_game_secs[k].items(), key=lambda kv: kv[1])
            tg = game_map.get(top_gid, {})
            top_game_id = int(top_gid)
            top_game_name = tg.get("name", "")
            top_game_platform = tg.get("sub_platform") or tg.get("platform") or ""
            top_game_hours = round(top_sec / 3600.0, 1)
            top_game_share = round((top_sec / sec * 100.0), 1) if sec > 0 else 0.0
            top_cov_path, top_cov_shot_id = _resolve_game_cover(tg, fb_map.get(top_gid), prio)
        buckets.append(
            {
                "key": k,
                "label": labels[k],
                "seconds": sec,
                "hours": hours,
                "share_pct": share_pct,
                "top_game_id": top_game_id,
                "top_game_name": top_game_name,
                "top_game_platform": top_game_platform,
                "top_game_hours": top_game_hours,
                "top_game_share": top_game_share,
                "top_game_cover_path": top_cov_path,
                "top_game_cover_shot_id": top_cov_shot_id,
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
    all_games = db.list_games(slim=True)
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

        shot_stat_rows = conn.execute(
            f"""
            SELECT game_id,
                   COUNT(*) AS total_shots,
                   SUM(CASE WHEN is_highlight = 1 THEN 1 ELSE 0 END) AS total_highlights,
                   SUM(CASE WHEN is_ai_picked = 1 THEN 1 ELSE 0 END) AS total_ai_picked
            FROM screenshots
            WHERE captured_at >= ? AND captured_at <= ? AND {src_where}
            GROUP BY game_id
            """,
            [start_ts, end_ts, *src_params],
        ).fetchall()
        shot_stats = {
            "total_shots": 0,
            "total_highlights": 0,
            "total_ai_picked": 0,
        }
        for sr in shot_stat_rows:
            if hide_demos and is_demo_or_trial_game(str(game_map.get(int(sr["game_id"]), {}).get("name") or "")):
                continue
            shot_stats["total_shots"] += int(sr["total_shots"] or 0)
            shot_stats["total_highlights"] += int(sr["total_highlights"] or 0)
            shot_stats["total_ai_picked"] += int(sr["total_ai_picked"] or 0)

        top_shots_raw = conn.execute(
            f"""
            SELECT sc.*, g.name AS game_name
            FROM screenshots sc JOIN games g ON g.id = sc.game_id
            WHERE sc.captured_at >= ? AND sc.captured_at <= ? AND {sc_where}
            ORDER BY sc.is_highlight DESC, sc.is_ai_picked DESC, sc.captured_at DESC
            LIMIT 120
            """,
            [start_ts, end_ts, *sc_params],
        ).fetchall()
        # Interleave highlight photo wall round-robin across distinct games (max 3 per game, 1 per game per pass)
        # so both Story Mode (top 6) and PNG Export showcase maximum variety!
        cand_shots = [
            dict(r) for r in top_shots_raw
            if not (hide_demos and is_demo_or_trial_game(str(r["game_name"] or "")))
        ]
        by_game_q: dict[int, list[dict[str, Any]]] = defaultdict(list)
        game_order: list[int] = []
        for sh in cand_shots:
            sgid = int(sh["game_id"])
            if sgid not in by_game_q:
                game_order.append(sgid)
            by_game_q[sgid].append(sh)
        top_shots: list[dict[str, Any]] = []
        used_ids: set[int] = set()
        for rnd in range(3):
            for sgid in game_order:
                q = by_game_q[sgid]
                if rnd < len(q):
                    top_shots.append(q[rnd])
                    used_ids.add(int(q[rnd]["id"]))
                    if len(top_shots) >= 18:
                        break
            if len(top_shots) >= 18:
                break
        if len(top_shots) < 18:
            for sh in cand_shots:
                if int(sh["id"]) not in used_ids:
                    top_shots.append(sh)
                    if len(top_shots) >= 18:
                        break

        # Screenshot count per game in period (for Champion Spotlight & Most Photogenic award)
        shot_per_game_rows = conn.execute(
            f"""
            SELECT sc.game_id, COUNT(*) AS cnt
            FROM screenshots sc
            WHERE sc.captured_at >= ? AND sc.captured_at <= ? AND {sc_where}
            GROUP BY sc.game_id
            """,
            [start_ts, end_ts, *sc_params],
        ).fetchall()
        shots_per_game: dict[int, int] = {
            int(r["game_id"]): int(r["cnt"] or 0)
            for r in shot_per_game_rows
            if not (hide_demos and is_demo_or_trial_game(str(game_map.get(int(r["game_id"]), {}).get("name") or "")))
        }

        # Best fallback screenshot per game (window function fetches only 1 row per game instead of scanning all rows into Python)
        game_shot_rows = conn.execute(
            f"""
            SELECT id, game_id, file_path, external_path FROM (
                SELECT sc.id, sc.game_id, sc.file_path, sc.external_path,
                       ROW_NUMBER() OVER (
                           PARTITION BY sc.game_id
                           ORDER BY sc.is_highlight DESC, sc.is_ai_picked DESC, sc.captured_at DESC, sc.id DESC
                       ) AS rn
                FROM screenshots sc
                WHERE sc.captured_at >= ? AND sc.captured_at <= ? AND {sc_where}
            ) WHERE rn = 1
            """,
            [start_ts, end_ts, *sc_params],
        ).fetchall()
        fallback_shot_map: dict[int, dict[str, Any]] = {int(r["game_id"]): dict(r) for r in game_shot_rows}

        period_rev_rows = [
            r for r in conn.execute(
                """
                SELECT r.id, r.game_id, r.style, r.title, r.content, r.rating_suggested, r.created_at,
                       g.name AS game_name
                FROM reviews r JOIN games g ON g.id = r.game_id
                WHERE r.created_at >= ? AND r.created_at <= ?
                ORDER BY r.created_at DESC
                """,
                (start_ts, end_ts),
            ).fetchall()
            if not (hide_demos and is_demo_or_trial_game(str(r["game_name"] or "")))
        ]
        rev_count = len(period_rev_rows)

        # Previous period delta (apples-to-apples: sessions + platform_daily_plays + 100%-contained multi-platform games!)
        prev = _prev_bounds(pt, s_str, e_str)
        prev_games_count = 0
        prev_hours = 0.0
        prev_sessions_count = 0
        prev_shots_count = 0
        prev_top_game = ""
        if prev:
            p_start_ts = f"{prev[0]} 00:00:00"
            p_end_ts = f"{prev[1]} 23:59:59"
            p_sess_rows = conn.execute(
                f"""
                SELECT game_id, substr(started_at, 1, 10) AS d, COALESCE(SUM(duration_seconds), 0) AS sec, COUNT(*) AS cnt
                FROM sessions WHERE started_at >= ? AND started_at <= ? AND {src_where}
                GROUP BY game_id, d
                """,
                [p_start_ts, p_end_ts, *src_params],
            ).fetchall()
            prev_game_sec: dict[int, int] = defaultdict(int)
            prev_day_sec: dict[tuple[int, str], int] = defaultdict(int)
            for pr in p_sess_rows:
                pgid = int(pr["game_id"])
                if hide_demos and is_demo_or_trial_game(str(game_map.get(pgid, {}).get("name") or "")):
                    continue
                psec = int(pr["sec"] or 0)
                prev_game_sec[pgid] += psec
                prev_day_sec[(pgid, str(pr["d"] or ""))] += psec
                prev_sessions_count += int(pr["cnt"] or 0)
            p_pdp_rows = conn.execute(
                """
                SELECT game_id, play_date, COALESCE(SUM(seconds), 0) AS sec
                FROM platform_daily_plays
                WHERE play_date >= ? AND play_date <= ?
                GROUP BY game_id, play_date
                """,
                (prev[0], prev[1]),
            ).fetchall()
            for pr in p_pdp_rows:
                pgid = int(pr["game_id"])
                pg = game_map.get(pgid)
                if not pg or (hide_demos and is_demo_or_trial_game(str(pg.get("name") or ""))):
                    continue
                extra_p = max(0, int(pr["sec"] or 0) - prev_day_sec.get((pgid, str(pr["play_date"] or "")[:10]), 0))
                if extra_p > 0:
                    prev_game_sec[pgid] += extra_p
            # Include 100%-contained multi-platform games inside [prev[0], prev[1]] for true apples-to-apples YoY!
            prev_cross_gids: set[int] = set()
            prev_end_yr = int(prev[1][:4])
            for g in all_games:
                pgid = int(g["id"])
                if hide_demos and is_demo_or_trial_game(str(g.get("name") or "")):
                    continue
                eff_tot = int(g.get("total_seconds") or 0)
                if eff_tot < 60:
                    continue
                lp_d = str(g.get("last_played_at") or g.get("platform_last_played") or "")[:10]
                if not (len(lp_d) == 10 and prev[0] <= lp_d <= prev[1]):
                    continue
                fp_c = [str(g.get("platform_first_played") or "")[:10]]
                for ed in (g.get("editions") or []):
                    efp = str(ed.get("first_played") or "")[:10]
                    if len(efp) == 10:
                        fp_c.append(efp)
                fp_c = [x for x in fp_c if len(x) == 10]
                fp_d = min(fp_c) if fp_c else ""
                ry = g.get("release_year")
                rel_in = (
                    isinstance(ry, int)
                    and prev[0] <= f"{ry:04d}-01-01"
                    and ry <= prev_end_yr
                    and pt in ("year", "custom")
                )
                if (fp_d and prev[0] <= fp_d <= prev[1]) or (not fp_d and rel_in):
                    if eff_tot > prev_game_sec[pgid]:
                        prev_game_sec[pgid] = eff_tot
                else:
                    prev_cross_gids.add(pgid)
            prev_played_set = {gid for gid, sec in prev_game_sec.items() if sec > 0} | prev_cross_gids
            prev_games_count = len(prev_played_set)
            prev_hours = round(sum(prev_game_sec.values()) / 3600.0, 1)
            if prev_game_sec:
                best_pgid = max(prev_game_sec.items(), key=lambda kv: kv[1])[0]
                prev_top_game = str(game_map.get(best_pgid, {}).get("name") or "")
            p_shot_rows = conn.execute(
                f"SELECT game_id, COUNT(*) AS cnt FROM screenshots WHERE captured_at >= ? AND captured_at <= ? AND {src_where} GROUP BY game_id",
                [p_start_ts, p_end_ts, *src_params],
            ).fetchall()
            prev_shots_count = sum(
                int(pr["cnt"] or 0)
                for pr in p_shot_rows
                if not (hide_demos and is_demo_or_trial_game(str(game_map.get(int(pr["game_id"]), {}).get("name") or "")))
            )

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
    unattributed_bucket_sec = 0
    end_year = int(e_str[:4])

    for g in all_games:
        gid = int(g["id"])
        if hide_demos and is_demo_or_trial_game(str(g.get("name") or "")):
            continue
        eff_tot = int(g.get("total_seconds") or 0)
        if eff_tot < 60:
            continue

        # Gather earliest known first_played across game & editions
        fp_candidates = [str(g.get("platform_first_played") or "")[:10]]
        for ed in (g.get("editions") or []):
            efp = str(ed.get("first_played") or "")[:10]
            if len(efp) == 10:
                fp_candidates.append(efp)
        fp_candidates = [x for x in fp_candidates if len(x) == 10]
        fp_date = min(fp_candidates) if fp_candidates else ""
        lp_date = str(g.get("last_played_at") or g.get("platform_last_played") or "")[:10]
        ry = g.get("release_year")

        if pt == "all":
            existing_sec = per_game_sec[gid]
            if eff_tot > existing_sec:
                delta = eff_tot - existing_sec
                per_game_sec[gid] = eff_tot
                # Place into yearly buckets ONLY when the timeframe is genuinely localized
                # (same-year fp..lp, short cross-year span <= 180d, or release_year == last_played year).
                # Long multi-year games & Steam lifetime totals without first_played stay in total_hours
                # without fabricating fake single-year spikes!
                placed = False
                if len(fp_date) == 10 and len(lp_date) == 10:
                    try:
                        d1, d2 = date.fromisoformat(fp_date), date.fromisoformat(lp_date)
                        if fp_date[:4] == lp_date[:4] or abs((d2 - d1).days) <= 180:
                            bucket_events.extend(_spread_period_events(gid, delta, fp_date, lp_date, s_str, e_str))
                            placed = True
                    except Exception:
                        pass
                elif len(lp_date) == 10 and isinstance(ry, int) and str(ry) == lp_date[:4]:
                    bucket_events.append({"game_id": gid, "started_at": f"{lp_date} 12:00:00", "duration_seconds": delta})
                    placed = True
                if not placed:
                    unattributed_bucket_sec += delta
            continue

        if not (len(lp_date) == 10 and s_str <= lp_date <= e_str):
            continue

        released_in_window = (
            isinstance(ry, int)
            and s_str <= f"{ry:04d}-01-01"
            and ry <= end_year
            and pt in ("year", "custom")
        )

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
        cov_path, cov_shot_id = _resolve_game_cover(g, fallback_shot_map.get(gid), cov_prio)
        top_games.append(
            {
                "id": gid,
                "name": g["name"],
                "cover_path": cov_path,
                "cover_shot_id": cov_shot_id,
                "platform": g["platform"],
                "sub_platform": g.get("sub_platform") or "",
                "genres": g["genres"],
                "status": g["status"],
                "release_year": g["release_year"],
                "rating": g["rating"],
                "seconds": sec,
                "hours": round(sec / 3600.0, 1),
                "sessions": per_game_sess[gid],
                "screenshots": shots_per_game.get(gid, 0),
                "share_pct": round((sec / total_seconds * 100.0), 1) if total_seconds > 0 else 0.0,
                "is_first_time": gid in first_in_period_gids or (first_play_map.get(gid, "") >= start_ts and gid not in cross_period_active_gids),
            }
        )

    # Platform breakdown: split multi-platform merged games via platform_breakdown so shares match Dashboard!
    plat_sec: dict[str, int] = defaultdict(int)
    plat_sess: dict[str, int] = defaultdict(int)
    plat_games: dict[str, set[int]] = defaultdict(set)
    for gid, sec in per_game_sec.items():
        if sec <= 0:
            continue
        g = game_map.get(gid) or {}
        bd = [b for b in (g.get("platform_breakdown") or []) if int(b.get("seconds") or 0) > 0]
        if bd and len(bd) > 1:
            bd_tot = sum(int(b["seconds"]) for b in bd)
            rem = sec
            for idx_b, b in enumerate(bd):
                bp = str(b.get("platform") or g.get("platform") or "Windows")
                part = rem if idx_b == len(bd) - 1 else int(round(sec * int(b["seconds"]) / bd_tot))
                part = max(0, min(rem, part))
                rem -= part
                if part > 0:
                    plat_sec[bp] += part
                    plat_games[bp].add(gid)
            prim = str(g.get("platform") or bd[0].get("platform") or "Windows")
            plat_sess[prim] += per_game_sess[gid]
        else:
            plat = str((bd[0].get("platform") if bd else None) or g.get("platform") or "Windows")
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

    # Time buckets (months / weeks / days) with top game cover per bucket
    bucket_title, buckets = _build_time_buckets(
        pt, s_str, e_str, bucket_events, game_map,
        fallback_shot_map=fallback_shot_map, cov_prio=cov_prio,
    )
    peak_bucket = next((b for b in buckets if b["is_peak"]), None)

    # --- 1. Champion Spotlight (Top #1 Game Deep Card) ---
    champion: dict[str, Any] | None = None
    if top_games:
        c0 = top_games[0]
        cg = game_map.get(c0["id"], {})
        c_sess_dates = [
            str(s.get("started_at") or "")[:10]
            for s in sessions
            if int(s["game_id"]) == c0["id"] and len(str(s.get("started_at") or "")) >= 10
        ]
        fp_cands = [
            str(cg.get("platform_first_played") or "")[:10],
            *(str(ed.get("first_played") or "")[:10] for ed in (cg.get("editions") or [])),
            *(c_sess_dates[:1]),
        ]
        fp_cands = [x for x in fp_cands if len(x) == 10]
        lp_cands = [
            str(cg.get("platform_last_played") or "")[:10],
            str(cg.get("last_played_at") or "")[:10],
            *(c_sess_dates[-1:]),
        ]
        lp_cands = [x for x in lp_cands if len(x) == 10]
        champion = {
            **c0,
            "first_played": min(fp_cands) if fp_cands else "",
            "last_played": max(lp_cands) if lp_cands else "",
            "achievements_unlocked": int(cg.get("achievements_unlocked") or 0),
            "achievements_total": int(cg.get("achievements_total") or 0),
            "notes": str(cg.get("notes") or "")[:120],
        }

    # --- 2. Period Awards Ceremony (up to 6 data-backed fun awards) ---
    period_prefix_map = {"week": "本周", "month": "本月", "quarter": "本季", "year": "年度", "all": "全史", "custom": "本期"}
    p_pfx = period_prefix_map.get(pt, "本阶段")
    awards: list[dict[str, Any]] = []
    if top_games:
        c0 = top_games[0]
        awards.append(
            {
                "id": "most_played",
                "badge": f"👑 {p_pfx}肝帝王",
                "title": "时间黑洞本命作",
                "game_id": c0["id"],
                "game_name": c0["name"],
                "metric": f"{c0['hours']}h · 占 {c0['share_pct']}%",
                "subtitle": f"{p_pfx}投入最深的游戏（{c0['sub_platform'] or c0['platform']}）",
                "cover_path": c0["cover_path"],
                "cover_shot_id": c0["cover_shot_id"],
                "accent": "#f59e0b",
            }
        )

    # Peak Day (combining real local sessions + authentic daily platform logs)
    day_totals: dict[str, int] = defaultdict(int)
    day_game_sec: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for (gid, d_str), sec in local_day_sec.items():
        if sec > 0:
            day_totals[d_str] += sec
            day_game_sec[d_str][gid] += sec
    for (gid, d_str), d_sec in daily_agg.items():
        extra = max(0, d_sec - local_day_sec.get((gid, d_str), 0))
        if extra > 0:
            day_totals[d_str] += extra
            day_game_sec[d_str][gid] += extra
    if day_totals:
        best_day, best_day_sec = max(day_totals.items(), key=lambda kv: kv[1])
        if best_day_sec >= 600:
            bd_gid = max(day_game_sec[best_day].items(), key=lambda kv: kv[1])[0]
            bd_g = game_map.get(bd_gid, {})
            bd_cov, bd_sid = _resolve_game_cover(bd_g, fallback_shot_map.get(bd_gid), cov_prio)
            awards.append(
                {
                    "id": "peak_day",
                    "badge": "🔥 最燃爆肝日",
                    "title": f"{best_day} 狂飙纪录",
                    "game_id": bd_gid,
                    "game_name": bd_g.get("name", ""),
                    "metric": f"{round(best_day_sec / 3600.0, 1)}h 单日峰值",
                    "subtitle": f"当天主打《{bd_g.get('name', '未知游戏')}》",
                    "cover_path": bd_cov,
                    "cover_shot_id": bd_sid,
                    "accent": "#ef4444",
                }
            )

    # Night Owl (23:00–04:59 local sessions) OR Marathon Longest Session
    night_game_sec: dict[int, int] = defaultdict(int)
    night_game_cnt: dict[int, int] = defaultdict(int)
    longest_sess_obj: dict[str, Any] | None = None
    for s in sessions:
        dur = int(s.get("duration_seconds") or 0)
        if longest_sess_obj is None or dur > int(longest_sess_obj.get("duration_seconds") or 0):
            longest_sess_obj = s
        st = str(s.get("started_at") or "")
        if len(st) >= 13 and st[11:13].isdigit():
            hr = int(st[11:13])
            if hr >= 23 or hr < 5:
                gid = int(s["game_id"])
                night_game_sec[gid] += max(dur, 60)
                night_game_cnt[gid] += 1
    if night_game_sec:
        no_gid, no_sec = max(night_game_sec.items(), key=lambda kv: kv[1])
        no_g = game_map.get(no_gid, {})
        no_cov, no_sid = _resolve_game_cover(no_g, fallback_shot_map.get(no_gid), cov_prio)
        awards.append(
            {
                "id": "night_owl",
                "badge": "🌙 深夜修仙奖",
                "title": "凌晨两点还在肝",
                "game_id": no_gid,
                "game_name": no_g.get("name", ""),
                "metric": f"{night_game_cnt[no_gid]} 次深夜 · {round(no_sec / 3600.0, 1)}h",
                "subtitle": "23:00-05:00 陪伴你最久的灵魂搭档",
                "cover_path": no_cov,
                "cover_shot_id": no_sid,
                "accent": "#8b5cf6",
            }
        )
    elif longest_sess_obj and int(longest_sess_obj.get("duration_seconds") or 0) >= 1800:
        ls_gid = int(longest_sess_obj["game_id"])
        ls_g = game_map.get(ls_gid, {})
        ls_cov, ls_sid = _resolve_game_cover(ls_g, fallback_shot_map.get(ls_gid), cov_prio)
        awards.append(
            {
                "id": "marathon",
                "badge": "⏱ 马拉松耐力王",
                "title": "一口气沉浸最长",
                "game_id": ls_gid,
                "game_name": ls_g.get("name", ""),
                "metric": f"单次 {round(int(longest_sess_obj['duration_seconds']) / 3600.0, 1)}h",
                "subtitle": f"记录于 {str(longest_sess_obj.get('started_at') or '')[:10]}",
                "cover_path": ls_cov,
                "cover_shot_id": ls_sid,
                "accent": "#8b5cf6",
            }
        )

    # Biggest New Pit (First-time game with most hours, preferring distinct from #1 if possible)
    new_candidates = [g for g in top_games if g.get("is_first_time") and g["hours"] > 0]
    if new_candidates:
        pick_new = next((g for g in new_candidates if not top_games or g["id"] != top_games[0]["id"]), new_candidates[0])
        awards.append(
            {
                "id": "biggest_new",
                "badge": "🌱 最佳入坑黑马",
                "title": "本阶段最上头新坑",
                "game_id": pick_new["id"],
                "game_name": pick_new["name"],
                "metric": f"{pick_new['hours']}h · 首次相遇",
                "subtitle": f"一开坑便停不下来（{pick_new['sub_platform'] or pick_new['platform']}）",
                "cover_path": pick_new["cover_path"],
                "cover_shot_id": pick_new["cover_shot_id"],
                "accent": "#10b981",
            }
        )

    # Nostalgic Return / Classic Archaeology (oldest release_year played in period)
    dated_played = [
        g for g in top_games
        if isinstance(g.get("release_year"), int) and 1975 <= g["release_year"] <= ref_year - 5
    ]
    if dated_played:
        oldest_g = min(dated_played, key=lambda x: (x["release_year"], -x["seconds"]))
        age = max(1, ref_year - int(oldest_g["release_year"]))
        awards.append(
            {
                "id": "nostalgic_return",
                "badge": "🕰 时光考古之星",
                "title": f"跨越 {age} 年的经典",
                "game_id": oldest_g["id"],
                "game_name": oldest_g["name"],
                "metric": f"{oldest_g['release_year']} 年发售 · {oldest_g['hours']}h",
                "subtitle": "好游戏永不过时，经典依然耐玩",
                "cover_path": oldest_g["cover_path"],
                "cover_shot_id": oldest_g["cover_shot_id"],
                "accent": "#06b6d4",
            }
        )

    # Most Photogenic Game (most screenshots in period)
    if shots_per_game:
        ph_gid, ph_cnt = max(shots_per_game.items(), key=lambda kv: kv[1])
        ph_g = game_map.get(ph_gid)
        if ph_g and ph_cnt >= 2:
            ph_cov, ph_sid = _resolve_game_cover(ph_g, fallback_shot_map.get(ph_gid), cov_prio)
            awards.append(
                {
                    "id": "most_photogenic",
                    "badge": "📸 最佳摄影奖",
                    "title": "快门按到停不下来",
                    "game_id": ph_gid,
                    "game_name": ph_g["name"],
                    "metric": f"{ph_cnt} 张珍藏瞬间",
                    "subtitle": "本阶段贡献最多精美画面的作品",
                    "cover_path": ph_cov,
                    "cover_shot_id": ph_sid,
                    "accent": "#ec4899",
                }
            )

    # --- 3. 24-Hour Chronotype & Weekday Rhythm ---
    hourly_sec = [0] * 24
    weekday_sec = [0] * 7  # 0=Mon .. 6=Sun
    chrono_samples = 0
    for s in sessions:
        st = str(s.get("started_at") or "")
        dur = max(60, int(s.get("duration_seconds") or 0))
        if len(st) >= 13 and st[11:13].isdigit():
            hr = int(st[11:13])
            if 0 <= hr <= 23:
                hourly_sec[hr] += dur
                chrono_samples += 1
        if len(st) >= 10:
            try:
                wd = date.fromisoformat(st[:10]).weekday()
                weekday_sec[wd] += dur
            except Exception:
                pass
    # Also incorporate authentic daily platform play dates into weekday distribution
    for (gid, d_str), d_sec in daily_agg.items():
        extra = max(0, d_sec - local_day_sec.get((gid, d_str), 0))
        if extra > 0:
            try:
                weekday_sec[date.fromisoformat(d_str).weekday()] += extra
            except Exception:
                pass

    band_defs = [
        ("morning", "晨光早鸟", "06:00-11:59", "🌅", range(6, 12)),
        ("afternoon", "午后漫游", "12:00-17:59", "☀️", range(12, 18)),
        ("evening", "黄金晚间", "18:00-22:59", "🌆", range(18, 23)),
        ("night", "深夜修仙", "23:00-05:59", "🌙", [23, 0, 1, 2, 3, 4, 5]),
    ]
    tot_hr_sec = sum(hourly_sec)
    bands = []
    for bid, blbl, brng, bico, hrs in band_defs:
        bsec = sum(hourly_sec[h] for h in hrs)
        bands.append(
            {
                "id": bid,
                "label": blbl,
                "range": brng,
                "icon": bico,
                "hours": round(bsec / 3600.0, 1),
                "pct": round(bsec / tot_hr_sec * 100.0, 1) if tot_hr_sec > 0 else 0.0,
            }
        )
    top_band = max(bands, key=lambda b: b["pct"]) if tot_hr_sec > 0 else None
    chrono_titles = {
        "morning": ("晨光早鸟型玩家", "趁世界还没醒来，先推两关开启元气一天"),
        "afternoon": ("午后漫游型玩家", "阳光正好，泡杯饮品慢慢探索游戏世界"),
        "evening": ("黄金晚间档玩家", "忙完一天后的快乐时光，全都留给了屏幕"),
        "night": ("深夜修仙型玩家", "夜深人静才是手感巅峰，再来一局就睡！"),
    }
    if top_band:
        c_title, c_sum = chrono_titles[top_band["id"]]
        c_icon = top_band["icon"]
    else:
        c_title, c_sum, c_icon = "全天候自由玩家", "本阶段以云端跨平台同步记录为主，暂无本地精确时段分布", "🎮"

    wd_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    tot_wd_sec = sum(weekday_sec)
    max_wd_sec = max(weekday_sec) if tot_wd_sec > 0 else 0
    weekdays = [
        {
            "day": i,
            "label": wd_names[i],
            "hours": round(weekday_sec[i] / 3600.0, 1),
            "pct": round(weekday_sec[i] / tot_wd_sec * 100.0, 1) if tot_wd_sec > 0 else 0.0,
            "is_peak": tot_wd_sec > 0 and weekday_sec[i] == max_wd_sec,
        }
        for i in range(7)
    ]
    weekend_pct = round((weekday_sec[5] + weekday_sec[6]) / tot_wd_sec * 100.0, 1) if tot_wd_sec > 0 else 0.0
    chronotype = {
        "label": c_title,
        "icon": c_icon,
        "summary": c_sum,
        "bands": bands,
        "hourly": [round(x / 3600.0, 2) for x in hourly_sec],
        "weekdays": weekdays,
        "weekend_pct": weekend_pct,
        "sample_sessions": chrono_samples,
    }

    # --- 4. Cross-Platform Camp Breakdown (derived from accurately split plat_sec/plat_games!) ---
    camp_meta = {
        "steam": ("Steam", "💨", "#1a9fff"),
        "nintendo": ("任天堂阵营", "🔴", "#ef4444"),
        "playstation": ("PlayStation", "🔷", "#2563eb"),
        "xbox": ("Xbox / XGP", "🟢", "#16a34a"),
        "retro": ("复古模拟器", "👾", "#9333ea"),
        "pc_other": ("其它 PC / 平台", "🖥️", "#f59e0b"),
    }
    camp_sec: dict[str, int] = defaultdict(int)
    camp_games: dict[str, set[int]] = defaultdict(set)
    for plat, sec in plat_sec.items():
        if sec <= 0:
            continue
        p_low = str(plat or "Windows").lower()
        if "steam" in p_low:
            ck = "steam"
        elif any(k in p_low for k in ("switch", "ns", "nintendo", "3ds", "nds", "wii", "gba", "gb")):
            ck = "nintendo"
        elif any(k in p_low for k in ("playstation", "ps5", "ps4", "ps3", "ps2", "ps1", "psp", "psv")):
            ck = "playstation"
        elif "xbox" in p_low or "xgp" in p_low:
            ck = "xbox"
        elif "模拟" in p_low or "emu" in p_low or "retro" in p_low or "掌机实机" in p_low:
            ck = "retro"
        else:
            ck = "pc_other"
        camp_sec[ck] += sec
        camp_games[ck] |= plat_games[plat]

    camp_breakdown = []
    for ck, sec in sorted(camp_sec.items(), key=lambda kv: kv[1], reverse=True):
        cname, cico, ccol = camp_meta[ck]
        camp_breakdown.append(
            {
                "id": ck,
                "name": cname,
                "icon": cico,
                "color": ccol,
                "hours": round(sec / 3600.0, 1),
                "games": len(camp_games[ck]),
                "share_pct": round(sec / total_seconds * 100.0, 1) if total_seconds > 0 else 0.0,
            }
        )

    # --- 5. Period Reviews & AI Adventure Logs Highlights ---
    period_reviews = []
    for rr in period_rev_rows[:6]:
        rg = game_map.get(int(rr["game_id"]), {})
        rcov, rsid = _resolve_game_cover(rg, fallback_shot_map.get(int(rr["game_id"])), cov_prio)
        plain = " ".join(str(rr["content"] or "").replace("#", "").replace("*", "").split())
        period_reviews.append(
            {
                "id": int(rr["id"]),
                "game_id": int(rr["game_id"]),
                "game_name": rr["game_name"],
                "style": rr["style"],
                "title": rr["title"] or f"《{rr['game_name']}》评测",
                "excerpt": plain[:140] + ("…" if len(plain) > 140 else ""),
                "rating": rr["rating_suggested"],
                "created_at": str(rr["created_at"] or "")[:10],
                "cover_path": rcov,
                "cover_shot_id": rsid,
            }
        )

    period_ai_logs = []
    for s in sorted(sessions, key=lambda x: str(x.get("started_at") or ""), reverse=True):
        if s.get("ai_status") == "done" and (s.get("ai_summary") or "").strip():
            gid = int(s["game_id"])
            lg = game_map.get(gid, {})
            lcov, lsid = _resolve_game_cover(lg, fallback_shot_map.get(gid), cov_prio)
            txt = " ".join(str(s["ai_summary"]).replace("#", "").replace("*", "").split())
            period_ai_logs.append(
                {
                    "id": int(s["id"]),
                    "game_id": gid,
                    "game_name": lg.get("name", "未知游戏"),
                    "started_at": str(s.get("started_at") or "")[:16],
                    "hours": round(int(s.get("duration_seconds") or 0) / 3600.0, 1),
                    "ai_title": str(s.get("ai_title") or "").strip() or f"《{lg.get('name', '')}》冒险记录",
                    "excerpt": txt[:130] + ("…" if len(txt) > 130 else ""),
                    "cover_path": lcov,
                    "cover_shot_id": lsid,
                }
            )
            if len(period_ai_logs) >= 6:
                break

    # --- 6. YoY / Previous Period Deep Comparison ---
    shots_now = int(shot_stats["total_shots"] or 0)
    hours_delta = round(total_hours - prev_hours, 1) if prev else 0.0
    hours_pct_change = (
        round(((total_hours - prev_hours) / prev_hours) * 100.0, 1)
        if (prev and prev_hours > 0)
        else None
    )
    yoy_comparison = {
        "available": prev is not None,
        "prev_range": f"{prev[0]} 至 {prev[1]}" if prev else "",
        "hours_now": total_hours,
        "hours_prev": prev_hours,
        "hours_delta": hours_delta,
        "hours_pct_change": hours_pct_change,
        "games_now": games_played,
        "games_prev": prev_games_count,
        "games_delta": games_played - prev_games_count if prev else 0,
        "shots_now": shots_now,
        "shots_prev": prev_shots_count,
        "shots_delta": shots_now - prev_shots_count if prev else 0,
        "sessions_now": total_sessions,
        "sessions_prev": prev_sessions_count,
        "sessions_delta": total_sessions - prev_sessions_count if prev else 0,
        "prev_top_game": prev_top_game,
    }

    # --- 7. Default Data-Driven Keywords & Persona Title (used before AI generation) ---
    default_keywords: list[str] = []
    if camp_breakdown:
        default_keywords.append(f"{camp_breakdown[0]['name']}主力")
    real_genre = next((r for r in genre_radar if r["hours"] > 0 and r["genre"] != "综合冒险"), None)
    if real_genre:
        default_keywords.append(f"{real_genre['genre']}控")
    elif genre_radar and genre_radar[0]["hours"] > 0:
        default_keywords.append(f"{genre_radar[0]['genre']}控")
    if release_eras["classic_pct"] >= 35:
        default_keywords.append("复古考古派")
    elif release_eras["new_pct"] >= 40:
        default_keywords.append("新作尝鲜党")
    elif perfect_count >= 1:
        default_keywords.append("白金猎人")
    elif top_band and top_band["id"] == "night":
        default_keywords.append("深夜修仙党")
    else:
        default_keywords.append("多世界旅人")
    if games_played >= 30 and len(default_keywords) < 3:
        default_keywords.append("百游收藏家")
    default_keywords = default_keywords[:3]

    if len(camp_breakdown) >= 4:
        default_persona = "全世代次元旅人"
    elif top_games and top_games[0]["share_pct"] >= 40:
        default_persona = "极致力作专精者"
    elif release_eras["classic_pct"] >= 40:
        default_persona = "时光考古鉴赏家"
    elif perfect_count >= 2:
        default_persona = "白金奖杯收割机"
    else:
        default_persona = "跨界冒险收藏家"

    story_moments, memory_notes = _build_story_moments(
        sessions=sessions,
        game_map=game_map,
        top_games=top_games,
        fallback_shot_map=fallback_shot_map,
        cov_prio=cov_prio,
        top_shots=top_shots,
    )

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
        "hours_delta": hours_delta,
        "has_prev": prev is not None,
        "first_time_games": first_time_games,
        "completed_count": completed_count,
        "perfect_count": perfect_count,
        "achievements_unlocked": achievements_unlocked,
        "rare_achievements": rare_achievements,
        "screenshots_count": shots_now,
        "highlights_count": int(shot_stats["total_highlights"] or 0),
        "ai_picked_count": int(shot_stats["total_ai_picked"] or 0),
        "ai_logs_count": ai_logs_count,
        "reviews_count": int(rev_count or 0),
        "longest_session_hours": round(longest_session_sec / 3600.0, 1),
        "top_games": top_games[:12],
        "champion": champion,
        "awards": awards,
        "chronotype": chronotype,
        "camp_breakdown": camp_breakdown,
        "period_reviews": period_reviews,
        "period_ai_logs": period_ai_logs,
        "yoy_comparison": yoy_comparison,
        "default_keywords": default_keywords,
        "default_persona": default_persona,
        "platforms": platforms,
        "genre_radar": genre_radar,
        "release_eras": release_eras,
        "bucket_title": bucket_title,
        "buckets": buckets,
        "buckets_placed_hours": round(sum(b["seconds"] for b in buckets) / 3600.0, 1),
        "buckets_unattributed_hours": round(unattributed_bucket_sec / 3600.0, 1),
        "peak_bucket": peak_bucket,
        "highlight_shots": [dict(s) for s in top_shots],
        "story_moments": story_moments,
        "memory_notes": memory_notes,
        "active_source_ids": active_src_ids,
        "active_source_labels": active_src_labels,
    }
    result["default_quote"] = _fallback_quote(result)
    return result


def _parse_dt(raw: Any) -> datetime | None:
    s = str(raw or "").strip().replace("T", " ")[:19]
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16)):
        if len(s) < n:
            continue
        try:
            return datetime.strptime(s[:n], fmt)
        except Exception:
            continue
    return None


_COZY_GENRE_KW = ("模拟", "经营", "解谜", "休闲", "派对", "养成", "音乐", "卡牌", "童趣", "平台跳跃", "农场", "生活")
_INTENSE_GENRE_KW = ("动作", "射击", "格斗", "恐怖", "生存", "魂", "刷宝", "电竞", "moba", "竞技", "犯罪", "战争")


def _genre_mood(genres: Any) -> int:
    """Return -1 for cozy, +1 for intense, 0 for neutral based on genre keywords."""
    txt = " ".join(str(x) for x in (genres or [])).lower()
    cozy = any(k in txt for k in _COZY_GENRE_KW)
    intense = any(k in txt for k in _INTENSE_GENRE_KW)
    if intense and not cozy:
        return 1
    if cozy and not intense:
        return -1
    return 0


def _build_story_moments(
    sessions: list[dict[str, Any]],
    game_map: dict[int, dict[str, Any]],
    top_games: list[dict[str, Any]],
    fallback_shot_map: dict[int, Any],
    cov_prio: list[str],
    top_shots: list[Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Mine dramatic, personal story slices (latest night, taste contrast, era span, streak) + real player notes."""
    moments: list[dict[str, Any]] = []
    _auto_note_re = ("来自历史目录", "来自目录", "录像解析", "截图目录", "导入", "同步自", "云端同步", "校准", "自动追踪", "自动截图", "手动补录", "Game Bar", "高光抓拍", ".mp4", ".webm", ".mkv")

    def _is_real_note(t: str) -> bool:
        return len(t) >= 4 and not any(k in t for k in _auto_note_re)

    def _cover(gid: int) -> tuple[str, int | None]:
        g = game_map.get(gid) or {}
        return _resolve_game_cover(g, fallback_shot_map.get(gid), cov_prio)

    # 1. 最上头的一晚: session ending deepest into the night (00:00-05:59), else the longest single session
    best_night: tuple[float, dict[str, Any], datetime, datetime] | None = None
    best_long: tuple[int, dict[str, Any], datetime, datetime] | None = None
    for s in sessions:
        dur = int(s.get("duration_seconds") or 0)
        if dur < 20 * 60:
            continue
        st = _parse_dt(s.get("started_at"))
        if not st:
            continue
        en = _parse_dt(s.get("ended_at")) or (st + timedelta(seconds=dur))
        if best_long is None or dur > best_long[0]:
            best_long = (dur, s, st, en)
        end_h = en.hour + en.minute / 60.0
        if en.date() > st.date() or end_h < 6.0 or st.hour >= 23:
            # Map clock time onto a continuous "night depth" scale: 18:00 -> 18 ... 23:59 -> 24, 03:00 -> 27
            lateness = end_h + 24.0 if end_h < 12.0 else end_h
            if best_night is None or lateness > best_night[0]:
                best_night = (lateness, s, st, en)
    chosen: tuple[Any, dict[str, Any], datetime, datetime] | None = best_night or best_long
    if chosen:
        _, s_obj, st, en = chosen
        gid = int(s_obj["game_id"])
        g = game_map.get(gid) or {}
        cov, sid = _cover(gid)
        shot_id: int | None = None
        try:
            with db.get_db() as conn:
                row = conn.execute(
                    "SELECT id FROM screenshots WHERE session_id = ? ORDER BY is_highlight DESC, is_ai_picked DESC, captured_at DESC LIMIT 1",
                    [int(s_obj["id"])],
                ).fetchone()
                if row:
                    shot_id = int(row["id"])
        except Exception:
            shot_id = None
        dur_h = round(int(s_obj.get("duration_seconds") or 0) / 3600.0, 1)
        is_night = best_night is not None
        moments.append({
            "id": "latest_night" if is_night else "marathon",
            "kicker": "最上头的一晚" if is_night else "最长的一口气",
            "game_id": gid,
            "game_name": g.get("name", ""),
            "date": st.strftime("%Y-%m-%d"),
            "start_time": st.strftime("%H:%M"),
            "end_time": en.strftime("%H:%M"),
            "hours": dur_h,
            "headline": (
                f"{st.month} 月 {st.day} 日 {en.strftime('%H:%M')}，你还在《{g.get('name', '')}》里不肯睡"
                if is_night
                else f"{st.month} 月 {st.day} 日，你在《{g.get('name', '')}》里一口气待了 {dur_h} 小时"
            ),
            "cover_path": cov,
            "cover_shot_id": sid,
            "shot_id": shot_id,
            "note": (lambda t: t if _is_real_note(t) else "")(" ".join(str(s_obj.get("user_note") or "").split())[:80]),
        })

    # 2. 口味反差萌: most contrasting pair among top played games
    cands = [g for g in top_games[:10] if float(g.get("hours") or 0) >= 1.0]
    best_pair: tuple[float, dict[str, Any], dict[str, Any]] | None = None
    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            a, b = cands[i], cands[j]
            ga = {str(x) for x in (a.get("genres") or [])}
            gb = {str(x) for x in (b.get("genres") or [])}
            union = ga | gb
            jacc = (len(ga & gb) / len(union)) if union else 1.0
            mood_gap = abs(_genre_mood(a.get("genres")) - _genre_mood(b.get("genres"))) / 2.0
            ya, yb = a.get("release_year"), b.get("release_year")
            year_gap = min(1.0, abs(int(ya) - int(yb)) / 20.0) if isinstance(ya, int) and isinstance(yb, int) else 0.0
            score = (1.0 - jacc) * 0.8 + mood_gap * 1.4 + year_gap * 0.5
            if best_pair is None or score > best_pair[0]:
                best_pair = (score, a, b)
    if best_pair and best_pair[0] >= 1.2:
        _, a, b = best_pair
        ma, mb = _genre_mood(a.get("genres")), _genre_mood(b.get("genres"))
        if ma > mb:
            a, b = b, a
            ma, mb = mb, ma
        if ma < 0 and mb > 0:
            tc_head = f"一边在《{a['name']}》里慢慢来，一边在《{b['name']}》里杀红了眼"
        elif mb > 0:
            tc_head = f"一边沉浸在《{a['name']}》的世界，一边在《{b['name']}》里肾上腺素飙升"
        elif ma < 0:
            tc_head = f"一边在《{a['name']}》里松弛漫游，一边在《{b['name']}》里全情投入"
        else:
            tc_head = f"从《{a['name']}》切到《{b['name']}》，你的口味跨度直接拉满"
        moments.append({
            "id": "taste_contrast",
            "kicker": "口味反差萌",
            "headline": tc_head,
            "games": [
                {"id": a["id"], "name": a["name"], "hours": a["hours"], "genres": list(a.get("genres") or [])[:2],
                 "cover_path": a["cover_path"], "cover_shot_id": a["cover_shot_id"]},
                {"id": b["id"], "name": b["name"], "hours": b["hours"], "genres": list(b.get("genres") or [])[:2],
                 "cover_path": b["cover_path"], "cover_shot_id": b["cover_shot_id"]},
            ],
        })

    # 3. 时空穿越跨度: oldest vs newest release year actually played
    dated = [g for g in top_games if isinstance(g.get("release_year"), int) and 1975 <= g["release_year"] <= 2100 and float(g.get("hours") or 0) >= 0.3]
    if len(dated) >= 2:
        old_g = min(dated, key=lambda x: (x["release_year"], -x["seconds"]))
        new_g = max(dated, key=lambda x: (x["release_year"], x["seconds"]))
        span = int(new_g["release_year"]) - int(old_g["release_year"])
        if span >= 5 and old_g["id"] != new_g["id"]:
            moments.append({
                "id": "era_span",
                "kicker": "时空穿越",
                "headline": f"从 {old_g['release_year']} 到 {new_g['release_year']}，你在 {span} 年的游戏史里来回穿梭",
                "span_years": span,
                "games": [
                    {"id": old_g["id"], "name": old_g["name"], "year": old_g["release_year"], "hours": old_g["hours"],
                     "cover_path": old_g["cover_path"], "cover_shot_id": old_g["cover_shot_id"]},
                    {"id": new_g["id"], "name": new_g["name"], "year": new_g["release_year"], "hours": new_g["hours"],
                     "cover_path": new_g["cover_path"], "cover_shot_id": new_g["cover_shot_id"]},
                ],
            })

    # 4. 连续打卡: longest consecutive-day streak with locally recorded sessions
    day_game_sec: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for s in sessions:
        d_str = str(s.get("started_at") or "")[:10]
        if len(d_str) == 10:
            day_game_sec[d_str][int(s["game_id"])] += int(s.get("duration_seconds") or 0)
    days_sorted: list[date] = []
    for d_str in day_game_sec:
        try:
            days_sorted.append(date.fromisoformat(d_str))
        except Exception:
            pass
    days_sorted.sort()
    best_run: tuple[int, date, date] | None = None
    run_start: date | None = None
    prev_d: date | None = None
    for d in days_sorted:
        if prev_d is not None and (d - prev_d).days == 1:
            pass
        else:
            run_start = d
        prev_d = d
        if run_start is not None:
            length = (d - run_start).days + 1
            if best_run is None or length > best_run[0]:
                best_run = (length, run_start, d)
    if best_run and best_run[0] >= 3:
        length, rs, re_ = best_run
        agg: dict[int, int] = defaultdict(int)
        cur = rs
        while cur <= re_:
            for gid, sec in day_game_sec.get(cur.isoformat(), {}).items():
                agg[gid] += sec
            cur += timedelta(days=1)
        main_gid = max(agg.items(), key=lambda kv: kv[1])[0] if agg else 0
        mg = game_map.get(main_gid) or {}
        cov, sid = _cover(main_gid) if main_gid else ("", None)
        moments.append({
            "id": "streak",
            "kicker": "连续打卡",
            "headline": f"连续 {length} 天没断过，主角是《{mg.get('name', '')}》",
            "days": length,
            "start": rs.isoformat(),
            "end": re_.isoformat(),
            "game_id": main_gid,
            "game_name": mg.get("name", ""),
            "cover_path": cov,
            "cover_shot_id": sid,
        })

    # Real player memory notes (session notes + screenshot captions) for de-templated AI writing
    notes: list[dict[str, Any]] = []
    seen_txt: set[str] = set()
    for s in sorted(sessions, key=lambda x: int(x.get("duration_seconds") or 0), reverse=True):
        txt = " ".join(str(s.get("user_note") or "").split())
        if _is_real_note(txt) and txt not in seen_txt:
            seen_txt.add(txt)
            g = game_map.get(int(s["game_id"])) or {}
            notes.append({"game_name": g.get("name", ""), "date": str(s.get("started_at") or "")[:10], "text": txt[:90], "kind": "note"})
        if len(notes) >= 6:
            break
    for sh in top_shots:
        shd = dict(sh)
        cap = " ".join(str(shd.get("caption") or "").split())
        if _is_real_note(cap) and cap not in seen_txt:
            seen_txt.add(cap)
            notes.append({"game_name": shd.get("game_name", ""), "date": str(shd.get("captured_at") or "")[:10], "text": cap[:90], "kind": "caption"})
        if len(notes) >= 10:
            break
    return moments, notes


def get_year_heatmap(year: int | None = None) -> dict[str, Any]:
    """Daily playtime seconds for a full year (GitHub-style dashboard heatmap), deduplicated per (game_id, day)."""
    yr = max(1970, min(2100, int(year or date.today().year)))
    start_ts = f"{yr}-01-01 00:00:00"
    end_ts = f"{yr}-12-31 23:59:59"
    hide_demos = bool(db.get_all_settings().get("hide_demo_games", True))
    with db.get_db() as conn:
        demo_ids: set[int] = set()
        if hide_demos:
            for gr in conn.execute("SELECT id, name FROM games").fetchall():
                if is_demo_or_trial_game(str(gr["name"] or "")):
                    demo_ids.add(int(gr["id"]))
        sess_rows = conn.execute(
            """
            SELECT game_id,
                   substr(started_at, 1, 10) AS day,
                   COALESCE(SUM(duration_seconds), 0) AS seconds,
                   COUNT(*) AS sessions
            FROM sessions
            WHERE started_at >= ? AND started_at <= ?
            GROUP BY game_id, day
            """,
            (start_ts, end_ts),
        ).fetchall()
        pdp_rows = conn.execute(
            """
            SELECT game_id, play_date AS day, COALESCE(SUM(seconds), 0) AS seconds, COUNT(*) AS entries
            FROM platform_daily_plays
            WHERE play_date >= ? AND play_date <= ?
            GROUP BY game_id, play_date
            """,
            (f"{yr}-01-01", f"{yr}-12-31"),
        ).fetchall()
        yr_rows = conn.execute(
            """
            SELECT DISTINCT CAST(substr(started_at, 1, 4) AS INTEGER) AS y FROM sessions WHERE length(started_at) >= 4
            UNION
            SELECT DISTINCT CAST(substr(play_date, 1, 4) AS INTEGER) AS y FROM platform_daily_plays WHERE length(play_date) >= 4 AND seconds > 0
            ORDER BY y DESC
            """
        ).fetchall()

    days: dict[str, dict[str, int]] = {}
    local_gd: dict[tuple[int, str], int] = defaultdict(int)
    for r in sess_rows:
        gid = int(r["game_id"])
        if gid in demo_ids:
            continue
        d = str(r["day"] or "")
        if len(d) != 10:
            continue
        sec = int(r["seconds"] or 0)
        cnt = int(r["sessions"] or 0)
        local_gd[(gid, d)] += sec
        slot = days.setdefault(d, {"seconds": 0, "sessions": 0})
        slot["seconds"] += sec
        slot["sessions"] += cnt

    for pr in pdp_rows:
        gid = int(pr["game_id"])
        if gid in demo_ids:
            continue
        d = str(pr["day"] or "")
        if len(d) != 10:
            continue
        psec = int(pr["seconds"] or 0)
        if psec <= 0:
            continue
        extra = max(0, psec - local_gd.get((gid, d), 0))
        if extra > 0:
            slot = days.setdefault(d, {"seconds": 0, "sessions": 0})
            slot["seconds"] += extra
            if local_gd.get((gid, d), 0) == 0:
                slot["sessions"] += int(pr["entries"] or 1)

    cur_yr = date.today().year
    avail_years = sorted(
        {cur_yr, cur_yr - 1, cur_yr - 2, *[int(r["y"]) for r in yr_rows if r["y"] and 1970 <= int(r["y"]) <= 2100]},
        reverse=True,
    )
    return {
        "year": yr,
        "years": avail_years,
        "days": days,
        "active_days": len(days),
        "total_hours": round(sum(v["seconds"] for v in days.values()) / 3600.0, 1),
    }
