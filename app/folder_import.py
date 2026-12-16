"""Custom Historical Screenshot Folder Indexer & Auto-Session Clusterer.

Allows users to add/remove/toggle arbitrary local screenshot directories (Switch album,
NVIDIA GeForce, Steam, OBS, emulators, personal archives) alongside GameChronicle's
built-in capture directory, and directly generate Replay Strip recaps & AI reviews
without copying or modifying the original files.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from app import db, video_import

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VIDEO_EXTS = video_import.VIDEO_EXTS

# Filename timestamp patterns (most specific first)
_TS_PATTERNS = [
    # Switch / NS2: 2024082021351200-HASH.jpg
    re.compile(r"(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\d{2}[-_]"),
    # Standard: 2024-08-20_21-35-12 / 2024.08.20 21.35.12 / 20240820_213512
    re.compile(r"(20\d{2})[-._]?(\d{2})[-._]?(\d{2})[T _.-](\d{2})[-._:]?(\d{2})[-._:]?(\d{2})"),
    # Compact 14 digits: 20240820213512
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(?!\d)"),
    # Date only: 2024-08-20 or 2024_08_20
    re.compile(r"(?<!\d)(20\d{2})[-._](\d{2})[-._](\d{2})(?!\d)"),
]

# NVIDIA / Xbox Game Bar filename prefix like "Elden Ring Screenshot 2024.06.21..." or "Black Myth Wukong 2024-08-20..."
_NAME_PREFIX_RE = re.compile(
    r"^(.+?)(?:\s+Screenshot|\s+截图|\s*[-_]\s*|\s+)(?:20\d{2}[-._]?\d{2}[-._]?\d{2})",
    re.IGNORECASE,
)

_DATE_FOLDER_RE = re.compile(r"^(?:19|20)\d{2}(?:[-._]?\d{1,2})?(?:[-._]?\d{1,2})?$|^\d{1,2}月?$|^\d{2}$")
_GENERIC_FOLDERS = {
    "screenshots",
    "screenshot",
    "captures",
    "capture",
    "album",
    "thumbnails",
    "thumb",
    "images",
    "img",
    "pictures",
    "截图",
    "游戏截图",
    "相册",
}


def _extract_timestamp(fp: Path) -> datetime:
    """Extract capture time from filename -> EXIF -> file mtime."""
    stem = fp.stem
    for pat in _TS_PATTERNS:
        m = pat.search(stem)
        if not m:
            continue
        nums = [int(g) for g in m.groups()]
        try:
            if len(nums) == 6:
                y, mo, d, h, mi, s = nums
                if 2000 <= y <= 2035 and 1 <= mo <= 12 and 1 <= d <= 31 and h <= 23 and mi <= 59 and s <= 59:
                    return datetime(y, mo, d, h, mi, s)
            elif len(nums) == 3:
                y, mo, d = nums
                if 2000 <= y <= 2035 and 1 <= mo <= 12 and 1 <= d <= 31:
                    return datetime(y, mo, d, 20, 0, 0)
        except ValueError:
            continue

    # Try EXIF DateTimeOriginal / DateTime (fast header read)
    try:
        with Image.open(fp) as im:
            exif = im.getexif()
            if exif:
                for tag in (36867, 36868, 306):
                    raw = exif.get(tag)
                    if isinstance(raw, str) and len(raw) >= 19:
                        try:
                            return datetime.strptime(raw[:19], "%Y:%m:%d %H:%M:%S")
                        except ValueError:
                            pass
    except Exception:
        pass

    try:
        st = fp.stat()
        return datetime.fromtimestamp(st.st_mtime)
    except Exception:
        return datetime.now()


def _infer_game_name_from_path(
    fp: Path,
    root: Path,
    source_label: str,
    existing_by_appid: dict[str, str],
) -> str:
    """Infer a sensible game name from subfolder structure or filename prefix."""
    try:
        rel_parts = fp.relative_to(root).parts[:-1]
    except Exception:
        rel_parts = ()

    # 1. Check meaningful subfolder names (skip pure dates like 2026/08 or generic "screenshots")
    for part in rel_parts:
        pl = part.strip()
        if not pl:
            continue
        if pl in existing_by_appid:
            return existing_by_appid[pl]
        if _DATE_FOLDER_RE.match(pl) or pl.lower() in _GENERIC_FOLDERS:
            continue
        return pl

    # 2. Check filename prefix (e.g. "Cyberpunk 2077 Screenshot 2025.05.01...")
    m = _NAME_PREFIX_RE.match(fp.stem)
    if m:
        cand = m.group(1).strip(" -_.")
        if cand and len(cand) >= 2 and cand.lower() not in ("screenshot", "capture", "img", "image", "photo", "hl", "auto", "obs", "vlcsnap"):
            return cand

    # 3. Fallback to the source label / root folder name
    return source_label or root.name or "历史截图集"


def _iter_media(root: Path, recursive: bool, include_videos: bool = True) -> tuple[list[Path], list[Path]]:
    images: list[Path] = []
    videos: list[Path] = []
    if not root.exists() or not root.is_dir():
        return images, videos
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() != "thumbnails"]
            for fn in filenames:
                suf = Path(fn).suffix.lower()
                if suf in IMAGE_EXTS:
                    images.append(Path(dirpath) / fn)
                elif include_videos and suf in VIDEO_EXTS:
                    videos.append(Path(dirpath) / fn)
    else:
        try:
            with os.scandir(root) as it:
                for entry in it:
                    if not entry.is_file():
                        continue
                    suf = Path(entry.name).suffix.lower()
                    if suf in IMAGE_EXTS:
                        images.append(Path(entry.path))
                    elif include_videos and suf in VIDEO_EXTS:
                        videos.append(Path(entry.path))
        except Exception:
            pass
    return images, videos


def scan_screenshot_source(source_id: int, gap_minutes: int = 90) -> dict[str, Any]:
    """Scan a registered custom screenshot directory, auto-cluster into sessions & index shots.

    Zero-copy: references user's original files via `external_path` and never modifies or deletes them.
    Preserves any previously generated AI session summaries if matching sessions still exist.
    """
    src = db.get_screenshot_source(source_id)
    if not src:
        raise ValueError("Screenshot source not found")
    if src["is_builtin"]:
        # Built-in directory is already tracked live
        return {"ok": True, "source": src, "indexed_files": src["file_count"], "sessions_created": 0, "games_matched": 0}

    root = Path(src["folder_path"])
    if not root.exists() or not root.is_dir():
        raise ValueError(f"目录不存在或无法访问：{root}")

    # Preserve existing AI summaries for this source before rebuilding clusters
    preserved_ai: dict[tuple[int, str], dict[str, Any]] = {}
    with db.get_db() as conn:
        old_rows = conn.execute(
            """
            SELECT game_id, started_at, user_note, ai_title, ai_summary, ai_events, ai_status, ai_model, ai_tokens_in, ai_tokens_out
            FROM sessions WHERE source_id = ? AND (ai_status = 'done' OR user_note != '')
            """,
            (source_id,),
        ).fetchall()
        for r in old_rows:
            preserved_ai[(r["game_id"], r["started_at"])] = dict(r)

    include_videos = bool(src.get("include_videos", True))
    images, videos = _iter_media(root, recursive=bool(src.get("recursive", True)), include_videos=include_videos)

    existing_games = db.list_games()
    games_by_lower: dict[str, dict[str, Any]] = {g["name"].strip().lower(): g for g in existing_games}
    existing_by_appid: dict[str, str] = {g["steam_appid"]: g["name"] for g in existing_games if g.get("steam_appid")}

    bound_game_id: int | None = src.get("game_id")
    default_platform = src.get("platform") or "Windows"

    def _resolve_gid(fp: Path) -> int:
        if bound_game_id is not None:
            return bound_game_id
        gname = _infer_game_name_from_path(fp, root, src["label"], existing_by_appid)
        key = gname.strip().lower()
        g = games_by_lower.get(key)
        if not g:
            g = db.create_game(
                {
                    "name": gname,
                    "platform": default_platform,
                    "status": "playing",
                    "auto_capture": False,
                    "notes": f"由历史媒体目录「{src['label']}」自动识别创建",
                }
            )
            games_by_lower[key] = g
        return g["id"]

    # Group discovered images by target game_id
    per_game_items: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for fp in images:
        gid = _resolve_gid(fp)

        ts = _extract_timestamp(fp)
        w, h, fsize = 0, 0, 0
        try:
            fsize = fp.stat().st_size
            with Image.open(fp) as im:
                w, h = im.size
        except Exception:
            continue

        per_game_items[gid].append(
            {
                "path": fp,
                "ts": ts,
                "width": w,
                "height": h,
                "file_size": fsize,
            }
        )

    # Rebuild indexed rows cleanly for this source
    db.clear_source_records(source_id)

    total_sessions = 0
    total_files = 0
    gap_sec = max(10, int(gap_minutes)) * 60

    for gid, items in per_game_items.items():
        items.sort(key=lambda x: x["ts"])
        # Cluster into sessions by timestamp gap
        clusters: list[list[dict[str, Any]]] = []
        for item in items:
            if not clusters or (item["ts"] - clusters[-1][-1]["ts"]).total_seconds() > gap_sec:
                clusters.append([item])
            else:
                clusters[-1].append(item)

        for cl in clusters:
            start_dt = cl[0]["ts"]
            end_dt = cl[-1]["ts"]
            span = int((end_dt - start_dt).total_seconds())
            # Realistic estimated duration from screenshot span
            est_dur = max(900, span + 600) if len(cl) > 1 else 900
            start_iso = start_dt.strftime("%Y-%m-%d %H:%M:%S")
            end_iso = end_dt.strftime("%Y-%m-%d %H:%M:%S")

            sess = db.create_session(
                game_id=gid,
                started_at=start_iso,
                ended_at=end_iso,
                duration_seconds=est_dur,
                source="folder",
                user_note=f"来自历史目录：{src['label']}",
                source_id=source_id,
            )
            prev = preserved_ai.get((gid, start_iso))
            if prev:
                ev_val = prev.get("ai_events")
                while isinstance(ev_val, str):
                    try:
                        ev_val = json.loads(ev_val)
                    except Exception:
                        ev_val = []
                        break
                db.update_session(
                    sess["id"],
                    {
                        "user_note": prev["user_note"],
                        "ai_title": prev["ai_title"],
                        "ai_summary": prev["ai_summary"],
                        "ai_events": ev_val if isinstance(ev_val, list) else [],
                        "ai_status": prev["ai_status"],
                        "ai_model": prev["ai_model"],
                        "ai_tokens_in": prev["ai_tokens_in"],
                        "ai_tokens_out": prev["ai_tokens_out"],
                    },
                )
            total_sessions += 1

            # Sparse manual historical screenshots are marked highlights; dense captures stay normal frames
            mark_hl = len(cl) <= 12
            for item in cl:
                db.add_screenshot(
                    game_id=gid,
                    session_id=sess["id"],
                    file_path="",
                    capture_type="folder",
                    is_highlight=mark_hl,
                    width=item["width"],
                    height=item["height"],
                    file_size=item["file_size"],
                    captured_at=item["ts"].strftime("%Y-%m-%d %H:%M:%S"),
                    source_id=source_id,
                    external_path=str(item["path"]),
                )
                total_files += 1

    # Also parse saved gameplay videos in this folder (Switch clips / OBS / ShadowPlay)
    matched_gids = set(per_game_items.keys())
    videos_parsed = 0
    for vp in videos:
        try:
            gid = _resolve_gid(vp)
            res_v = video_import.import_video_to_game(
                game_id=gid,
                video_path=vp,
                interval_seconds=None,
                user_note=f"来自目录：{src['label']}",
                dedup=True,
                source_id=source_id,
                max_frames=36,
            )
            vsess = res_v.get("session")
            if vsess:
                prev = preserved_ai.get((gid, vsess["started_at"]))
                if prev:
                    ev_val = prev.get("ai_events")
                    while isinstance(ev_val, str):
                        try:
                            ev_val = json.loads(ev_val)
                        except Exception:
                            ev_val = []
                            break
                    db.update_session(
                        vsess["id"],
                        {
                            "user_note": prev["user_note"],
                            "ai_title": prev["ai_title"],
                            "ai_summary": prev["ai_summary"],
                            "ai_events": ev_val if isinstance(ev_val, list) else [],
                            "ai_status": prev["ai_status"],
                            "ai_model": prev["ai_model"],
                            "ai_tokens_in": prev["ai_tokens_in"],
                            "ai_tokens_out": prev["ai_tokens_out"],
                        },
                    )
            matched_gids.add(gid)
            total_sessions += 1
            total_files += int(res_v.get("kept_frames") or 0)
            videos_parsed += 1
        except Exception:
            continue

    updated_src = db.update_screenshot_source(
        source_id,
        {"last_scanned_at": db.now_iso(), "file_count": total_files},
    )
    return {
        "ok": True,
        "source": updated_src,
        "indexed_files": total_files,
        "videos_parsed": videos_parsed,
        "sessions_created": total_sessions,
        "games_matched": len(matched_gids),
    }


def pick_folder_dialog(initial_dir: str = "") -> str:
    """Open a thread-safe topmost native Windows folder browser dialog via STA PowerShell."""
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$owner = New-Object System.Windows.Forms.Form; "
        "$owner.TopMost = $true; $owner.StartPosition = 'CenterScreen'; "
        "$owner.Width = 1; $owner.Height = 1; $owner.ShowInTaskbar = $false; $owner.Opacity = 0; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$d.Description = '选择游戏历史截图/录像目录'; "
        "$d.ShowNewFolderButton = $false; "
        "$owner.Show(); $owner.Activate(); "
        "$res = $d.ShowDialog($owner); "
        "$owner.Close(); $owner.Dispose(); "
        "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
    )
    try:
        create_no_win = 0x08000000 if os.name == "nt" else 0
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=create_no_win,
            timeout=120,
        )
        return res.stdout.strip()
    except Exception:
        return ""
