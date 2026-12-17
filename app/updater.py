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
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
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
_UPDATE_CACHE: dict[str, Any] = {"data": None, "expires": 0.0, "repo": ""}
_RESTART_HANDLER: Callable[[], None] | None = None

# Top-level files/directories that may be safely refreshed by a Release ZIP update.
# User data (`data/`) and virtualenv (`.venv/`) are strictly excluded.
_SAFE_UPDATE_PREFIXES = (
    "app/",
    "web/",
    "main.py",
    "requirements.txt",
    "README.md",
    "LICENSE",
    "start_gamechronicle.bat",
    "start_debug.bat",
    "start_silent.vbs",
)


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
        cmd = [
            sys.executable,
            str((BASE_DIR / "main.py").resolve()),
            "--port",
            str(PORT),
            "--no-browser",
            "--wait-port",
            "15",
        ]
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        try:
            subprocess.Popen(cmd, cwd=str(BASE_DIR), env=_python_utf8_env(), creationflags=flags, close_fds=True)
        finally:
            os._exit(0)

    t = threading.Timer(delay_seconds, _fallback_restart)
    t.daemon = True
    t.start()
    return True


def _parse_semver(v: str) -> tuple[int, ...]:
    cleaned = re.sub(r"^[^0-9]*", "", str(v or "").strip())
    nums = [int(x) for x in re.findall(r"\d+", cleaned)[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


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


def _build_client(timeout: float = 12.0) -> httpx.Client:
    s = db.get_all_settings()
    raw_proxy = str(s.get("ai_proxy") or "").strip()
    proxy = (raw_proxy if "://" in raw_proxy else f"http://{raw_proxy}") if raw_proxy else None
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
    with _UPDATE_CACHE_LOCK:
        cached = dict(_UPDATE_CACHE["data"]) if (_UPDATE_CACHE["repo"] == repo and _UPDATE_CACHE["data"]) else None
    return {
        "ok": True,
        "current": v,
        "repo": repo,
        "repo_url": f"https://github.com/{repo}",
        "releases_url": f"https://github.com/{repo}/releases",
        "auto_check": bool(s.get("update_auto_check", True)),
        "channel": str(s.get("update_channel") or "auto"),
        "cached_check": cached,
    }


def check_for_updates(force: bool = False, repo_override: str = "", channel_override: str = "") -> dict[str, Any]:
    """Check GitHub Releases (and Git main branch commits for git installs / pre-release repos)."""
    s = db.get_all_settings()
    repo = _sanitize_repo(repo_override or str(s.get("update_repo") or DEFAULT_UPDATE_REPO))
    channel = (channel_override or str(s.get("update_channel") or "auto")).strip().lower()
    now = time.time()

    with _UPDATE_CACHE_LOCK:
        if not force and _UPDATE_CACHE["data"] and _UPDATE_CACHE["repo"] == repo and now < _UPDATE_CACHE["expires"]:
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
                    # Prefer a .zip release asset; fall back to GitHub's source zipball
                    dl_url = ""
                    for asset in (rd.get("assets") or []):
                        aname = str(asset.get("name") or "").lower()
                        if aname.endswith(".zip"):
                            dl_url = str(asset.get("browser_download_url") or "")
                            break
                    result["download_url"] = dl_url or str(rd.get("zipball_url") or "")
                    if _parse_semver(rel_ver) > _parse_semver(cur["version"]):
                        result["has_update"] = True
                        result["update_kind"] = "release"
                        result["message"] = f"发现新发行版 v{rel_ver}（当前 v{cur['version']}）"
                elif rr.status_code not in (404,):
                    raise RuntimeError(f"GitHub Releases 查询返回 HTTP {rr.status_code}")

            # 2. Check Git branch commits (when running from git clone OR no Release has been published yet)
            if not result["has_update"] and (cur["install_mode"] == "git" or not rel_found or channel == "main"):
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
                    elif not cur["commit_sha"] and not rel_found:
                        result["message"] = f"仓库暂无正式 Release（主分支最新提交 {remote_short} · {remote_date}）"
                    else:
                        result["message"] = f"当前已是最新版本（v{cur['version']}{(' · ' + cur['commit_short']) if cur['commit_short'] else ''}）"
                elif cr.status_code == 404:
                    result["message"] = f"未找到仓库 {repo}（若仓库为私有，公开开源后即可自动检查更新）"
                elif not rel_found:
                    raise RuntimeError(f"GitHub API 返回 HTTP {cr.status_code}")

    except Exception as exc:
        return {
            **result,
            "ok": False,
            "error": f"检查更新失败：{exc}（若无法直连 GitHub，请在上方配置 HTTP 代理后重试）",
        }

    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["data"] = dict(result)
        _UPDATE_CACHE["repo"] = repo
        _UPDATE_CACHE["expires"] = now + 1800.0
    return result


def backup_database(tag_label: str = "pre_update") -> str:
    """Create a WAL-safe online SQLite backup before updating/rolling back (retains latest 12 backups)."""
    backups_dir = DATA_DIR / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    safe_lbl = re.sub(r"[^A-Za-z0-9._-]+", "_", str(tag_label or "pre_update")).strip("_")[:40] or "pre_update"
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backups_dir / f"chronicle_{safe_lbl}_{ts}.db"
    if DB_PATH.exists():
        src_conn: sqlite3.Connection | None = None
        dst_conn: sqlite3.Connection | None = None
        try:
            src_conn = sqlite3.connect(str(DB_PATH))
            dst_conn = sqlite3.connect(str(dest))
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
    src = (DATA_DIR / "backups" / fname).resolve()
    backups_root = (DATA_DIR / "backups").resolve()
    if not str(src).lower().startswith(str(backups_root).lower()) or not src.is_file():
        raise FileNotFoundError(f"未找到数据库快照：{fname}")

    safety_path = backup_database("pre_restore")
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(src))
        dst_conn = sqlite3.connect(str(DB_PATH))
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
    if proxy:
        cmd.extend(["-c", f"http.proxy={proxy}", "-c", f"https.proxy={proxy}"])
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
    if not norm or ".." in norm.split("/"):
        return False
    if norm.startswith(("data/", ".venv/", ".git/", "tmp/")):
        return False
    return any(norm == p or norm.startswith(p) for p in _SAFE_UPDATE_PREFIXES)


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
    proxy = str(s.get("ai_proxy") or "").strip()

    if cancel_event and cancel_event.is_set():
        from app.task_manager import TaskCancelledError
        raise TaskCancelledError("更新已撤销")

    if info.get("install_mode") == "git" and (BASE_DIR / ".git").exists():
        # Git fast-forward update
        _rep(22, "正在检查本地工作区状态...")
        st = _run_git(["status", "--porcelain"], timeout=10.0)
        if st.stdout.strip():
            raise RuntimeError("检测到本地源码有未提交修改，为防覆盖已中止自动更新；请先提交或暂存本地改动，或前往 GitHub 手动下载。")
        branch = get_version_info().get("branch") or DEFAULT_UPDATE_BRANCH
        _rep(35, f"正在拉取远端更新 (origin/{branch})...")
        r_fetch = _run_git(["fetch", "origin", branch], proxy=proxy, timeout=90.0)
        if r_fetch.returncode != 0:
            raise RuntimeError(f"git fetch 失败：{r_fetch.stderr.strip()[:300]}")
        _rep(65, "正在应用快进合并 (git pull --ff-only)...")
        r_pull = _run_git(["pull", "--ff-only", "origin", branch], proxy=proxy, timeout=90.0)
        if r_pull.returncode != 0:
            raise RuntimeError(f"git pull 失败（可能与远端分支分叉）：{r_pull.stderr.strip()[:300]}")
    else:
        # Release / Zipball download & safe overwrite (never touches data/ or .venv/)
        dl_url = str(info.get("download_url") or "").strip()
        if not dl_url:
            raise RuntimeError("未找到可用的更新包下载地址，请点击「前往 GitHub Releases」手动下载。")
        tmp_zip = DATA_DIR / "backups" / "_update_pkg.zip"
        try:
            _rep(20, "正在下载更新包...")
            with _build_client(timeout=180.0) as client:
                with client.stream("GET", dl_url) as resp:
                    if resp.status_code >= 400:
                        raise RuntimeError(f"下载更新包失败 (HTTP {resp.status_code})")
                    total = int(resp.headers.get("Content-Length") or 0)
                    got = 0
                    with tmp_zip.open("wb") as fp:
                        for chunk in resp.iter_bytes(65536):
                            if cancel_event and cancel_event.is_set():
                                from app.task_manager import TaskCancelledError
                                raise TaskCancelledError("更新已撤销")
                            fp.write(chunk)
                            got += len(chunk)
                            if total > 0:
                                pct = 20 + int(min(1.0, got / total) * 45)
                                _rep(pct, f"正在下载更新包... {got / 1024 / 1024:.1f} / {total / 1024 / 1024:.1f} MB")
            _rep(68, "正在校验并解压更新文件（严格保留 data/ 用户数据）...")
            with zipfile.ZipFile(tmp_zip, "r") as zf:
                names = zf.namelist()
                # Detect GitHub zipball top-level wrapper dir (e.g. ZeldaBreath-GameChronicle-abc1234/)
                roots = {n.split("/", 1)[0] for n in names if "/" in n}
                strip_root = (next(iter(roots)) + "/") if len(roots) == 1 and all(n.startswith(next(iter(roots)) + "/") for n in names) else ""
                extracted = 0
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    rel = member.filename[len(strip_root):] if (strip_root and member.filename.startswith(strip_root)) else member.filename
                    if not _is_safe_rel_path(rel):
                        continue
                    dst = (BASE_DIR / rel).resolve()
                    if not str(dst).lower().startswith(str(BASE_DIR.resolve()).lower()):
                        continue
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member, "r") as src_f, dst.open("wb") as out_f:
                        shutil.copyfileobj(src_f, out_f)
                    extracted += 1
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
                    dl_url = ""
                    for asset in (rd.get("assets") or []):
                        if str(asset.get("name") or "").lower().endswith(".zip"):
                            dl_url = str(asset.get("browser_download_url") or "")
                            break
                    dl_url = dl_url or str(rd.get("zipball_url") or "")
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
                            "is_current": (ver == cur_ver and cur_ver != ""),
                        }
                    )
                source_note = f"GitHub Releases ({len(releases)} 个稳定版)"
            elif rr.status_code == 404:
                source_note = "仓库暂未公开或尚未发布正式 Release"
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
                            "is_current": (ver == cur_ver and cur_ver != ""),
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


