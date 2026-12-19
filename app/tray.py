"""Windows System Tray wrapper for GameChronicle."""
from __future__ import annotations

import os
import threading
import webbrowser
from typing import Callable

import pystray
from PIL import Image, ImageDraw

from app.config import DATA_DIR, HOST, PORT
from app.server import tracker


def _make_tray_icon() -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([2, 2, size - 3, size - 3], radius=14, fill=(10, 26, 16, 255), outline=(124, 242, 78, 255), width=3)
    # Stylized emerald chronicle badge / gamepad motif
    dr.rounded_rectangle([14, 21, 50, 44], radius=10, fill=(124, 242, 78, 255))
    # D-pad cross on left
    dr.rectangle([20, 30, 30, 34], fill=(10, 26, 16, 255))
    dr.rectangle([23, 27, 27, 37], fill=(10, 26, 16, 255))
    # Action dots on right
    dr.ellipse([36, 27, 41, 32], fill=(10, 26, 16, 255))
    dr.ellipse([41, 33, 46, 38], fill=(10, 26, 16, 255))
    return img


def run_tray(
    port: int = PORT,
    on_exit: Callable[[], None] | None = None,
    on_restart: Callable[[], None] | None = None,
    stop_ref: list[object] | None = None,
) -> None:
    url = f"http://{HOST}:{port}"

    def open_ui(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    def open_update(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            webbrowser.open(f"{url}/#settings-update")
        except Exception:
            pass

    def capture_hl(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        # Never run blocking capture + SQLite I/O synchronously on the Win32 tray UI thread
        def _bg() -> None:
            try:
                tracker.trigger_manual_capture(is_highlight=True)
            except Exception:
                pass
        threading.Thread(target=_bg, name="TrayCaptureHL", daemon=True).start()

    def toggle_pause(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            tracker.toggle_pause()
        except Exception:
            pass

    def open_data(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            os.startfile(str(DATA_DIR))
        except Exception:
            pass

    def _stop_icon_cleanly(icon: pystray.Icon) -> None:
        try:
            icon.visible = False
        except Exception:
            pass
        try:
            icon.stop()
        except Exception:
            pass

    def restart_app(icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            icon.visible = False
        except Exception:
            pass
        try:
            if on_restart:
                on_restart()
            else:
                icon.stop()
        except Exception:
            _stop_icon_cleanly(icon)

    def quit_app(icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        # Never run blocking shutdown work synchronously inside the Win32 tray menu callback:
        # hide + stop icon immediately so the Win32 message loop exits cleanly, then main.py's
        # `finally:` performs full graceful shutdown & guaranteed process exit.
        _stop_icon_cleanly(icon)

    def pause_label(_item: pystray.MenuItem) -> str:
        try:
            return "恢复自动追踪" if getattr(tracker, "_paused", False) else "暂停自动追踪"
        except Exception:
            return "暂停自动追踪"

    def capture_label(_item: pystray.MenuItem) -> str:
        try:
            from app import db
            hk = str(db.get_all_settings().get("highlight_hotkey") or "Ctrl+Alt+S").upper()
            return f"立即抓拍高光 ({hk})"
        except Exception:
            return "立即抓拍高光 (Ctrl+Alt+S)"

    menu_items = [
        pystray.MenuItem("打开 GameChronicle 面板", open_ui, default=True),
        pystray.MenuItem(capture_label, capture_hl),
        pystray.MenuItem(pause_label, toggle_pause),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("打开数据与导出目录", open_data),
        pystray.MenuItem("检查软件更新", open_update),
    ]
    if on_restart:
        menu_items.append(pystray.MenuItem("重启后台服务", restart_app))
    menu_items.append(pystray.MenuItem("退出 GameChronicle", quit_app))

    menu = pystray.Menu(*menu_items)

    icon = pystray.Icon(
        name="GameChronicle",
        icon=_make_tray_icon(),
        title="GameChronicle · 游戏历程记录",
        menu=menu,
    )
    if stop_ref is not None:
        stop_ref.append(lambda: _stop_icon_cleanly(icon))
    icon.run()
