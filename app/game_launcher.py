"""Universal Game Direct Launcher, Multi-Server / Platform Launcher, Emulator Resolver & Auto-Configurator (Windows).

Supports:
- Strict platform gating: pure non-PC consoles (Switch / NS2, PlayStation, PS4/PS5, Xbox Series X/One, handhelds)
  are marked `platform_launchable=False` so UI never shows bogus launch / config-launch buttons.
- Only truly ready, locally verified launch targets set `can_launch=True` (uninstalled Steam cloud
  games or unconfigured emulators/launchers are NEVER falsely advertised as launchable).
- Full `.lnk` shortcut resolution for standalone emulators + automatic RetroArch `-L <core>.dll` args.
- Multi-server & platform-launched games (LoL WeGame CN vs Riot Client INTL/PBE, VALORANT,
  HoYoPlay CN/Global, Battle.net, Steam, Epic, GOG, Ubisoft, EA).
- Hybrid Heuristics + Concurrent AI batch auto-configuration of launch paths (`batch_auto_configure_launch_paths`).
- Reliable foreground Windows Explorer folder reveal & Win32 `SHOpenFolderAndSelectItems` file highlight.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shlex
import string
import subprocess
import threading
import time
import winreg
from pathlib import Path
from typing import Any, Callable

from app import db, emulator_scanner, library_scanner, platform_sync, steam_import

_CACHE_LOCK = threading.Lock()
_SCAN_CACHE: dict[str, Any] = {"items": [], "steam_installed": set(), "expires": 0.0}
_LAUNCHER_CACHE: dict[str, Any] = {"data": {}, "expires": 0.0}
_EMU_CACHE: dict[str, Any] = {"by_sub": {}, "retroarch": "", "ra_cores": {}, "ra_installs": [], "expires": 0.0}
_PEGASUS_CACHE: dict[str, Any] = {"installs": [], "index": None, "expires": 0.0}

# Platforms that CANNOT be launched natively on Windows PC (unless merged with a PC/Emulator edition)
_NON_PC_CONSOLE_PLATFORMS: set[str] = {
    "Switch / NS2",
    "PlayStation",
    "PS5",
    "PS4",
    "PS3",
    "PS2",
    "PS1",
    "PSV",
    "PSP",
    "Xbox 360",
    "Xbox One",
    "Xbox Series",
    "XSX",
    "Xbox",
    "Xbox 主机",
    "NS2",
    "掌机实机",
    "3DS",
    "NDS",
    "GBA",
    "GBC",
    "GB",
    "Wii",
    "Wii U",
    "Switch",
}

_XBOX_CONSOLE_ONLY_SUBS: set[str] = {
    "xsx",
    "xbox one",
    "xbox 360",
    "xbox series",
    "xbox",
}

_PC_LAUNCHABLE_PLATFORMS: set[str] = {
    "Steam",
    "Epic Games",
    "GOG",
    "Xbox / XGP",
    "Ubisoft",
    "EA App",
    "Battle.net",
    "WeGame",
    "Windows",
    "模拟器",
    "PC",
}

# Executables that CANNOT be run directly to launch the game
_BLOCKED_DIRECT_EXES: set[str] = {
    "league of legends.exe",
    "leagueclientuxrender.exe",
    "leaguecrashhandler.exe",
    "leaguecrashhandler64.exe",
    "valorant-win64-shipping.exe",
    "vgc.exe",
    "vgtray.exe",
    "riotclientcrashhandler.exe",
    "riotclientuxrender.exe",
    "unitycrashhandler64.exe",
    "unitycrashhandler32.exe",
    "crashreportclient.exe",
    "easyanticheat_eos.exe",
    "easyanticheat.exe",
    "beservice.exe",
    "battlenethelper.exe",
    "blizzarderror.exe",
    "agent.exe",
    "unins000.exe",
    "uninstall.exe",
}

# Sub-platform -> (standalone exe prefixes, shortcut name keywords, preferred RetroArch core dll stems)
_EMU_SPECS: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "PS2": (("pcsx2",), ("ps2", "pcsx2"), ("pcsx2_libretro",)),
    "PS1": (("duckstation", "epsxe", "mednafen", "ares"), ("ps1", "psx", "duckstation"), ("swanstation_libretro", "mednafen_psx_hw_libretro", "pcsx_rearmed_libretro")),
    "PSP": (("ppsspp",), ("psp", "ppsspp"), ("ppsspp_libretro",)),
    "PS3": (("rpcs3",), ("ps3", "rpcs3"), ()),
    "PSV": (("vita3k",), ("psv", "vita", "vita3k"), ()),
    "3DS": (("azahar", "lime3ds", "citra"), ("3ds", "citra", "azahar"), ("citra_libretro",)),
    "NDS": (("melonds", "desmume"), ("nds", "desmume", "melonds"), ("melonds_libretro", "desmume_libretro")),
    "GBA": (("mgba", "mesen", "visualboyadvance"), ("gba", "mgba"), ("vbam_libretro", "mgba_libretro", "gpsp_libretro")),
    "GB / GBC": (("sameboy", "mgba", "mesen", "bgb"), ("gbc", "gb", "sameboy", "bgb", "mgba"), ("gambatte_libretro", "sameboy_libretro", "mgba_libretro")),
    "GBC": (("sameboy", "mgba", "mesen", "bgb"), ("gbc", "gb", "sameboy", "bgb"), ("gambatte_libretro", "sameboy_libretro", "mgba_libretro")),
    "GB": (("sameboy", "bgb", "mgba", "mesen"), ("gb", "sameboy", "bgb"), ("gambatte_libretro", "sameboy_libretro", "mgba_libretro")),
    "NGC": (("dolphin",), ("ngc", "gc", "dolphin"), ("dolphin_libretro",)),
    "Wii": (("dolphin",), ("wii", "dolphin"), ("dolphin_libretro",)),
    "Wii U": (("cemu",), ("wiiu", "wii u", "cemu"), ()),
    "N64": (("rmg", "ares", "project64", "mupen64"), ("n64", "rmg", "project64", "ares"), ("mupen64plus_next_libretro", "parallel_n64_libretro")),
    "DC": (("flycast", "redream"), ("dc", "dreamcast", "flycast", "redream"), ("flycast_libretro",)),
    "SS": (("emuhawk", "medsat", "kronos", "ymir", "mednafen", "ssf"), ("ss", "saturn", "bizhawk", "medsat", "kronos"), ("mednafen_saturn_libretro", "kronos_libretro", "yabause_libretro")),
    "MD": (("ares", "blastem", "fusion"), ("md", "megadrive", "genesis"), ("genesis_plus_gx_libretro", "picodrive_libretro")),
    "SFC": (("mesen", "ares", "snes9x", "bsnes"), ("sfc", "snes", "mesen", "snes9x"), ("snes9x_libretro", "bsnes_libretro")),
    "FC": (("mesen", "fceux", "nestopia", "punes", "ares"), ("fc", "nes", "mesen", "fceux"), ("nestopia_libretro", "fceumm_libretro", "mesen_libretro")),
    "PCE": (("mesen", "mednafen", "ares"), ("pce", "pcengine"), ("mednafen_pce_fast_libretro", "mednafen_pce_libretro")),
    "Xbox / 360": (("xenia", "xemu"), ("xbox", "360", "xenia", "xemu"), ()),
    "街机 Arcade": (("fbneo", "mame", "hbmame", "demul", "model2"), ("街机", "arcade", "fbneo", "mame", "hbmame"), ("fbneo_libretro", "fbneo_plus_libretro", "mame_libretro", "mame2003_plus_libretro", "fbalpha_libretro")),
    "Atari / 其它": (("stella", "ares"), ("atari", "lynx", "stella"), ("stella_libretro", "a5200_libretro", "prosystem_libretro", "handy_libretro")),
    "Switch / NS2": (("ryujinx", "eden", "citron", "sudachi", "yuzu"), ("switch", "ryujinx", "yuzu", "eden"), ()),
    "Switch 模拟": (("ryujinx", "eden", "citron", "sudachi", "yuzu"), ("switch", "ryujinx", "yuzu", "eden"), ()),
}

_EMU_SUB_KEY_MAP: dict[str, str] = {k.lower(): k for k in _EMU_SPECS}


def _existing_drives() -> list[str]:
    return [f"{c}:" for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]


def invalidate_pegasus_cache() -> None:
    """Clear cached Pegasus / emulator / launcher discovery state (called after root changes or scans)."""
    with _CACHE_LOCK:
        _PEGASUS_CACHE["expires"] = 0.0
        _PEGASUS_CACHE["installs"] = []
        _PEGASUS_CACHE["index"] = None
        _EMU_CACHE["expires"] = 0.0
        _LAUNCHER_CACHE["expires"] = 0.0


def detect_pegasus_installations(force: bool = False) -> list[dict[str, str]]:
    """Detect installed Pegasus Frontend G (天马启动器) roots and executables on this PC."""
    now = time.time()
    with _CACHE_LOCK:
        if not force and _PEGASUS_CACHE["expires"] > now and _PEGASUS_CACHE["installs"]:
            return [dict(x) for x in _PEGASUS_CACHE["installs"]]

    candidates: list[Path] = []
    seen: set[str] = set()

    def _add_cand(p: Path) -> None:
        try:
            if not p.is_dir():
                return
            norm = os.path.normpath(str(p))
            k = os.path.normcase(norm)
            if k in seen:
                return
            if emulator_scanner.is_pegasus_root(p):
                seen.add(k)
                candidates.append(Path(norm))
        except OSError:
            pass

    # 1. Configured emulator scan roots (and immediate child folders in case user added parent wrapper)
    for r_str in emulator_scanner.get_configured_emulator_roots():
        rp = Path(str(r_str).strip().strip('"'))
        _add_cand(rp)
        if rp.is_dir() and os.path.normcase(os.path.normpath(str(rp))) not in seen:
            try:
                for sub in rp.iterdir():
                    if sub.is_dir() and any(k in sub.name.lower() for k in ("pegasus", "天马")):
                        _add_cand(sub)
            except OSError:
                pass

    # 2. Pegasus catalog meta root if already indexed previously
    try:
        cat_root = str((emulator_scanner.load_pegasus_catalog().get("meta") or {}).get("pegasus_root") or "").strip()
        if cat_root:
            _add_cand(Path(cat_root))
    except Exception:
        pass

    # 3. Desktop & Public Desktop shortcuts referencing 天马 / Pegasus
    shortcut_dirs = [
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC") or r"C:\Users\Public") / "Desktop",
    ]
    for sdir in shortcut_dirs:
        if not sdir.is_dir():
            continue
        try:
            for it in emulator_scanner._resolve_lnk_targets(sdir):
                lname = str(it.get("Name") or "")
                tgt = str(it.get("Target") or "").strip()
                if not tgt:
                    continue
                if any(k in f"{lname} {tgt}".lower() for k in ("pegasus", "天马")):
                    tp = Path(tgt)
                    _add_cand(tp.parent if tp.is_file() else tp)
        except Exception:
            pass

    # 4. Shallow scan on common drive folders (only if still nothing found)
    if not candidates:
        for d in _existing_drives():
            for base_rel in ("", "Games", "games", "Game", "游戏", "Emulators"):
                bp = Path(f"{d}\\{base_rel}") if base_rel else Path(f"{d}\\")
                if not bp.is_dir():
                    continue
                try:
                    for sub in bp.iterdir():
                        if not sub.is_dir():
                            continue
                        if any(k in sub.name.lower() for k in ("pegasus", "天马")):
                            _add_cand(sub)
                            try:
                                for sub2 in sub.iterdir():
                                    if sub2.is_dir():
                                        _add_cand(sub2)
                            except OSError:
                                pass
                except OSError:
                    continue

    installs: list[dict[str, str]] = []
    for root_p in candidates:
        exe = emulator_scanner.find_pegasus_frontend_exe(root_p)
        installs.append({
            "root": os.path.normpath(str(root_p)),
            "exe": exe,
            "label": f"天马启动器 ({root_p.name})" if root_p.name else "天马启动器 (Pegasus G)",
        })

    with _CACHE_LOCK:
        _PEGASUS_CACHE["installs"] = [dict(x) for x in installs]
        if _PEGASUS_CACHE["expires"] <= now:
            _PEGASUS_CACHE["expires"] = now + 120.0
    return installs


def _get_pegasus_launch_index(force: bool = False) -> dict[str, Any]:
    """Build and cache an in-memory index of all Pegasus Frontend G `metadata.pegasus.txt` launch recipes."""
    now = time.time()
    with _CACHE_LOCK:
        if not force and _PEGASUS_CACHE["index"] is not None and _PEGASUS_CACHE["expires"] > now:
            return _PEGASUS_CACHE["index"]

    installs = detect_pegasus_installations(force=force)
    by_rom_path: dict[str, dict[str, Any]] = {}
    by_dir_default: dict[str, dict[str, Any]] = {}
    by_sub_canon: dict[tuple[str, str], dict[str, Any]] = {}
    roots_norm: list[str] = []
    collections_scanned = 0

    for inst in installs:
        peg_root = Path(inst["root"])
        peg_exe = inst.get("exe") or ""
        roots_norm.append(inst["root"])

        rom_dirs: list[Path] = []
        seen_rdirs: set[str] = set()
        gd = peg_root / "config" / "game_dirs.txt"
        if gd.is_file():
            for ln in gd.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if not s:
                    continue
                p = Path(s)
                if p.is_dir():
                    rk = os.path.normcase(os.path.normpath(str(p)))
                    if rk not in seen_rdirs:
                        seen_rdirs.add(rk)
                        rom_dirs.append(p)
        roms_dir = peg_root / "Roms"
        if not rom_dirs and roms_dir.is_dir():
            try:
                for e in os.scandir(roms_dir):
                    if e.is_dir():
                        rk = os.path.normcase(os.path.normpath(e.path))
                        if rk not in seen_rdirs:
                            seen_rdirs.add(rk)
                            rom_dirs.append(Path(e.path))
            except OSError:
                pass

        for rdir in rom_dirs:
            meta_path = rdir / "metadata.pegasus.txt"
            if not meta_path.is_file():
                continue
            collections_scanned += 1
            sub_plat, folder_var, _emu = emulator_scanner.classify_pegasus_folder(rdir.name)
            is_hack = ("hack" in folder_var.lower()) or ("hack" in rdir.name.lower())
            col_name, col_launch, entries = emulator_scanner.parse_pegasus_metadata_with_launch(meta_path)

            col_parsed = (
                emulator_scanner.parse_pegasus_launch_template(col_launch, peg_root, None)
                if col_launch
                else None
            )
            if col_parsed and col_parsed.get("append_rom"):
                dir_key = os.path.normcase(os.path.normpath(str(rdir)))
                by_dir_default[dir_key] = {
                    "pegasus_root": inst["root"],
                    "pegasus_exe": peg_exe,
                    "collection": col_name or rdir.name,
                    "dir_name": rdir.name,
                    "sub_platform": sub_plat,
                    "folder_variant": folder_var,
                    "is_hack": is_hack,
                    "exe": col_parsed["exe"],
                    "exe_name": col_parsed["exe_name"],
                    "args": list(col_parsed["args"]),
                    "append_rom": True,
                    "core_stem": col_parsed["core_stem"],
                    "engine_label": col_parsed["engine_label"],
                    "launch_template": col_launch,
                }

            try:
                existing_entries = {e.name.lower(): e.name for e in os.scandir(rdir)}
            except OSError:
                continue

            for ent in entries:
                fn = (ent.get("file") or "").strip().rstrip("\\/")
                if not fn:
                    continue
                real_name = existing_entries.get(fn.lower())
                rom_fp = (rdir / real_name) if real_name else (rdir / fn)
                if not real_name and not rom_fp.exists():
                    continue

                ent_launch = (ent.get("launch") or col_launch or "").strip()
                if not ent_launch:
                    continue

                # Fast path: reuse parsed collection-level template when identical & standard append_rom
                if ent_launch == col_launch and col_parsed and col_parsed.get("append_rom"):
                    parsed = col_parsed
                else:
                    parsed = emulator_scanner.parse_pegasus_launch_template(ent_launch, peg_root, rom_fp)
                if not parsed:
                    continue

                rom_norm = os.path.normpath(str(rom_fp))
                title_raw = (ent.get("game") or Path(fn).stem).strip()
                ident = emulator_scanner.parse_rom_identity(title_raw, sub_platform=sub_plat, folder_variant=folder_var)
                fn_ident = emulator_scanner.parse_rom_identity(fn, sub_platform=sub_plat, folder_variant=folder_var)

                rec = {
                    "pegasus_root": inst["root"],
                    "pegasus_exe": peg_exe,
                    "collection": col_name or rdir.name,
                    "dir_name": rdir.name,
                    "sub_platform": sub_plat,
                    "folder_variant": folder_var,
                    "is_hack": is_hack,
                    "title": ident["display_title"],
                    "raw_title": title_raw,
                    "edition_label": ident["edition_label"],
                    "rom_path": rom_norm,
                    "exe": parsed["exe"],
                    "exe_name": parsed["exe_name"],
                    "args": list(parsed["args"]),
                    "append_rom": bool(parsed["append_rom"]),
                    "core_stem": parsed["core_stem"],
                    "engine_label": parsed["engine_label"],
                    "launch_template": ent_launch,
                }
                rom_key = os.path.normcase(rom_norm)
                if rom_key not in by_rom_path:
                    by_rom_path[rom_key] = rec

                # Index by (sub_platform, canonical title) — prefer non-hack & canonical entries
                for ck in (ident["canon_key"], fn_ident["canon_key"], emulator_scanner._canon_key(title_raw)):
                    if not ck:
                        continue
                    sk = (sub_plat.lower(), ck)
                    prev = by_sub_canon.get(sk)
                    if prev is None:
                        by_sub_canon[sk] = rec
                    else:
                        new_rank = (0 if not is_hack else 1, 0 if not folder_var else 1, len(title_raw))
                        old_rank = (0 if not prev["is_hack"] else 1, 0 if not prev["folder_variant"] else 1, len(prev["raw_title"]))
                        if new_rank < old_rank:
                            by_sub_canon[sk] = rec

    index = {
        "installs": installs,
        "roots": roots_norm,
        "collections_scanned": collections_scanned,
        "indexed_roms": len(by_rom_path),
        "by_rom_path": by_rom_path,
        "by_dir_default": by_dir_default,
        "by_sub_canon": by_sub_canon,
    }
    with _CACHE_LOCK:
        _PEGASUS_CACHE["installs"] = [dict(x) for x in installs]
        _PEGASUS_CACHE["index"] = index
        _PEGASUS_CACHE["expires"] = now + 120.0
    return index


def _lookup_pegasus_recipe_for_rom(rom_path: str, peg_idx: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Look up the exact Pegasus Frontend launch recipe for an on-disk ROM path."""
    if not rom_path:
        return None
    idx = peg_idx if peg_idx is not None else _get_pegasus_launch_index()
    rom_norm = os.path.normpath(str(rom_path)).rstrip("\\/")
    rom_key = os.path.normcase(rom_norm)
    hit = (idx.get("by_rom_path") or {}).get(rom_key)
    if hit:
        return hit
    p = Path(rom_norm)
    dir_key = os.path.normcase(os.path.normpath(str(p.parent)))
    dir_hit = (idx.get("by_dir_default") or {}).get(dir_key)
    if dir_hit:
        rec = dict(dir_hit)
        rec["rom_path"] = rom_norm
        return rec
    return None


