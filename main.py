"""GameChronicle entry point — local FastAPI server + auto game tracker + Windows system tray."""
from __future__ import annotations

import argparse
import io
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Fix pythonw.exe (windowless mode) where sys.stdout / sys.stderr are None,
# which otherwise crashes uvicorn's logging formatter (`sys.stdout.isatty()`).
_LOG_DIR = Path(__file__).resolve().parent / "data"
_LOG_DIR.mkdir(parents=True, exist_ok=True)
if sys.stdout is None or sys.stderr is None:
    _log_fp = open(_LOG_DIR / "gamechronicle.log", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = _log_fp
    if sys.stderr is None:
        sys.stderr = _log_fp

import uvicorn

from app import db
from app.config import HOST, PORT
from app.server import app, tracker


def _is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def _wait_and_open_browser(url: str, port: int) -> None:
    for _ in range(40):
        if _is_port_in_use(HOST, port):
            webbrowser.open(url)
            return
        time.sleep(0.25)


def main() -> None:
    parser = argparse.ArgumentParser(description="GameChronicle — Windows Game Chronicle & AI Reviewer")
    parser.add_argument("--port", type=int, default=PORT, help=f"Local HTTP port (default {PORT})")
    parser.add_argument("--headless", action="store_true", help="Run without Windows system tray icon")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser on start")
    parser.add_argument("--wait-port", type=float, default=0.0, help="Wait up to N seconds for port release on restart")
    args = parser.parse_args()

    url = f"http://{HOST}:{args.port}"
    if args.wait_port > 0:
        deadline = time.time() + float(args.wait_port)
        while time.time() < deadline and _is_port_in_use(HOST, args.port):
            time.sleep(0.2)
    if _is_port_in_use(HOST, args.port):
        print(f"GameChronicle is already running at {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return

    db.init_db()
    tracker.start()

    config = uvicorn.Config(
        app=app,
        host=HOST,
        port=args.port,
        log_level="warning",
        access_log=False,
        use_colors=False,
    )
    server = uvicorn.Server(config)

    if not args.no_browser:
        threading.Thread(target=_wait_and_open_browser, args=(url, args.port), daemon=True).start()

    if args.headless:
        def _restart_headless() -> None:
            tracker.stop()
            server.should_exit = True
            cmd = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--port",
                str(args.port),
                "--headless",
                "--no-browser",
                "--wait-port",
                "15",
            ]
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            try:
                subprocess.Popen(cmd, cwd=str(Path(__file__).resolve().parent), creationflags=flags, close_fds=True)
            finally:
                os._exit(0)

        from app import updater
        updater.register_restart_handler(_restart_headless)
        print(f"GameChronicle running at {url} (Press Ctrl+C to stop)")
        try:
            server.run()
        finally:
            tracker.stop()
    else:
        srv_thread = threading.Thread(target=server.run, name="UvicornServer", daemon=True)
        srv_thread.start()

        restarting = threading.Event()
        tray_stop_ref: list[object] = []

        def _shutdown() -> None:
            tracker.stop()
            server.should_exit = True

        def _restart() -> None:
            if restarting.is_set():
                return
            restarting.set()
            if tray_stop_ref:
                try:
                    tray_stop_ref[0]()  # type: ignore[operator]
                except Exception:
                    pass
            _shutdown()
            try:
                srv_thread.join(timeout=2.5)
            except Exception:
                pass
            cmd = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--port",
                str(args.port),
                "--no-browser",
                "--wait-port",
                "15",
            ]
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            try:
                subprocess.Popen(
                    cmd,
                    cwd=str(Path(__file__).resolve().parent),
                    creationflags=flags,
                    close_fds=True,
                )
            except Exception as exc:
                print(f"Restart failed: {exc}")

        from app import updater
        from app.tray import run_tray

        updater.register_restart_handler(_restart)
        try:
            run_tray(port=args.port, on_exit=_shutdown, on_restart=_restart, stop_ref=tray_stop_ref)
        finally:
            _shutdown()
            if restarting.is_set():
                try:
                    srv_thread.join(timeout=2.0)
                except Exception:
                    pass
                os._exit(0)


if __name__ == "__main__":
    main()
