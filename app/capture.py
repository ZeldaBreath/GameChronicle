"""Windows window capture, dHash deduplication, and 2x2 AI contact sheet builder.

100% pure Win32 / MSS screen capture — zero DLL injection, zero process memory access
(safe for EAC / BattlEye / Vanguard / VAC).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import io
import os
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import mss
import psutil
import win32con
import win32gui
import win32process
import win32ui
from PIL import Image, ImageDraw, ImageFont, ImageStat

from app.config import SCREENSHOTS_DIR

_DPI_INITIALIZED = False

# System / shell processes to hide from the window picker
IGNORED_EXES = {
    "explorer.exe",
    "applicationframehost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "textinputhost.exe",
    "lockapp.exe",
    "systemsettings.exe",
    "taskmgr.exe",
    "nvidia overlay.exe",
}

IGNORED_TITLES = {
    "program manager",
    "windows input experience",
    "default ime",
    "msctfime ui",
    "settings",
    "microsoft text input application",
}


def ensure_dpi_awareness() -> None:
    global _DPI_INITIALIZED
    if _DPI_INITIALIZED:
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    _DPI_INITIALIZED = True


def compute_dhash(img: Image.Image) -> str:
    """Compute a 64-bit difference hash (16 hex chars) in pure Pillow."""
    gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = list(gray.getdata())
    bits = 0
    for y in range(8):
        row_off = y * 9
        for x in range(8):
            bits = (bits << 1) | (1 if px[row_off + x] > px[row_off + x + 1] else 0)
    return f"{bits:016x}"


def hamming_distance(h1: str, h2: str) -> int:
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except Exception:
        return 64


def is_mostly_black(img: Image.Image) -> bool:
    thumb = img.convert("L").resize((32, 18), Image.Resampling.BILINEAR)
    stat = ImageStat.Stat(thumb)
    return stat.mean[0] < 3.5 and stat.stddev[0] < 3.5


def _is_window_cloaked(hwnd: int) -> bool:
    try:
        DWMWA_CLOAKED = 14
        cloaked = ctypes.c_int(0)
        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            ctypes.wintypes.HWND(hwnd),
            ctypes.wintypes.DWORD(DWMWA_CLOAKED),
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return hr == 0 and cloaked.value != 0
    except Exception:
        return False


def is_window_alive(hwnd: int) -> bool:
    """Return True if the Win32 window handle still refers to an existing window (even if minimized)."""
    try:
        return bool(hwnd and win32gui.IsWindow(int(hwnd)))
    except Exception:
        return False


def get_window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Return accurate visible window bounds (excluding invisible Win10/11 shadows)."""
    ensure_dpi_awareness()
    if not hwnd or not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        return None
    try:
        DWMWA_EXTENDED_FRAME_BOUNDS = 9
        rect = ctypes.wintypes.RECT()
        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            ctypes.wintypes.HWND(hwnd),
            ctypes.wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if hr == 0 and (rect.right - rect.left) > 50 and (rect.bottom - rect.top) > 50:
            return (rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        pass
    try:
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        if (right - left) > 50 and (bottom - top) > 50:
            return (left, top, right, bottom)
    except Exception:
        pass
    return None


def _capture_via_printwindow(hwnd: int, width: int, height: int) -> Image.Image | None:
    """Pure Win32 PrintWindow fallback (PW_RENDERFULLCONTENT=2) with strict GDI handle cleanup."""
    hwnd_dc = None
    mfc_dc = None
    save_dc = None
    save_bitmap = None
    old_bmp = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        save_bitmap = win32ui.CreateBitmap()
        save_bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        old_bmp = save_dc.SelectObject(save_bitmap)
        PW_RENDERFULLCONTENT = 2
        res = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), PW_RENDERFULLCONTENT)
        if res != 1:
            return None
        bmpinfo = save_bitmap.GetInfo()
        bmpstr = save_bitmap.GetBitmapBits(True)
        img = Image.frombuffer(
            "RGB",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr,
            "raw",
            "BGRX",
            0,
            1,
        )
        return img
    except Exception:
        return None
    finally:
        # Strict Win32 GDI order: deselect bitmap -> delete bitmap -> delete compat DC -> release window DC
        if save_dc is not None and old_bmp is not None:
            try:
                save_dc.SelectObject(old_bmp)
            except Exception:
                pass
        if save_bitmap is not None:
            try:
                win32gui.DeleteObject(save_bitmap.GetHandle())
            except Exception:
                pass
        if save_dc is not None:
            try:
                save_dc.DeleteDC()
            except Exception:
                pass
        if hwnd_dc:
            try:
                win32gui.ReleaseDC(hwnd, hwnd_dc)
            except Exception:
                pass


