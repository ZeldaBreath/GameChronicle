"""Open-source Software Updater for GameChronicle (GitHub Releases + Git Fast-Forward).

Safety guarantees:
- NEVER touches or overwrites `data/` (SQLite DB, screenshots, covers, exports, thumbs) or `.venv/`.
- Automatically creates a WAL-safe SQLite backup under `data/backups/` before applying any update.
- Respects the user's configured HTTP proxy (`ai_proxy`) so GitHub checks work behind proxies.
- Supports both Git-cloned developer installs (`git pull --ff-only`) and GitHub Release ZIP installs.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import httpx

from app import db
from app.config import BASE_DIR, DATA_DIR, DB_PATH, HOST, PORT
from app.version import (
    APP_VERSION,
    CREATE_NO_WINDOW,
    DEFAULT_UPDATE_BRANCH,
    DEFAULT_UPDATE_REPO,
    get_version_info,
)

_UPDATE_CACHE_LOCK = threading.Lock()
_UPDATE_CACHE: dict[str, Any] = {"data": None, "expires": 0.0, "repo": "", "channel": ""}
_RESTART_HANDLER: Callable[[], None] | None = None

# Top-level files/directories that may be safely refreshed by a Release ZIP update.
# User data (`data/`) and virtualenv (`.venv/`) are strictly excluded.
_SAFE_UPDATE_PREFIXES = (
    "app/",
    "web/",
    "scripts/",
    "main.py",
    "requirements.txt",
    "README.md",
    "LICENSE",
    "NOTICE.md",
    "start_gamechronicle.bat",
    "start_debug.bat",
    "start_silent.vbs",
    "install.bat",
    "setup.bat",
)

_ALLOWED_GITHUB_DOWNLOAD_HOSTS = {
    "github.com",
    "api.github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


def _normalize_proxy(raw: Any) -> str | None:
    p = str(raw or "").strip()
    if not p:
        return None
    return p if "://" in p else f"http://{p}"


def _python_utf8_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _console_python_exe() -> str:
    """Resolve sibling python.exe when running under pythonw.exe so pip stdout/stderr capture works cleanly."""
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        cand = py.with_name("python.exe")
        if cand.is_file():
            return str(cand)
    return str(py)


def register_restart_handler(fn: Callable[[], None]) -> None:
    """Register main.py's graceful restart callback so both tray & web UI share one clean path."""
    global _RESTART_HANDLER
    _RESTART_HANDLER = fn


def request_app_restart(delay_seconds: float = 0.55) -> bool:
    """Schedule a clean self-restart shortly after the HTTP response is sent."""
    if _RESTART_HANDLER is not None:
        t = threading.Timer(delay_seconds, _RESTART_HANDLER)
        t.daemon = True
        t.start()
        return True
    # Fallback if running under external uvicorn
    def _fallback_restart() -> None:
        exe = Path(sys.executable)
        if exe.name.lower() == "python.exe":
            pyw = exe.with_name("pythonw.exe")
            if pyw.is_file():
                exe = pyw
        cmd = [
            str(exe),
            str((BASE_DIR / "main.py").resolve()),
            "--port",
            str(PORT),
            "--no-browser",
            "--wait-port",
            "25",
        ]
        if exe.name.lower() == "pythonw.exe":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        log_path = DATA_DIR / "gamechronicle.log"
        try:
            db.close_connection()
        except Exception:
            pass
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(log_path, "ab") as log_fp:
                subprocess.Popen(
                    cmd,
                    cwd=str(BASE_DIR),
                    stdin=subprocess.DEVNULL,
                    stdout=log_fp,
                    stderr=subprocess.STDOUT,
                    env=_python_utf8_env(),
                    creationflags=flags,
                    close_fds=True,
                )
        finally:
            os._exit(0)

    t = threading.Timer(delay_seconds, _fallback_restart)
    t.daemon = True
    t.start()
    return True


def _parse_semver(v: str) -> tuple[int, int, int, int, int]:
    """Parse version/tag into a fixed 5-tuple `(major, minor, patch, patch4, is_stable)`.

    Guarantees `v1.0.0 == 1.0.0 == v1.0`, `v1.0.0-rc1 < 1.0.0 < v1.0.1`, and `v0.9.9 < 1.0.0`.
    """
    raw = str(v or "").strip()
    if not raw:
        return (0, 0, 0, 0, 0)
    # Strip build metadata (+...) first, then detect prerelease (-... or alpha/beta/rc)
    no_build = raw.split("+", 1)[0].strip()
    core_part = no_build
    is_prerelease = False
    if "-" in no_build:
        core_part, pre_part = no_build.split("-", 1)
        if pre_part.strip():
            is_prerelease = True
    elif re.search(r"(?:alpha|beta|rc|pre|dev)", no_build, re.IGNORECASE):
        is_prerelease = True
        core_part = re.split(r"(?:alpha|beta|rc|pre|dev)", no_build, maxsplit=1, flags=re.IGNORECASE)[0]
    cleaned = re.sub(r"^[^0-9]*", "", core_part.strip())
    nums = [int(x) for x in re.findall(r"\d+", cleaned)[:4]]
    if not nums:
        return (0, 0, 0, 0, 0)
    while len(nums) < 4:
        nums.append(0)
    return (nums[0], nums[1], nums[2], nums[3], 0 if is_prerelease else 1)


