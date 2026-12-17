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
import json
import os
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
_EMU_CACHE: dict[str, Any] = {"by_sub": {}, "retroarch": "", "ra_cores": {}, "expires": 0.0}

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
    "GBA": (("mgba", "mesen", "visualboyadvance"), ("gba", "mgba"), ("mgba_libretro", "vbam_libretro")),
    "GB / GBC": (("sameboy", "mgba", "mesen", "bgb"), ("gbc", "gb", "sameboy", "bgb", "mgba"), ("sameboy_libretro", "gambatte_libretro", "mgba_libretro")),
    "GBC": (("sameboy", "mgba", "mesen", "bgb"), ("gbc", "gb", "sameboy", "bgb"), ("sameboy_libretro", "gambatte_libretro", "mgba_libretro")),
    "GB": (("sameboy", "bgb", "mgba", "mesen"), ("gb", "sameboy", "bgb"), ("sameboy_libretro", "gambatte_libretro", "mgba_libretro")),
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
    "街机 ARCADE": (("fbneo", "flycast", "mame", "hbmame", "demul", "model2"), ("街机", "arcade", "fbneo", "mame", "hbmame"), ("fbneo_libretro", "mame2003_plus_libretro", "mame_libretro")),
    "Switch / NS2": (("ryujinx", "eden", "citron", "sudachi", "yuzu"), ("switch", "ryujinx", "yuzu", "eden"), ()),
}


def _existing_drives() -> list[str]:
    return [f"{c}:" for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]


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
    """Resolve standalone emulator .exe files (including .lnk shortcuts!) & RetroArch cores across emulator_roots."""
    now = time.time()
    with _CACHE_LOCK:
        if not force and _EMU_CACHE["expires"] > now:
            return {
                "by_sub": dict(_EMU_CACHE["by_sub"]),
                "retroarch": _EMU_CACHE["retroarch"],
                "ra_cores": dict(_EMU_CACHE["ra_cores"]),
                "expires": _EMU_CACHE["expires"],
            }

    roots = list(emulator_scanner.get_configured_emulator_roots())
    inst_dir = str(db.get_all_settings().get("emulator_install_dir") or "").strip()
    if inst_dir and not any(os.path.normcase(r) == os.path.normcase(inst_dir) for r in roots):
        roots.append(inst_dir)
    # Discovered items: list of (exe_path_norm, exe_stem_low, shortcut_name_low)
    discovered: list[tuple[str, str, str]] = []
    retroarch_exe = ""
    ra_cores: dict[str, str] = {}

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
                    if stem == "retroarch" and not retroarch_exe:
                        retroarch_exe = norm
        except Exception:
            pass
        # 2. Scan direct & nested .exe files (up to depth 3)
        for pat in ("*.exe", "*/*.exe", "*/*/*.exe"):
            for fp in rp.glob(pat):
                if not fp.is_file():
                    continue
                norm = os.path.normpath(str(fp))
                stem = fp.stem.lower()
                if stem == "retroarch" and not retroarch_exe:
                    retroarch_exe = norm
                if any(stem.startswith(pref) for spec in _EMU_SPECS.values() for pref in spec[0]):
                    discovered.append((norm, stem, ""))

    # Index available RetroArch libretro cores
    if retroarch_exe:
        cores_dir = Path(retroarch_exe).parent / "cores"
        if cores_dir.is_dir():
            for dll in cores_dir.glob("*_libretro.dll"):
                ra_cores[dll.stem.lower()] = os.path.normpath(str(dll))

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
        # Priority 3: RetroArch with verified matching libretro core DLL
        if retroarch_exe and core_stems:
            for cs in core_stems:
                if cs.lower() in ra_cores:
                    hits.append((retroarch_exe, ["-L", ra_cores[cs.lower()]], f"RetroArch ({cs.replace('_libretro', '')})"))
                    break
        if hits:
            by_sub[sub] = hits

    with _CACHE_LOCK:
        _EMU_CACHE["by_sub"] = by_sub
        _EMU_CACHE["retroarch"] = retroarch_exe
        _EMU_CACHE["ra_cores"] = ra_cores
        _EMU_CACHE["expires"] = now + 120.0
        return {
            "by_sub": dict(by_sub),
            "retroarch": retroarch_exe,
            "ra_cores": dict(ra_cores),
            "expires": _EMU_CACHE["expires"],
        }


def _find_emulator_launch(sub_platform: str, emulator_name: str = "") -> tuple[str, list[str], str] | None:
    """Find best verified emulator exe + args for a sub_platform / emulator_name."""
    cache = _discover_emulator_exes()
    hits = cache["by_sub"].get(sub_platform) or []
    if not hits:
        return None
    if emulator_name:
        em_low = emulator_name.strip().lower().removesuffix(".exe")
        if em_low == "retroarch":
            for exe, args, lbl in hits:
                if Path(exe).stem.lower() == "retroarch":
                    return exe, args, lbl
        for exe, args, lbl in hits:
            if em_low and em_low in Path(exe).stem.lower():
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
        args = shlex.split(raw_args, posix=False) if raw_args.strip() else []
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
    return out