def _extract_zip_safely(zip_path: Path) -> int:
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        roots = {n.split("/", 1)[0] for n in names if "/" in n}
        strip_root = (next(iter(roots)) + "/") if len(roots) == 1 and all(n.startswith(next(iter(roots)) + "/") for n in names) else ""
        extracted = 0
        for member in zf.infolist():
            if member.is_dir():
                continue
            rel = member.filename[len(strip_root):] if (strip_root and member.filename.startswith(strip_root)) else member.filename
            if not _is_safe_rel_path(rel):
                continue
            dst = (BASE_DIR / rel).resolve()
            if not str(dst).lower().startswith(str(BASE_DIR.resolve()).lower()):
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src_f, dst.open("wb") as out_f:
                shutil.copyfileobj(src_f, out_f)
            extracted += 1
        return extracted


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
    proxy = str(s.get("ai_proxy") or "").strip()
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
        tmp_zip = DATA_DIR / "backups" / "_rollback_pkg.zip"
        try:
            _rep(22, f"正在下载版本 {tag} 程序包...")
            with _build_client(timeout=180.0) as client:
                with client.stream("GET", dl) as resp:
                    if resp.status_code >= 400:
                        raise RuntimeError(f"下载版本 {tag} 失败 (HTTP {resp.status_code})")
                    total = int(resp.headers.get("Content-Length") or 0)
                    got = 0
                    with tmp_zip.open("wb") as fp:
                        for chunk in resp.iter_bytes(65536):
                            if cancel_event and cancel_event.is_set():
                                from app.task_manager import TaskCancelledError
                                raise TaskCancelledError("版本切换已撤销")
                            fp.write(chunk)
                            got += len(chunk)
                            if total > 0:
                                pct = 22 + int(min(1.0, got / total) * 44)
                                _rep(pct, f"正在下载 {tag}... {got / 1024 / 1024:.1f} / {total / 1024 / 1024:.1f} MB")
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
