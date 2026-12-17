"""Universal Game Direct Launcher & Local Install / ROM Directory Locator (Windows).

Supports direct launching & Explorer folder reveal for:
- Custom user `launch_cmd` / `install_dir`
- Steam (`steam://rungameid/{appid}` + exact `steamapps/common/...` install dir)
- Epic Games (`com.epicgames.launcher://apps/{app}?action=launch&silent=true` + manifest install dir)
- GOG / Xbox / Ubisoft / EA / Standalone PC games via `library_scanner`
- Emulators / Pegasus G ROMs (selects ROM file in Explorer & launches matching emulator!)
"""
from __future__ import annotations

import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any

from app import db, library_scanner, platform_sync, steam_import

_SCAN_CACHE: dict[str, Any] = {"items": [], "expires": 0.0}

_EMU_EXE_HINTS: dict[str, tuple[str, ...]] = {
    "PS2": ("pcsx2-qt.exe", "pcsx2.exe"),
    "PS1": ("duckstation-qt-x64-releaseltcg.exe", "duckstation-qt.exe", "retroarch.exe"),
    "PSP": ("ppssppwindows64.exe", "ppssppwindows.exe", "retroarch.exe"),
    "PS3": ("rpcs3.exe",),
    "3DS": ("azahar.exe", "lime3ds.exe", "citra-qt.exe", "retroarch.exe"),
    "NDS": ("melonds.exe", "desmume.exe", "retroarch.exe"),
    "GBA": ("mgba.exe", "visualboyadvance-m.exe", "retroarch.exe"),
    "GBC": ("mgba.exe", "sameboy.exe", "retroarch.exe"),
    "GB": ("mgba.exe", "sameboy.exe", "retroarch.exe"),
    "NGC": ("dolphin.exe",),
    "Wii": ("dolphin.exe",),
    "Wii U": ("cemu.exe",),
    "N64": ("rmg.exe", "project64.exe", "retroarch.exe"),
    "DC": ("flycast.exe", "redream.exe", "retroarch.exe"),
    "SS": ("kronos.exe", "ymir.exe", "mednafen.exe", "retroarch.exe"),
    "MD": ("retroarch.exe", "blastem.exe", "fusion.exe"),
    "SFC": ("snes9x-x64.exe", "snes9x.exe", "bsnes.exe", "retroarch.exe"),
    "FC": ("mesen.exe", "fceux.exe", "retroarch.exe"),
    "Switch / NS2": ("ryujinx.exe", "eden.exe", "citron.exe", "sudachi.exe", "yuzu.exe"),
}


