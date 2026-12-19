"""Custom Historical Screenshot Folder Indexer, Platform Auto-Discovery & Auto-Session Clusterer.

Allows users to auto-discover existing Steam, GOG Galaxy, PC Xbox (Game Bar), Ubisoft, NVIDIA,
and Switch/NS local screenshot directories, or add/remove/toggle arbitrary custom folders alongside
GameChronicle's built-in capture directory — zero-copy, never modifying or deleting original files.
"""
from __future__ import annotations

import json
import os
import re
import string
import threading
import winreg
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import httpx
from PIL import Image

from app import db, steam_import, video_import
from app.config import DATA_DIR, clean_emulator_game_name, is_non_game_or_launcher

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VIDEO_EXTS = video_import.VIDEO_EXTS
STEAM_APPID_CACHE_FILE = DATA_DIR / "steam_appid_cache.json"

_SCAN_LOCKS_GUARD = threading.Lock()
_SOURCE_SCAN_LOCKS: dict[int, threading.Lock] = {}


def _get_source_scan_lock(source_id: int) -> threading.Lock:
    with _SCAN_LOCKS_GUARD:
        lk = _SOURCE_SCAN_LOCKS.get(source_id)
        if lk is None:
            lk = threading.Lock()
            _SOURCE_SCAN_LOCKS[source_id] = lk
        return lk

# Filename timestamp patterns (most specific first)
_TS_PATTERNS = [
    # Switch / NS2: 2024082021351200-HASH.jpg or 2021021517170400_s.jpg
    re.compile(r"(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\d{2}[-_]"),
    # Standard, Xbox Game Bar & Ubisoft (supports 1-or-2 digit M/D/H, e.g. 2023_5_20 1_00_05 / 2025-10-10-0-13-56)
    re.compile(r"(20\d{2})[-._](\d{1,2})[-._](\d{1,2})[T _.-](\d{1,2})[-._:](\d{1,2})[-._:](\d{1,2})"),
    # Compact 14 digits (Steam: 20240820213512_1.jpg)
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(?!\d)"),
    # GOG Galaxy: 2026-12-05_2252_1.png (YYYY-MM-DD_HHMM)
    re.compile(r"(20\d{2})[-._](\d{1,2})[-._](\d{1,2})[T _.-](\d{2})(\d{2})(?!\d)"),
    # Date only: 2024-08-20 or 2024_08_20
    re.compile(r"(?<!\d)(20\d{2})[-._](\d{1,2})[-._](\d{1,2})(?!\d)"),
]

# NVIDIA / Xbox Game Bar filename prefix like:
#   "Elden Ring Screenshot 2024.06.21..."
#   "A Hat in Time 2023_5_20 1_00_05.png"
#   "A Plague Tale_ Requiem - Windows 2022_10_22 19_22_18.png"
_NAME_PREFIX_RE = re.compile(
    r"^(.+?)(?:\s+Screenshot|\s+截图|\s*[-_]\s*|\s+)(?:20\d{2}[-._]\d{1,2}[-._]\d{1,2}|20\d{2}\d{4})",
    re.IGNORECASE,
)

_CLEAN_SUFFIX_RE = re.compile(
    r"(?:\s*[-–—]\s*(?:Windows|DirectX\s*\d+|DX\d+|Vulkan|OpenGL|Steam|Epic|GOG)|\s*\(TM\)\s*Client|\s+Client|\s+Shipping)+$",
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
    "remote",
    "760",
    "create",
    "video clips",
    "videoclips",
    "videos",
    "share",
    "ps5",
    "ps4",
    "playstation",
    "media",
    "截图",
    "游戏截图",
    "相册",
}

# Obvious non-game desktop/browser captures that Windows Xbox Game Bar sometimes saves into Videos\Captures
_NON_GAME_CAPTURE_KEYWORDS = (
    "google chrome",
    "microsoft edge",
    "mozilla firefox",
    "visual studio code",
    "leetcode",
    "力扣",
    "windows 资源管理器",
    "file explorer",
    "task manager",
    "任务管理器",
    "powershell",
    "命令提示符",
    "屏幕截图",
    "wechat",
    "微信",
    "bilibili",
    "哔哩哔哩",
    "youtube",
    "notepad",
    "记事本",
    "settings",
    "系统设置",
    "腾讯会议",
    "飞书",
    "钉钉",
)


def _canon_game_key(name: str) -> str:
    """Punctuation-insensitive key so 'A Plague Tale_ Requiem' matches 'A Plague Tale: Requiem'."""
    s = (name or "").strip().lower()
    s = s.replace("™", "").replace("®", "").replace("©", "")
    return re.sub(r"[\s_\-:：·'’\".,!?()\[\]【】（）/\\]+", "", s)


def _clean_inferred_game_name(raw: str) -> str:
    s = (raw or "").strip(" -_.")
    s = clean_emulator_game_name(s)
    s = _CLEAN_SUFFIX_RE.sub("", s).strip(" -_.")
    # Replace Windows-sanitized colon "_ " back to ": " (e.g. "A Plague Tale_ Requiem" -> "A Plague Tale: Requiem")
    s = re.sub(r"([A-Za-z0-9])_\s+", r"\1: ", s)
    return s.strip()


def _is_non_game_capture(stem: str) -> bool:
    sl = (stem or "").lower()
    if any(kw in sl for kw in _NON_GAME_CAPTURE_KEYWORDS):
        return True
    # Also filter launcher / OBS / Steam / Xbox client captures by filename prefix
    m = _NAME_PREFIX_RE.match(stem or "")
    if m and is_non_game_or_launcher(name=_clean_inferred_game_name(m.group(1))):
        return True
    return False