def _profile_target_valid(opt: dict[str, Any]) -> bool:
    """Verify the target of a launch option actually exists on disk (or is a valid URI)."""
    kind = opt.get("kind") or ""
    target = str(opt.get("target") or "").strip()
    if not target:
        return False
    if kind == "uri":
        return "://" in target
    if kind == "emulator":
        emu = str(opt.get("emulator_exe") or "").strip()
        return bool(emu and Path(emu).is_file() and Path(target).is_file())
    if kind in ("launcher", "exe"):
        return Path(target.strip('"')).is_file()
    if kind == "custom":
        if "://" in target:
            return True
        parts = shlex.split(target, posix=False)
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

    # 5. Epic Games URI — only if installed locally
    ext_id = str(g.get("external_id") or "")
    if ext_id.startswith("epic:") and install_dir:
        app_name = ext_id.split("epic:", 1)[1]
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

    # 6. GOG Galaxy — only if installed locally
    if ext_id.startswith("gog:") and install_dir and "gog" in launchers:
        gid_gog = ext_id.split("gog:", 1)[1]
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

    # 8. Emulator ROM editions (with .lnk resolution + RetroArch libretro core auto-args!)
    rom_eds = [e for e in (g.get("editions") or []) if e.get("rom_path") and Path(str(e["rom_path"])).exists()]
    rom_path = str(rom_eds[0]["rom_path"]) if rom_eds else ""
    for ed in rom_eds:
        sub_p = str(ed.get("sub_platform") or g.get("sub_platform") or "")
        found_emu = _find_emulator_launch(sub_p, str(ed.get("emulator_name") or ""))
        if found_emu:
            emu_exe, emu_args, emu_lbl = found_emu
            lbl_extra = str(ed.get("edition_label") or sub_p or emu_lbl)
            _add_opt({
                "id": f"auto:emu_{ed['id']}",
                "label": f"{emu_lbl} · {lbl_extra}",
                "server": sub_p,
                "platform": "模拟器",
                "kind": "emulator",
                "target": os.path.normpath(str(ed["rom_path"])),
                "emulator_exe": emu_exe,
                "args": emu_args,
                "install_dir": os.path.normpath(str(Path(str(ed["rom_path"])).parent)),
                "rom_path": os.path.normpath(str(ed["rom_path"])),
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
            os.startfile(target)  # type: ignore[attr-defined]
        elif kind == "emulator":
            emu_p = Path(opt.get("emulator_exe") or info.get("emulator_exe") or "")
            if not emu_p.is_file():
                raise RuntimeError(f"模拟器可执行文件不存在：{emu_p}")
            if not Path(target).is_file():
                raise RuntimeError(f"ROM 文件不存在：{target}")
            launch_rom = _prepare_emulator_rom_path(target)
            cmd = _build_emulator_launch_cmd(emu_p, launch_rom, args)
            proc = _spawn_exe_with_uac_fallback(cmd, cwd=str(emu_p.parent), flags=flags)
        elif kind in ("launcher", "exe"):
            exe_p = Path(target.strip('"'))
            if not exe_p.is_file():
                raise RuntimeError(f"启动程序不存在：{exe_p}")
            proc = _spawn_exe_with_uac_fallback([str(exe_p), *args], cwd=str(exe_p.parent), flags=flags)
        elif kind == "custom":
            if "://" in target or target.lower().endswith((".lnk", ".url")):
                os.startfile(target)  # type: ignore[attr-defined]
            else:
                parts = shlex.split(target, posix=False)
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
    else:
        msg = f"已通过「{opt['label']}」启动游戏（自动追踪监测中）"

    return {
        "ok": True,
        "message": msg,
        "option": opt,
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


def batch_auto_configure_launch_paths(
    only_missing: bool = True,
    use_ai: bool = True,
    workers: int = 6,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Stage 1 (heuristics: PC storefronts, launchers, emulators/.lnk/RetroArch cores, Desktop shortcuts)
    + Stage 2 (concurrent AI fuzzy matcher for remaining unconfigured PC games).
    """
    from app import ai_service

    def _rep(p: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(p, msg)
            except Exception:
                pass

    _rep(2, "正在扫描本机 PC 平台库、启动器、模拟器快捷方式与桌面快捷方式...")
    pc_items, steam_inst = _get_scanned_pc_games(force=True)
    launchers = detect_installed_launchers(force=True)
    _discover_emulator_exes(force=True)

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
                    if main_exe and main_exe.lower() not in _BLOCKED_DIRECT_EXES:
                        for pat in (main_exe, f"*/{main_exe}", f"*/*/{main_exe}"):
                            hits = list(Path(cand["dir"]).glob(pat))
                            if hits and hits[0].is_file():
                                exe_path = os.path.normpath(str(hits[0]))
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
                    is_file = True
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
