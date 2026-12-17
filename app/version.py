"""Application version & open-source repository metadata for GameChronicle."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from app.config import BASE_DIR

APP_NAME = "GameChronicle"
APP_VERSION = "1.0.0"
DEFAULT_UPDATE_REPO = "ZeldaBreath/GameChronicle"
DEFAULT_UPDATE_BRANCH = "main"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _git_output(args: list[str], timeout: float = 3.0) -> str:
    if not (BASE_DIR / ".git").exists():
        return ""
    try:
        r = subprocess.run(
            ["git", *args],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=timeout,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def get_version_info() -> dict[str, Any]:
    is_git = (BASE_DIR / ".git").exists()
    sha = _git_output(["rev-parse", "HEAD"]) if is_git else ""
    branch = _git_output(["rev-parse", "--abbrev-ref", "HEAD"]) if is_git else ""
    commit_date = _git_output(["log", "-1", "--format=%ci"]) if is_git else ""
    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "install_mode": "git" if is_git else "release",
        "branch": branch or DEFAULT_UPDATE_BRANCH,
        "commit_sha": sha,
        "commit_short": sha[:7] if sha else "",
        "commit_date": commit_date[:19] if commit_date else "",
        "default_repo": DEFAULT_UPDATE_REPO,
    }