def _pick_release_zip_url(rd: dict[str, Any]) -> str:
    """Pick the application release .zip asset (never a voice/model/audio pack) or fall back to zipball_url."""
    excluded_tokens = ("voice", "audio", "model", "tts", "pack", "checksum", "sha256")
    preferred = ""
    fallback_asset = ""
    for asset in (rd.get("assets") or []):
        aname = str(asset.get("name") or "").lower()
        dl = str(asset.get("browser_download_url") or "").strip()
        if not dl or not aname.endswith(".zip"):
            continue
        if any(tok in aname for tok in excluded_tokens):
            continue
        if "gamechronicle" in aname and not preferred:
            preferred = dl
        elif not fallback_asset:
            fallback_asset = dl
    return preferred or fallback_asset or str(rd.get("zipball_url") or "").strip()


def _is_allowed_download_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme == "https" and (
            host in _ALLOWED_GITHUB_DOWNLOAD_HOSTS or host.endswith(".githubusercontent.com")
        )
    except Exception:
        return False


def _file_sha256(p: Path) -> str:
    if not p.is_file():
        return ""
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sanitize_repo(repo: str) -> str:
    r = str(repo or "").strip()
    r = re.sub(r"^https?://github\.com/", "", r, flags=re.IGNORECASE).strip("/")
    r = r.removesuffix(".git")
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r):
        return r
    return DEFAULT_UPDATE_REPO


def _route_client_configs(timeout: float = 12.0) -> list[tuple[str, dict[str, Any]]]:
    s = db.get_all_settings()
    proxy = _normalize_proxy(s.get("ai_proxy"))
    sys_has_proxy = False
    try:
        import urllib.request
        sys_has_proxy = bool(urllib.request.getproxies())
    except Exception:
        sys_has_proxy = False
    base: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=min(12.0, timeout)),
        "follow_redirects": True,
        "headers": {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GameChronicle/{APP_VERSION}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    }
    routes: list[tuple[str, dict[str, Any]]] = []
    if proxy:
        routes.append(("应用代理", {**base, "trust_env": False, "proxy": proxy}))
    if sys_has_proxy:
        routes.append(("系统代理", {**base, "trust_env": True}))
    routes.append(("直连", {**base, "trust_env": False}))
    return routes


def _download_zip_dual_route(
    url: str,
    dst_zip: Path,
    *,
    label: str,
    start_pct: int,
    span_pct: int,
    rep_cb: Any,
    cancel_event: Any = None,
    cancel_msg: str = "更新已撤销",
) -> None:
    routes = _route_client_configs(timeout=180.0)
    last_err: Exception | None = None
    for idx_r, (r_lbl, r_kw) in enumerate(routes):
        if cancel_event and cancel_event.is_set():
            from app.task_manager import TaskCancelledError
            raise TaskCancelledError(cancel_msg)
        rep_cb(start_pct, f"正在下载{label}（{r_lbl}）..." if idx_r == 0 else f"上一通道失败，自动切换{r_lbl}重试下载{label}...")
        try:
            with httpx.Client(**r_kw) as client:
                with client.stream("GET", url) as resp:
                    if resp.status_code >= 400:
                        raise RuntimeError(f"下载{label}失败 (HTTP {resp.status_code})")
                    total = int(resp.headers.get("Content-Length") or 0)
                    got = 0
                    with dst_zip.open("wb") as fp:
                        for chunk in resp.iter_bytes(65536):
                            if cancel_event and cancel_event.is_set():
                                from app.task_manager import TaskCancelledError
                                raise TaskCancelledError(cancel_msg)
                            fp.write(chunk)
                            got += len(chunk)
                            if total > 0:
                                pct = start_pct + int(min(1.0, got / total) * span_pct)
                                rep_cb(pct, f"正在下载{label}（{r_lbl}）... {got / 1024 / 1024:.1f} / {total / 1024 / 1024:.1f} MB")
            return
        except Exception as exc:
            if cancel_event and cancel_event.is_set():
                raise
            last_err = exc
            if dst_zip.exists():
                try:
                    dst_zip.unlink()
                except Exception:
                    pass
            continue
    raise RuntimeError(f"下载{label}失败（已尝试代理与直连）：{last_err}")