def _extract_filename_timestamp(stem: str) -> datetime | None:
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
            elif len(nums) == 5:
                y, mo, d, h, mi = nums
                if 2000 <= y <= 2035 and 1 <= mo <= 12 and 1 <= d <= 31 and h <= 23 and mi <= 59:
                    return datetime(y, mo, d, h, mi, 0)
            elif len(nums) == 3:
                y, mo, d = nums
                if 2000 <= y <= 2035 and 1 <= mo <= 12 and 1 <= d <= 31:
                    return datetime(y, mo, d, 20, 0, 0)
        except ValueError:
            continue
    return None


def _extract_exif_timestamp(fp: Path) -> datetime | None:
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
    return None


def _extract_mtime(fp: Path) -> datetime:
    try:
        return datetime.fromtimestamp(fp.stat().st_mtime)
    except Exception:
        return datetime.now()


def _extract_timestamp(fp: Path, time_mode: str = "auto") -> tuple[datetime, str]:
    """Extract capture timestamp according to `time_mode` (never uses Windows copy ctime!).

    Returns (datetime, kind) where kind is 'filename' | 'exif' | 'mtime'.
    - auto (default): filename -> EXIF -> file mtime (ideal for Switch USB, Steam, GOG, Xbox)
    - mtime: strictly use file modified time (st_mtime)
    - exif: EXIF -> file mtime -> filename
    """
    mode = (time_mode or "auto").lower()
    if mode == "mtime":
        return _extract_mtime(fp), "mtime"

    if mode == "exif":
        ex = _extract_exif_timestamp(fp)
        if ex:
            return ex, "exif"
        return _extract_mtime(fp), "mtime"

    # Default 'auto': filename -> EXIF -> mtime
    fn_dt = _extract_filename_timestamp(fp.stem)
    if fn_dt:
        return fn_dt, "filename"
    ex_dt = _extract_exif_timestamp(fp)
    if ex_dt:
        return ex_dt, "exif"
    return _extract_mtime(fp), "mtime"


_STEAM_APPID_CACHE_LOCK = threading.Lock()


def _load_steam_appid_cache() -> dict[str, str]:
    with _STEAM_APPID_CACHE_LOCK:
        if not STEAM_APPID_CACHE_FILE.exists():
            return {}
        try:
            data = json.loads(STEAM_APPID_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if v}
        except Exception:
            pass
        return {}


def _save_steam_appid_cache(cache: dict[str, str]) -> None:
    with _STEAM_APPID_CACHE_LOCK:
        try:
            STEAM_APPID_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp_f = STEAM_APPID_CACHE_FILE.with_name(
                f".{STEAM_APPID_CACHE_FILE.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            try:
                tmp_f.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp_f, STEAM_APPID_CACHE_FILE)
            finally:
                if tmp_f.exists():
                    try:
                        tmp_f.unlink()
                    except Exception:
                        pass
        except Exception:
            pass


def _parse_steam_shortcutnames(vdf_path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not vdf_path.exists():
        return out
    try:
        text = vdf_path.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'"shortcutnames"\s*\{([^}]*)\}', text, re.IGNORECASE | re.DOTALL)
        if m:
            for pair in re.finditer(r'"(\d+)"\s+"([^"]+)"', m.group(1)):
                out[pair.group(1)] = pair.group(2).strip()
    except Exception:
        pass
    return out


def _fetch_steam_app_name_online(appid: str, proxy: str = "", client: httpx.Client | None = None) -> str:
    url = f"https://store.steampowered.com/api/appdetails?appids={appid}&l=schinese"
    try:
        if client is not None:
            resp = client.get(url)
        else:
            kwargs: dict[str, Any] = {"timeout": 4.0, "follow_redirects": True}
            p_norm = proxy.strip()
            if p_norm:
                kwargs["proxy"] = p_norm if "://" in p_norm else f"http://{p_norm}"
            with httpx.Client(**kwargs) as own_client:
                resp = own_client.get(url)
        if resp.status_code != 200:
            return ""
        data = resp.json()
        entry = data.get(str(appid))
        if isinstance(entry, dict) and entry.get("success") and isinstance(entry.get("data"), dict):
            return str(entry["data"].get("name") or "").strip()
    except Exception:
        pass
    return ""