def _get_scanned_pc_games() -> list[dict[str, Any]]:
    now = time.time()
    if _SCAN_CACHE["items"] and now < _SCAN_CACHE["expires"]:
        return _SCAN_CACHE["items"]
    try:
        res = library_scanner.scan_all_pc_libraries()
        items = (res.get("games") or []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
    except Exception:
        items = []
    _SCAN_CACHE["items"] = items
    _SCAN_CACHE["expires"] = now + 90.0
    return items


def _find_pc_scan_match(game: dict[str, Any]) -> dict[str, Any] | None:
    items = _get_scanned_pc_games()
    appid = str(game.get("steam_appid") or "").strip()
    ext_id = str(game.get("external_id") or "").strip().lower()
    procs = {str(p).strip().lower() for p in (game.get("process_names") or []) if p}
    ck = platform_sync._canon_key(game.get("name") or "")

    for it in items:
        if appid and str(it.get("steam_appid") or "") == appid:
            return it
    for it in items:
        if ext_id and str(it.get("external_id") or "").lower() == ext_id:
            return it
    if procs:
        for it in items:
            it_procs = {str(p).strip().lower() for p in (it.get("process_names") or []) if p}
            if procs & it_procs:
                return it
    for it in items:
        if ck and platform_sync._canon_key(it.get("name") or "") == ck:
            return it
    return None


def _pick_main_exe(install_dir: Path, process_names: list[str]) -> Path | None:
    if not install_dir.exists() or not install_dir.is_dir():
        return None
    wanted = [p.lower() for p in (process_names or []) if p.lower().endswith(".exe")]
    # Direct match for registered process_names first
    if wanted:
        for depth_pat in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for cand in install_dir.glob(depth_pat):
                if cand.name.lower() in wanted:
                    return cand
    # Fallback via steam_import candidate exe heuristic
    cands = steam_import._find_candidate_exes(install_dir)
    for cname in cands:
        for depth_pat in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for cand in install_dir.glob(depth_pat):
                if cand.name.lower() == cname.lower():
                    return cand
    return None


def _find_emulator_exe(sub_platform: str, emulator_name: str = "") -> Path | None:
    settings = db.get_all_settings()
    roots = settings.get("emulator_roots") or []
    hints: list[str] = []
    if emulator_name:
        em_low = emulator_name.strip().lower()
        hints.append(em_low if em_low.endswith(".exe") else f"{em_low}.exe")
    hints.extend(_EMU_EXE_HINTS.get(sub_platform, ("retroarch.exe",)))

    for root in roots:
        rp = Path(str(root))
        if not rp.exists():
            continue
        for h in hints:
            for pat in (h, f"*/{h}", f"*/*/{h}", f"*/*/*/{h}"):
                for hit in rp.glob(pat):
                    if hit.is_file():
                        return hit
    return None


def resolve_launch_info(game_id: int) -> dict[str, Any]:
    """Resolve best direct launch command and Explorer directory for any game."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("游戏不存在")

    custom_cmd = str(g.get("launch_cmd") or "").strip()
    install_dir = str(g.get("install_dir") or "").strip()
    if install_dir and not Path(install_dir).exists():
        install_dir = ""

    scan_hit = _find_pc_scan_match(g)
    if not install_dir and scan_hit and scan_hit.get("install_dir"):
        cand_dir = str(scan_hit["install_dir"])
        if Path(cand_dir).exists():
            install_dir = cand_dir
            # Opportunistically cache discovered install_dir on the game row
            try:
                db.update_game(game_id, {"install_dir": install_dir})
            except Exception:
                pass

    # Inspect ROM editions
    rom_ed = next((e for e in (g.get("editions") or []) if e.get("rom_path") and Path(str(e["rom_path"])).exists()), None)
    rom_path = str(rom_ed["rom_path"]) if rom_ed else ""

    can_launch = False
    launch_kind = ""
    launch_target = ""
    launch_label = "启动游戏"
    emu_exe_path = ""

    if custom_cmd:
        can_launch = True
        launch_kind = "custom"
        launch_target = custom_cmd
        launch_label = "🚀 启动游戏"
    elif g.get("steam_appid"):
        can_launch = True
        launch_kind = "uri"
        launch_target = f"steam://rungameid/{g['steam_appid']}"
        launch_label = "🚀 Steam 启动"
    elif str(g.get("external_id") or "").startswith("epic:") and install_dir:
        app_name = str(g["external_id"]).split("epic:", 1)[1]
        can_launch = True
        launch_kind = "uri"
        launch_target = f"com.epicgames.launcher://apps/{app_name}?action=launch&silent=true"
        launch_label = "🚀 Epic 启动"
    elif install_dir:
        exe = _pick_main_exe(Path(install_dir), g.get("process_names") or [])
        if exe:
            can_launch = True
            launch_kind = "exe"
            launch_target = str(exe)
            launch_label = "🚀 直接启动"
    elif rom_path:
        emu_exe = _find_emulator_exe(str(rom_ed.get("sub_platform") or g.get("sub_platform") or ""), str(rom_ed.get("emulator_name") or ""))
        if emu_exe:
            can_launch = True
            launch_kind = "emulator"
            emu_exe_path = str(emu_exe)
            launch_target = rom_path
            launch_label = f"🚀 {emu_exe.stem} 启动"

    open_dir_target = ""
    open_dir_is_file = False
    if install_dir:
        open_dir_target = install_dir
    elif rom_path:
        open_dir_target = rom_path
        open_dir_is_file = True
    elif custom_cmd and Path(custom_cmd.strip('"')).exists():
        p = Path(custom_cmd.strip('"'))
        open_dir_target = str(p)
        open_dir_is_file = p.is_file()

    return {
        "game_id": game_id,
        "can_launch": can_launch,
        "launch_kind": launch_kind,
        "launch_target": launch_target,
        "launch_label": launch_label,
        "emulator_exe": emu_exe_path,
        "install_dir": install_dir,
        "rom_path": rom_path,
        "open_dir_target": open_dir_target,
        "open_dir_is_file": open_dir_is_file,
        "can_open_dir": bool(open_dir_target),
    }


def launch_game(game_id: int) -> dict[str, Any]:
    """Launch the game process or storefront URI detached cleanly on Windows."""
    info = resolve_launch_info(game_id)
    if not info["can_launch"]:
        raise RuntimeError("暂未定位到此游戏的本机启动路径（可在「⋯ 更多操作 → 编辑设置」中手动填写安装目录或启动命令）。")

    kind = info["launch_kind"]
    target = info["launch_target"]
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    if kind == "uri":
        os.startfile(target)  # type: ignore[attr-defined]
    elif kind == "exe":
        exe_p = Path(target)
        subprocess.Popen([str(exe_p)], cwd=str(exe_p.parent), creationflags=flags)
    elif kind == "emulator":
        emu_p = Path(info["emulator_exe"])
        subprocess.Popen([str(emu_p), target], cwd=str(emu_p.parent), creationflags=flags)
    elif kind == "custom":
        if "://" in target or target.lower().endswith((".lnk", ".url")):
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            parts = shlex.split(target, posix=False)
            exe_p = Path(parts[0].strip('"'))
            cwd = str(exe_p.parent) if exe_p.exists() else (info["install_dir"] or None)
            subprocess.Popen([parts[0].strip('"'), *parts[1:]], cwd=cwd, creationflags=flags)
    return {"ok": True, "message": f"正在通过 {info['launch_label']} 启动游戏...", "info": info}


def open_game_directory(game_id: int, explicit_path: str = "") -> dict[str, Any]:
    """Open the game's install folder or highlight its ROM / executable in Windows Explorer."""
    target = (explicit_path or "").strip()
    is_file = False
    if target:
        p = Path(target)
        if not p.exists():
            raise FileNotFoundError(f"路径不存在：{target}")
        is_file = p.is_file()
    else:
        info = resolve_launch_info(game_id)
        if not info["can_open_dir"]:
            raise FileNotFoundError("未找到该游戏的本机安装目录或 ROM 路径（主机云端游戏可先在编辑设置中指定目录）。")
        target = info["open_dir_target"]
        is_file = bool(info["open_dir_is_file"])

    if is_file:
        subprocess.Popen(["explorer.exe", f"/select,{target}"])
    else:
        os.startfile(target)  # type: ignore[attr-defined]
    return {"ok": True, "opened": target}