def _build_client(timeout: float = 12.0) -> httpx.Client:
    s = db.get_all_settings()
    proxy = _normalize_proxy(s.get("ai_proxy"))
    return httpx.Client(
        timeout=timeout,
        proxy=proxy,
        follow_redirects=True,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GameChronicle/{APP_VERSION}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )


def get_cached_update_status() -> dict[str, Any]:
    v = get_version_info()
    s = db.get_all_settings()
    repo = _sanitize_repo(str(s.get("update_repo") or DEFAULT_UPDATE_REPO))
    channel = str(s.get("update_channel") or "auto").strip().lower()
    with _UPDATE_CACHE_LOCK:
        cached = (
            dict(_UPDATE_CACHE["data"])
            if (_UPDATE_CACHE["repo"] == repo and _UPDATE_CACHE["channel"] == channel and _UPDATE_CACHE["data"])
            else None
        )
    return {
        "ok": True,
        "current": v,
        "repo": repo,
        "repo_url": f"https://github.com/{repo}",
        "releases_url": f"https://github.com/{repo}/releases",
        "auto_check": bool(s.get("update_auto_check", True)),
        "channel": channel,
        "cached_check": cached,
    }


def _github_rate_limit_msg(resp: httpx.Response) -> str | None:
    if resp.status_code == 429 or (
        resp.status_code == 403 and str(resp.headers.get("X-RateLimit-Remaining") or "").strip() == "0"
    ):
        return f"GitHub API 请求频率受限（HTTP {resp.status_code}），请稍后再试或切换代理节点"
    return None


def check_for_updates(force: bool = False, repo_override: str = "", channel_override: str = "") -> dict[str, Any]:
    """Check GitHub Releases (and Git main branch commits for git installs / pre-release repos)."""
    s = db.get_all_settings()
    repo = _sanitize_repo(repo_override or str(s.get("update_repo") or DEFAULT_UPDATE_REPO))
    channel = (channel_override or str(s.get("update_channel") or "auto")).strip().lower()
    now = time.time()

    with _UPDATE_CACHE_LOCK:
        if (
            not force
            and _UPDATE_CACHE["data"]
            and _UPDATE_CACHE["repo"] == repo
            and _UPDATE_CACHE["channel"] == channel
            and now < _UPDATE_CACHE["expires"]
        ):
            return dict(_UPDATE_CACHE["data"])

    cur = get_version_info()
    result: dict[str, Any] = {
        "ok": True,
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "repo": repo,
        "repo_url": f"https://github.com/{repo}",
        "releases_url": f"https://github.com/{repo}/releases",
        "current_version": cur["version"],
        "current_commit": cur["commit_short"],
        "install_mode": cur["install_mode"],
        "has_update": False,
        "update_kind": "",  # "release" | "git"
        "latest_version": cur["version"],
        "latest_commit": cur["commit_short"],
        "behind_commits": 0,
        "release_name": "",
        "release_notes": "",
        "release_url": f"https://github.com/{repo}/releases",
        "download_url": "",
        "published_at": "",
        "message": "当前已是最新版本",
    }

    try:
        with _build_client(timeout=14.0) as client:
            # 1. Check latest GitHub Release
            rel_found = False
            if channel in ("auto", "release"):
                rr = client.get(f"https://api.github.com/repos/{repo}/releases/latest")
                if rr.status_code == 200:
                    rd = rr.json()
                    tag = str(rd.get("tag_name") or "").strip()
                    rel_ver = tag.lstrip("vV") or cur["version"]
                    rel_found = True
                    result["latest_version"] = rel_ver
                    result["release_name"] = str(rd.get("name") or tag)
                    result["release_notes"] = str(rd.get("body") or "").strip()[:6000]
                    result["release_url"] = str(rd.get("html_url") or result["releases_url"])
                    result["published_at"] = str(rd.get("published_at") or "")[:10]
                    result["download_url"] = _pick_release_zip_url(rd)
                    if _parse_semver(rel_ver) > _parse_semver(cur["version"]):
                        result["has_update"] = True
                        result["update_kind"] = "release"
                        result["message"] = f"发现新发行版 v{rel_ver}（当前 v{cur['version']}）"
                elif rr.status_code not in (404,):
                    rl_msg = _github_rate_limit_msg(rr)
                    raise RuntimeError(rl_msg or f"GitHub Releases 查询返回 HTTP {rr.status_code}")

            # 2. Check Git branch commits (for git installs on auto/main, or informational when no Release exists yet)
            should_check_commits = (
                not result["has_update"]
                and (
                    channel == "main"
                    or (channel == "auto" and (cur["install_mode"] == "git" or not rel_found))
                    or (channel == "release" and not rel_found)
                )
            )
            if should_check_commits:
                branch = cur["branch"] or DEFAULT_UPDATE_BRANCH
                cr = client.get(f"https://api.github.com/repos/{repo}/commits/{branch}")
                if cr.status_code == 200:
                    cd = cr.json()
                    remote_sha = str(cd.get("sha") or "")
                    remote_short = remote_sha[:7]
                    remote_date = str((cd.get("commit") or {}).get("committer", {}).get("date") or "")[:10]
                    remote_msg = str((cd.get("commit") or {}).get("message") or "").splitlines()[0]
                    result["latest_commit"] = remote_short
                    result["published_at"] = result["published_at"] or remote_date
                    result["download_url"] = result["download_url"] or f"https://api.github.com/repos/{repo}/zipball/{branch}"
                    if not rel_found:
                        result["release_url"] = f"https://github.com/{repo}/commits/{branch}"

                    if cur["commit_sha"] and remote_sha and remote_sha.lower() != cur["commit_sha"].lower():
                        # Check commit comparison so local-ahead commits never trigger a false update!
                        cmp_r = client.get(f"https://api.github.com/repos/{repo}/compare/{cur['commit_sha']}...{branch}")
                        if cmp_r.status_code == 200:
                            cmp_d = cmp_r.json()
                            ahead = int(cmp_d.get("ahead_by") or 0)
                            if ahead > 0:
                                result["has_update"] = True
                                result["update_kind"] = "git"
                                result["behind_commits"] = ahead
                                result["release_name"] = f"{branch} 分支最新提交 ({remote_short})"
                                result["release_url"] = f"https://github.com/{repo}/commits/{branch}"
                                notes = []
                                for c in (cmp_d.get("commits") or [])[-12:]:
                                    csha = str(c.get("sha") or "")[:7]
                                    cmsg = str((c.get("commit") or {}).get("message") or "").splitlines()[0]
                                    notes.append(f"- `{csha}` {cmsg}")
                                result["release_notes"] = "\n".join(reversed(notes))
                                result["message"] = f"发现 {ahead} 个新提交可更新（最新 {remote_short}）"
                            else:
                                result["message"] = f"当前已是最新版本（v{cur['version']} · {cur['commit_short']}）"
                        else:
                            result["release_notes"] = f"- `{remote_short}` {remote_msg}"
                    elif not cur["commit_sha"] and channel == "main":
                        result["message"] = f"主分支最新提交 {remote_short} · {remote_date}（发行版安装请按正式 Release 升级）"
                    elif not cur["commit_sha"] and not rel_found:
                        result["message"] = f"仓库暂无正式 Release（主分支最新提交 {remote_short} · {remote_date}）"
                    else:
                        result["message"] = f"当前已是最新版本（v{cur['version']}{(' · ' + cur['commit_short']) if cur['commit_short'] else ''}）"
                elif cr.status_code == 404:
                    result["message"] = f"未找到仓库 {repo}（若仓库为私有，公开开源后即可自动检查更新）"
                elif not rel_found:
                    rl_msg = _github_rate_limit_msg(cr)
                    raise RuntimeError(rl_msg or f"GitHub API 返回 HTTP {cr.status_code}")

    except Exception as exc:
        return {
            **result,
            "ok": False,
            "error": f"检查更新失败：{exc}（若无法直连 GitHub，请在上方配置 HTTP 代理后重试）",
        }

    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["data"] = dict(result)
        _UPDATE_CACHE["repo"] = repo
        _UPDATE_CACHE["channel"] = channel
        _UPDATE_CACHE["expires"] = now + 1800.0
    return result