def _build_steam_appid_map(
    root: Path,
    existing_games: list[dict[str, Any]],
    resolve_online: bool = True,
) -> dict[str, str]:
    """Resolve Steam appid -> human game name via DB, local ACF manifests, VDF, cache & Steam API."""
    mapping: dict[str, str] = {}

    # 1. Existing DB games
    for g in existing_games:
        aid = str(g.get("steam_appid") or "").strip()
        if aid:
            mapping[aid] = g["name"]

    # 2. Local installed Steam .acf manifests across all Steam library folders
    sp = steam_import.find_steam_path()
    if sp:
        for lib in steam_import.get_steam_library_folders(sp):
            sapps = lib / "steamapps"
            if not sapps.exists():
                continue
            for acf in sapps.glob("appmanifest_*.acf"):
                try:
                    kv = steam_import._parse_acf_kv(acf.read_text(encoding="utf-8", errors="ignore"))
                    aid = kv.get("appid", "").strip()
                    nm = kv.get("name", "").strip()
                    if aid and nm and aid not in mapping:
                        mapping[aid] = nm
                except Exception:
                    continue

    # 3. screenshots.vdf shortcutnames (if root is .../760/remote)
    vdf = root.parent / "screenshots.vdf"
    for aid, nm in _parse_steam_shortcutnames(vdf).items():
        if aid not in mapping:
            mapping[aid] = nm

    # 4. Persistent local cache
    cache = _load_steam_appid_cache()
    for aid, nm in cache.items():
        if aid not in mapping:
            mapping[aid] = nm

    # 5. Online lookup for uninstalled Steam appids present directly under `760/remote`
    is_steam_remote = root.name.lower() == "remote" and root.parent.name == "760"
    if resolve_online and is_steam_remote and root.exists():
        missing: list[str] = []
        try:
            for entry in os.scandir(root):
                if entry.is_dir() and entry.name.isdigit() and entry.name not in mapping:
                    if (Path(entry.path) / "screenshots").exists():
                        missing.append(entry.name)
        except Exception:
            pass
        if missing:
            proxy = str(db.get_all_settings().get("ai_proxy") or "").strip()
            cli_kw: dict[str, Any] = {"timeout": 4.0, "follow_redirects": True}
            if proxy:
                cli_kw["proxy"] = proxy if "://" in proxy else f"http://{proxy}"
            updated = False
            # Cap at 50 online lookups per scan, reusing one pooled httpx.Client across workers
            with httpx.Client(**cli_kw) as shared_cli, ThreadPoolExecutor(max_workers=6) as pool:
                futs = {pool.submit(_fetch_steam_app_name_online, aid, proxy, shared_cli): aid for aid in missing[:50]}
                for fut in as_completed(futs):
                    aid = futs[fut]
                    try:
                        nm = fut.result()
                        if nm:
                            mapping[aid] = nm
                            cache[aid] = nm
                            updated = True
                    except Exception:
                        pass
            if updated:
                _save_steam_appid_cache(cache)

    return mapping


def _infer_game_name_and_appid(
    fp: Path,
    root: Path,
    source_label: str,
    existing_by_appid: dict[str, str],
) -> tuple[str, str]:
    """Infer (game_name, steam_appid) from subfolder structure or filename prefix."""
    try:
        rel_parts = fp.relative_to(root).parts[:-1]
    except Exception:
        rel_parts = ()

    # 1. Check meaningful subfolder names (skip pure dates like 2026/08 or generic "screenshots")
    for part in rel_parts:
        pl = part.strip()
        if not pl:
            continue
        if pl.isdigit() and pl in existing_by_appid:
            return existing_by_appid[pl], pl
        if pl.isdigit() and len(pl) >= 1 and root.name.lower() == "remote":
            return f"Steam App {pl}", pl
        if _DATE_FOLDER_RE.match(pl) or pl.lower() in _GENERIC_FOLDERS:
            continue
        return _clean_inferred_game_name(pl) or pl, ""

    # 2. Check filename prefix (e.g. "Cyberpunk 2077 Screenshot 2025.05.01..." or Xbox "A Hat in Time 2023_5_20...")
    m = _NAME_PREFIX_RE.match(fp.stem)
    if m:
        cand = _clean_inferred_game_name(m.group(1))
        if cand and len(cand) >= 2 and cand.lower() not in (
            "screenshot",
            "capture",
            "img",
            "image",
            "photo",
            "hl",
            "auto",
            "obs",
            "vlcsnap",
            "屏幕截图",
        ):
            return cand, ""

    # 3. Fallback to the source label / root folder name
    return source_label or root.name or "历史截图集", ""


def _norm_path_key(p: Path | str) -> str:
    try:
        return str(Path(p).resolve()).lower()
    except Exception:
        return str(p).strip().lower()


def _is_strict_subpath(child: Path, parent: Path) -> bool:
    try:
        cr = child.resolve()
        pr = parent.resolve()
        if cr == pr:
            return False
        cr.relative_to(pr)
        return True
    except Exception:
        return False


def _iter_media(
    root: Path,
    recursive: bool,
    include_videos: bool = True,
    exclude_dirs: set[str] | None = None,
) -> tuple[list[Path], list[Path]]:
    images: list[Path] = []
    videos: list[Path] = []
    if not root.exists() or not root.is_dir():
        return images, videos
    ex_set = exclude_dirs or set()
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            dp = Path(dirpath)
            if _norm_path_key(dp) in ex_set:
                dirnames[:] = []
                continue
            kept_dirs = []
            for d in dirnames:
                if d.startswith(".") or d.lower() == "thumbnails":
                    continue
                if _norm_path_key(dp / d) in ex_set:
                    continue
                kept_dirs.append(d)
            dirnames[:] = kept_dirs
            # Skip PS5/console sidecar poster thumbnails (e.g. Clip_2022.jpg right next to Clip_2022.webm/.mp4)
            dir_vid_stems = {
                Path(fn).stem.lower()
                for fn in filenames
                if Path(fn).suffix.lower() in VIDEO_EXTS
            }
            for fn in filenames:
                pfn = Path(fn)
                suf = pfn.suffix.lower()
                if suf in IMAGE_EXTS:
                    if dir_vid_stems and pfn.stem.lower() in dir_vid_stems:
                        continue
                    images.append(dp / fn)
                elif include_videos and suf in VIDEO_EXTS:
                    videos.append(dp / fn)
    else:
        try:
            entries = [e for e in os.scandir(root) if e.is_file()]
            dir_vid_stems = {
                Path(e.name).stem.lower()
                for e in entries
                if Path(e.name).suffix.lower() in VIDEO_EXTS
            }
            for entry in entries:
                pfn = Path(entry.name)
                suf = pfn.suffix.lower()
                if suf in IMAGE_EXTS:
                    if dir_vid_stems and pfn.stem.lower() in dir_vid_stems:
                        continue
                    images.append(Path(entry.path))
                elif include_videos and suf in VIDEO_EXTS:
                    videos.append(Path(entry.path))
        except Exception:
            pass
    return images, videos