def apply_crop(img: Image.Image, crop: dict[str, Any] | None) -> Image.Image:
    """Apply fractional margin crop {top, bottom, left, right} (0.0-0.45) — ideal for OBS UI stripping."""
    if not crop or not isinstance(crop, dict):
        return img
    try:
        t = max(0.0, min(0.45, float(crop.get("top") or 0.0)))
        b = max(0.0, min(0.45, float(crop.get("bottom") or 0.0)))
        l = max(0.0, min(0.45, float(crop.get("left") or 0.0)))
        r = max(0.0, min(0.45, float(crop.get("right") or 0.0)))
    except Exception:
        return img
    if t == 0 and b == 0 and l == 0 and r == 0:
        return img
    w, h = img.size
    x0 = int(round(w * l))
    y0 = int(round(h * t))
    x1 = int(round(w * (1.0 - r)))
    y1 = int(round(h * (1.0 - b)))
    if x1 - x0 < 100 or y1 - y0 < 80:
        return img
    return img.crop((x0, y0, x1, y1))


def get_window_client_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Return accurate screen-space client area (excluding Windows title bar & frame borders)."""
    ensure_dpi_awareness()
    if not hwnd or not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        return None
    try:
        cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
        cw, ch = cr - cl, cb - ct
        if cw < 100 or ch < 100:
            return None
        sx, sy = win32gui.ClientToScreen(hwnd, (0, 0))
        return (sx, sy, sx + cw, sy + ch)
    except Exception:
        return None


_MONITORS_LOCK = threading.Lock()
_MONITORS_CACHE: list[tuple[int, int]] = []
_MONITORS_TS: float = 0.0


def _get_monitor_sizes() -> list[tuple[int, int]]:
    global _MONITORS_CACHE, _MONITORS_TS
    now = time.monotonic()
    with _MONITORS_LOCK:
        if _MONITORS_CACHE and (now - _MONITORS_TS) < 15.0:
            return list(_MONITORS_CACHE)
    sizes: list[tuple[int, int]] = []
    try:
        with mss.mss() as sct:
            for mon in sct.monitors[1:]:
                mw, mh = int(mon["width"]), int(mon["height"])
                if mw > 0 and mh > 0:
                    sizes.append((mw, mh))
    except Exception:
        pass
    if sizes:
        with _MONITORS_LOCK:
            _MONITORS_CACHE = sizes
            _MONITORS_TS = now
    return sizes


def is_window_fullscreen(hwnd: int) -> bool:
    """Return True if the given window covers practically its entire monitor (fullscreen / borderless)."""
    rect = get_window_rect(hwnd)
    if not rect:
        return False
    l, t, r, b = rect
    w, h = r - l, b - t
    for mw, mh in _get_monitor_sizes():
        if w >= mw * 0.97 and h >= mh * 0.97:
            return True
    return False


def capture_window_image(
    hwnd: int,
    crop: dict[str, Any] | None = None,
    is_foreground: bool = True,
    allow_printwindow: bool = True,
    client_area_only: bool = False,
    top_trim_px: int = 0,
) -> Image.Image | None:
    """Capture the given window safely.

    - Supports pure client-area capture (`client_area_only=True`) to automatically strip Windows title
      bars and optional `top_trim_px` (e.g. emulator menu bars) for non-fullscreen windowed games.
    - Foreground windows: MSS clamped to virtual screen (fast & works with DirectX/Vulkan fullscreen),
      falling back to PrintWindow only when `allow_printwindow=True`.
    - Background / unfocused windows (e.g. OBS covered by Chrome/QQ): try PrintWindow(PW_RENDERFULLCONTENT)
      FIRST so we capture the actual target window instead of whatever window sits on top of it.
    - Anti-cheat safe mode passes `allow_printwindow=False` for protected competitive games so zero
      Win32 window messages are ever sent to the game window.
    """
    ensure_dpi_awareness()
    full_rect = get_window_rect(hwnd)
    if not full_rect:
        return None
    fw, fh = full_rect[2] - full_rect[0], full_rect[3] - full_rect[1]
    if fw < 120 or fh < 120:
        return None

    client_rect = get_window_client_rect(hwnd) if client_area_only else None
    target_rect = client_rect or full_rect
    has_user_top_crop = bool(crop and isinstance(crop, dict) and float(crop.get("top") or 0) > 0)
    eff_top_trim = int(top_trim_px) if (top_trim_px > 0 and not has_user_top_crop and not is_window_fullscreen(hwnd)) else 0

    def _crop_pw_to_client(pw_img: Image.Image) -> Image.Image:
        if not client_rect:
            return pw_img
        try:
            wr = win32gui.GetWindowRect(hwnd)
            dx0 = max(0, client_rect[0] - wr[0])
            dy0 = max(0, client_rect[1] - wr[1] + eff_top_trim)
            dx1 = min(pw_img.width, client_rect[2] - wr[0])
            dy1 = min(pw_img.height, client_rect[3] - wr[1])
            if dx1 - dx0 >= 120 and dy1 - dy0 >= 100:
                return pw_img.crop((dx0, dy0, dx1, dy1))
        except Exception:
            pass
        return pw_img

    if not is_foreground and allow_printwindow:
        pw_img = _capture_via_printwindow(hwnd, fw, fh)
        if pw_img and not is_mostly_black(pw_img):
            return apply_crop(_crop_pw_to_client(pw_img), crop)

    left, top, right, bottom = target_rect
    top_adj = top + eff_top_trim if (bottom - (top + eff_top_trim)) >= 120 else top

    with mss.mss() as sct:
        virt = sct.monitors[0]
        vl, vt = virt["left"], virt["top"]
        vr, vb = vl + virt["width"], vt + virt["height"]

        cl = max(left, vl)
        ct = max(top_adj, vt)
        cr = min(right, vr)
        cb = min(bottom, vb)
        if cr - cl < 120 or cb - ct < 120:
            return None

        region = {"left": cl, "top": ct, "width": cr - cl, "height": cb - ct}
        raw = sct.grab(region)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    if is_mostly_black(img) and allow_printwindow:
        alt = _capture_via_printwindow(hwnd, fw, fh)
        if alt and not is_mostly_black(alt):
            img = _crop_pw_to_client(alt)
    return apply_crop(img, crop)


def capture_primary_screen() -> Image.Image | None:
    ensure_dpi_awareness()
    try:
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except Exception:
        return None


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.wintypes.DWORD),
        ("cntUsage", ctypes.wintypes.DWORD),
        ("th32ProcessID", ctypes.wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.wintypes.DWORD),
        ("cntThreads", ctypes.wintypes.DWORD),
        ("th32ParentProcessID", ctypes.wintypes.DWORD),
        ("pcPriClassBase", ctypes.wintypes.LONG),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


_PID_MAP_LOCK = threading.Lock()
_PID_MAP_CACHE: dict[int, str] = {}
_PID_MAP_TS: float = 0.0


def _snapshot_pid_names() -> dict[int, str]:
    """Enumerate PID -> exe_name via Toolhelp32 snapshot (ZERO OpenProcess handles on game processes)."""
    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return {}
    mapping: dict[int, str] = {}
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(entry)):
            while True:
                mapping[int(entry.th32ProcessID)] = str(entry.szExeFile)
                if not k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(entry)):
                    break
    finally:
        k32.CloseHandle(ctypes.c_void_p(snap))
    return mapping


def _get_exe_name(pid: int) -> str:
    global _PID_MAP_CACHE, _PID_MAP_TS
    if not pid:
        return ""
    now = time.monotonic()
    with _PID_MAP_LOCK:
        # Pure zero-OpenProcess Toolhelp32 snapshot (refreshed every 1.8s, or on cache miss after 0.35s)
        if now - _PID_MAP_TS > 1.8 or (pid not in _PID_MAP_CACHE and now - _PID_MAP_TS > 0.35):
            snap = _snapshot_pid_names()
            if snap:
                _PID_MAP_CACHE = snap
                _PID_MAP_TS = now
        return _PID_MAP_CACHE.get(pid, "")


def get_foreground_window_info() -> dict[str, Any] | None:
    ensure_dpi_awareness()
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        title = win32gui.GetWindowText(hwnd) or ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = _get_exe_name(pid)
        rect = get_window_rect(hwnd)
        w = (rect[2] - rect[0]) if rect else 0
        h = (rect[3] - rect[1]) if rect else 0
        return {
            "hwnd": hwnd,
            "title": title,
            "exe_name": exe,
            "pid": pid,
            "width": w,
            "height": h,
            "is_foreground": True,
        }
    except Exception:
        return None


def list_visible_dialogs_for_pid(pid: int) -> list[dict[str, Any]]:
    """List ALL visible top-level windows/dialogs owned by a specific PID (including small error MessageBoxes).

    100% pure Win32 EnumWindows metadata query — zero OpenProcess handles (anti-cheat safe).
    """
    if not pid:
        return []
    out: list[dict[str, Any]] = []

    def _cb(hwnd: int, _extra: Any) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            _, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if int(wpid) != int(pid):
                return True
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return True
            rect = get_window_rect(hwnd)
            w = (rect[2] - rect[0]) if rect else 0
            h = (rect[3] - rect[1]) if rect else 0
            out.append({"hwnd": hwnd, "pid": int(wpid), "title": title, "width": w, "height": h})
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        pass
    return out


def list_running_windows(include_shell: bool = False) -> list[dict[str, Any]]:
    """List visible top-level windows with exe names so users can pick a game in 1 click."""
    ensure_dpi_awareness()
    fg_hwnd = 0
    try:
        fg_hwnd = win32gui.GetForegroundWindow()
    except Exception:
        pass

    results: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    my_pid = os.getpid()

    def _cb(hwnd: int, _extra: Any) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        if _is_window_cloaked(hwnd):
            return True
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title:
            return True
        if not include_shell and title.lower() in IGNORED_TITLES:
            return True
        rect = get_window_rect(hwnd)
        if not rect:
            return True
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        if w < 180 or h < 120:
            return True
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            return True
        if pid == my_pid:
            return True
        exe = _get_exe_name(pid)
        if not exe:
            return True
        if not include_shell and exe.lower() in IGNORED_EXES:
            return True
        key = (exe.lower(), title)
        if key in seen_keys:
            return True
        seen_keys.add(key)
        results.append(
            {
                "hwnd": hwnd,
                "title": title,
                "exe_name": exe,
                "pid": pid,
                "width": w,
                "height": h,
                "is_foreground": hwnd == fg_hwnd,
            }
        )
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        pass

    results.sort(key=lambda r: (not r["is_foreground"], r["exe_name"].lower(), r["title"].lower()))
    return results


def save_screenshot_image(
    img: Image.Image,
    game_id: int,
    session_id: int | None,
    is_highlight: bool,
    settings: dict[str, Any],
    dhash: str | None = None,
) -> dict[str, Any]:
    """Save screenshot to data/screenshots/{game_id}/{session_id}/ and return metadata."""
    img_rgb = img.convert("RGB")
    computed_hash = dhash or compute_dhash(img_rgb)

    keep_lossless = bool(settings.get("keep_highlight_lossless", False))
    max_width = int(settings.get("capture_max_width", 1280))
    webp_quality = int(settings.get("capture_webp_quality", 78))

    if is_highlight and keep_lossless:
        ext = "png"
    else:
        ext = "webp"
        target_max_w = max(1920, max_width) if is_highlight else max_width
        if img_rgb.width > target_max_w:
            ratio = target_max_w / float(img_rgb.width)
            new_h = max(1, int(round(img_rgb.height * ratio)))
            img_rgb = img_rgb.resize((target_max_w, new_h), Image.Resampling.LANCZOS)

    sub_dir = Path(str(game_id)) / (str(session_id) if session_id is not None else "manual")
    raw_custom = str(settings.get("custom_screenshots_dir") or "").strip().strip('"')
    base_dir = Path(raw_custom) if raw_custom else SCREENSHOTS_DIR
    try:
        out_dir = base_dir / sub_dir
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        base_dir = SCREENSHOTS_DIR
        out_dir = base_dir / sub_dir
        out_dir.mkdir(parents=True, exist_ok=True)

    prefix = "hl" if is_highlight else "auto"
    ts_slug = datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = f"{prefix}_{ts_slug}_{secrets.token_hex(2)}.{ext}"
    full_path = out_dir / fname

    if ext == "png":
        img_rgb.save(full_path, format="PNG", optimize=True)
    else:
        q = 92 if is_highlight else max(50, min(95, webp_quality))
        img_rgb.save(full_path, format="WEBP", quality=q, method=4)

    # Store absolute path when saved in a custom storage folder so switching folders never breaks older shots
    rel_path = str(full_path) if base_dir.resolve() != SCREENSHOTS_DIR.resolve() else (sub_dir / fname).as_posix()
    return {
        "file_path": rel_path,
        "width": img_rgb.width,
        "height": img_rgb.height,
        "file_size": full_path.stat().st_size,
        "dhash": computed_hash,
    }


def _load_badge_font(size: int = 16) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fonts_dir = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows") / "Fonts"
    for fname in ("consolab.ttf", "msyhbd.ttc", "arialbd.ttf"):
        candidate = fonts_dir / fname
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def build_contact_sheets(
    image_items: list[dict[str, Any]],
    cell_size: tuple[int, int] = (640, 360),
    jpeg_quality: int = 82,
) -> list[tuple[bytes, list[dict[str, Any]]]]:
    """Pack up to 4 sequential screenshots into each 2x2 contact sheet JPEG.

    Each item in `image_items` must contain:
      - path: Path to image file
      - label: short ASCII/UTF-8 badge text (e.g. '#42 21:14:20')
    Returns list of (jpeg_bytes, items_in_sheet).
    """
    if not image_items:
        return []

    cw, ch = cell_size
    font = _load_badge_font(16)
    sheets: list[tuple[bytes, list[dict[str, Any]]]] = []

    for i in range(0, len(image_items), 4):
        batch = image_items[i : i + 4]
        canvas = Image.new("RGB", (cw * 2, ch * 2), (14, 18, 23))
        draw = ImageDraw.Draw(canvas, "RGBA")
        positions = [(0, 0), (cw, 0), (0, ch), (cw, ch)]

        used_items: list[dict[str, Any]] = []
        for item, (ox, oy) in zip(batch, positions):
            p = Path(item["path"])
            if not p.exists():
                continue
            try:
                with Image.open(p) as im:
                    im_rgb = im.convert("RGB")
                    im_rgb.thumbnail((cw, ch), Image.Resampling.LANCZOS)
                    px = ox + (cw - im_rgb.width) // 2
                    py = oy + (ch - im_rgb.height) // 2
                    canvas.paste(im_rgb, (px, py))
            except Exception:
                continue

            label = str(item.get("label") or "")
            if label:
                bbox = draw.textbbox((0, 0), label, font=font)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]
                pad_x, pad_y = 8, 4
                draw.rounded_rectangle(
                    [ox + 8, oy + 8, ox + 8 + tw + pad_x * 2, oy + 8 + th + pad_y * 2],
                    radius=5,
                    fill=(8, 12, 18, 200),
                    outline=(122, 230, 88, 180),
                    width=1,
                )
                draw.text((ox + 8 + pad_x, oy + 8 + pad_y - 1), label, font=font, fill=(242, 250, 245, 255))
            used_items.append(item)

        if not used_items:
            continue

        # Subtle grid divider lines
        draw.line([(cw, 0), (cw, ch * 2)], fill=(40, 56, 48, 220), width=2)
        draw.line([(0, ch), (cw * 2, ch)], fill=(40, 56, 48, 220), width=2)

        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
        sheets.append((buf.getvalue(), used_items))

    return sheets


def image_to_jpeg_bytes(path: Path, max_width: int = 1280, quality: int = 85) -> bytes | None:
    """Convert any stored screenshot to compact JPEG bytes for multimodal AI input."""
    if not path.exists():
        return None
    try:
        with Image.open(path) as im:
            im_rgb = im.convert("RGB")
            if im_rgb.width > max_width:
                ratio = max_width / float(im_rgb.width)
                im_rgb = im_rgb.resize((max_width, max(1, int(round(im_rgb.height * ratio)))), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im_rgb.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception:
        return None