def backup_database(tag_label: str = "pre_update") -> str:
    """Create a WAL-safe online SQLite backup before updating/rolling back (retains latest 12 backups)."""
    backups_dir = DATA_DIR / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    safe_lbl = re.sub(r"[^A-Za-z0-9._-]+", "_", str(tag_label or "pre_update")).strip("_")[:40] or "pre_update"
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backups_dir / f"chronicle_{safe_lbl}_{ts}.db"
    if dest.exists():
        dest = backups_dir / f"chronicle_{safe_lbl}_{ts}_{secrets.token_hex(2)}.db"
    if DB_PATH.exists():
        src_conn: sqlite3.Connection | None = None
        dst_conn: sqlite3.Connection | None = None
        try:
            src_conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
            dst_conn = sqlite3.connect(str(dest), timeout=30.0)
            src_conn.backup(dst_conn)
        finally:
            if dst_conn is not None:
                dst_conn.close()
            if src_conn is not None:
                src_conn.close()
    # Keep latest 12 snapshots across updates & rollbacks
    old = sorted(backups_dir.glob("chronicle_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for extra in old[12:]:
        try:
            extra.unlink()
        except Exception:
            pass
    return str(dest)


def list_db_backups() -> list[dict[str, Any]]:
    """List local WAL-safe SQLite database snapshots under data/backups/."""
    backups_dir = DATA_DIR / "backups"
    if not backups_dir.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(backups_dir.glob("chronicle_*.db"), key=lambda x: x.stat().st_mtime, reverse=True)[:15]:
        try:
            st = p.stat()
            out.append(
                {
                    "filename": p.name,
                    "size_mb": round(st.st_size / (1024 * 1024), 2),
                    "created_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "kind": "回退前快照" if "switch" in p.name or "rollback" in p.name else ("恢复前保护" if "restore" in p.name else "更新前快照"),
                }
            )
        except Exception:
            continue
    return out


def restore_database_backup(filename: str) -> dict[str, Any]:
    """Safely restore a previous SQLite snapshot using online SQLite backup API (takes safety backup first)."""
    fname = Path(str(filename or "").strip()).name
    if not fname or not fname.startswith("chronicle_") or not fname.endswith(".db"):
        raise ValueError("无效的快照文件名")
    backups_root = (DATA_DIR / "backups").resolve()
    src = (backups_root / fname).resolve()
    try:
        src.relative_to(backups_root)
    except ValueError as exc:
        raise ValueError("非法的快照路径") from exc
    if not src.is_file():
        raise FileNotFoundError(f"未找到数据库快照：{fname}")

    # Validate snapshot integrity & schema before touching live DB
    chk_conn: sqlite3.Connection | None = None
    try:
        chk_conn = sqlite3.connect(str(src), timeout=10.0)
        qc = chk_conn.execute("PRAGMA quick_check").fetchone()
        if not qc or str(qc[0]).lower() != "ok":
            raise ValueError("数据库快照校验失败（文件可能已损坏）")
        tbls = {str(r[0]) for r in chk_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if not {"games", "settings"} <= tbls:
            raise ValueError("该文件不是有效的 GameChronicle 数据库快照")
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"快照文件无法作为 SQLite 数据库打开：{exc}") from exc
    finally:
        if chk_conn is not None:
            chk_conn.close()

    with db.suspended_connection():
        safety_path = backup_database("pre_restore")
        src_conn: sqlite3.Connection | None = None
        dst_conn: sqlite3.Connection | None = None
        try:
            src_conn = sqlite3.connect(str(src), timeout=30.0)
            dst_conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
            src_conn.backup(dst_conn)
        finally:
            if dst_conn is not None:
                dst_conn.close()
            if src_conn is not None:
                src_conn.close()
    return {
        "ok": True,
        "restored": fname,
        "safety_backup": Path(safety_path).name,
        "restart_required": True,
        "message": f"已恢复数据库快照 {fname}（恢复前已自动留存 {Path(safety_path).name}），建议重启后台服务刷新缓存",
    }


def _run_git(args: list[str], proxy: str = "", timeout: float = 90.0) -> subprocess.CompletedProcess:
    cmd = ["git"]
    norm_proxy = _normalize_proxy(proxy)
    if norm_proxy:
        cmd.extend(["-c", f"http.proxy={norm_proxy}", "-c", f"https.proxy={norm_proxy}"])
    cmd.extend(args)
    return subprocess.run(
        cmd,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        timeout=timeout,
    )


def _is_safe_rel_path(rel: str) -> bool:
    norm = rel.replace("\\", "/").lstrip("/")
    if not norm:
        return False
    parts = norm.split("/")
    if ".." in parts or "__pycache__" in parts or norm.endswith((".pyc", ".pyo")):
        return False
    if norm.startswith(("data/", ".venv/", ".git/", "tmp/")):
        return False
    return any(norm == p or (p.endswith("/") and norm.startswith(p)) for p in _SAFE_UPDATE_PREFIXES)


def _atomic_replace_file(src_file: Path, dst_file: Path) -> None:
    """Replace `dst_file` via same-directory temp file + os.replace with brief retry for Windows read locks."""
    dst_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst_file.parent / f".{dst_file.name}.{secrets.token_hex(3)}.upd"
    try:
        shutil.copy2(src_file, tmp_dst)
        for attempt in range(5):
            try:
                os.replace(tmp_dst, dst_file)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.08 * (attempt + 1))
    finally:
        if tmp_dst.exists():
            try:
                tmp_dst.unlink()
            except OSError:
                pass


def _extract_zip_safely(zip_path: Path) -> int:
    """Validate and stage safe app files from a Release/Zipball archive, then atomically replace into BASE_DIR."""
    base_resolved = BASE_DIR.resolve()
    stage_dir = DATA_DIR / "backups" / f"_update_stage_{secrets.token_hex(4)}"
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            file_members = [m for m in zf.infolist() if not m.is_dir()]
            norm_files = [m.filename.replace("\\", "/").lstrip("/") for m in file_members]
            # Detect single top-level wrapper folder (GitHub zipball or packaged release dir)
            roots = {n.split("/", 1)[0] for n in norm_files if "/" in n}
            strip_root = ""
            if len(roots) == 1:
                root_name = next(iter(roots))
                prefix = root_name + "/"
                if all(n.startswith(prefix) for n in norm_files):
                    strip_root = prefix

            staged_pairs: list[tuple[Path, Path]] = []
            for member, norm_name in zip(file_members, norm_files):
                rel = norm_name[len(strip_root):] if (strip_root and norm_name.startswith(strip_root)) else norm_name
                if not _is_safe_rel_path(rel):
                    continue
                dst = (BASE_DIR / rel).resolve()
                try:
                    dst.relative_to(base_resolved)
                except ValueError:
                    continue
                staged = stage_dir / rel
                staged.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src_f, staged.open("wb") as out_f:
                    shutil.copyfileobj(src_f, out_f)
                staged_pairs.append((staged, dst))

            if not staged_pairs:
                return 0

            # All staged files extracted cleanly — now atomically swap into place
            for staged, dst in staged_pairs:
                _atomic_replace_file(staged, dst)
            return len(staged_pairs)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)