def _get_windows_shell_dirs() -> dict[str, Path]:
    home = Path.home()
    res = {
        "documents": home / "Documents",
        "videos": home / "Videos",
        "pictures": home / "Pictures",
        "captures": home / "Videos" / "Captures",
    }
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as k:
            for key_name, out_k in [
                ("Personal", "documents"),
                ("My Video", "videos"),
                ("My Pictures", "pictures"),
                ("{EDC0FE71-98D8-4F4A-B920-C8DC133CB165}", "captures"),
            ]:
                try:
                    raw, _ = winreg.QueryValueEx(k, key_name)
                    if raw:
                        p = Path(os.path.expandvars(str(raw)))
                        res[out_k] = p
                except FileNotFoundError:
                    pass
    except Exception:
        pass
    if "captures" not in res or not res["captures"].exists():
        alt = res["videos"] / "Captures"
        if alt.exists():
            res["captures"] = alt
    return res


def discover_platform_screenshot_dirs() -> list[dict[str, Any]]:
    """Auto-discover existing local Steam, GOG Galaxy, PC Xbox (Game Bar), Ubisoft, NVIDIA & NS screenshot folders."""
    existing_sources = db.list_screenshot_sources()
    existing_by_path: dict[str, dict[str, Any]] = {}
    for s in existing_sources:
        try:
            existing_by_path[str(Path(s["folder_path"]).resolve()).lower()] = s
        except Exception:
            existing_by_path[(s.get("folder_path") or "").lower()] = s

    candidates: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    def _add_candidate(
        folder: Path,
        label: str,
        platform: str,
        description: str,
        include_videos: bool = True,
        time_mode: str = "auto",
    ) -> None:
        if not folder or not folder.exists() or not folder.is_dir():
            return
        try:
            resolved = str(folder.resolve())
        except Exception:
            resolved = str(folder)
        rkey = resolved.lower()
        if rkey in seen_paths:
            return
        seen_paths.add(rkey)

        imgs, vids = _iter_media(folder, recursive=True, include_videos=True)
        # Skip non-game browser captures in count preview for Windows Game Bar / Xbox Captures
        if platform in ("Xbox / XGP", "其它") and folder.name.lower() == "captures":
            imgs = [p for p in imgs if not _is_non_game_capture(p.stem)]
            vids = [p for p in vids if not _is_non_game_capture(p.stem)]

        total = len(imgs) + len(vids)
        if total == 0:
            return
        ex = existing_by_path.get(rkey)
        candidates.append(
            {
                "label": label,
                "folder_path": resolved,
                "platform": platform,
                "description": description,
                "image_count": len(imgs),
                "video_count": len(vids),
                "total_count": total,
                "include_videos": include_videos and len(vids) > 0,
                "time_mode": time_mode,
                "already_added": ex is not None,
                "existing_source_id": ex["id"] if ex else None,
            }
        )

    # 1. Steam userdata/<uid>/760/remote
    sp = steam_import.find_steam_path()
    if sp:
        ud = sp / "userdata"
        if ud.exists():
            uid_dirs = [u for u in ud.iterdir() if u.is_dir() and (u / "760" / "remote").exists()]
            for u in uid_dirs:
                rem = u / "760" / "remote"
                lbl = "Steam 游戏截图库" if len(uid_dirs) == 1 else f"Steam 游戏截图库 ({u.name})"
                _add_candidate(
                    rem,
                    label=lbl,
                    platform="Steam",
                    description="自动识别 Steam AppID 对应的游戏名称并按游玩时段聚合",
                    include_videos=False,
                    time_mode="auto",
                )

    shell = _get_windows_shell_dirs()
    home = Path.home()

    # 2. GOG Galaxy Screenshots
    gog_dirs: list[Path] = [
        shell["documents"] / "GOG Galaxy" / "Screenshots",
        home / "Documents" / "GOG Galaxy" / "Screenshots",
        home / "OneDrive" / "Documents" / "GOG Galaxy" / "Screenshots",
        home / "OneDrive" / "文档" / "GOG Galaxy" / "Screenshots",
        shell["pictures"] / "GOG Galaxy" / "Screenshots",
    ]
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    gog_cfg = (Path(local_appdata) / "GOG.com" / "Galaxy" / "Configuration" / "config.json") if local_appdata else None
    if gog_cfg and gog_cfg.exists():
        try:
            cfg = json.loads(gog_cfg.read_text(encoding="utf-8", errors="ignore"))
            for k, v in cfg.items():
                if "screen" in k.lower() and isinstance(v, str) and v.strip():
                    gog_dirs.insert(0, Path(v.strip()))
        except Exception:
            pass
    for gd in gog_dirs:
        _add_candidate(
            gd,
            label="GOG Galaxy 游戏截图",
            platform="GOG",
            description="自动按子文件夹识别 GOG 游戏名称与拍摄时间",
            include_videos=False,
            time_mode="auto",
        )

    # 3. PC Xbox / Windows Game Bar Captures (records any PC game; non-Microsoft-Store games classify as 其它)
    for xd in [shell["captures"], shell["videos"] / "Captures", home / "Videos" / "Captures"]:
        _add_candidate(
            xd,
            label="PC Xbox / Game Bar 捕获",
            platform="其它",
            description="自动识别截图与录像，仅微软商店/Xbox 游戏归入 Xbox / XGP，其余非商店游戏归入「其它」",
            include_videos=True,
            time_mode="auto",
        )

    # 4. Ubisoft Connect / Uplay Screenshots
    for ud_dir in [
        shell["pictures"] / "UbisoftConnect",
        shell["pictures"] / "Uplay",
        home / "Pictures" / "UbisoftConnect",
    ]:
        _add_candidate(
            ud_dir,
            label="Ubisoft Connect 截图",
            platform="Ubisoft",
            description="育碧客户端本地游戏截图目录",
            include_videos=False,
            time_mode="auto",
        )

    # 5. NVIDIA GeForce Experience / App Captures
    for nd in [shell["videos"] / "NVIDIA", shell["pictures"] / "NVIDIA"]:
        _add_candidate(
            nd,
            label="NVIDIA 游戏截图 / 录像",
            platform="Windows",
            description="NVIDIA App / GeForce Experience 本地游戏捕获",
            include_videos=True,
            time_mode="auto",
        )

    # 6. Local Switch / NS album folders under Pictures (e.g. "ns游戏截图", "Switch")
    pic_root = shell["pictures"]
    if pic_root.exists():
        try:
            for entry in os.scandir(pic_root):
                if not entry.is_dir():
                    continue
                nl = entry.name.lower()
                if any(k in nl for k in ("ns游戏", "switch", "任天堂", "nintendo")):
                    _add_candidate(
                        Path(entry.path),
                        label=entry.name,
                        platform="Switch / NS2",
                        description="Switch 本地相册目录（支持按原始时间与修改时间精准还原日期）",
                        include_videos=True,
                        time_mode="auto",
                    )
                elif any(k in nl for k in ("ps5", "ps4", "playstation")):
                    _add_candidate(
                        Path(entry.path),
                        label=f"PlayStation ({entry.name})",
                        platform="PlayStation",
                        description="PS5 / PS4 导出截图与录像（自动跳过 CREATE 层级与视频封面副图）",
                        include_videos=True,
                        time_mode="auto",
                    )
        except Exception:
            pass

    # 7. PS5 / PS4 USB export roots on local drives (e.g. F:\PS5, D:\PS5, E:\PS4)
    #    Prefer fixed local drives over removable USB sticks so users don't accidentally index an unplug-able drive.
    fixed_ps_hits: list[tuple[Path, str, str]] = []
    removable_ps_hits: list[tuple[Path, str, str]] = []
    try:
        import ctypes
        _get_drive_type = ctypes.windll.kernel32.GetDriveTypeW
    except Exception:
        _get_drive_type = None

    for letter in string.ascii_uppercase:
        drv_str = f"{letter}:\\"
        drv = Path(drv_str)
        if not drv.exists():
            continue
        dtype = _get_drive_type(drv_str) if _get_drive_type else 3
        is_removable = dtype == 2  # DRIVE_REMOVABLE
        for sub, base_lbl in (
            ("PS5", "PS5 截图与录像库"),
            ("PS4", "PS4 截图与录像库"),
            ("PlayStation", "PlayStation 截图与录像库"),
        ):
            cand = drv / sub
            if cand.exists() and cand.is_dir():
                if is_removable:
                    removable_ps_hits.append((cand, f"{base_lbl} ({letter}: 移动盘)", "移动存储中的 PS 导出目录（建议优先勾选已拷到本地硬盘的副本）"))
                else:
                    fixed_ps_hits.append((cand, f"{base_lbl} ({letter}:)", "PS5 / PS4 导出目录（自动识别 CREATE/Screenshots 与 Video Clips 游戏名、过滤视频封面副图）"))

    # If local fixed drive already has a copy, still list fixed ones first; only add removable if no fixed copy with identical counts
    for cand, lbl, desc in fixed_ps_hits:
        _add_candidate(cand, label=lbl, platform="PlayStation", description=desc, include_videos=True, time_mode="auto")
    if not fixed_ps_hits:
        for cand, lbl, desc in removable_ps_hits:
            _add_candidate(cand, label=lbl, platform="PlayStation", description=desc, include_videos=True, time_mode="auto")

    return candidates