def _game_title_match_keys(g: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return `(strict_canon_keys, alias_canon_keys)` for matching a library game against Pegasus catalog."""
    strict_keys: list[str] = []
    seen_s: set[str] = set()

    def _add_s(raw: str) -> None:
        s = str(raw or "").strip()
        if not s:
            return
        ck = emulator_scanner._canon_key(s)
        if ck and ck not in seen_s:
            seen_s.add(ck)
            strict_keys.append(ck)
        if len(s) >= 3 and s[0].isalpha() and s[1] == " ":
            ck2 = emulator_scanner._canon_key(s[2:].strip(" ★☆"))
            if ck2 and ck2 not in seen_s:
                seen_s.add(ck2)
                strict_keys.append(ck2)
        if s.lower().startswith("wiiware "):
            ck3 = emulator_scanner._canon_key(s[8:].strip())
            if ck3 and ck3 not in seen_s:
                seen_s.add(ck3)
                strict_keys.append(ck3)

    _add_s(g.get("name") or "")
    _add_s(g.get("en_name") or "")

    alias_keys: list[str] = []
    seen_a = set(seen_s)
    for a in (g.get("aliases") or []):
        ck = emulator_scanner._canon_key(str(a or ""))
        if ck and ck not in seen_a:
            seen_a.add(ck)
            alias_keys.append(ck)
    return strict_keys, alias_keys


def _find_pegasus_match_for_game(g: dict[str, Any], peg_idx: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Find an exact same-platform Pegasus G ROM match for a library game (strict title first, then alias)."""
    idx = peg_idx if peg_idx is not None else _get_pegasus_launch_index()
    by_sc = idx.get("by_sub_canon") or {}
    if not by_sc:
        return None
    subs: list[str] = []
    for sp in [g.get("sub_platform"), *(e.get("sub_platform") for e in (g.get("editions") or []))]:
        s = str(sp or "").strip()
        if s and s.lower() not in [x.lower() for x in subs]:
            subs.append(s)
    if not subs:
        return None
    strict_keys, alias_keys = _game_title_match_keys(g)
    for sp in subs:
        spl = sp.lower()
        for k in strict_keys:
            hit = by_sc.get((spl, k))
            if hit:
                return hit
    for sp in subs:
        spl = sp.lower()
        for k in alias_keys:
            hit = by_sc.get((spl, k))
            if hit:
                return hit
    return None


def _clean_reg_exe(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    if "," in s and not Path(s).exists():
        s = s.rsplit(",", 1)[0].strip()
    s = s.strip('"').strip("'")
    if s.lower().endswith(".exe") and Path(s).is_file():
        return os.path.normpath(s)
    return ""


def _scan_uninstall_for_exe(match_keywords: tuple[str, ...], exe_hints: tuple[str, ...]) -> str:
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, sub in roots:
        try:
            with winreg.OpenKey(hive, sub) as parent:
                i = 0
                while True:
                    try:
                        kname = winreg.EnumKey(parent, i)
                        i += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(parent, kname) as k:
                            dname = ""
                            try:
                                dname = str(winreg.QueryValueEx(k, "DisplayName")[0])
                            except OSError:
                                pass
                            hay = f"{kname} {dname}".lower()
                            if not any(kw in hay for kw in match_keywords):
                                continue
                            for val_name in ("DisplayIcon", "InstallLocation"):
                                try:
                                    v = str(winreg.QueryValueEx(k, val_name)[0])
                                except OSError:
                                    continue
                                if val_name == "DisplayIcon":
                                    ex = _clean_reg_exe(v)
                                    if ex and (not exe_hints or any(Path(ex).name.lower() == h for h in exe_hints)):
                                        return ex
                                else:
                                    p = Path(v.strip().strip('"'))
                                    if p.is_dir():
                                        for h in exe_hints:
                                            cand = p / h
                                            if cand.is_file():
                                                return os.path.normpath(str(cand))
                    except OSError:
                        continue
        except OSError:
            continue
    return ""


def detect_installed_launchers(force: bool = False) -> dict[str, dict[str, str]]:
    """Detect installed PC game platform launchers (WeGame, Riot Client, Battle.net, HoYoPlay, Steam, etc.)."""
    now = time.time()
    with _CACHE_LOCK:
        if not force and _LAUNCHER_CACHE["data"] and now < _LAUNCHER_CACHE["expires"]:
            return dict(_LAUNCHER_CACHE["data"])

    drives = _existing_drives()
    found: dict[str, dict[str, str]] = {}

    def _first_file(rels: list[str]) -> str:
        for d in drives:
            for r in rels:
                p = Path(f"{d}\\{r}")
                if p.is_file():
                    return os.path.normpath(str(p))
        return ""

    wg = _scan_uninstall_for_exe(("wegame",), ("wegame.exe", "tgp_daemon.exe")) or _first_file([
        "WeGame\\wegame.exe",
        "Program Files\\WeGame\\wegame.exe",
        "Program Files (x86)\\WeGame\\wegame.exe",
        "Tencent\\WeGame\\wegame.exe",
    ])
    if wg:
        found["wegame"] = {"id": "wegame", "label": "WeGame", "exe": wg}

    riot_exe = _first_file([
        "Riot Games\\Riot Client\\RiotClientServices.exe",
        "Program Files\\Riot Games\\Riot Client\\RiotClientServices.exe",
        "Program Files (x86)\\Riot Games\\Riot Client\\RiotClientServices.exe",
    ])
    if not riot_exe:
        rc_json = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "Riot Games" / "RiotClientInstalls.json"
        if rc_json.is_file():
            try:
                rc_data = json.loads(rc_json.read_text(encoding="utf-8", errors="ignore"))
                cands = [str(rc_data.get(k) or "").strip() for k in ("rc_live", "rc_default", "rc_beta")]
                cands.sort(key=lambda s: 1 if ("wegame" in s.lower() or "腾讯" in s) else 0)
                for val in cands:
                    if val and Path(val).is_file():
                        riot_exe = os.path.normpath(val)
                        break
            except Exception:
                pass
    if riot_exe:
        found["riot"] = {"id": "riot", "label": "Riot Client", "exe": riot_exe}

    bnet = _scan_uninstall_for_exe(("battle.net",), ("battle.net launcher.exe", "battle.net.exe")) or _first_file([
        "Program Files (x86)\\Battle.net\\Battle.net Launcher.exe",
        "Program Files (x86)\\Battle.net\\Battle.net.exe",
        "Battle.net\\Battle.net Launcher.exe",
        "Battle.net\\Battle.net.exe",
    ])
    if bnet:
        found["battlenet"] = {"id": "battlenet", "label": "战网 Battle.net", "exe": bnet}

    hoyo_cn = _scan_uninstall_for_exe(("米哈游启动器",), ("launcher.exe", "hyp.exe")) or _first_file([
        "Program Files\\miHoYo Launcher\\launcher.exe",
        "miHoYo Launcher\\launcher.exe",
    ])
    if hoyo_cn:
        found["hoyoplay_cn"] = {"id": "hoyoplay_cn", "label": "米哈游启动器 (国服)", "exe": hoyo_cn}

    hoyo_gl = _scan_uninstall_for_exe(("hoyoplay",), ("launcher.exe", "hyp.exe")) or _first_file([
        "Program Files\\HoYoPlay\\launcher.exe",
        "HoYoPlay\\launcher.exe",
    ])
    if hoyo_gl and hoyo_gl.lower() != (hoyo_cn or "").lower():
        found["hoyoplay_global"] = {"id": "hoyoplay_global", "label": "HoYoPlay (国际服)", "exe": hoyo_gl}

    st_path = steam_import.find_steam_path()
    if st_path and (st_path / "steam.exe").is_file():
        found["steam"] = {"id": "steam", "label": "Steam", "exe": os.path.normpath(str(st_path / "steam.exe"))}

    epic_exe = _first_file([
        "Program Files (x86)\\Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
        "Program Files\\Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
        "Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
    ])
    if epic_exe:
        found["epic"] = {"id": "epic", "label": "Epic Games", "exe": epic_exe}

    gog_exe = _scan_uninstall_for_exe(("gog galaxy",), ("galaxyclient.exe",)) or _first_file([
        "Program Files (x86)\\GOG Galaxy\\GalaxyClient.exe",
        "GOG Galaxy\\GalaxyClient.exe",
    ])
    if gog_exe:
        found["gog"] = {"id": "gog", "label": "GOG Galaxy", "exe": gog_exe}

    ubi_exe = _scan_uninstall_for_exe(("ubisoft connect",), ("ubisoftconnect.exe", "upc.exe")) or _first_file([
        "Program Files (x86)\\Ubisoft\\Ubisoft Game Launcher\\UbisoftConnect.exe",
    ])
    if ubi_exe:
        found["ubisoft"] = {"id": "ubisoft", "label": "Ubisoft Connect", "exe": ubi_exe}

    ea_exe = _scan_uninstall_for_exe(("ea app",), ("eadesktop.exe", "ealauncher.exe")) or _first_file([
        "Program Files\\Electronic Arts\\EA Desktop\\EA Desktop\\EALauncher.exe",
    ])
    if ea_exe:
        found["ea"] = {"id": "ea", "label": "EA App", "exe": ea_exe}

    peg_installs = detect_pegasus_installations(force=force)
    for pi in peg_installs:
        if pi.get("exe") and Path(pi["exe"]).is_file():
            found["pegasus"] = {
                "id": "pegasus",
                "label": "天马启动器 (Pegasus G)",
                "exe": pi["exe"],
                "root": pi["root"],
            }
            break

    with _CACHE_LOCK:
        _LAUNCHER_CACHE["data"] = found
        _LAUNCHER_CACHE["expires"] = now + 120.0
    return dict(found)


def _get_scanned_pc_games(force: bool = False) -> tuple[list[dict[str, Any]], set[str]]:
    now = time.time()
    with _CACHE_LOCK:
        if not force and _SCAN_CACHE["items"] and now < _SCAN_CACHE["expires"]:
            return list(_SCAN_CACHE["items"]), set(_SCAN_CACHE["steam_installed"])
    try:
        res = library_scanner.scan_all_pc_libraries()
        items = (res.get("games") or []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
    except Exception:
        items = []
    steam_inst = {
        str(it.get("steam_appid") or "").strip()
        for it in items
        if it.get("steam_appid") and it.get("install_dir") and Path(str(it["install_dir"])).exists()
    }
    with _CACHE_LOCK:
        _SCAN_CACHE["items"] = items
        _SCAN_CACHE["steam_installed"] = steam_inst
        _SCAN_CACHE["expires"] = now + 90.0
    return list(items), set(steam_inst)


def _find_pc_scan_match(game: dict[str, Any]) -> dict[str, Any] | None:
    items, _ = _get_scanned_pc_games()
    appid = str(game.get("steam_appid") or "").strip()
    ext_id = str(game.get("external_id") or "").strip().lower()
    procs = {str(p).strip().lower() for p in (game.get("process_names") or []) if p}
    ck = platform_sync._canon_key(game.get("name") or "")
    ck_en = platform_sync._canon_key(game.get("en_name") or "")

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
        ick = platform_sync._canon_key(it.get("name") or "")
        if ick and (ick == ck or (ck_en and ick == ck_en)):
            return it
    return None


def _discover_emulator_exes(force: bool = False) -> dict[str, Any]:
    """Resolve standalone emulator .exe files (including .lnk shortcuts!) & ALL RetroArch installs/cores across emulator_roots."""
    now = time.time()
    with _CACHE_LOCK:
        if not force and _EMU_CACHE["expires"] > now:
            return {
                "by_sub": dict(_EMU_CACHE["by_sub"]),
                "retroarch": _EMU_CACHE["retroarch"],
                "ra_cores": dict(_EMU_CACHE["ra_cores"]),
                "ra_installs": list(_EMU_CACHE.get("ra_installs") or []),
                "expires": _EMU_CACHE["expires"],
            }

    roots = list(emulator_scanner.get_configured_emulator_roots())
    inst_dir = str(db.get_all_settings().get("emulator_install_dir") or "").strip()
    if inst_dir and not any(os.path.normcase(r) == os.path.normcase(inst_dir) for r in roots):
        roots.append(inst_dir)
    for pi in detect_pegasus_installations(force=force):
        pr = pi.get("root") or ""
        if pr and not any(os.path.normcase(r) == os.path.normcase(pr) for r in roots):
            roots.append(pr)

    # Discovered items: list of (exe_path_norm, exe_stem_low, shortcut_name_low)
    discovered: list[tuple[str, str, str]] = []
    retroarch_exes: list[str] = []
    seen_ra: set[str] = set()

    def _add_ra(norm_exe: str) -> None:
        k = os.path.normcase(norm_exe)
        if k not in seen_ra and Path(norm_exe).is_file():
            seen_ra.add(k)
            retroarch_exes.append(norm_exe)

    for r_str in roots:
        rp = Path(str(r_str).strip().strip('"'))
        if not rp.is_dir():
            continue
        # 1. Resolve all .lnk shortcuts inside this root (fast single PowerShell call)
        try:
            for item in emulator_scanner._resolve_lnk_targets(rp):
                tgt = str(item.get("Target") or "").strip()
                lname = str(item.get("Name") or "").lower()
                if tgt and tgt.lower().endswith(".exe") and Path(tgt).is_file():
                    norm = os.path.normpath(tgt)
                    stem = Path(norm).stem.lower()
                    discovered.append((norm, stem, lname))
                    if stem == "retroarch":
                        _add_ra(norm)
        except Exception:
            pass
        # 2. Scan direct & nested .exe files (up to depth 3)
        for pat in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for fp in rp.glob(pat):
                if not fp.is_file():
                    continue
                norm = os.path.normpath(str(fp))
                stem = fp.stem.lower()
                if stem == "retroarch":
                    _add_ra(norm)
                if any(stem.startswith(pref) for spec in _EMU_SPECS.values() for pref in spec[0]):
                    discovered.append((norm, stem, ""))

    # Index available RetroArch libretro cores across ALL RetroArch installs (preferring richest install, e.g. Pegasus G!)
    ra_installs: list[tuple[str, dict[str, str]]] = []
    for ra_exe in retroarch_exes:
        cores_dir = Path(ra_exe).parent / "cores"
        cmap: dict[str, str] = {}
        if cores_dir.is_dir():
            for dll in cores_dir.glob("*_libretro.dll"):
                cmap[dll.stem.lower()] = os.path.normpath(str(dll))
        ra_installs.append((ra_exe, cmap))
    ra_installs.sort(key=lambda pair: (len(pair[1]), 1 if "pegasus" in pair[0].lower() else 0), reverse=True)

    retroarch_exe = ra_installs[0][0] if ra_installs else ""
    ra_cores: dict[str, str] = {}
    for _exe, cmap in reversed(ra_installs):
        ra_cores.update(cmap)

    by_sub: dict[str, list[tuple[str, list[str], str]]] = {}
    for sub, (exe_prefs, lnk_kws, core_stems) in _EMU_SPECS.items():
        hits: list[tuple[str, list[str], str]] = []
        seen_exes: set[str] = set()
        # Priority 1: standalone emulator exe matching exe_prefs
        for norm, stem, _lname in discovered:
            if stem == "retroarch":
                continue
            if any(stem.startswith(pref) for pref in exe_prefs):
                if norm.lower() not in seen_exes:
                    seen_exes.add(norm.lower())
                    hits.append((norm, [], Path(norm).stem))
        # Priority 2: shortcut filename hint (e.g. ps1.lnk -> duckstation)
        for norm, stem, lname in discovered:
            if not lname or stem == "retroarch" or norm.lower() in seen_exes:
                continue
            if any(kw in lname for kw in lnk_kws):
                seen_exes.add(norm.lower())
                hits.append((norm, [], Path(norm).stem))
        # Priority 3: RetroArch with verified matching libretro core DLL (checking all RetroArch installs!)
        if ra_installs and core_stems:
            ra_added = False
            for cs in core_stems:
                csl = cs.lower()
                for ra_exe_i, cmap_i in ra_installs:
                    if csl in cmap_i:
                        hits.append((ra_exe_i, ["-L", cmap_i[csl]], f"RetroArch ({csl.removesuffix('_libretro')})"))
                        ra_added = True
                        break
                if ra_added:
                    break
        if hits:
            by_sub[sub] = hits

    with _CACHE_LOCK:
        _EMU_CACHE["by_sub"] = by_sub
        _EMU_CACHE["retroarch"] = retroarch_exe
        _EMU_CACHE["ra_cores"] = ra_cores
        _EMU_CACHE["ra_installs"] = ra_installs
        _EMU_CACHE["expires"] = now + 120.0
        return {
            "by_sub": dict(by_sub),
            "retroarch": retroarch_exe,
            "ra_cores": dict(ra_cores),
            "ra_installs": list(ra_installs),
            "expires": _EMU_CACHE["expires"],
        }


def _find_emulator_launch(
    sub_platform: str,
    emulator_name: str = "",
    *,
    exclude_exe: str = "",
) -> tuple[str, list[str], str] | None:
    """Find best verified emulator exe + args for a sub_platform / emulator_name."""
    cache = _discover_emulator_exes()
    canon_sub = _EMU_SUB_KEY_MAP.get((sub_platform or "").strip().lower(), sub_platform)
    hits = cache["by_sub"].get(canon_sub) or []
    if exclude_exe:
        ex_k = os.path.normcase(os.path.normpath(exclude_exe))
        hits = [h for h in hits if os.path.normcase(os.path.normpath(h[0])) != ex_k]
    if not hits:
        return None
    if emulator_name:
        em_low = emulator_name.strip().lower().removesuffix(".exe")
        if em_low.startswith("retroarch"):
            m_core = re.search(r"\(([^)]+)\)", em_low)
            core_hint = m_core.group(1).strip() if m_core else ""
            if core_hint:
                for ra_exe_i, cmap_i in (cache.get("ra_installs") or []):
                    for ck, cpath in cmap_i.items():
                        if ck.removesuffix("_libretro") == core_hint:
                            if not exclude_exe or os.path.normcase(ra_exe_i) != os.path.normcase(exclude_exe):
                                return ra_exe_i, ["-L", cpath], f"RetroArch ({core_hint})"
            for exe, args, lbl in hits:
                if Path(exe).stem.lower() == "retroarch":
                    return exe, args, lbl
        for exe, args, lbl in hits:
            stem_l = Path(exe).stem.lower()
            if em_low and (em_low in stem_l or stem_l in em_low):
                return exe, args, lbl
    return hits[0]


def _pick_main_exe(install_dir: Path, process_names: list[str]) -> Path | None:
    if not install_dir.exists() or not install_dir.is_dir():
        return None
    wanted = [
        p.lower()
        for p in (process_names or [])
        if p.lower().endswith(".exe") and p.lower() not in _BLOCKED_DIRECT_EXES
    ]
    if wanted:
        for depth_pat in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for cand in install_dir.glob(depth_pat):
                if cand.name.lower() in wanted:
                    return cand
    cands = steam_import._find_candidate_exes(install_dir)
    for cname in cands:
        if cname.lower() in _BLOCKED_DIRECT_EXES:
            continue
        for depth_pat in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for cand in install_dir.glob(depth_pat):
                if cand.name.lower() == cname.lower():
                    return cand
    return None


def _find_first_existing_dir(rels: list[str]) -> str:
    for d in _existing_drives():
        for rel in rels:
            p = Path(f"{d}\\{rel}")
            if p.is_dir():
                return os.path.normpath(str(p))
    return ""


def is_platform_launchable(game: dict[str, Any]) -> bool:
    """Return False for pure non-PC consoles (Switch / NS2, PlayStation, Xbox XSX/One/360, handhelds) with no PC/Emulator edition."""
    # Any local PC/ROM artifact or custom profile overrides
    if str(game.get("launch_cmd") or "").strip():
        return True
    if game.get("launch_profiles"):
        return True
    inst = str(game.get("install_dir") or "").strip()
    if inst and Path(inst).exists():
        return True
    if any(e.get("rom_path") and Path(str(e["rom_path"])).exists() for e in (game.get("editions") or [])):
        return True

    slots: list[tuple[str, str]] = []
    seen_plats: set[str] = set()
    prim_p = str(game.get("platform") or "").strip()
    prim_sub = str(game.get("sub_platform") or "").strip()
    if prim_p:
        slots.append((prim_p, prim_sub))
        seen_plats.add(prim_p)
    for e in (game.get("editions") or []):
        ep = str(e.get("platform") or "").strip()
        esub = str(e.get("sub_platform") or "").strip()
        if ep:
            slots.append((ep, esub))
            seen_plats.add(ep)
    for p in (game.get("all_platforms") or []):
        ps = str(p or "").strip()
        if ps and ps not in seen_plats:
            slots.append((ps, ""))
            seen_plats.add(ps)

    def _slot_is_pc_launchable(plat: str, sub: str) -> bool:
        if plat not in _PC_LAUNCHABLE_PLATFORMS:
            return False
        if plat == "Xbox / XGP" and sub.lower() in _XBOX_CONSOLE_ONLY_SUBS:
            return False
        return True

    def _slot_is_non_pc_console(plat: str, sub: str) -> bool:
        if plat in _NON_PC_CONSOLE_PLATFORMS:
            return True
        if plat == "Xbox / XGP" and sub.lower() in _XBOX_CONSOLE_ONLY_SUBS:
            return True
        return False

    if any(_slot_is_pc_launchable(p, s) for p, s in slots):
        return True
    if slots and all(_slot_is_non_pc_console(p, s) for p, s in slots):
        return False
    # "其它" platform: launchable only if it has a process name or Windows hint
    if seen_plats == {"其它"}:
        return bool(game.get("process_names"))
    return True


def _build_platform_game_options(
    game: dict[str, Any],
    launchers: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], bool]:
    """Build auto-detected platform & multi-server launch options for special launcher-based games."""
    name_all = " ".join(
        [
            str(game.get("name") or ""),
            str(game.get("en_name") or ""),
            " ".join(str(x) for x in (game.get("aliases") or [])),
            str(game.get("external_id") or ""),
        ]
    ).lower()
    procs = {str(p).lower() for p in (game.get("process_names") or [])}
    opts: list[dict[str, Any]] = []
    suppress_direct = False

    # 1. League of Legends (英雄联盟) — 国服 WeGame vs 国际服 Riot Client vs PBE
    if (
        "league of legends" in name_all
        or "英雄联盟" in name_all
        or "league of legends.exe" in procs
        or "esports:league_of_legends" in name_all
    ):
        suppress_direct = True
        cn_dir = _find_first_existing_dir([
            "WeGameApps\\英雄联盟",
            "腾讯游戏\\英雄联盟",
            "Program Files\\WeGameApps\\英雄联盟",
            "Program Files (x86)\\WeGameApps\\英雄联盟",
        ])
        intl_dir = _find_first_existing_dir([
            "Riot Games\\League of Legends",
            "Program Files\\Riot Games\\League of Legends",
        ])
        pbe_dir = _find_first_existing_dir(["Riot Games\\League of Legends (PBE)"])

        if cn_dir and "wegame" in launchers:
            opts.append({
                "id": "auto:lol_cn",
                "label": "国服 · WeGame 启动",
                "server": "国服",
                "platform": "WeGame",
                "kind": "launcher",
                "target": launchers["wegame"]["exe"],
                "args": [],
                "install_dir": cn_dir,
                "auto": True,
            })

        if intl_dir and "riot" in launchers:
            opts.append({
                "id": "auto:lol_intl",
                "label": "国际服 · Riot Client",
                "server": "国际服",
                "platform": "Riot Client",
                "kind": "launcher",
                "target": launchers["riot"]["exe"],
                "args": ["--launch-product=league_of_legends", "--launch-patchline=live"],
                "install_dir": intl_dir,
                "auto": True,
            })
        elif intl_dir and (Path(intl_dir) / "LeagueClient.exe").is_file():
            opts.append({
                "id": "auto:lol_intl",
                "label": "国际服 · LeagueClient",
                "server": "国际服",
                "platform": "Riot Client",
                "kind": "launcher",
                "target": str(Path(intl_dir) / "LeagueClient.exe"),
                "args": [],
                "install_dir": intl_dir,
                "auto": True,
            })

        if pbe_dir and "riot" in launchers:
            opts.append({
                "id": "auto:lol_pbe",
                "label": "PBE 测试服 · Riot Client",
                "server": "PBE",
                "platform": "Riot Client",
                "kind": "launcher",
                "target": launchers["riot"]["exe"],
                "args": ["--launch-product=league_of_legends", "--launch-patchline=pbe"],
                "install_dir": pbe_dir,
                "auto": True,
            })

    # 2. VALORANT (无畏契约)
    elif "valorant" in name_all or "无畏契约" in name_all or "valorant-win64-shipping.exe" in procs:
        suppress_direct = True
        cn_dir = _find_first_existing_dir(["WeGameApps\\无畏契约", "腾讯游戏\\无畏契约"])
        intl_dir = _find_first_existing_dir(["Riot Games\\VALORANT"])
        if cn_dir and "wegame" in launchers:
            opts.append({
                "id": "auto:val_cn",
                "label": "国服 · WeGame 启动",
                "server": "国服",
                "platform": "WeGame",
                "kind": "launcher",
                "target": launchers["wegame"]["exe"],
                "args": [],
                "install_dir": cn_dir,
                "auto": True,
            })
        if intl_dir and "riot" in launchers:
            opts.append({
                "id": "auto:val_intl",
                "label": "国际服 · Riot Client",
                "server": "国际服",
                "platform": "Riot Client",
                "kind": "launcher",
                "target": launchers["riot"]["exe"],
                "args": ["--launch-product=valorant", "--launch-patchline=live"],
                "install_dir": intl_dir,
                "auto": True,
            })

    # 3. HoYoverse (原神 / 星穹铁道 / 绝区零) — only when launcher AND PC platform
    elif any(k in name_all for k in ("原神", "genshin", "星穹铁道", "star rail", "绝区零", "zenless")):
        if "hoyoplay_cn" in launchers:
            opts.append({
                "id": "auto:hoyo_cn",
                "label": "国服 · 米哈游启动器",
                "server": "国服",
                "platform": "米哈游启动器",
                "kind": "launcher",
                "target": launchers["hoyoplay_cn"]["exe"],
                "args": [],
                "install_dir": str(game.get("install_dir") or Path(launchers["hoyoplay_cn"]["exe"]).parent),
                "auto": True,
            })
        if "hoyoplay_global" in launchers:
            opts.append({
                "id": "auto:hoyo_global",
                "label": "国际服 · HoYoPlay",
                "server": "国际服",
                "platform": "HoYoPlay",
                "kind": "launcher",
                "target": launchers["hoyoplay_global"]["exe"],
                "args": [],
                "install_dir": str(game.get("install_dir") or Path(launchers["hoyoplay_global"]["exe"]).parent),
                "auto": True,
            })

    # 4. Blizzard Battle.net games
    bnet_codes = (
        (("魔兽世界", "world of warcraft"), "WoW"),
        (("守望先锋", "overwatch"), "Pro"),
        (("暗黑破坏神4", "暗黑破坏神 iv", "diablo iv", "diablo 4"), "Fen"),
        (("暗黑破坏神3", "暗黑破坏神 iii", "diablo iii"), "D3"),
        (("暗黑破坏神2", "diablo ii"), "OSI"),
        (("炉石传说", "hearthstone"), "WTCG"),
        (("星际争霸2", "starcraft ii"), "S2"),
    )
    if "battlenet" in launchers:
        for kws, code in bnet_codes:
            if any(k in name_all for k in kws):
                suppress_direct = True
                opts.append({
                    "id": f"auto:bnet_{code.lower()}",
                    "label": "战网 · Battle.net 启动",
                    "server": "战网分服",
                    "platform": "Battle.net",
                    "kind": "launcher",
                    "target": launchers["battlenet"]["exe"],
                    "args": [f"--exec=launch {code}"],
                    "install_dir": str(game.get("install_dir") or Path(launchers["battlenet"]["exe"]).parent),
                    "auto": True,
                })
                break

    return opts, suppress_direct


_SAFE_LAUNCH_URI_SCHEMES: set[str] = {
    "steam",
    "com.epicgames.launcher",
    "uplay",
    "ubisoft",
    "origin",
    "origin2",
    "eadm",
    "ea",
    "battlenet",
    "xbox",
    "ms-xbl",
    "goggalaxy",
    "wegame",
    "riotclient",
    "hoyoplay",
    "playnite",
    "heroic",
    "minecraft",
    "roblox-player",
    "http",
    "https",
}


def _is_safe_launch_uri(uri: str) -> bool:
    s = (uri or "").strip()
    if "://" not in s:
        return False
    scheme = s.split("://", 1)[0].strip().lower()
    return bool(scheme) and scheme in _SAFE_LAUNCH_URI_SCHEMES


def _split_win_cmdline(cmd: str) -> list[str]:
    """Split a Windows command line using double-quote rules only (preserves apostrophes like Baldur's Gate 3)."""
    s = (cmd or "").strip()
    if not s:
        return []
    tokens: list[str] = []
    cur: list[str] = []
    in_quotes = False
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] == '"':
            cur.append('"')
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
            i += 1
            continue
        if ch.isspace() and not in_quotes:
            if cur:
                tokens.append("".join(cur))
                cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    if cur:
        tokens.append("".join(cur))
    return [t for t in tokens if t]


def _normalize_profile(raw: dict[str, Any], idx: int) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    target = str(raw.get("target") or "").strip()
    if not target:
        return None
    pid = str(raw.get("id") or f"custom:{idx + 1}").strip()
    label = str(raw.get("label") or "").strip()
    server = str(raw.get("server") or "").strip()
    plat = str(raw.get("platform") or "").strip()
    if not label:
        label = " · ".join(x for x in (server, plat) if x) or Path(target.strip('"')).stem or "自定义启动"
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in ("launcher", "uri", "exe", "emulator", "custom"):
        kind = "uri" if "://" in target else "custom"
    raw_args = raw.get("args")
    if isinstance(raw_args, str):
        args = _split_win_cmdline(raw_args) if raw_args.strip() else []
    elif isinstance(raw_args, list):
        args = [str(a) for a in raw_args if str(a).strip()]
    else:
        args = []
    out = {
        "id": pid,
        "label": label,
        "server": server,
        "platform": plat,
        "kind": kind,
        "target": target,
        "args": args,
        "install_dir": str(raw.get("install_dir") or "").strip(),
        "auto": bool(raw.get("auto", False)),
    }
    if raw.get("emulator_exe"):
        out["emulator_exe"] = str(raw["emulator_exe"]).strip()
    if raw.get("rom_path"):
        out["rom_path"] = str(raw["rom_path"]).strip()
    if "append_rom" in raw:
        out["append_rom"] = bool(raw["append_rom"])
    return out


def _profile_target_valid(opt: dict[str, Any]) -> bool:
    """Verify the target of a launch option actually exists on disk (or is a valid URI)."""
    kind = opt.get("kind") or ""
    target = str(opt.get("target") or "").strip()
    if not target:
        return False
    if kind == "uri":
        if target.lower().endswith((".lnk", ".url")):
            return Path(target.strip('"')).is_file()
        return _is_safe_launch_uri(target)
    if kind == "emulator":
        emu = str(opt.get("emulator_exe") or "").strip()
        if not (emu and Path(emu).is_file()):
            return False
        if opt.get("append_rom") is False:
            return True
        return Path(target).exists()
    if kind in ("launcher", "exe"):
        return Path(target.strip('"')).is_file()
    if kind == "custom":
        if target.lower().endswith((".lnk", ".url")):
            return Path(target.strip('"')).is_file()
        if "://" in target:
            return _is_safe_launch_uri(target)
        parts = _split_win_cmdline(target)
        return bool(parts and Path(parts[0].strip('"')).exists())
    return False


def _resolve_for_game_obj(g: dict[str, Any], persist_dir: bool = True) -> dict[str, Any]:
    game_id = int(g["id"])
    launchable_plat = is_platform_launchable(g)
    launchers = detect_installed_launchers()

    if not launchable_plat:
        return {
            "game_id": game_id,
            "platform_launchable": False,
            "can_launch": False,
            "launch_kind": "",
            "launch_target": "",
            "launch_label": "",
            "active_option": None,
            "active_option_id": "",
            "options": [],
            "custom_profiles": [],
            "installed_launchers": list(launchers.values()),
            "is_launcher_based": False,
            "emulator_exe": "",
            "install_dir": "",
            "rom_path": "",
            "open_dir_target": "",
            "open_dir_is_file": False,
            "can_open_dir": False,
        }

    custom_cmd = str(g.get("launch_cmd") or "").strip()
    install_dir = str(g.get("install_dir") or "").strip()
    if install_dir and not Path(install_dir).exists():
        install_dir = ""

    _, steam_installed_ids = _get_scanned_pc_games()
    scan_hit = _find_pc_scan_match(g)
    if not install_dir and scan_hit and scan_hit.get("install_dir"):
        cand_dir = str(scan_hit["install_dir"])
        if Path(cand_dir).exists():
            install_dir = os.path.normpath(cand_dir)
            if persist_dir:
                try:
                    db.update_game_launch_prefs(game_id, install_dir=install_dir)
                except Exception:
                    pass

    options: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add_opt(opt: dict[str, Any]) -> None:
        oid = str(opt.get("id") or "")
        if not oid or oid in seen_ids:
            return
        if not _profile_target_valid(opt):
            return
        seen_ids.add(oid)
        options.append(opt)

    # 1. Saved user/auto launch profiles
    saved_profiles = g.get("launch_profiles") or []
    for idx, raw in enumerate(saved_profiles):
        norm = _normalize_profile(raw, idx)
        if norm:
            _add_opt(norm)

    # 2. Custom launch_cmd
    if custom_cmd:
        is_uri = "://" in custom_cmd or custom_cmd.lower().endswith((".lnk", ".url"))
        _add_opt({
            "id": "custom:cmd",
            "label": "自定义启动命令",
            "server": "",
            "platform": str(g.get("platform") or ""),
            "kind": "uri" if is_uri else "custom",
            "target": custom_cmd,
            "args": [],
            "install_dir": install_dir,
            "auto": False,
        })

    # 3. Auto-detected platform-launched & multi-server games
    plat_opts, suppress_direct_exe = _build_platform_game_options(g, launchers)
    for po in plat_opts:
        _add_opt(po)

    # 4. Steam URI — ONLY if locally installed on this PC!
    appid = str(g.get("steam_appid") or "").strip()
    if appid and (appid in steam_installed_ids or bool(install_dir)):
        _add_opt({
            "id": f"auto:steam_{appid}",
            "label": "Steam 启动",
            "server": "",
            "platform": "Steam",
            "kind": "uri",
            "target": f"steam://rungameid/{appid}",
            "args": [],
            "install_dir": install_dir,
            "auto": True,
        })

    # 5. Epic Games URI — only if installed locally (accept both epic: and epic_ external_id formats)
    ext_id = str(g.get("external_id") or "").strip()
    ext_l = ext_id.lower()
    if (ext_l.startswith("epic:") or ext_l.startswith("epic_")) and install_dir:
        app_name = ext_id[5:].strip()
        if app_name:
            _add_opt({
                "id": f"auto:epic_{app_name}",
                "label": "Epic Games 启动",
                "server": "",
                "platform": "Epic Games",
                "kind": "uri",
                "target": f"com.epicgames.launcher://apps/{app_name}?action=launch&silent=true",
                "args": [],
                "install_dir": install_dir,
                "auto": True,
            })

    # 6. GOG Galaxy — only if installed locally (accept both gog: and gog_ external_id formats)
    if (ext_l.startswith("gog:") or ext_l.startswith("gog_")) and install_dir and "gog" in launchers:
        gid_gog = ext_id[4:].strip()
        if gid_gog:
            _add_opt({
                "id": f"auto:gog_{gid_gog}",
                "label": "GOG Galaxy 启动",
                "server": "",
                "platform": "GOG",
                "kind": "launcher",
                "target": launchers["gog"]["exe"],
                "args": ["/command=runGame", f"/gameId={gid_gog}"],
                "install_dir": install_dir,
                "auto": True,
            })

    # 7. Direct EXE (when locally installed & not a launcher-mandatory game)
    if install_dir and not suppress_direct_exe:
        exe = _pick_main_exe(Path(install_dir), g.get("process_names") or [])
        if exe:
            _add_opt({
                "id": "auto:direct_exe",
                "label": "直接启动 EXE",
                "server": "",
                "platform": str(g.get("platform") or "Windows"),
                "kind": "exe",
                "target": os.path.normpath(str(exe)),
                "args": [],
                "install_dir": install_dir,
                "auto": True,
            })

    # 8. Emulator ROM editions (Pegasus G exact launch recipes + .lnk resolution + RetroArch libretro cores!)
    peg_idx = _get_pegasus_launch_index()
    rom_eds = [e for e in (g.get("editions") or []) if e.get("rom_path") and Path(str(e["rom_path"])).exists()]
    rom_path = str(rom_eds[0]["rom_path"]) if rom_eds else ""
    has_pegasus_opt = False

    def _resolve_dir_rom(rp_str: str, sub_p: str) -> str:
        p = Path(rp_str)
        if p.is_file():
            return os.path.normpath(str(p))
        if p.is_dir() and sub_p.lower() == "wii u":
            for rpx in (p / "code").glob("*.rpx") if (p / "code").is_dir() else []:
                return os.path.normpath(str(rpx))
            for rpx in p.glob("*/*.rpx"):
                return os.path.normpath(str(rpx))
        return os.path.normpath(str(p))

    for ed in rom_eds:
        sub_p = str(ed.get("sub_platform") or g.get("sub_platform") or "")
        ed_rom_raw = str(ed["rom_path"])
        ed_rom = _resolve_dir_rom(ed_rom_raw, sub_p)
        lbl_extra = str(ed.get("edition_label") or sub_p or "原版")

        peg_rec = _lookup_pegasus_recipe_for_rom(ed_rom_raw, peg_idx)
        if peg_rec:
            peg_opt = {
                "id": f"auto:pegasus_{ed['id']}",
                "label": f"天马启动器 · {lbl_extra}",
                "server": peg_rec["engine_label"],
                "platform": "天马启动器",
                "kind": "emulator",
                "target": os.path.normpath(ed_rom_raw),
                "emulator_exe": peg_rec["exe"],
                "args": list(peg_rec["args"]),
                "append_rom": bool(peg_rec["append_rom"]),
                "install_dir": os.path.normpath(
                    str(Path(ed_rom_raw).parent if Path(ed_rom_raw).is_file() else Path(ed_rom_raw))
                ),
                "rom_path": os.path.normpath(ed_rom_raw),
                "pegasus_root": peg_rec["pegasus_root"],
                "edition_id": int(ed["id"]),
                "auto": True,
            }
            before_n = len(options)
            _add_opt(peg_opt)
            if len(options) > before_n:
                has_pegasus_opt = True
            # Also expose a standalone emulator alternative in dropdown when the ROM is a real playable file
            if peg_rec.get("append_rom") and Path(ed_rom).is_file():
                alt_emu = _find_emulator_launch(sub_p, "", exclude_exe=peg_rec["exe"])
                peg_stem_l = Path(peg_rec["exe"]).stem.lower()
                if alt_emu and Path(alt_emu[0]).stem.lower() != peg_stem_l:
                    emu_exe, emu_args, emu_lbl = alt_emu
                    _add_opt({
                        "id": f"auto:emu_{ed['id']}",
                        "label": f"{emu_lbl} · {lbl_extra}",
                        "server": sub_p,
                        "platform": "模拟器",
                        "kind": "emulator",
                        "target": ed_rom,
                        "emulator_exe": emu_exe,
                        "args": emu_args,
                        "append_rom": True,
                        "install_dir": os.path.normpath(str(Path(ed_rom).parent)),
                        "rom_path": ed_rom,
                        "edition_id": int(ed["id"]),
                        "auto": True,
                    })
            continue

        found_emu = _find_emulator_launch(sub_p, str(ed.get("emulator_name") or ""))
        if found_emu and Path(ed_rom).is_file():
            emu_exe, emu_args, emu_lbl = found_emu
            _add_opt({
                "id": f"auto:emu_{ed['id']}",
                "label": f"{emu_lbl} · {lbl_extra}",
                "server": sub_p,
                "platform": "模拟器",
                "kind": "emulator",
                "target": ed_rom,
                "emulator_exe": emu_exe,
                "args": emu_args,
                "append_rom": True,
                "install_dir": os.path.normpath(str(Path(ed_rom).parent)),
                "rom_path": ed_rom,
                "edition_id": int(ed["id"]),
                "auto": True,
            })

    # 8b. Same-platform Pegasus G catalog match for emulator games without a Pegasus ROM edition yet
    is_emu_related = (
        str(g.get("platform") or "") == "模拟器"
        or any(str(e.get("platform") or "") == "模拟器" for e in (g.get("editions") or []))
    )
    if is_emu_related and not has_pegasus_opt and peg_idx.get("by_sub_canon"):
        peg_match = _find_pegasus_match_for_game(g, peg_idx)
        if peg_match and Path(peg_match["rom_path"]).exists():
            mh = hashlib.sha1(peg_match["rom_path"].lower().encode("utf-8")).hexdigest()[:8]
            m_lbl = peg_match.get("edition_label") or peg_match.get("sub_platform") or "天马版"
            peg_m_opt = {
                "id": f"auto:pegasus_match_{mh}",
                "label": f"天马启动器 · {m_lbl}",
                "server": peg_match["engine_label"],
                "platform": "天马启动器",
                "kind": "emulator",
                "target": peg_match["rom_path"],
                "emulator_exe": peg_match["exe"],
                "args": list(peg_match["args"]),
                "append_rom": bool(peg_match["append_rom"]),
                "install_dir": os.path.normpath(
                    str(Path(peg_match["rom_path"]).parent if Path(peg_match["rom_path"]).is_file() else Path(peg_match["rom_path"]))
                ),
                "rom_path": peg_match["rom_path"],
                "pegasus_root": peg_match["pegasus_root"],
                "auto": True,
            }
            before_n = len(options)
            _add_opt(peg_m_opt)
            if len(options) > before_n:
                has_pegasus_opt = True
                if not rom_path:
                    rom_path = peg_match["rom_path"]

    # 8c. Convenient dropdown entry to open Pegasus Frontend G GUI directly for Pegasus-linked games
    if has_pegasus_opt and "pegasus" in launchers and Path(launchers["pegasus"]["exe"]).is_file():
        _add_opt({
            "id": "auto:pegasus_gui",
            "label": "打开天马 G 启动器界面",
            "server": "天马 G 前端",
            "platform": "天马启动器",
            "kind": "launcher",
            "target": launchers["pegasus"]["exe"],
            "args": [],
            "install_dir": launchers["pegasus"].get("root") or str(Path(launchers["pegasus"]["exe"]).parent),
            "auto": True,
        })

    def_id = str(g.get("default_launch_id") or "").strip()
    active = next((o for o in options if o["id"] == def_id), None) or (options[0] if options else None)

    can_launch = active is not None
    launch_kind = active["kind"] if active else ""
    launch_target = active["target"] if active else ""
    launch_label = f"🚀 {active['label']}" if active else ""
    emu_exe_path = active.get("emulator_exe", "") if active else ""

    open_dir_target = ""
    open_dir_is_file = False
    active_dir = str((active or {}).get("install_dir") or "").strip()
    active_rom = str((active or {}).get("rom_path") or "").strip()
    if active_rom and Path(active_rom).exists():
        open_dir_target = os.path.normpath(active_rom)
        open_dir_is_file = True
    elif active_dir and Path(active_dir).exists():
        open_dir_target = os.path.normpath(active_dir)
    elif install_dir and Path(install_dir).exists():
        open_dir_target = os.path.normpath(install_dir)
    elif rom_path and Path(rom_path).exists():
        open_dir_target = os.path.normpath(rom_path)
        open_dir_is_file = True
    elif custom_cmd and Path(custom_cmd.strip('"')).exists():
        p = Path(custom_cmd.strip('"'))
        open_dir_target = os.path.normpath(str(p))
        open_dir_is_file = p.is_file()

    return {
        "game_id": game_id,
        "platform_launchable": True,
        "can_launch": can_launch,
        "launch_kind": launch_kind,
        "launch_target": launch_target,
        "launch_label": launch_label,
        "active_option": active,
        "active_option_id": active["id"] if active else "",
        "options": options,
        "custom_profiles": [p for p in saved_profiles if not p.get("auto")],
        "installed_launchers": list(launchers.values()),
        "is_launcher_based": launch_kind in ("launcher", "uri") or suppress_direct_exe,
        "emulator_exe": emu_exe_path,
        "install_dir": active_dir or install_dir,
        "rom_path": active_rom or rom_path,
        "open_dir_target": open_dir_target,
        "open_dir_is_file": open_dir_is_file,
        "can_open_dir": bool(open_dir_target),
    }


def resolve_launch_info(game_id: int) -> dict[str, Any]:
    g = db.get_game(game_id)
    if not g:
        raise ValueError("游戏不存在")
    return _resolve_for_game_obj(g, persist_dir=True)


def get_batch_launch_status(game_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Fast batch lookup of launch readiness for Gacha / secondary cards (<10ms)."""
    out: dict[int, dict[str, Any]] = {}
    for gid in game_ids[:50]:
        g = db.get_game(int(gid))
        if not g:
            continue
        info = _resolve_for_game_obj(g, persist_dir=False)
        out[int(gid)] = {
            "platform_launchable": info["platform_launchable"],
            "can_launch": info["can_launch"],
            "launch_label": info["launch_label"],
            "is_launcher_based": info["is_launcher_based"],
        }
    return out


_ASCII_ROM_ALIAS_MAP: dict[str, str] = {}
_SELF_CONTAINED_ROM_EXTS = {
    ".iso", ".mdf", ".chd", ".cso", ".zso", ".gz", ".rvz", ".gcm", ".wbfs",
    ".nsp", ".xci", ".cia", ".3ds", ".nds", ".gba", ".gbc", ".gb", ".nes",
    ".sfc", ".smc", ".md", ".gen", ".z64", ".v64", ".n64", ".pbp", ".zip", ".7z",
}


def resolve_ascii_rom_alias(path_str: str) -> str:
    """Resolve an internal pure-ASCII ROM bridge hardlink back to the user's original ROM path."""
    s = str(path_str or "").strip().strip('"')
    if not s:
        return ""
    return _ASCII_ROM_ALIAS_MAP.get(s.lower(), s)


_ANSI_ONLY_EMULATOR_PREFIXES: tuple[str, ...] = (
    "pcsx2",
    "epsxe",
    "project64",
    "bgb",
    "medsat",
    "ssf",
    "fusion",
    "model2",
    "demul",
)


def _needs_ascii_rom_bridge(emu_p: Path) -> bool:
    """Only legacy ANSI-argv emulators should receive ASCII hardlink bridges; modern UTF-8 emulators
    (RetroArch, Dolphin, DuckStation, Cemu, PPSSPP, mGBA, SameBoy, etc.) MUST get the real Unicode path
    so Chinese-named saves/states and Arcade ROMset shortnames work identically to Pegasus G!"""
    stem_l = emu_p.stem.lower()
    return any(stem_l.startswith(pref) for pref in _ANSI_ONLY_EMULATOR_PREFIXES)


def _prepare_emulator_rom_path(rom_path: str) -> str:
    """Ensure legacy emulators (e.g. PCSX2 v1.7 Nightly with ANSI/UTF-8 argv bug) receive a pure-ASCII path.

    Strategy (zero copy, zero admin privileges):
      1. Already ASCII -> return directly.
      2. Windows 8.3 GetShortPathNameW -> use if ASCII.
      3. Same-drive hidden NTFS hardlink (<drive>:\\.gc_ascii_rom\\rom_<sha1><ext>) -> 0 bytes, instant!
    """
    raw = str(rom_path or "").strip()
    if not raw or raw.isascii() or os.name != "nt":
        return raw
    p = Path(raw)
    if not p.is_file():
        return raw

    # 1. Try Windows 8.3 short path first
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(raw, buf, 1024)
        if n > 0 and buf.value and buf.value.isascii() and Path(buf.value).is_file():
            _ASCII_ROM_ALIAS_MAP[buf.value.lower()] = raw
            return buf.value
    except Exception:
        pass

    # 2. Same-drive hidden NTFS hardlink for self-contained ROM/disc images (0 extra bytes, no admin needed!)
    ext = p.suffix.lower()
    if ext not in _SELF_CONTAINED_ROM_EXTS or not p.drive:
        return raw
    try:
        import ctypes
        import hashlib

        bridge_dir = Path(f"{p.drive}\\.gc_ascii_rom")
        bridge_dir.mkdir(parents=True, exist_ok=True)
        try:
            # Mark bridge folder hidden (FILE_ATTRIBUTE_HIDDEN = 0x2) so it stays tidy in Explorer
            ctypes.windll.kernel32.SetFileAttributesW(str(bridge_dir), 0x02)
        except Exception:
            pass

        digest = hashlib.sha1(raw.lower().encode("utf-8")).hexdigest()[:12]
        link_p = bridge_dir / f"rom_{digest}{ext}"
        need_link = True
        if link_p.exists():
            try:
                if os.path.samefile(raw, str(link_p)):
                    need_link = False
                else:
                    link_p.unlink()
            except Exception:
                try:
                    link_p.unlink()
                except Exception:
                    pass
        if need_link:
            os.link(raw, str(link_p))
        _ASCII_ROM_ALIAS_MAP[str(link_p).lower()] = raw

        # Keep bridge folder compact (at most 40 zero-byte hardlink entries)
        try:
            entries = sorted(bridge_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)
            for old in entries[40:]:
                try:
                    old.unlink()
                except Exception:
                    pass
        except Exception:
            pass

        return str(link_p)
    except Exception:
        return raw


def _build_emulator_launch_cmd(emu_p: Path, launch_rom: str, extra_args: list[str]) -> list[str]:
    """Build exact per-emulator direct-boot CLI flags so games launch straight into gameplay (skipping idle ROM lists!)."""
    exe_l = emu_p.name.lower()
    args = [str(a) for a in (extra_args or []) if str(a).strip()]
    args_l = {a.lower() for a in args}

    # 1. RetroArch: retroarch.exe -L core.dll rom_path
    if "retroarch" in exe_l or (args and args[0] == "-L"):
        return [str(emu_p), *args, launch_rom]

    # 2. Dolphin (NGC/Wii): `-b -e <rom>` boots directly into game & closes cleanly on exit (zero lingering ROM list!)
    if exe_l.startswith("dolphin"):
        if not ({"-e", "--exec"} & args_l):
            prefix = [] if ({"-b", "--batch"} & args_l) else ["-b"]
            return [str(emu_p), *prefix, "-e", launch_rom, *args]
        return [str(emu_p), *args, launch_rom]

    # 3. Cemu (Wii U): REQUIRES `-g <rom>` (bare positional ROM path only opens Cemu's game list!)
    if exe_l.startswith("cemu"):
        if not ({"-g", "--game"} & args_l):
            return [str(emu_p), "-g", launch_rom, *args]
        return [str(emu_p), *args, launch_rom]

    # 4. PCSX2 Qt (1.7+/2.x): `-batch -- <rom>` boots directly into PS2 game & exits cleanly without idle lobby!
    if exe_l.startswith("pcsx2") and "qt" in exe_l:
        if not ({"-batch", "--batch", "--nogui"} & args_l):
            return [str(emu_p), "-batch", *args, "--", launch_rom]
        return [str(emu_p), *args, launch_rom]

    # 5. DuckStation Qt (PS1): `-batch -- <rom>` boots straight into game & exits cleanly
    if exe_l.startswith("duckstation"):
        if not ({"-batch", "--batch"} & args_l):
            return [str(emu_p), "-batch", *args, "--", launch_rom]
        return [str(emu_p), *args, launch_rom]

    # 6. RPCS3 (PS3): `--no-gui <eboot/rom>` skips idle game-list window and closes cleanly on exit
    if exe_l.startswith("rpcs3"):
        if "--no-gui" not in args_l:
            return [str(emu_p), "--no-gui", *args, launch_rom]
        return [str(emu_p), *args, launch_rom]

    # 7. xemu (Original Xbox): `-dvd_path <iso>`
    if exe_l.startswith("xemu"):
        if "-dvd_path" not in args_l:
            return [str(emu_p), "-dvd_path", launch_rom, *args]
        idx_dvd = args_l.index("-dvd_path")
        if idx_dvd == len(args) - 1 or args[idx_dvd + 1].startswith("-"):
            return [str(emu_p), *args[: idx_dvd + 1], launch_rom, *args[idx_dvd + 1 :]]
        return [str(emu_p), *args]

    # 8. All other standalone emulators (PPSSPP, Citra/Azahar, yuzu/Ryujinx/Eden, Flycast, Redream, Xenia, mGBA, melonDS, Mesen, Snes9x, Ares, Project64, RMG, SameBoy, BGB, BizHawk, MedSat, etc.)
    return [str(emu_p), launch_rom, *args]


def _spawn_exe_with_uac_fallback(cmd: list[str], cwd: str | None, flags: int) -> subprocess.Popen | None:
    """Spawn a Windows executable; if UAC elevation is required (WinError 740, e.g. WeGame), fall back to ShellExecuteW."""
    try:
        return subprocess.Popen(cmd, cwd=cwd, creationflags=flags)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 740 or os.name != "nt":
            raise
        import ctypes

        exe = str(cmd[0])
        params = subprocess.list2cmdline(cmd[1:]) if len(cmd) > 1 else None
        # Try ShellExecuteW with "open" (honors exe manifest UAC) then "runas"
        rc = ctypes.windll.shell32.ShellExecuteW(None, "open", exe, params, cwd or None, 1)
        if rc <= 32:
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, cwd or None, 1)
        if rc <= 32:
            if rc == 5:
                raise RuntimeError("权限被拒绝或取消了 Windows 管理员授权，未启动程序。") from exc
            raise RuntimeError(f"以管理员权限唤起程序失败（ShellExecute 错误码 {rc}）。") from exc
        return None


def launch_game(game_id: int, profile_id: str = "") -> dict[str, Any]:
    """Launch the chosen server/platform profile or default game target cleanly on Windows."""
    info = resolve_launch_info(game_id)
    if not info.get("platform_launchable"):
        raise RuntimeError("该游戏属于非 PC 实机平台，无法在本机直接启动。")

    options = info.get("options") or []
    opt = None
    if profile_id:
        opt = next((o for o in options if o["id"] == profile_id), None)
        if not opt:
            raise RuntimeError("未找到指定的启动配置")
        try:
            db.update_game_launch_prefs(game_id, default_launch_id=profile_id)
        except Exception:
            pass
    else:
        opt = info.get("active_option")

    if not opt:
        raise RuntimeError("尚未配置可用的本机启动路径，请先配置启动项或使用「智能整理 → 自动配置启动路径」。")

    g = db.get_game(game_id) or {}
    kind = opt["kind"]
    target = str(opt["target"] or "").strip()
    args = [str(a) for a in (opt.get("args") or []) if str(a).strip()]
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    proc: subprocess.Popen | None = None
    try:
        if kind == "uri":
            if target.lower().endswith((".lnk", ".url")):
                lnk_p = Path(target.strip('"'))
                if not lnk_p.is_file():
                    raise RuntimeError(f"快捷方式文件不存在：{lnk_p}")
                os.startfile(str(lnk_p))  # type: ignore[attr-defined]
            else:
                if not _is_safe_launch_uri(target):
                    raise RuntimeError(f"出于安全限制，不允许通过此协议直接启动：{target.split('://', 1)[0]}")
                os.startfile(target)  # type: ignore[attr-defined]
        elif kind == "emulator":
            emu_p = Path(opt.get("emulator_exe") or info.get("emulator_exe") or "")
            if not emu_p.is_file():
                raise RuntimeError(f"模拟器可执行文件不存在：{emu_p}")
            if opt.get("append_rom") is False:
                cmd = [str(emu_p), *args]
            else:
                if not Path(target).exists():
                    raise RuntimeError(f"ROM 文件不存在：{target}")
                launch_rom = _prepare_emulator_rom_path(target) if _needs_ascii_rom_bridge(emu_p) else target
                cmd = _build_emulator_launch_cmd(emu_p, launch_rom, args)
            proc = _spawn_exe_with_uac_fallback(cmd, cwd=str(emu_p.parent), flags=flags)
        elif kind in ("launcher", "exe"):
            exe_p = Path(target.strip('"'))
            if not exe_p.is_file():
                raise RuntimeError(f"启动程序不存在：{exe_p}")
            proc = _spawn_exe_with_uac_fallback([str(exe_p), *args], cwd=str(exe_p.parent), flags=flags)
        elif kind == "custom":
            if target.lower().endswith((".lnk", ".url")):
                lnk_p = Path(target.strip('"'))
                if not lnk_p.is_file():
                    raise RuntimeError(f"快捷方式文件不存在：{lnk_p}")
                os.startfile(str(lnk_p))  # type: ignore[attr-defined]
            elif "://" in target:
                if not _is_safe_launch_uri(target):
                    raise RuntimeError(f"出于安全限制，不允许通过此协议直接启动：{target.split('://', 1)[0]}")
                os.startfile(target)  # type: ignore[attr-defined]
            else:
                parts = _split_win_cmdline(target)
                if not parts:
                    raise RuntimeError("自定义启动命令为空")
                exe_str = parts[0].strip('"')
                exe_p = Path(exe_str)
                if not exe_p.exists():
                    raise RuntimeError(f"找不到可执行文件：{exe_str}")
                cwd = str(exe_p.parent) if exe_p.is_file() else (opt.get("install_dir") or info.get("install_dir") or None)
                proc = _spawn_exe_with_uac_fallback([exe_str, *parts[1:], *args], cwd=cwd, flags=flags)
    except OSError as exc:
        raise RuntimeError(f"启动失败：{exc}") from exc

    # Verify spawned EXE / Emulator didn't immediately crash
    if proc is not None and kind in ("exe", "custom", "emulator"):
        time.sleep(0.45)
        rc = proc.poll()
        if rc is not None and rc != 0:
            raise RuntimeError(
                f"启动失败（进程立即退出，代码 {rc}）。该游戏可能需要通过对应平台启动器运行，请点启动旁「▾」检查配置。"
            )

    # Smart auto-tracking handoff: NEVER spawn bogus empty manual sessions on launch!
    # The background auto-tracker automatically detects the game / emulator window once it actually starts.
    if kind in ("launcher", "uri"):
        msg = f"已唤起「{opt['label']}」，进入游戏后自动追踪将自动接管记录"
    elif opt.get("pegasus_root"):
        msg = f"已通过「{opt['label']}」启动游戏（自动追踪监测中，结束后同步时长回天马 G）"
    else:
        msg = f"已通过「{opt['label']}」启动游戏（自动追踪监测中）"

    spawned_pid = int(proc.pid) if proc is not None and getattr(proc, "pid", None) else 0
    spawned_exe = Path(str(opt.get("emulator_exe") or (target if kind == "exe" else "") or "")).name
    return {
        "ok": True,
        "message": msg,
        "option": opt,
        "spawned_pid": spawned_pid,
        "spawned_exe": spawned_exe,
        "rom_path": str(opt.get("rom_path") or (target if kind == "emulator" else "") or ""),
        "pegasus_root": str(opt.get("pegasus_root") or ""),
        "edition_id": opt.get("edition_id"),
        "should_manual_track": False,
        "info": resolve_launch_info(game_id),
    }


def _collect_local_shortcuts_and_folders(exclude_dirs: set[str]) -> list[dict[str, Any]]:
    """Collect Desktop/StartMenu .lnk shortcuts & top-level game folders for heuristic + AI matching."""
    out: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    # 1. Desktop & Start Menu shortcuts
    shortcut_dirs = [
        Path.home() / "Desktop",
        Path(os.environ.get("PUBLIC") or r"C:\Users\Public") / "Desktop",
        Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / r"Microsoft\Windows\Start Menu\Programs",
    ]
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        shortcut_dirs.insert(2, Path(appdata) / r"Microsoft\Windows\Start Menu\Programs")
    bad_lnk_kw = ("uninstall", "卸载", "readme", "help", "manual", "website", "官网", "driver", "update", "setup", "install")
    for sdir in shortcut_dirs:
        if not sdir.is_dir():
            continue
        try:
            items = emulator_scanner._resolve_lnk_targets(sdir)
        except Exception:
            items = []
        for it in items:
            tgt = str(it.get("Target") or "").strip()
            lname = Path(str(it.get("Name") or "")).stem.strip()
            if not tgt or not tgt.lower().endswith(".exe") or not Path(tgt).is_file():
                continue
            low = f"{lname} {tgt}".lower()
            if any(b in low for b in bad_lnk_kw):
                continue
            if Path(tgt).name.lower() in _BLOCKED_DIRECT_EXES:
                continue
            norm = os.path.normpath(tgt)
            if norm.lower() in seen_paths:
                continue
            seen_paths.add(norm.lower())
            out.append({
                "idx": len(out),
                "kind": "shortcut",
                "name": lname,
                "path": norm,
                "dir": os.path.normpath(str(Path(norm).parent)),
                "exes": [Path(norm).name],
            })

    # 2. Common PC game folders across drives
    skip_dirs = {"wegame", "riot client", "steam", "epic games", "gog galaxy", "pegasus g quick"}
    for d in _existing_drives():
        for root_rel in ("Games", "Game", "单机游戏", "WeGameApps", "Riot Games"):
            rp = Path(f"{d}\\{root_rel}")
            if not rp.is_dir():
                continue
            try:
                for sub in rp.iterdir():
                    if not sub.is_dir() or sub.name.startswith(".") or sub.name.lower() in skip_dirs:
                        continue
                    norm_d = os.path.normpath(str(sub))
                    if norm_d.lower() in exclude_dirs or norm_d.lower() in seen_paths:
                        continue
                    exes = [
                        e for e in steam_import._find_candidate_exes(sub)
                        if e.lower() not in _BLOCKED_DIRECT_EXES
                    ]
                    if not exes:
                        continue
                    seen_paths.add(norm_d.lower())
                    out.append({
                        "idx": len(out),
                        "kind": "dir",
                        "name": sub.name,
                        "path": norm_d,
                        "dir": norm_d,
                        "exes": exes[:6],
                    })
                    if len(out) >= 180:
                        return out
            except OSError:
                continue
    return out


def scan_and_link_pegasus_launcher(
    pegasus_root: str = "",
    prefer_pegasus_default: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Scan installed Pegasus Frontend G (天马启动器) launch configs and associate all matching library games.

    - Auto-registers discovered Pegasus G root into `emulator_scan_roots` if not yet present.
    - Parses every `metadata.pegasus.txt` collection/per-game `launch:` command (RetroArch cores, Dolphin, TeknoParrot, etc.).
    - Links all existing Pegasus-ROM games directly to their exact Pegasus launch recipe (fixing stale/wrong standalone
      defaults such as `ares`/`bgb64` and unlaunchable Arcade/GBA/TeknoParrot titles).
    - Restores Pegasus editions whose ROM path was previously overwritten by a standalone scan.
    - Links matching same-platform library games so Pegasus launch is immediately available in their launch picker.
    """
    def _rep(p: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(p, msg)
            except Exception:
                pass

    _rep(5, "正在检测本机天马启动器 (Pegasus G) 目录与前端程序...")
    if pegasus_root and pegasus_root.strip():
        rp = Path(pegasus_root.strip().strip('"'))
        if not emulator_scanner.is_pegasus_root(rp):
            raise ValueError(f"所选目录不是有效的天马启动器 (Pegasus G) 根目录：{rp}")
        cur_roots = emulator_scanner.get_configured_emulator_roots()
        norm_rp = os.path.normpath(str(rp))
        if not any(os.path.normcase(r) == os.path.normcase(norm_rp) for r in cur_roots):
            emulator_scanner.set_configured_emulator_roots([*cur_roots, norm_rp])

    invalidate_pegasus_cache()
    installs = detect_pegasus_installations(force=True)
    if not installs:
        raise RuntimeError("未检测到本机天马启动器 (Pegasus G)，请先在「扫描模拟器库」中添加天马 G 根目录。")

    # Ensure detected Pegasus root(s) are saved into emulator_scan_roots
    cur_roots = emulator_scanner.get_configured_emulator_roots()
    updated_roots = list(cur_roots)
    for inst in installs:
        nr = inst["root"]
        if not any(os.path.normcase(r) == os.path.normcase(nr) for r in updated_roots):
            updated_roots.append(nr)
    if len(updated_roots) != len(cur_roots):
        emulator_scanner.set_configured_emulator_roots(updated_roots)

    _rep(18, "正在解析天马启动器全部平台与单游戏 launch 启动规则...")
    peg_idx = _get_pegasus_launch_index(force=True)
    _discover_emulator_exes(force=True)
    detect_installed_launchers(force=True)

    # Fast lightweight Pegasus activity check (stats.db / favorites / saves) so previously-clobbered Pegasus editions can be restored
    peg_activities: dict[str, dict[str, Any]] = {}
    for inst in installs:
        try:
            peg_activities[os.path.normcase(inst["root"])] = emulator_scanner._load_pegasus_activity(Path(inst["root"]))
        except Exception:
            pass

    def _lookup_peg_activity(rec: dict[str, Any]) -> dict[str, Any] | None:
        act = peg_activities.get(os.path.normcase(rec["pegasus_root"]))
        if not act:
            return None
        try:
            rel_key = Path(rec["rom_path"]).resolve().relative_to((Path(rec["pegasus_root"]) / "Roms").resolve()).as_posix().lower()
        except Exception:
            rel_key = f"{rec['dir_name']}/{Path(rec['rom_path']).name}".lower()
        fn_low = Path(rec["rom_path"]).name.lower()
        stem_low = Path(rec["rom_path"]).stem.lower()
        sub_p = rec["sub_platform"]
        fvar_l = (rec.get("folder_variant") or "").lower()
        is_hack = bool(rec.get("is_hack"))
        st_rec = act["stats_by_rel"].get(rel_key) or (None if is_hack else act["stats_by_plat_fn"].get((sub_p, fvar_l, fn_low)))
        is_fav = (rel_key in act["fav_rel_keys"]) or (not is_hack and (sub_p, fvar_l, fn_low) in act["fav_plat_fn"])
        sv = None if is_hack else act["saves_by_plat_stem"].get((sub_p, stem_low))
        if not (st_rec or is_fav or sv):
            return None
        return {
            "playtime_seconds": int(st_rec["playtime_seconds"]) if st_rec else 0,
            "play_count": int(st_rec["play_count"]) if st_rec else 0,
            "last_played": str(st_rec["last_played"]) if st_rec else (sv[1] if sv else ""),
            "save_path": sv[0] if sv else "",
            "save_updated_at": sv[1] if sv else "",
        }

    all_games = db.list_games()
    total = max(1, len(all_games))
    direct_pegasus_linked = 0
    restored_pegasus_editions = 0
    matched_existing_games = 0
    fixed_unlaunchable = 0
    fixed_wrong_default = 0
    linked_samples: list[dict[str, Any]] = []

    for i, g in enumerate(all_games):
        if cancel_event and cancel_event.is_set():
            from app.task_manager import TaskCancelledError
            raise TaskCancelledError("任务已被用户撤销")
        if i % 80 == 0:
            _rep(35 + int(i / total * 60), f"正在关联游戏库与天马启动器 [{i + 1}/{total}]...")

        gid = int(g["id"])
        eds = g.get("editions") or []
        cur_def = str(g.get("default_launch_id") or "").strip()
        is_custom_def = bool(cur_def and not cur_def.startswith("auto:"))

        # 1. Check editions already pointing to a Pegasus ROM
        peg_ed_hits: list[tuple[dict[str, Any], dict[str, Any]]] = []
        had_peg_src_clobbered = False
        for ed in eds:
            rp = str(ed.get("rom_path") or "").strip()
            rec = _lookup_pegasus_recipe_for_rom(rp, peg_idx) if rp else None
            if rec:
                peg_ed_hits.append((ed, rec))
            elif "天马" in str(ed.get("source_label") or ""):
                had_peg_src_clobbered = True

        # 2. If this game was originally a Pegasus game whose ROM path got clobbered by a standalone scan
        #    (e.g. `source_label` says `天马 G`, OR it exists in Pegasus `stats.db`/saves/favorites!), restore its Pegasus edition cleanly!
        if not peg_ed_hits:
            m_rec = _find_pegasus_match_for_game(g, peg_idx)
            if m_rec:
                act_it = _lookup_peg_activity(m_rec)
                if had_peg_src_clobbered or act_it is not None:
                    ed_lbl = m_rec.get("edition_label") or f"{m_rec['sub_platform']} · 天马G"
                    new_ed = db.upsert_game_edition(
                        gid,
                        {
                            "edition_label": ed_lbl,
                            "platform": "模拟器",
                            "sub_platform": m_rec["sub_platform"],
                            "emulator_name": m_rec["engine_label"],
                            "rom_path": m_rec["rom_path"],
                            "status": "playing" if act_it else (g.get("status") or "playing"),
                            "playtime_seconds": int((act_it or {}).get("playtime_seconds") or 0),
                            "play_count": int((act_it or {}).get("play_count") or 0),
                            "last_played": str((act_it or {}).get("last_played") or ""),
                            "save_path": str((act_it or {}).get("save_path") or ""),
                            "save_updated_at": str((act_it or {}).get("save_updated_at") or ""),
                            "source_label": f"天马 G · {m_rec['dir_name']}",
                        },
                    )
                    peg_ed_hits.append((new_ed, m_rec))
                    restored_pegasus_editions += 1
                    g = db.get_game(gid) or g

        if peg_ed_hits:
            direct_pegasus_linked += 1
            first_ed, first_rec = peg_ed_hits[0]
            target_def = f"auto:pegasus_{first_ed['id']}"

            # Sync accurate emulator_name on Pegasus edition(s)
            for ed, rec in peg_ed_hits:
                if str(ed.get("emulator_name") or "").strip() != rec["engine_label"]:
                    try:
                        db.update_game_edition(int(ed["id"]), {"emulator_name": rec["engine_label"]})
                    except Exception:
                        pass

            # Ensure process_names includes the real Pegasus launcher executable (retroarch.exe / dolphin.exe / teknoparrotui.exe)
            cur_procs = list(g.get("process_names") or [])
            cur_procs_l = {str(p).lower() for p in cur_procs}
            proc_changed = False
            for _ed, rec in peg_ed_hits:
                if rec["exe_name"] and rec["exe_name"] not in cur_procs_l:
                    cur_procs.append(rec["exe_name"])
                    cur_procs_l.add(rec["exe_name"])
                    proc_changed = True
            if proc_changed:
                try:
                    db.update_game(gid, {"process_names": cur_procs})
                except Exception:
                    pass

            if not is_custom_def and cur_def != target_def:
                if cur_def.startswith("auto:emu_"):
                    fixed_wrong_default += 1
                try:
                    db.update_game_launch_prefs(gid, default_launch_id=target_def)
                except Exception:
                    pass

            if len(linked_samples) < 30:
                linked_samples.append({
                    "game_id": gid,
                    "name": g.get("name") or "",
                    "sub_platform": first_rec["sub_platform"],
                    "engine": first_rec["engine_label"],
                    "mode": "direct",
                })
            continue

        # 3. Other same-platform emulator games that ALSO exist in Pegasus G
        is_emu_related = (
            str(g.get("platform") or "") == "模拟器"
            or any(str(e.get("platform") or "") == "模拟器" for e in eds)
        )
        if not is_emu_related:
            continue

        m_rec = _find_pegasus_match_for_game(g, peg_idx)
        if not m_rec or not Path(m_rec["rom_path"]).exists():
            continue

        matched_existing_games += 1
        has_non_peg_launch = any(
            e.get("rom_path")
            and Path(str(e["rom_path"])).is_file()
            and _find_emulator_launch(str(e.get("sub_platform") or g.get("sub_platform") or ""), str(e.get("emulator_name") or "")) is not None
            for e in eds
        )
        mh = hashlib.sha1(m_rec["rom_path"].lower().encode("utf-8")).hexdigest()[:8]
        match_opt_id = f"auto:pegasus_match_{mh}"

        # Ensure auto-tracker recognizes the Pegasus exe when launched from dropdown
        cur_procs = list(g.get("process_names") or [])
        if m_rec["exe_name"] and m_rec["exe_name"] not in [str(p).lower() for p in cur_procs]:
            cur_procs.append(m_rec["exe_name"])
            try:
                db.update_game(gid, {"process_names": cur_procs})
            except Exception:
                pass

        if not is_custom_def and (prefer_pegasus_default or not has_non_peg_launch):
            if not has_non_peg_launch:
                fixed_unlaunchable += 1
            try:
                db.update_game_launch_prefs(gid, default_launch_id=match_opt_id)
            except Exception:
                pass

        if len(linked_samples) < 30:
            linked_samples.append({
                "game_id": gid,
                "name": g.get("name") or "",
                "sub_platform": m_rec["sub_platform"],
                "engine": m_rec["engine_label"],
                "mode": "matched",
            })

    total_peg_ready = direct_pegasus_linked + matched_existing_games
    summary = (
        f"天马启动器扫描关联完成：索引 {peg_idx['collections_scanned']} 个平台目录 / {peg_idx['indexed_roms']} 款 ROM · "
        f"直连天马游戏 {direct_pegasus_linked} 款"
        + (f"（恢复 {restored_pegasus_editions} 项天马版本）" if restored_pegasus_editions else "")
        + f" · 同平台匹配可切换天马启动 {matched_existing_games} 款 · 共 {total_peg_ready} 款游戏就绪"
    )
    _rep(100, summary)
    return {
        "ok": True,
        "pegasus_roots": peg_idx["roots"],
        "pegasus_exe": next((x["exe"] for x in installs if x.get("exe")), ""),
        "collections_scanned": peg_idx["collections_scanned"],
        "indexed_roms": peg_idx["indexed_roms"],
        "direct_pegasus_linked": direct_pegasus_linked,
        "restored_pegasus_editions": restored_pegasus_editions,
        "matched_existing_games": matched_existing_games,
        "fixed_unlaunchable": fixed_unlaunchable,
        "fixed_wrong_default": fixed_wrong_default,
        "total_pegasus_ready": total_peg_ready,
        "samples": linked_samples,
        "summary_text": summary,
    }


def batch_auto_configure_launch_paths(
    only_missing: bool = True,
    use_ai: bool = True,
    workers: int = 6,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Stage 1 (heuristics: PC storefronts, launchers, Pegasus G, emulators/.lnk/RetroArch cores, Desktop shortcuts)
    + Stage 2 (concurrent AI fuzzy matcher for remaining unconfigured PC games).
    """
    from app import ai_service

    def _rep(p: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(p, msg)
            except Exception:
                pass

    _rep(2, "正在扫描本机 PC 平台库、天马启动器、独立模拟器与桌面快捷方式...")
    pc_items, steam_inst = _get_scanned_pc_games(force=True)
    launchers = detect_installed_launchers(force=True)
    _discover_emulator_exes(force=True)
    if detect_pegasus_installations(force=True):
        try:
            scan_and_link_pegasus_launcher(cancel_event=cancel_event)
        except Exception:
            pass

    all_games = db.list_games()
    heuristic_configured = 0
    already_ready = 0
    skipped_console = 0
    ai_candidates: list[dict[str, Any]] = []
    used_dirs: set[str] = set()

    # Build shortcut lookup by canonical key
    raw_cands = _collect_local_shortcuts_and_folders(set())
    cand_by_canon: dict[str, dict[str, Any]] = {}
    for c in raw_cands:
        ck = platform_sync._canon_key(c["name"])
        if ck and ck not in cand_by_canon:
            cand_by_canon[ck] = c

    total = max(1, len(all_games))
    for i, g in enumerate(all_games):
        if cancel_event and cancel_event.is_set():
            from app.task_manager import TaskCancelledError
            raise TaskCancelledError("任务已被用户撤销")
        if i % 60 == 0:
            _rep(5 + int(i / total * 45), f"启发式匹配启动路径 [{i + 1}/{total}]...")

        if not is_platform_launchable(g):
            skipped_console += 1
            continue

        gid = int(g["id"])
        info = _resolve_for_game_obj(g, persist_dir=True)
        if info.get("install_dir"):
            used_dirs.add(info["install_dir"].lower())
        if info["can_launch"]:
            has_manual = bool(g.get("launch_cmd")) or any(not p.get("auto") for p in (g.get("launch_profiles") or []))
            if only_missing or has_manual or bool(info.get("install_dir")):
                # If heuristics newly bound an emulator / platform option and game had no install_dir yet, count it
                if not g.get("install_dir") and info.get("install_dir"):
                    heuristic_configured += 1
                else:
                    already_ready += 1
                continue

        # Try exact canonical match against Desktop/StartMenu shortcuts & local game folders
        keys = [platform_sync._canon_key(g.get("name") or ""), platform_sync._canon_key(g.get("en_name") or "")]
        keys.extend(platform_sync._canon_key(a) for a in (g.get("aliases") or []))
        hit = next((cand_by_canon[k] for k in keys if k and k in cand_by_canon), None)
        if hit:
            if hit["kind"] == "shortcut":
                prof = {
                    "id": f"auto:lnk_{gid}",
                    "label": f"快捷方式 · {hit['name']}",
                    "server": "",
                    "platform": str(g.get("platform") or "Windows"),
                    "kind": "exe",
                    "target": hit["path"],
                    "args": [],
                    "install_dir": hit["dir"],
                    "auto": True,
                }
                existing_profs = [p for p in (g.get("launch_profiles") or []) if not p.get("auto")]
                db.update_game_launch_prefs(gid, launch_profiles=[*existing_profs, prof], install_dir=hit["dir"])
            else:
                db.update_game_launch_prefs(gid, install_dir=hit["dir"])
            used_dirs.add(hit["dir"].lower())
            heuristic_configured += 1
            continue

        # Queue PC games (skip Steam cloud uninstalled ones with no local dir, skip ROM-less emu entries) for AI matcher
        if g.get("platform") != "模拟器" and not (g.get("steam_appid") and str(g["steam_appid"]) not in steam_inst):
            ai_candidates.append(g)

    ai_configured = 0
    unmatched_local = [c for c in raw_cands if c["dir"].lower() not in used_dirs]
    # Re-index unmatched local candidates cleanly for AI prompt
    for new_i, c in enumerate(unmatched_local):
        c["idx"] = new_i

    if use_ai and ai_candidates and (unmatched_local or launchers):
        _rep(52, f"AI 辅助匹配剩余 {len(ai_candidates)} 款 PC 游戏与本机目录/启动器...")
        ai_matches = ai_service.ai_match_launch_paths(
            games=ai_candidates[:240],
            local_candidates=unmatched_local,
            installed_launchers=list(launchers.values()),
            workers=workers,
            progress_cb=lambda p, d: _rep(52 + int(p * 0.44), d),
            cancel_event=cancel_event,
        )
        cand_by_idx = {c["idx"]: c for c in unmatched_local}
        by_gid = {int(g["id"]): g for g in ai_candidates}
        for gid, m in ai_matches.items():
            g = by_gid.get(gid)
            if not g:
                continue
            existing_profs = [p for p in (g.get("launch_profiles") or []) if not p.get("auto")]
            c_idx = m.get("c_idx")
            cand = cand_by_idx.get(c_idx) if isinstance(c_idx, int) else None
            lid = str(m.get("launcher_id") or "").strip().lower()
            srv = str(m.get("server") or "").strip()

            if cand and Path(cand["path"]).exists():
                if cand["kind"] == "shortcut" and Path(cand["path"]).is_file():
                    prof = {
                        "id": f"auto:ai_lnk_{gid}",
                        "label": f"{srv + ' · ' if srv else ''}AI 匹配启动",
                        "server": srv,
                        "platform": str(g.get("platform") or "Windows"),
                        "kind": "exe",
                        "target": cand["path"],
                        "args": [],
                        "install_dir": cand["dir"],
                        "auto": True,
                    }
                    db.update_game_launch_prefs(gid, launch_profiles=[*existing_profs, prof], install_dir=cand["dir"])
                    ai_configured += 1
                elif Path(cand["dir"]).is_dir():
                    main_exe = str(m.get("main_exe") or "").strip()
                    exe_path = None
                    if (
                        main_exe
                        and main_exe.lower().endswith(".exe")
                        and not any(ch in main_exe for ch in ("/", "\\", "*", "?", "[", "]", ".."))
                        and main_exe.lower() not in _BLOCKED_DIRECT_EXES
                    ):
                        cand_root = Path(cand["dir"]).resolve()
                        for pat in (main_exe, f"*/{main_exe}", f"*/*/{main_exe}"):
                            hits = list(cand_root.glob(pat))
                            for h in hits:
                                try:
                                    hr = h.resolve()
                                    if hr.is_file() and hr.is_relative_to(cand_root):
                                        exe_path = os.path.normpath(str(hr))
                                        break
                                except OSError:
                                    continue
                            if exe_path:
                                break
                    if exe_path:
                        prof = {
                            "id": f"auto:ai_exe_{gid}",
                            "label": f"{srv + ' · ' if srv else ''}直接启动",
                            "server": srv,
                            "platform": str(g.get("platform") or "Windows"),
                            "kind": "exe",
                            "target": exe_path,
                            "args": [],
                            "install_dir": cand["dir"],
                            "auto": True,
                        }
                        db.update_game_launch_prefs(gid, launch_profiles=[*existing_profs, prof], install_dir=cand["dir"])
                    else:
                        db.update_game_launch_prefs(gid, install_dir=cand["dir"])
                    ai_configured += 1
            elif lid and lid in launchers and Path(launchers[lid]["exe"]).is_file():
                ln = launchers[lid]
                prof = {
                    "id": f"auto:ai_{lid}_{gid}",
                    "label": f"{srv + ' · ' if srv else ''}{ln['label']} 启动",
                    "server": srv,
                    "platform": ln["label"],
                    "kind": "launcher",
                    "target": ln["exe"],
                    "args": [],
                    "install_dir": str(g.get("install_dir") or Path(ln["exe"]).parent),
                    "auto": True,
                }
                db.update_game_launch_prefs(gid, launch_profiles=[*existing_profs, prof])
                ai_configured += 1

    total_ready = already_ready + heuristic_configured + ai_configured
    summary = (
        f"自动配置启动路径完成：新增配置 {heuristic_configured + ai_configured} 款"
        f"（启发式 {heuristic_configured} / AI {ai_configured}）· 当前共 {total_ready} 款就绪 · 跳过 {skipped_console} 款非 PC 实机游戏"
    )
    _rep(100, summary)
    return {
        "ok": True,
        "heuristic_configured": heuristic_configured,
        "ai_configured": ai_configured,
        "total_ready": total_ready,
        "skipped_console": skipped_console,
        "summary_text": summary,
    }


def _allow_foreground() -> None:
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(ctypes.c_uint(-1))
    except Exception:
        pass


def _list_explorer_windows() -> list[tuple[int, str]]:
    """Return list of (hwnd, title) for all visible Windows Explorer (CabinetWClass) windows."""
    user32 = ctypes.windll.user32
    found: list[tuple[int, str]] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd: int, _lp: int) -> bool:
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls_buf, 64)
            if cls_buf.value == "CabinetWClass":
                t_len = user32.GetWindowTextLengthW(hwnd)
                t_buf = ctypes.create_unicode_buffer(max(1, t_len + 1))
                if t_len > 0:
                    user32.GetWindowTextW(hwnd, t_buf, t_len + 1)
                found.append((int(hwnd), t_buf.value))
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(EnumWindowsProc(_cb), 0)
    except Exception:
        pass
    return found


def _force_foreground_hwnd(hwnd: int) -> None:
    """Reliably pop a newly opened Explorer window to the foreground ahead of Chrome/Edge on Windows 10/11."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        SW_RESTORE = 9
        SW_SHOW = 5
        HWND_TOPMOST = ctypes.c_void_p(-1)
        HWND_NOTOPMOST = ctypes.c_void_p(-2)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_SHOWWINDOW = 0x0040
        VK_MENU = 0x12
        KEYEVENTF_KEYUP = 0x0002

        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        tgt_tid = user32.GetWindowThreadProcessId(hwnd, None)

        attached_fg = bool(fg_tid and fg_tid != cur_tid and user32.AttachThreadInput(cur_tid, fg_tid, True))
        attached_tgt = bool(tgt_tid and tgt_tid != cur_tid and user32.AttachThreadInput(cur_tid, tgt_tid, True))
        try:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            else:
                user32.ShowWindow(hwnd, SW_SHOW)
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            # If Windows foreground lock still resists, tap Alt to grant focus permission cleanly
            if user32.GetForegroundWindow() != hwnd:
                user32.keybd_event(VK_MENU, 0, 0, 0)
                user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
                user32.SetForegroundWindow(hwnd)
        finally:
            if attached_tgt:
                user32.AttachThreadInput(cur_tid, tgt_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception:
        pass


def _pop_explorer_to_front_async(before_hwnds: set[int], folder_name: str) -> None:
    """Wait briefly for the newly opened or reused Explorer window and bring it straight to foreground."""
    def _worker() -> None:
        hint = (folder_name or "").strip().lower()
        deadline = time.monotonic() + 2.2
        matched_existing = 0
        while time.monotonic() < deadline:
            cur = _list_explorer_windows()
            # Priority 1: brand-new Explorer window that did not exist before
            new_wins = [(h, t) for h, t in cur if h not in before_hwnds]
            if new_wins:
                # Prefer one matching folder_name if multiple appeared
                pick = next((h for h, t in new_wins if hint and hint in t.lower()), new_wins[0][0])
                _force_foreground_hwnd(pick)
                return
            # Priority 2: existing Explorer tab/window whose title now matches target folder
            if hint:
                for h, t in cur:
                    if hint in t.lower():
                        matched_existing = h
                        break
            time.sleep(0.06)
        if matched_existing:
            _force_foreground_hwnd(matched_existing)

    threading.Thread(target=_worker, name="ExplorerPopFront", daemon=True).start()


def _select_file_in_explorer(file_path: str) -> bool:
    """Use Win32 SHOpenFolderAndSelectItems so spaces/CJK/commas never break Explorer selection."""
    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)
        shell32.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
        shell32.ILCreateFromPathW.restype = ctypes.c_void_p
        shell32.SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_ulong,
        ]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
        shell32.ILFree.argtypes = [ctypes.c_void_p]

        pidl = shell32.ILCreateFromPathW(file_path)
        if not pidl:
            return False
        try:
            _allow_foreground()
            hr = shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
            return hr == 0
        finally:
            shell32.ILFree(pidl)
    except Exception:
        return False


def open_game_directory(game_id: int, explicit_path: str = "", profile_id: str = "") -> dict[str, Any]:
    """Open the game's install folder directly in Windows Explorer, or highlight its ROM / file, and pop it to front."""
    target = (explicit_path or "").strip().strip('"')
    is_file = False
    if target:
        p = Path(target)
        if not p.exists():
            raise FileNotFoundError(f"路径不存在：{target}")
        target = os.path.normpath(str(p.resolve()))
        is_file = p.is_file()
    else:
        info = resolve_launch_info(game_id)
        if profile_id:
            opt = next((o for o in (info.get("options") or []) if o["id"] == profile_id), None)
            if opt:
                cand_rom = str(opt.get("rom_path") or "").strip()
                cand_dir = str(opt.get("install_dir") or "").strip()
                if cand_rom and Path(cand_rom).exists():
                    target = os.path.normpath(str(Path(cand_rom).resolve()))
                    is_file = Path(cand_rom).is_file()
                elif cand_dir and Path(cand_dir).exists():
                    target = os.path.normpath(str(Path(cand_dir).resolve()))
                    is_file = False
        if not target:
            if not info["can_open_dir"]:
                raise FileNotFoundError("未找到该游戏的本机安装目录或 ROM 路径。")
            p = Path(info["open_dir_target"])
            if not p.exists():
                raise FileNotFoundError(f"目录已不存在：{p}")
            target = os.path.normpath(str(p.resolve()))
            is_file = p.is_file()

    before_hwnds = {h for h, _ in _list_explorer_windows()}
    folder_hint = Path(target).parent.name if is_file else Path(target).name
    _allow_foreground()
    if is_file:
        if not _select_file_in_explorer(target):
            subprocess.Popen(f'explorer.exe /select,"{target}"')
    else:
        subprocess.Popen(["explorer.exe", target])
    _pop_explorer_to_front_async(before_hwnds, folder_hint)
    return {"ok": True, "opened": target, "is_file": is_file}
