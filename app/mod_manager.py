"""Game MOD Scanner, Manager & Safe Importer (Steam Workshop + Local Mod Folders + ZIP Import).

Supports:
- Auto-scanning Steam Workshop items across all Steam library folders
- Auto-scanning common PC game mod folders (Mods, BepInEx/plugins, UE4SS, Paks/~mods, nativePC, reframework, Data/.esp)
- Safe one-click ZIP / file MOD import (with strict zip-slip protection)
- Lossless enable / disable toggling via sibling `.gc_disabled_mods/` folder
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from app import db, game_launcher, steam_import
from app.config import DATA_DIR

MANAGED_MODS_ROOT = DATA_DIR / "mods"

_COMMON_MOD_REL_DIRS = (
    "Mods",
    "BepInEx/plugins",
    "MelonLoader/Mods",
    "UE4SS/Mods",
    "Content/Paks/~mods",
    "Paks/~mods",
    "nativePC",
    "reframework/plugins",
    "plugins",
    "scripts",
)

_MOD_FILE_EXTS = {
    ".pak", ".dll", ".asi", ".esp", ".esm", ".esl", ".bsa", ".ba2",
    ".lua", ".jar", ".vpk", ".mod", ".scs", ".package", ".ts4script",
    ".ips", ".bps", ".xdelta", ".pchtxt", ".nro",
}


def _dir_size(p: Path) -> int:
    if p.is_file():
        try:
            return p.stat().st_size
        except Exception:
            return 0
    tot = 0
    try:
        for sub in p.rglob("*"):
            if sub.is_file():
                try:
                    tot += sub.stat().st_size
                except Exception:
                    pass
    except Exception:
        pass
    return tot


def _read_mod_meta(item: Path) -> tuple[str, str, str, str]:
    """Try reading name/version/author/description from common mod manifest JSONs."""
    if item.is_file():
        return (item.stem, "", "", "")
    for mf in ("manifest.json", "mod.json", "info.json", "modinfo.json", "metadata.json", "package.json"):
        mp = item / mf
        if mp.exists() and mp.is_file():
            try:
                d = json.loads(mp.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(d, dict):
                    nm = str(d.get("Name") or d.get("name") or d.get("title") or item.name).strip()
                    ver = str(d.get("Version") or d.get("version") or "").strip()
                    au = str(d.get("Author") or d.get("author") or "").strip()
                    desc = str(d.get("Description") or d.get("description") or "").strip()[:180]
                    return (nm or item.name, ver[:32], au[:48], desc)
            except Exception:
                pass
    return (item.name, "", "", "")


def _find_steam_workshop_dir(appid: str) -> Path | None:
    if not appid or not appid.isdigit():
        return None
    steam_root = steam_import.find_steam_path()
    if not steam_root:
        return None
    for lib in steam_import.get_steam_library_folders(steam_root):
        cand = lib / "steamapps" / "workshop" / "content" / appid
        if cand.exists() and cand.is_dir():
            return cand
    return None


def _find_game_mod_dirs(install_dir: str, game_id: int) -> list[Path]:
    found: list[Path] = []
    seen_norm: set[str] = set()

    def _add_dir(p: Path) -> None:
        if not (p.exists() and p.is_dir()):
            return
        try:
            key = os.path.normcase(os.path.normpath(str(p.resolve())))
        except Exception:
            key = os.path.normcase(os.path.normpath(str(p)))
        if key not in seen_norm:
            seen_norm.add(key)
            found.append(p)

    if install_dir:
        root = Path(install_dir)
        if root.exists() and root.is_dir():
            for rel in _COMMON_MOD_REL_DIRS:
                _add_dir(root / rel)
            # Also scan Unreal Engine `<GameName>/Content/Paks/~mods`
            try:
                for paks in root.glob("*/Content/Paks/~mods"):
                    _add_dir(paks)
            except Exception:
                pass
    _add_dir(MANAGED_MODS_ROOT / f"game_{game_id}")
    return found


def scan_game_mods(game_id: int) -> dict[str, Any]:
    """Discover installed local & Steam Workshop MODs for a game and sync into `game_mods`."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("游戏不存在")

    linfo = game_launcher.resolve_launch_info(game_id)
    install_dir = linfo.get("install_dir") or ""
    mod_dirs = _find_game_mod_dirs(install_dir, game_id)
    ws_dir = _find_steam_workshop_dir(str(g.get("steam_appid") or ""))

    discovered_paths: set[str] = set()

    # 1. Scan Steam Workshop items
    if ws_dir:
        for child in sorted(ws_dir.iterdir()):
            if child.name.startswith("."):
                continue
            p_str = str(child)
            discovered_paths.add(p_str.lower())
            nm, ver, au, desc = _read_mod_meta(child)
            if nm == child.name and child.name.isdigit():
                nm = f"创意工坊 MOD #{child.name}"
            db.upsert_game_mod(
                game_id,
                {
                    "name": nm,
                    "version": ver,
                    "author": au or "Steam Workshop",
                    "source": "workshop",
                    "mod_path": p_str,
                    "disabled_path": "",
                    "enabled": True,
                    "size_bytes": _dir_size(child),
                    "description": desc or f"Steam 创意工坊条目 ID: {child.name}",
                    "installed_at": datetime.fromtimestamp(child.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                },
            )

    # 2. Scan Local / Managed Mod directories (both enabled and `.gc_disabled_mods/` items)
    for mdir in mod_dirs:
        src_tag = "managed" if str(mdir).startswith(str(MANAGED_MODS_ROOT)) else "local"
        for child in sorted(mdir.iterdir()):
            if child.name.startswith(".") or child.name.lower() in ("readme.txt", "desktop.ini"):
                continue
            if child.is_file() and child.suffix.lower() not in _MOD_FILE_EXTS:
                continue
            p_str = str(child)
            discovered_paths.add(p_str.lower())
            nm, ver, au, desc = _read_mod_meta(child)
            db.upsert_game_mod(
                game_id,
                {
                    "name": nm,
                    "version": ver,
                    "author": au,
                    "source": src_tag,
                    "mod_path": p_str,
                    "disabled_path": "",
                    "enabled": True,
                    "size_bytes": _dir_size(child),
                    "description": desc,
                    "installed_at": datetime.fromtimestamp(child.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                },
            )
        dis_dir = mdir / ".gc_disabled_mods"
        if dis_dir.exists() and dis_dir.is_dir():
            for child in sorted(dis_dir.iterdir()):
                active_p = str(mdir / child.name)
                discovered_paths.add(active_p.lower())
                nm, ver, au, desc = _read_mod_meta(child)
                db.upsert_game_mod(
                    game_id,
                    {
                        "name": nm,
                        "version": ver,
                        "author": au,
                        "source": src_tag,
                        "mod_path": active_p,
                        "disabled_path": str(child),
                        "enabled": False,
                        "size_bytes": _dir_size(child),
                        "description": desc,
                        "installed_at": datetime.fromtimestamp(child.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    },
                )

    # Prune DB entries whose disk files no longer exist at either active or disabled path
    existing = db.list_game_mods(game_id)
    for m in existing:
        mp = Path(m["mod_path"])
        dp = Path(m["disabled_path"]) if m.get("disabled_path") else None
        if not mp.exists() and (not dp or not dp.exists()):
            db.delete_game_mod(m["id"])

    mods = db.list_game_mods(game_id)
    return {
        "ok": True,
        "mods": mods,
        "install_dir": install_dir,
        "mod_dirs": [str(d) for d in mod_dirs],
        "workshop_dir": str(ws_dir) if ws_dir else "",
    }


def _safe_extract_zip(raw_bytes: bytes, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            rel = Path(member.filename)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"压缩包包含非法路径：{member.filename}")
            out_path = (dest_dir / rel).resolve()
            if dest_resolved not in out_path.parents and out_path != dest_resolved:
                raise ValueError(f"检测到非法解压路径：{member.filename}")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src, open(out_path, "wb") as dst:
                shutil.copyfileobj(src, dst)


def import_mod_file(
    game_id: int,
    filename: str,
    raw_bytes: bytes,
    target_dir: str = "",
    mod_name: str = "",
) -> dict[str, Any]:
    """Import a MOD archive (.zip) or standalone MOD file into the game's mod directory."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("游戏不存在")
    if not raw_bytes:
        raise ValueError("上传的 MOD 文件为空")
    if len(raw_bytes) > 512 * 1024 * 1024:
        raise ValueError("单个 MOD 上传上限为 512MB，超大整合包请直接放入游戏目录后点击「扫描 MOD」")

    linfo = game_launcher.resolve_launch_info(game_id)
    install_dir = linfo.get("install_dir") or ""
    allowed_roots: list[Path] = [MANAGED_MODS_ROOT.resolve()]
    if install_dir and Path(install_dir).exists():
        allowed_roots.append(Path(install_dir).resolve())
    if target_dir.strip():
        cand_dir = Path(target_dir.strip()).resolve()
        if not any(cand_dir == r or cand_dir.is_relative_to(r) for r in allowed_roots):
            raise ValueError("目标 MOD 目录必须位于当前游戏安装目录或 GameChronicle 托管 MOD 目录内")
        base_dir = cand_dir
    else:
        existing_dirs = _find_game_mod_dirs(install_dir, game_id)
        if existing_dirs:
            base_dir = existing_dirs[0]
        elif install_dir and Path(install_dir).exists():
            base_dir = Path(install_dir) / "Mods"
        else:
            base_dir = MANAGED_MODS_ROOT / f"game_{game_id}"
    base_dir.mkdir(parents=True, exist_ok=True)

    safe_fname = re.sub(r'[<>:"/\\|?*]+', "_", Path(filename or "mod").name).strip() or "mod"
    stem = re.sub(r'[<>:"/\\|?*]+', "_", (mod_name or Path(safe_fname).stem)).strip() or "mod"

    if safe_fname.lower().endswith(".zip"):
        dest = base_dir / stem
        idx = 2
        while dest.exists():
            dest = base_dir / f"{stem}_{idx}"
            idx += 1
        _safe_extract_zip(raw_bytes, dest)
        nm, ver, au, desc = _read_mod_meta(dest)
        saved = db.upsert_game_mod(
            game_id,
            {
                "name": mod_name.strip() or nm,
                "version": ver,
                "author": au,
                "source": "imported",
                "mod_path": str(dest),
                "disabled_path": "",
                "enabled": True,
                "size_bytes": _dir_size(dest),
                "description": desc or f"由 {safe_fname} 导入解压",
            },
        )
    else:
        ext_low = Path(safe_fname).suffix.lower()
        if ext_low not in _MOD_FILE_EXTS:
            raise ValueError(f"不支持的单文件 MOD 格式（{ext_low or '无扩展名'}），请打包为 .zip 或上传常见 MOD 文件")
        dest = base_dir / safe_fname
        idx = 2
        while dest.exists():
            dest = base_dir / f"{Path(safe_fname).stem}_{idx}{ext_low}"
            idx += 1
        dest.write_bytes(raw_bytes)
        saved = db.upsert_game_mod(
            game_id,
            {
                "name": mod_name.strip() or Path(safe_fname).stem,
                "version": "",
                "author": "",
                "source": "imported",
                "mod_path": str(dest),
                "disabled_path": "",
                "enabled": True,
                "size_bytes": len(raw_bytes),
                "description": f"单文件 MOD ({Path(safe_fname).suffix})",
            },
        )
    return {"ok": True, "mod": saved, "target_dir": str(base_dir)}


def toggle_mod(mod_id: int, enabled: bool) -> dict[str, Any]:
    """Losslessly enable or disable a local MOD by moving to/from sibling `.gc_disabled_mods/`."""
    m = db.get_game_mod(mod_id)
    if not m:
        raise ValueError("MOD 记录不存在")
    if m.get("source") == "workshop":
        raise RuntimeError("Steam 创意工坊 MOD 由 Steam 客户端托管，暂不支持本地移动禁用（可直接在 Steam 取消订阅）。")

    active_p = Path(m["mod_path"])
    dis_dir = active_p.parent / ".gc_disabled_mods"
    dis_p = Path(m["disabled_path"]) if m.get("disabled_path") else (dis_dir / active_p.name)

    if enabled:
        if active_p.exists() and dis_p.exists():
            raise RuntimeError(f"启用目录已存在同名 MOD（{active_p.name}），请先手动处理冲突文件再启用")
        if not active_p.exists() and dis_p.exists():
            shutil.move(str(dis_p), str(active_p))
        updated = db.update_game_mod(mod_id, {"enabled": True, "disabled_path": ""})
    else:
        if active_p.exists():
            dis_dir.mkdir(parents=True, exist_ok=True)
            target_dis = dis_dir / active_p.name
            if target_dis.exists():
                raise RuntimeError(f"禁用暂存目录已存在同名文件（{target_dis.name}），为防覆盖已中止操作")
            shutil.move(str(active_p), str(target_dis))
            dis_p = target_dis
        updated = db.update_game_mod(mod_id, {"enabled": False, "disabled_path": str(dis_p)})
    return {"ok": True, "mod": updated}


def remove_mod(mod_id: int, delete_files: bool = False) -> dict[str, Any]:
    """Remove MOD from database and optionally delete its local files (never deletes Steam Workshop)."""
    m = db.get_game_mod(mod_id)
    if not m:
        raise ValueError("MOD 记录不存在")
    if delete_files and m.get("source") != "workshop":
        for raw_p in (m.get("mod_path"), m.get("disabled_path")):
            if not raw_p:
                continue
            p = Path(raw_p)
            if p.exists():
                try:
                    if p.is_dir():
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        p.unlink(missing_ok=True)
                except Exception:
                    pass
    db.delete_game_mod(mod_id)
    return {"ok": True}