def scan_screenshot_source(
    source_id: int,
    gap_minutes: int = 90,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Scan a registered custom screenshot directory, auto-cluster into sessions & index shots.

    Zero-copy: references user's original files via `external_path` and never modifies or deletes them.
    Preserves any previously generated AI session summaries if matching sessions still exist.
    Serialized per `source_id` so accidental double-clicks never clobber an active scan.
    """
    src_lock = _get_source_scan_lock(source_id)
    with src_lock:
        return _scan_screenshot_source_locked(source_id, gap_minutes=gap_minutes, progress_cb=progress_cb)


def _scan_screenshot_source_locked(
    source_id: int,
    gap_minutes: int = 90,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    def _report(pct: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    src = db.get_screenshot_source(source_id)
    if not src:
        raise ValueError("Screenshot source not found")
    if src["is_builtin"]:
        return {"ok": True, "source": src, "indexed_files": src["file_count"], "sessions_created": 0, "games_matched": 0}

    root = Path(src["folder_path"])
    if not root.exists() or not root.is_dir():
        raise ValueError(f"目录不存在或无法访问：{root}")

    _report(4, f"正在扫描目录「{src['label']}」中的文件...")

    # Preserve existing AI summaries, notes & screenshot highlights/captions before rebuilding clusters
    preserved_ai: dict[tuple[int, str], dict[str, Any]] = {}
    preserved_ai_by_file: dict[str, dict[str, Any]] = {}
    preserved_shots: dict[str, dict[str, Any]] = {}
    with db.get_db() as conn:
        old_rows = conn.execute(
            """
            SELECT id, game_id, started_at, user_note, ai_title, ai_summary, ai_events, ai_status, ai_model, ai_tokens_in, ai_tokens_out, video_path, videos_json
            FROM sessions WHERE source_id = ? AND (ai_status = 'done' OR user_note != '')
            """,
            (source_id,),
        ).fetchall()
        old_sess_by_id: dict[int, dict[str, Any]] = {}
        for r in old_rows:
            rd = dict(r)
            old_sess_by_id[int(rd["id"])] = rd
            preserved_ai[(rd["game_id"], rd["started_at"])] = rd
            if rd.get("video_path"):
                preserved_ai_by_file.setdefault(_norm_path_key(rd["video_path"]), rd)
            try:
                for vc in json.loads(rd.get("videos_json") or "[]"):
                    if isinstance(vc, dict) and vc.get("path"):
                        preserved_ai_by_file.setdefault(_norm_path_key(vc["path"]), rd)
            except Exception:
                pass
        for sr in conn.execute(
            """
            SELECT session_id, external_path, is_highlight, is_ai_picked, caption
            FROM screenshots WHERE source_id = ? AND external_path != ''
            """,
            (source_id,),
        ).fetchall():
            ep_key = _norm_path_key(sr["external_path"])
            if not ep_key:
                continue
            if sr["is_highlight"] or sr["is_ai_picked"] or (sr["caption"] or "").strip():
                preserved_shots[ep_key] = {
                    "is_highlight": bool(sr["is_highlight"]),
                    "is_ai_picked": bool(sr["is_ai_picked"]),
                    "caption": str(sr["caption"] or ""),
                }
            sid_old = sr["session_id"]
            if sid_old is not None and int(sid_old) in old_sess_by_id:
                preserved_ai_by_file.setdefault(ep_key, old_sess_by_id[int(sid_old)])

    include_videos = bool(src.get("include_videos", True))
    time_mode = str(src.get("time_mode") or "auto")

    # 1. Nested/overlapping directory deduplication:
    #    - If a more-specific child folder is already registered as its own source (e.g.
    #      "ns游戏截图\集合啦！动物森友会" inside "ns游戏截图"), skip that subfolder here so
    #      nothing is ever duplicated!
    #    - Also load external_path / video_path already indexed by OTHER sources as a file-level safety net.
    other_sources = [
        s for s in db.list_screenshot_sources()
        if not s.get("is_builtin") and s["id"] != source_id
    ]
    exclude_dirs: set[str] = set()
    for os_item in other_sources:
        op = Path(os_item["folder_path"])
        if _is_strict_subpath(op, root):
            exclude_dirs.add(_norm_path_key(op))

    claimed_files: set[str] = set()
    with db.get_db() as conn:
        for r in conn.execute(
            "SELECT external_path FROM screenshots WHERE external_path != '' AND (source_id IS NULL OR source_id != ?)",
            (source_id,),
        ).fetchall():
            claimed_files.add(_norm_path_key(r["external_path"]))
        for r in conn.execute(
            "SELECT video_path, videos_json FROM sessions WHERE (video_path != '' OR (videos_json != '' AND videos_json != '[]')) AND (source_id IS NULL OR source_id != ?)",
            (source_id,),
        ).fetchall():
            if r["video_path"]:
                claimed_files.add(_norm_path_key(r["video_path"]))
            try:
                for vc in json.loads(r["videos_json"] or "[]"):
                    if isinstance(vc, dict) and vc.get("path"):
                        claimed_files.add(_norm_path_key(vc["path"]))
            except Exception:
                pass

    images, videos = _iter_media(
        root,
        recursive=bool(src.get("recursive", True)),
        include_videos=include_videos,
        exclude_dirs=exclude_dirs,
    )

    skipped_overlap = 0
    if claimed_files:
        before_i, before_v = len(images), len(videos)
        images = [p for p in images if _norm_path_key(p) not in claimed_files]
        videos = [p for p in videos if _norm_path_key(p) not in claimed_files]
        skipped_overlap = (before_i - len(images)) + (before_v - len(videos))

    # Filter out obvious non-game desktop/browser recordings when scanning Windows Game Bar Captures
    is_xbox_captures = (
        src.get("game_id") is None
        and (
            root.name.lower() == "captures"
            or "game bar" in str(src.get("label") or "").lower()
        )
        and (src.get("platform") or "") in ("Xbox / XGP", "Windows", "其它")
    )
    if is_xbox_captures:
        images = [p for p in images if not _is_non_game_capture(p.stem)]
        videos = [p for p in videos if not _is_non_game_capture(p.stem)]

    existing_games = db.list_games()
    games_by_lower: dict[str, dict[str, Any]] = {g["name"].strip().lower(): g for g in existing_games}
    games_by_canon: dict[str, dict[str, Any]] = {_canon_game_key(g["name"]): g for g in existing_games if _canon_game_key(g["name"])}
    games_by_appid: dict[str, dict[str, Any]] = {
        str(g["steam_appid"]).strip(): g for g in existing_games if g.get("steam_appid")
    }
    # For Windows Game Bar Captures, ONLY classify newly discovered games as "Xbox / XGP"
    # if they genuinely belong to PC Microsoft Store / Xbox; all other games default to "其它".
    xbox_store_canon_keys: set[str] = set()
    if is_xbox_captures:
        for g in existing_games:
            pl = str(g.get("platform") or "")
            psrc = str(g.get("playtime_source") or "").lower()
            ext = str(g.get("external_id") or "").lower()
            if pl in ("Xbox / XGP", "Xbox 主机") and ("xbox" in psrc or ext.startswith("xbox")):
                ck_x = _canon_game_key(g["name"])
                if ck_x:
                    xbox_store_canon_keys.add(ck_x)
        try:
            from app import library_scanner
            for xit in (library_scanner._scan_xbox_xgp() or []):
                ck_x = _canon_game_key(str(xit.get("name") or ""))
                if ck_x:
                    xbox_store_canon_keys.add(ck_x)
        except Exception:
            pass
    existing_by_appid = _build_steam_appid_map(root, existing_games, resolve_online=True)
    _report(10, f"发现 {len(images)} 张截图、{len(videos)} 段录像，正在读取时间戳与归类...")

    bound_game_id: int | None = src.get("game_id")
    default_platform = src.get("platform") or "Windows"
    steam_path = steam_import.find_steam_path() if default_platform == "Steam" else None

    def _resolve_gid(fp: Path) -> int | None:
        if bound_game_id is not None:
            return bound_game_id
        gname, appid = _infer_game_name_and_appid(fp, root, src["label"], existing_by_appid)
        if is_non_game_or_launcher(name=gname, steam_appid=appid):
            return None
        if appid and appid in games_by_appid:
            return games_by_appid[appid]["id"]
        key = gname.strip().lower()
        ckey = _canon_game_key(gname)
        g = games_by_lower.get(key) or (games_by_canon.get(ckey) if ckey else None)
        if not g:
            cover_name = ""
            if appid and steam_path:
                cov_src = steam_import._find_local_cover(steam_path, appid)
                if cov_src:
                    cover_name = steam_import.copy_steam_cover(str(cov_src), appid)
            target_plat = default_platform
            if is_xbox_captures:
                target_plat = "Xbox / XGP" if (ckey and ckey in xbox_store_canon_keys) else "其它"
            g, _created = db.find_or_create_game(
                {
                    "name": gname,
                    "platform": target_plat,
                    "steam_appid": appid,
                    "cover_path": cover_name,
                    "status": "playing",
                    "auto_capture": False,
                    "notes": f"由历史媒体目录「{src['label']}」自动识别创建",
                }
            )
            games_by_lower[key] = g
            if ckey:
                games_by_canon[ckey] = g
            if appid:
                games_by_appid[appid] = g
        return g["id"]

    # Group discovered images AND videos into ONE unified per-game timeline so nearby clips & shots cluster together!
    per_game_items: dict[int, list[dict[str, Any]]] = defaultdict(list)
    img_end_pct = 20 if videos else 90
    img_weight = img_end_pct - 10
    n_imgs = len(images)

    for idx_i, fp in enumerate(images, start=1):
        gid = _resolve_gid(fp)
        if gid is None:
            continue

        ts, ts_kind = _extract_timestamp(fp, time_mode=time_mode)
        w, h, fsize = 0, 0, 0
        try:
            fsize = fp.stat().st_size
            with Image.open(fp) as im:
                w, h = im.size
        except Exception:
            continue

        per_game_items[gid].append(
            {
                "kind": "image",
                "path": fp,
                "ts": ts,
                "end_ts": ts,
                "ts_kind": ts_kind,
                "width": w,
                "height": h,
                "file_size": fsize,
            }
        )
        if n_imgs and (idx_i % 25 == 0 or idx_i == n_imgs):
            pct = 10 + int(img_weight * idx_i / n_imgs)
            _report(pct, f"「{src['label']}」已读取截图 {idx_i}/{n_imgs}")

    # Probe video timestamps quickly (header-only) so clips cluster seamlessly alongside nearby screenshots
    from datetime import timedelta
    n_vids = len(videos)
    for idx_v, vp in enumerate(videos, start=1):
        try:
            gid = _resolve_gid(vp)
            if gid is None:
                continue
            vmeta = video_import.probe_video(vp, time_mode=time_mode)
            v_start: datetime = vmeta["started_at"]
            v_dur = float(vmeta["duration_seconds"] or 0.0)
            v_end = v_start + timedelta(seconds=max(0.0, v_dur))
            per_game_items[gid].append(
                {
                    "kind": "video",
                    "path": vp,
                    "ts": v_start,
                    "end_ts": v_end,
                    "ts_kind": "video",
                    "duration": max(1, int(round(v_dur))) if v_dur > 0 else 0,
                    "meta": vmeta,
                }
            )
        except Exception:
            continue

    # Rebuild indexed rows cleanly for this source
    _report(img_end_pct + 1, f"「{src['label']}」正在写入 {len(per_game_items)} 款游戏的统一历程聚类...")
    db.clear_source_records(source_id)

    total_sessions = 0
    total_files = 0
    videos_parsed = 0
    gap_sec = max(10, int(gap_minutes)) * 60
    bulk_shots: list[dict[str, Any]] = []
    pending_video_jobs: list[tuple[int, int, dict[str, Any]]] = []  # (gid, session_id, vitem)

    for gid, items in per_game_items.items():
        items.sort(key=lambda x: x["ts"])
        # Cluster BOTH screenshots and videos together by timestamp proximity!
        clusters: list[list[dict[str, Any]]] = []
        for item in items:
            if not clusters:
                clusters.append([item])
                continue
            cur_end = max(x["end_ts"] for x in clusters[-1])
            if (item["ts"] - cur_end).total_seconds() > gap_sec:
                clusters.append([item])
            else:
                clusters[-1].append(item)

        for cl in clusters:
            cl_imgs = [x for x in cl if x["kind"] == "image"]
            cl_vids = [x for x in cl if x["kind"] == "video"]

            start_dt = cl[0]["ts"]
            end_dt = max(x["end_ts"] for x in cl)
            span = max(0, int((end_dt - start_dt).total_seconds()))
            total_vdur = sum(int(v["duration"]) for v in cl_vids)

            if cl_imgs:
                # Single standalone screenshot has no duration span -> record 0s instead of fabricating 15 min
                est_dur = max(900, span + 600, total_vdur) if (len(cl) > 1 or cl_vids) else 0
            else:
                last_vd = int(cl_vids[-1]["duration"]) if cl_vids else 0
                est_dur = max(total_vdur, span + last_vd) if span <= 1800 else max(total_vdur, span)
                est_dur = max(1, est_dur)

            start_iso = start_dt.strftime("%Y-%m-%d %H:%M:%S")
            end_iso = end_dt.strftime("%Y-%m-%d %H:%M:%S")

            all_mtime = bool(cl_imgs) and not cl_vids and all(it["ts_kind"] == "mtime" for it in cl_imgs)
            if time_mode == "auto" and all_mtime and len(cl_imgs) >= 4 and span <= 600:
                default_note = f"来自历史目录：{src['label']}（未检测到原始拍摄时间，已暂用修改时间；可点「笔记/时间」校准日期）"
            elif cl_vids and cl_imgs:
                default_note = f"来自历史目录：{src['label']}（含 {len(cl_vids)} 段录像）"
            elif cl_vids:
                default_note = (
                    f"录像解析：{cl_vids[0]['path'].name} | 来自目录：{src['label']}"
                    if len(cl_vids) == 1
                    else f"来自历史目录：{src['label']}（含 {len(cl_vids)} 段录像）"
                )
            else:
                default_note = f"来自历史目录：{src['label']}"

            # Start with empty videos list; only clips whose ffmpeg extraction succeeds get attached cleanly
            sess = db.create_session(
                game_id=gid,
                started_at=start_iso,
                ended_at=end_iso,
                duration_seconds=est_dur,
                source="folder",
                user_note=default_note,
                source_id=source_id,
                video_path="",
                videos=[],
            )
            prev = preserved_ai.get((gid, start_iso))
            if not prev:
                # Fallback: match by overlapping file path (handles sessions whose started_at was manually calibrated)
                for cl_it in cl:
                    cand_p = preserved_ai_by_file.get(_norm_path_key(cl_it["path"]))
                    if cand_p and int(cand_p.get("game_id") or 0) == int(gid):
                        prev = cand_p
                        break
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

            for item in cl_imgs:
                shot_meta = preserved_shots.get(_norm_path_key(item["path"])) or {}
                bulk_shots.append(
                    {
                        "game_id": gid,
                        "session_id": sess["id"],
                        "file_path": "",
                        "capture_type": "folder",
                        "is_highlight": bool(shot_meta.get("is_highlight", False)),
                        "is_ai_picked": bool(shot_meta.get("is_ai_picked", False)),
                        "caption": str(shot_meta.get("caption") or ""),
                        "width": item["width"],
                        "height": item["height"],
                        "file_size": item["file_size"],
                        "captured_at": item["ts"].strftime("%Y-%m-%d %H:%M:%S"),
                        "source_id": source_id,
                        "external_path": str(item["path"]),
                    }
                )
                total_files += 1

            for vitem in cl_vids:
                pending_video_jobs.append((gid, sess["id"], vitem))

    if bulk_shots:
        db.add_screenshots_bulk(bulk_shots)

    # Extract keyframes for all clustered videos directly into their unified sessions
    matched_gids = set(per_game_items.keys())
    n_jobs = len(pending_video_jobs)
    vid_start_pct = img_end_pct + 2
    vid_span_pct = max(1, 99 - vid_start_pct)
    for idx_v, (gid, sid, vitem) in enumerate(pending_video_jobs, start=1):
        vp = vitem["path"]
        pct = vid_start_pct + int(vid_span_pct * (idx_v - 1) / max(1, n_jobs))
        _report(pct, f"「{src['label']}」抽帧录像 {idx_v}/{n_jobs}：{vp.name[:32]}")
        try:
            res_v = video_import.import_video_to_game(
                game_id=gid,
                video_path=vp,
                interval_seconds=None,
                user_note="",
                dedup=True,
                source_id=source_id,
                max_frames=36,
                time_mode=time_mode,
                attach_session_id=sid,
                probed_meta=vitem["meta"],
            )
            total_files += int(res_v.get("kept_frames") or 0)
            videos_parsed += 1
        except Exception:
            continue

    # Prune any empty 0-screenshot sessions (e.g. corrupted video where ffmpeg extracted 0 frames)
    with db.get_db() as conn:
        empty_rows = conn.execute(
            """
            SELECT id FROM sessions
            WHERE source_id = ? AND NOT EXISTS (SELECT 1 FROM screenshots sh WHERE sh.session_id = sessions.id)
            """,
            (source_id,),
        ).fetchall()
        if empty_rows:
            eids = [r["id"] for r in empty_rows]
            ph = ",".join("?" for _ in eids)
            conn.execute(f"DELETE FROM sessions WHERE id IN ({ph})", eids)
            total_sessions = max(0, total_sessions - len(eids))

    updated_src = db.update_screenshot_source(
        source_id,
        {"last_scanned_at": db.now_iso(), "file_count": total_files},
    )
    dedup_note = ""
    if exclude_dirs or skipped_overlap:
        dedup_note = f"（已自动去重 {len(exclude_dirs)} 个子目录 / {skipped_overlap} 个重叠文件）"
    _report(100, f"「{src['label']}」完成：{total_files} 帧 · {total_sessions} 次历程{dedup_note}")
    return {
        "ok": True,
        "source": updated_src,
        "indexed_files": total_files,
        "videos_parsed": videos_parsed,
        "sessions_created": total_sessions,
        "games_matched": len(matched_gids),
        "excluded_subfolders": len(exclude_dirs),
        "skipped_overlap": skipped_overlap,
    }


def pick_folder_dialog(initial_dir: str = "") -> str:
    """Open the modern Windows 11 Explorer-style folder picker (COM IFileOpenDialog)."""
    from app.win_dialogs import pick_modern_folder

    return pick_modern_folder(title="选择游戏历史截图 / 录像目录", initial_dir=initial_dir)