def apply_update(
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Safely back up DB, pull/download latest code (preserving data/ & .venv/), and sync Python deps."""
    def _rep(p: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(p, msg)
            except Exception:
                pass

    _rep(5, "正在校验最新版本信息...")
    info = check_for_updates(force=True)
    if not info.get("ok"):
        raise RuntimeError(info.get("error") or "无法连接更新源")
    if not info.get("has_update"):
        return {"ok": True, "updated": False, "restart_required": False, "summary_text": info.get("message") or "当前已是最新版本"}

    _rep(12, "正在备份本地游戏数据库 (chronicle.db)...")
    backup_path = backup_database()
    req_before = _file_sha256(BASE_DIR / "requirements.txt")
    s = db.get_all_settings()
    proxy = _normalize_proxy(s.get("ai_proxy")) or ""

    if cancel_event and cancel_event.is_set():
        from app.task_manager import TaskCancelledError
        raise TaskCancelledError("更新已撤销")

    if info.get("install_mode") == "git" and (BASE_DIR / ".git").exists():
        # Git fast-forward update (also cleanly handles detached HEAD after a previous tag rollback)
        _rep(22, "正在检查本地工作区状态...")
        st = _run_git(["status", "--porcelain"], timeout=10.0)
        if st.stdout.strip():
            raise RuntimeError("检测到本地源码有未提交修改，为防覆盖已中止自动更新；请先提交或暂存本地改动，或前往 GitHub 手动下载。")
        vinfo = get_version_info()
        branch = vinfo.get("branch") or DEFAULT_UPDATE_BRANCH
        if vinfo.get("detached"):
            _rep(28, f"检测到处于历史标签状态，正在切回分支 {branch}...")
            r_sw = _run_git(["checkout", branch], timeout=30.0)
            if r_sw.returncode != 0:
                raise RuntimeError(f"切回分支 {branch} 失败：{r_sw.stderr.strip()[:260]}")
        _rep(35, f"正在拉取远端更新 (origin/{branch})...")
        r_fetch = _run_git(["fetch", "origin", branch], proxy=proxy, timeout=90.0)
        if r_fetch.returncode != 0:
            raise RuntimeError(f"git fetch 失败：{r_fetch.stderr.strip()[:300]}")
        _rep(65, "正在应用快进合并 (git pull --ff-only)...")
        r_pull = _run_git(["pull", "--ff-only", "origin", branch], proxy=proxy, timeout=90.0)
        if r_pull.returncode != 0:
            raise RuntimeError(f"git pull 失败（可能与远端分支分叉）：{r_pull.stderr.strip()[:300]}")
    else:
        # Release / Zipball download & safe staged overwrite (never touches data/ or .venv/)
        dl_url = str(info.get("download_url") or "").strip()
        if not dl_url or not _is_allowed_download_url(dl_url):
            raise RuntimeError("未找到受信任的 GitHub 更新包下载地址，请点击「前往 GitHub Releases」手动下载。")
        tmp_zip = DATA_DIR / "backups" / f"_update_pkg_{secrets.token_hex(3)}.zip"
        try:
            _download_zip_dual_route(
                dl_url,
                tmp_zip,
                label="更新包",
                start_pct=20,
                span_pct=45,
                rep_cb=_rep,
                cancel_event=cancel_event,
                cancel_msg="更新已撤销",
            )
            _rep(68, "正在校验并解压更新文件（严格保留 data/ 用户数据）...")
            extracted = _extract_zip_safely(tmp_zip)
            if extracted == 0:
                raise RuntimeError("更新包内未发现有效程序文件")
        finally:
            if tmp_zip.exists():
                try:
                    tmp_zip.unlink()
                except Exception:
                    pass

    # Sync Python dependencies if requirements.txt changed
    req_after = _file_sha256(BASE_DIR / "requirements.txt")
    deps_updated = False
    if req_after and req_after != req_before:
        _rep(82, "检测到依赖变更，正在自动同步 Python 依赖...")
        pip_cmd = [_console_python_exe(), "-m", "pip", "install", "-r", str(BASE_DIR / "requirements.txt"), "--disable-pip-version-check", "-q"]
        if proxy:
            pip_cmd.extend(["--proxy", proxy])
        r_pip = subprocess.run(
            pip_cmd,
            cwd=str(BASE_DIR),
            env=_python_utf8_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=240,
        )
        if r_pip.returncode != 0:
            raise RuntimeError(f"代码已更新，但依赖同步失败：{r_pip.stderr.strip()[:260]}")
        deps_updated = True

    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["data"] = None
        _UPDATE_CACHE["expires"] = 0.0
    ver_label = f"v{info['latest_version']}" if info.get("update_kind") == "release" else f"提交 {info.get('latest_commit')}"
    summary = f"已更新至 {ver_label}{'（依赖已同步）' if deps_updated else ''}，点击「重启后台服务」立即生效"
    _rep(100, summary)
    return {
        "ok": True,
        "updated": True,
        "restart_required": True,
        "backup_path": backup_path,
        "deps_updated": deps_updated,
        "summary_text": summary,
    }


def list_stable_releases(repo_override: str = "", include_prerelease: bool = False) -> dict[str, Any]:
    """Fetch available stable GitHub Releases (plus local Git tags fallback) for version switching / rollback."""
    s = db.get_all_settings()
    repo = _sanitize_repo(repo_override or str(s.get("update_repo") or DEFAULT_UPDATE_REPO))
    cur = get_version_info()
    cur_ver = str(cur.get("version") or "").lstrip("vV")
    cur_sem = _parse_semver(cur_ver)
    releases: list[dict[str, Any]] = []
    source_note = ""

    try:
        with _build_client(timeout=14.0) as client:
            rr = client.get(f"https://api.github.com/repos/{repo}/releases", params={"per_page": 25})
            if rr.status_code == 200:
                for rd in rr.json() or []:
                    if rd.get("draft"):
                        continue
                    is_pre = bool(rd.get("prerelease"))
                    if is_pre and not include_prerelease:
                        continue
                    tag = str(rd.get("tag_name") or "").strip()
                    if not tag:
                        continue
                    ver = tag.lstrip("vV")
                    dl_url = _pick_release_zip_url(rd)
                    releases.append(
                        {
                            "tag_name": tag,
                            "version": ver,
                            "name": str(rd.get("name") or tag).strip(),
                            "published_at": str(rd.get("published_at") or "")[:10],
                            "prerelease": is_pre,
                            "download_url": dl_url,
                            "html_url": str(rd.get("html_url") or f"https://github.com/{repo}/releases/tag/{tag}"),
                            "notes_preview": str(rd.get("body") or "").strip()[:400],
                            "is_current": bool(cur_ver and (_parse_semver(ver) == cur_sem)),
                        }
                    )
                source_note = f"GitHub Releases ({len(releases)} 个稳定版)" if releases else "仓库尚未发布正式 Release"
            elif rr.status_code == 404:
                source_note = "仓库暂未公开或尚未发布正式 Release"
            else:
                rl_msg = _github_rate_limit_msg(rr)
                source_note = rl_msg or f"GitHub Releases 查询返回 HTTP {rr.status_code}"
    except Exception as exc:
        source_note = f"拉取 GitHub Releases 失败：{exc}"

    # Fallback: list local git tags if running from a git clone and no releases published yet
    if not releases and (BASE_DIR / ".git").exists():
        try:
            rt = _run_git(["tag", "--sort=-creatordate", "--format=%(refname:short)|%(creatordate:short)"], timeout=8.0)
            if rt.returncode == 0:
                for line in (rt.stdout or "").splitlines()[:20]:
                    parts = line.split("|", 1)
                    tag = parts[0].strip()
                    if not tag:
                        continue
                    ver = tag.lstrip("vV")
                    releases.append(
                        {
                            "tag_name": tag,
                            "version": ver,
                            "name": f"本地标签 {tag}",
                            "published_at": parts[1].strip() if len(parts) > 1 else "",
                            "prerelease": False,
                            "download_url": "",
                            "html_url": f"https://github.com/{repo}/releases/tag/{tag}",
                            "notes_preview": "",
                            "is_current": bool(cur_ver and (_parse_semver(ver) == cur_sem)),
                        }
                    )
                if releases:
                    source_note = f"本地 Git 标签 ({len(releases)} 个)"
        except Exception:
            pass

    return {
        "ok": True,
        "repo": repo,
        "current_version": cur_ver,
        "install_mode": cur.get("install_mode", "release"),
        "releases": releases,
        "backups": list_db_backups(),
        "source_note": source_note,
    }


def rollback_to_version(
    target_tag: str,
    download_url: str = "",
    repo_override: str = "",
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Safely switch / rollback to any specified stable release tag (or 'main') with pre-switch DB snapshot."""
    def _rep(p: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(p, msg)
            except Exception:
                pass

    tag = str(target_tag or "").strip()
    if not tag or not re.fullmatch(r"[A-Za-z0-9._/-]{1,64}", tag) or ".." in tag:
        raise ValueError("无效的目标版本号 / 标签名")

    s = db.get_all_settings()
    repo = _sanitize_repo(repo_override or str(s.get("update_repo") or DEFAULT_UPDATE_REPO))
    proxy = _normalize_proxy(s.get("ai_proxy")) or ""
    cur = get_version_info()

    _rep(10, f"切换至 {tag} 前正在自动备份本地数据库快照...")
    backup_path = backup_database(tag_label=f"pre_switch_{tag}")
    req_before = _file_sha256(BASE_DIR / "requirements.txt")

    if cancel_event and cancel_event.is_set():
        from app.task_manager import TaskCancelledError
        raise TaskCancelledError("版本切换已撤销")

    if cur.get("install_mode") == "git" and (BASE_DIR / ".git").exists():
        _rep(24, "正在检查本地源码工作区...")
        st = _run_git(["status", "--porcelain"], timeout=10.0)
        if st.stdout.strip():
            raise RuntimeError("检测到本地源码有未提交改动，为避免覆盖已中止切换；请先提交或暂存本地修改。")
        _rep(40, "正在同步远端版本标签...")
        _run_git(["fetch", "origin", "--tags"], proxy=proxy, timeout=90.0)
        if tag == DEFAULT_UPDATE_BRANCH:
            _rep(65, f"正在切回主分支 {DEFAULT_UPDATE_BRANCH} 并拉取最新提交...")
            r1 = _run_git(["checkout", DEFAULT_UPDATE_BRANCH], timeout=30.0)
            if r1.returncode != 0:
                raise RuntimeError(f"切换分支失败：{r1.stderr.strip()[:260]}")
            r2 = _run_git(["pull", "--ff-only", "origin", DEFAULT_UPDATE_BRANCH], proxy=proxy, timeout=90.0)
            if r2.returncode != 0:
                raise RuntimeError(f"拉取主分支失败：{r2.stderr.strip()[:260]}")
        else:
            _rep(65, f"正在切换代码至稳定版本 {tag}...")
            r_co = _run_git(["checkout", "--detach", tag], timeout=30.0)
            if r_co.returncode != 0:
                raise RuntimeError(f"未找到或无法切换至标签 {tag}：{r_co.stderr.strip()[:260]}")
    else:
        dl = str(download_url or "").strip()
        if not dl:
            dl = f"https://api.github.com/repos/{repo}/zipball/{tag}"
        if not _is_allowed_download_url(dl):
            raise ValueError("仅允许从 GitHub 官方地址下载版本包")
        tmp_zip = DATA_DIR / "backups" / f"_rollback_pkg_{secrets.token_hex(3)}.zip"
        try:
            _download_zip_dual_route(
                dl,
                tmp_zip,
                label=f"版本 {tag} 程序包",
                start_pct=22,
                span_pct=44,
                rep_cb=_rep,
                cancel_event=cancel_event,
                cancel_msg="版本切换已撤销",
            )
            _rep(70, "正在覆盖程序文件（严格保留 data/ 数据库、截图与封面）...")
            extracted = _extract_zip_safely(tmp_zip)
            if extracted == 0:
                raise RuntimeError("目标版本压缩包内未发现有效程序文件")
        finally:
            if tmp_zip.exists():
                try:
                    tmp_zip.unlink()
                except Exception:
                    pass

    req_after = _file_sha256(BASE_DIR / "requirements.txt")
    deps_updated = False
    if req_after and req_after != req_before:
        _rep(84, "正在同步目标版本 Python 依赖...")
        pip_cmd = [_console_python_exe(), "-m", "pip", "install", "-r", str(BASE_DIR / "requirements.txt"), "--disable-pip-version-check", "-q"]
        if proxy:
            pip_cmd.extend(["--proxy", proxy])
        r_pip = subprocess.run(
            pip_cmd,
            cwd=str(BASE_DIR),
            env=_python_utf8_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=240,
        )
        if r_pip.returncode != 0:
            raise RuntimeError(f"代码已切换，但依赖同步失败：{r_pip.stderr.strip()[:260]}")
        deps_updated = True

    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["data"] = None
        _UPDATE_CACHE["expires"] = 0.0
    summary = f"已安全切换至 {tag}（已留存快照 {Path(backup_path).name}），点击「重启后台服务」立即生效"
    _rep(100, summary)
    return {
        "ok": True,
        "target_tag": tag,
        "backup_path": backup_path,
        "deps_updated": deps_updated,
        "restart_required": True,
        "summary_text": summary,
    }
