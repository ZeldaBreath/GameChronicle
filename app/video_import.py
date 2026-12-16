"""Gameplay Video Parser & Keyframe Extractor (powered by ffmpeg / imageio-ffmpeg).

Supports .mp4, .mkv, .mov, .webm, .avi, .flv, .ts, .m4v (OBS recordings, Switch/NS2
30s clips, PS5/Xbox captures, NVIDIA ShadowPlay, Steam Game Recording).
Reads videos directly from disk (zero upload copy even for multi-GB recordings),
extracts real duration & timestamps, samples frames with dHash deduplication, and
creates full timeline sessions ready for AI 2x2 summarization & review essays.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from PIL import Image

from app import capture, db

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".flv", ".ts", ".m4v"}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_RES_RE = re.compile(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})(?:[\s,\[]|$)")
_CREATE_RE = re.compile(r"creation_time\s*:\s*(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})")

_TS_PATTERNS = [
    re.compile(r"(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\d{2}[-_]"),
    re.compile(r"(20\d{2})[-._]?(\d{2})[-._]?(\d{2})[T _.-](\d{2})[-._:]?(\d{2})[-._:]?(\d{2})"),
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(?!\d)"),
    re.compile(r"(?<!\d)(20\d{2})[-._](\d{2})[-._](\d{2})(?!\d)"),
]


def get_ffmpeg_exe() -> str:
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(f"未找到 ffmpeg，请确认已安装 imageio-ffmpeg：{exc}")


def _extract_filename_ts(fp: Path) -> datetime | None:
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
    return None


def probe_video(video_path: Path) -> dict[str, Any]:
    """Read video duration, resolution, and recording start time via ffmpeg header inspection."""
    ff = get_ffmpeg_exe()
    res = subprocess.run(
        [ff, "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
        timeout=20,
    )
    info = res.stderr or ""

    duration = 0.0
    m_dur = _DUR_RE.search(info)
    if m_dur:
        duration = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))

    width, height = 0, 0
    m_res = _RES_RE.search(info)
    if m_res:
        width, height = int(m_res.group(1)), int(m_res.group(2))

    # Determine real start timestamp: filename (local time) -> container metadata -> file mtime - duration
    started_dt = _extract_filename_ts(video_path)
    if started_dt is None:
        m_cr = _CREATE_RE.search(info)
        if m_cr:
            try:
                started_dt = datetime.strptime(f"{m_cr.group(1)} {m_cr.group(2)}", "%Y-%m-%d %H:%M:%S")
            except ValueError:
                started_dt = None
    if started_dt is None:
        try:
            mtime = datetime.fromtimestamp(video_path.stat().st_mtime)
            started_dt = mtime - timedelta(seconds=duration) if duration > 0 else mtime
        except Exception:
            started_dt = datetime.now()

    return {
        "duration_seconds": duration,
        "width": width,
        "height": height,
        "started_at": started_dt,
    }


def _seek_single_frame(ff: str, video_path: Path, ts_sec: float, max_width: int) -> tuple[float, Image.Image] | None:
    cmd = [
        ff,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, ts_sec):.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale='min({max_width},iw)':-2",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-q:v",
        "4",
        "-",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=20)
        if res.returncode == 0 and res.stdout:
            with Image.open(io.BytesIO(res.stdout)) as im:
                return (ts_sec, im.convert("RGB").copy())
    except Exception:
        pass
    return None


def extract_video_frames(
    video_path: Path,
    duration: float,
    interval_seconds: int,
    max_width: int = 1280,
    max_frames: int = 180,
) -> list[tuple[float, Image.Image]]:
    """Extract timestamped frames fast: single-pass for short clips, parallel keyframe-seek for long recordings."""
    ff = get_ffmpeg_exe()
    step = max(1.0, float(interval_seconds))
    if duration > 0 and (duration / step) > max_frames:
        step = duration / float(max_frames)

    # Short videos (<= 3 min): single-pass decode to temp dir is super fast and frame-accurate
    if duration <= 180.0 and duration > 0:
        frames: list[tuple[float, Image.Image]] = []
        with tempfile.TemporaryDirectory(prefix="gc_vid_") as td:
            out_pat = str(Path(td) / "f_%05d.jpg")
            cmd = [
                ff,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(video_path),
                "-vf",
                f"fps=1/{step:.3f},scale='min({max_width},iw)':-2",
                "-q:v",
                "4",
                out_pat,
            ]
            subprocess.run(cmd, capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=90)
            jpgs = sorted(Path(td).glob("f_*.jpg"))
            for idx, jf in enumerate(jpgs[:max_frames]):
                try:
                    with Image.open(jf) as im:
                        frames.append((min(duration, idx * step), im.convert("RGB").copy()))
                except Exception:
                    continue
        if frames:
            return frames

    # Long recordings (> 3 min) or unknown duration: fast parallel keyframe input-seek!
    if duration <= 0:
        timestamps = [0.0, 5.0, 15.0]
    else:
        count = max(1, min(max_frames, int(duration // step) + 1))
        # Avoid seeking past very end where last frame may be empty
        usable_end = max(0.0, duration - 0.5)
        timestamps = [min(usable_end, i * step) for i in range(count)]

    out_frames: list[tuple[float, Image.Image]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_seek_single_frame, ff, video_path, ts, max_width) for ts in timestamps]
        for f in futs:
            item = f.result()
            if item is not None:
                out_frames.append(item)
    out_frames.sort(key=lambda x: x[0])
    return out_frames


def import_video_to_game(
    game_id: int,
    video_path: str | Path,
    interval_seconds: int | None = None,
    user_note: str = "",
    dedup: bool = True,
    source_id: int | None = None,
    max_frames: int = 180,
) -> dict[str, Any]:
    """Parse a saved gameplay video into a real session + deduplicated timeline screenshots."""
    vp = Path(str(video_path).strip().strip('"'))
    if not vp.exists() or not vp.is_file():
        raise ValueError(f"视频文件不存在：{vp}")
    game = db.get_game(game_id)
    if not game:
        raise ValueError("未找到目标游戏")

    settings = db.get_all_settings()
    meta = probe_video(vp)
    dur = float(meta["duration_seconds"] or 0.0)
    started_dt: datetime = meta["started_at"]
    ended_dt = started_dt + timedelta(seconds=dur)

    # Smart default interval if user chooses "auto"
    if interval_seconds is None or int(interval_seconds) <= 0:
        if dur <= 60:
            step = 3
        elif dur <= 600:
            step = 10
        else:
            step = int(game.get("capture_interval") or settings.get("default_capture_interval", 20))
    else:
        step = max(1, int(interval_seconds))

    max_w = int(settings.get("capture_max_width", 1280))
    raw_frames = extract_video_frames(vp, dur, interval_seconds=step, max_width=max_w, max_frames=max_frames)
    if not raw_frames:
        raise RuntimeError(f"未能从视频中提取到画面（可能编码损坏或不受支持）：{vp.name}")

    note_prefix = f"录像解析：{vp.name}"
    final_note = f"{note_prefix} | {user_note.strip()}" if user_note.strip() else note_prefix
    sess = db.create_session(
        game_id=game_id,
        started_at=started_dt.strftime("%Y-%m-%d %H:%M:%S"),
        ended_at=ended_dt.strftime("%Y-%m-%d %H:%M:%S"),
        duration_seconds=max(1, int(round(dur))) if dur > 0 else max(60, len(raw_frames) * step),
        source="folder" if source_id is not None else "video",
        user_note=final_note,
        source_id=source_id,
        video_path=str(vp),
    )

    thresh = int(settings.get("dedup_threshold", 6)) if dedup else -1
    last_hash = ""
    kept = 0
    skipped = 0
    # Short clips (<= 60s) treat extracted frames as highlights; long recordings as process frames (2x2 AI packed!)
    mark_hl = dur > 0 and dur <= 60 and len(raw_frames) <= 12

    for offset_sec, img in raw_frames:
        dh = capture.compute_dhash(img)
        if dedup and last_hash and capture.hamming_distance(dh, last_hash) <= thresh:
            skipped += 1
            continue
        saved_meta = capture.save_screenshot_image(
            img=img,
            game_id=game_id,
            session_id=sess["id"],
            is_highlight=mark_hl,
            settings=settings,
            dhash=dh,
        )
        frame_ts = (started_dt + timedelta(seconds=offset_sec)).strftime("%Y-%m-%d %H:%M:%S")
        db.add_screenshot(
            game_id=game_id,
            session_id=sess["id"],
            file_path=saved_meta["file_path"],
            capture_type="video",
            is_highlight=mark_hl,
            dhash=dh,
            width=saved_meta["width"],
            height=saved_meta["height"],
            file_size=saved_meta["file_size"],
            captured_at=frame_ts,
            caption=f"{vp.name} @{int(offset_sec // 60):02d}:{int(offset_sec % 60):02d}",
            source_id=source_id,
        )
        last_hash = dh
        kept += 1

    return {
        "ok": True,
        "session": db.get_session(sess["id"]),
        "video_name": vp.name,
        "duration_seconds": int(round(dur)),
        "interval_used": step,
        "extracted_frames": len(raw_frames),
        "kept_frames": kept,
        "dedup_skipped": skipped,
    }


def pick_video_files_dialog() -> list[str]:
    """Open a thread-safe topmost native Windows multi-file video picker via STA PowerShell."""
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$owner = New-Object System.Windows.Forms.Form; "
        "$owner.TopMost = $true; $owner.StartPosition = 'CenterScreen'; "
        "$owner.Width = 1; $owner.Height = 1; $owner.ShowInTaskbar = $false; $owner.Opacity = 0; "
        "$d = New-Object System.Windows.Forms.OpenFileDialog; "
        "$d.Title = '选择已保存的游戏录像（支持多选）'; "
        "$d.Multiselect = $true; "
        "$d.Filter = '游戏录像|*.mp4;*.mkv;*.mov;*.webm;*.avi;*.flv;*.ts;*.m4v|所有文件|*.*'; "
        "$owner.Show(); $owner.Activate(); "
        "$res = $d.ShowDialog($owner); "
        "$owner.Close(); $owner.Dispose(); "
        "if ($res -eq [System.Windows.Forms.DialogResult]::OK) { $d.FileNames -join [Environment]::NewLine }"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
            timeout=120,
        )
        return [line.strip() for line in res.stdout.splitlines() if line.strip()]
    except Exception:
        return []
