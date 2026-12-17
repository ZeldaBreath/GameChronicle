"""Universal Game Direct Launcher, Multi-Server / Platform Launcher & Explorer Locator (Windows).

Supports:
- Platform-launched & multi-server games (LoL WeGame CN vs Riot Client INTL/PBE,
  VALORANT CN vs INTL, HoYoPlay CN/Global, Battle.net, FF14, Steam, Epic, GOG, Ubisoft, EA, Xbox)
- User-customizable per-game multi-server launch profiles (`games.launch_profiles`)
- Reliable foreground Windows Explorer folder open & file highlight (`SHOpenFolderAndSelectItems`)
- Immediate crash detection for direct EXE launches & smart auto-tracking handoff
"""
from __future__ import annotations

import ctypes
import json
import os
import shlex
import string
import subprocess
import time
import winreg
from pathlib import Path
from typing import Any

from app import db, library_scanner, platform_sync, steam_import

_SCAN_CACHE: dict[str, Any] = {"items": [], "expires": 0.0}
_LAUNCHER_CACHE: dict[str, Any] = {"data": {}, "expires": 0.0}

# Executables that CANNOT be run directly to launch the game (in-game match clients,
# crash handlers, render helpers, anti-cheat stubs).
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


def _existing_drives() -> list[str]:
    return [f"{c}:" for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]


def _clean_reg_exe(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    # Strip trailing icon index like ",0"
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
    if not force and _LAUNCHER_CACHE["data"] and now < _LAUNCHER_CACHE["expires"]:
        return _LAUNCHER_CACHE["data"]

    drives = _existing_drives()
    found: dict[str, dict[str, str]] = {}

    def _first_file(rels: list[str]) -> str:
        for d in drives:
            for r in rels:
                p = Path(f"{d}\\{r}")
                if p.is_file():
                    return os.path.normpath(str(p))
        return ""

    # 1. WeGame
    wg = _scan_uninstall_for_exe(("wegame",), ("wegame.exe", "tgp_daemon.exe")) or _first_file([
        "WeGame\\wegame.exe",
        "Program Files\\WeGame\\wegame.exe",
        "Program Files (x86)\\WeGame\\wegame.exe",
        "Tencent\\WeGame\\wegame.exe",
    ])
    if wg:
        found["wegame"] = {"id": "wegame", "label": "WeGame", "exe": wg}

    # 2. Riot Client (prefer standalone international *\Riot Games\Riot Client over WeGame's embedded Riot Client)
    riot_exe = _first_file([
        "Riot Games\\Riot Client\\RiotClientServices.exe",
        "Program Files\\Riot Games\\Riot Client\\RiotClientServices.exe",
        "Program Files (x86)\\Riot Games\\Riot Client\\RiotClientServices.exe",
    ])
    if not riot_exe:
        rc_json = Path(r"C:\ProgramData\Riot Games\RiotClientInstalls.json")
        if rc_json.is_file():
            try:
                rc_data = json.loads(rc_json.read_text(encoding="utf-8", errors="ignore"))
                cands = [str(rc_data.get(k) or "").strip() for k in ("rc_live", "rc_default", "rc_beta")]
                # Prefer non-WeGame Riot Client first
                cands.sort(key=lambda s: 1 if ("wegame" in s.lower() or "腾讯" in s) else 0)
                for val in cands:
                    if val and Path(val).is_file():
                        riot_exe = os.path.normpath(val)
                        break
            except Exception:
                pass
    if riot_exe:
        found["riot"] = {"id": "riot", "label": "Riot Client", "exe": riot_exe}

    # 3. Battle.net
    bnet = _scan_uninstall_for_exe(("battle.net",), ("battle.net launcher.exe", "battle.net.exe")) or _first_file([
        "Program Files (x86)\\Battle.net\\Battle.net Launcher.exe",
        "Program Files (x86)\\Battle.net\\Battle.net.exe",
        "Battle.net\\Battle.net Launcher.exe",
        "Battle.net\\Battle.net.exe",
    ])
    if bnet:
        found["battlenet"] = {"id": "battlenet", "label": "战网 Battle.net", "exe": bnet}

    # 4. HoYoPlay / 米哈游启动器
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

    # 5. Steam
    st_path = steam_import.find_steam_path()
    if st_path and (st_path / "steam.exe").is_file():
        found["steam"] = {"id": "steam", "label": "Steam", "exe": os.path.normpath(str(st_path / "steam.exe"))}

    # 6. Epic Games Launcher
    epic_exe = _first_file([
        "Program Files (x86)\\Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
        "Program Files\\Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
        "Epic Games\\Launcher\\Portal\\Binaries\\Win64\\EpicGamesLauncher.exe",
    ])
    if epic_exe:
        found["epic"] = {"id": "epic", "label": "Epic Games", "exe": epic_exe}

    # 7. GOG Galaxy
    gog_exe = _scan_uninstall_for_exe(("gog galaxy",), ("galaxyclient.exe",)) or _first_file([
        "Program Files (x86)\\GOG Galaxy\\GalaxyClient.exe",
        "GOG Galaxy\\GalaxyClient.exe",
    ])
    if gog_exe:
        found["gog"] = {"id": "gog", "label": "GOG Galaxy", "exe": gog_exe}

    # 8. Ubisoft Connect
    ubi_exe = _scan_uninstall_for_exe(("ubisoft connect",), ("ubisoftconnect.exe", "upc.exe")) or _first_file([
        "Program Files (x86)\\Ubisoft\\Ubisoft Game Launcher\\UbisoftConnect.exe",
    ])
    if ubi_exe:
        found["ubisoft"] = {"id": "ubisoft", "label": "Ubisoft Connect", "exe": ubi_exe}

    # 9. EA App
    ea_exe = _scan_uninstall_for_exe(("ea app",), ("eadesktop.exe", "ealauncher.exe")) or _first_file([
        "Program Files\\Electronic Arts\\EA Desktop\\EA Desktop\\EALauncher.exe",
    ])
    if ea_exe:
        found["ea"] = {"id": "ea", "label": "EA App", "exe": ea_exe}

    _LAUNCHER_CACHE["data"] = found
    _LAUNCHER_CACHE["expires"] = now + 120.0
    return found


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


def _find_first_existing_dir(rels: list[str]) -> str:
    for d in _existing_drives():
        for rel in rels:
            p = Path(f"{d}\\{rel}")
            if p.is_dir():
                return os.path.normpath(str(p))
    return ""


def _build_platform_game_options(
    game: dict[str, Any],
    launchers: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], bool]:
    """Build auto-detected platform & multi-server launch options for special games.

    Returns (options, suppress_direct_exe).
    """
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

    # 1. League of Legends (英雄联盟) — 国服 WeGame vs 国际服/外服 Riot Client vs PBE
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

        if cn_dir or "wegame" in launchers:
            wg_exe = launchers.get("wegame", {}).get("exe", "")
            # Prefer WeGame launcher; fallback to TCLS Client inside CN dir
            cn_target = wg_exe
            if not cn_target and cn_dir:
                for sub in ("TCLS\\Client.exe", "WeGameLauncher.exe"):
                    cand = Path(cn_dir) / sub
                    if cand.is_file():
                        cn_target = str(cand)
                        break
            if cn_target:
                opts.append({
                    "id": "auto:lol_cn",
                    "label": "国服 · WeGame 启动",
                    "server": "国服",
                    "platform": "WeGame",
                    "kind": "launcher",
                    "target": cn_target,
                    "args": [],
                    "install_dir": cn_dir or str(Path(cn_target).parent),
                    "auto": True,
                })

        if intl_dir or "riot" in launchers:
            rc_exe = launchers.get("riot", {}).get("exe", "")
            if rc_exe:
                opts.append({
                    "id": "auto:lol_intl",
                    "label": "国际服 · Riot Client",
                    "server": "国际服",
                    "platform": "Riot Client",
                    "kind": "launcher",
                    "target": rc_exe,
                    "args": ["--launch-product=league_of_legends", "--launch-patchline=live"],
                    "install_dir": intl_dir or str(Path(rc_exe).parent),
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

    # 2. VALORANT (无畏契约) — 国服 WeGame vs 国际服 Riot Client
    elif "valorant" in name_all or "无畏契约" in name_all or "valorant-win64-shipping.exe" in procs:
        suppress_direct = True
        cn_dir = _find_first_existing_dir(["WeGameApps\\无畏契约", "腾讯游戏\\无畏契约"])
        intl_dir = _find_first_existing_dir(["Riot Games\\VALORANT"])
        if (cn_dir or "wegame" in launchers) and launchers.get("wegame", {}).get("exe"):
            opts.append({
                "id": "auto:val_cn",
                "label": "国服 · WeGame 启动",
                "server": "国服",
                "platform": "WeGame",
                "kind": "launcher",
                "target": launchers["wegame"]["exe"],
                "args": [],
                "install_dir": cn_dir or str(Path(launchers["wegame"]["exe"]).parent),
                "auto": True,
            })
        if (intl_dir or "riot" in launchers) and launchers.get("riot", {}).get("exe"):
            opts.append({
                "id": "auto:val_intl",
                "label": "国际服 · Riot Client",
                "server": "国际服",
                "platform": "Riot Client",
                "kind": "launcher",
                "target": launchers["riot"]["exe"],
                "args": ["--launch-product=valorant", "--launch-patchline=live"],
                "install_dir": intl_dir or str(Path(launchers["riot"]["exe"]).parent),
                "auto": True,
            })

    # 3. HoYoverse (原神 / 星穹铁道 / 绝区零) — 国服 vs 国际服启动器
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
        (("魔兽世界", "world of warcraft"), "WoW", "魔兽世界"),
        (("守望先锋", "overwatch"), "Pro", "守望先锋"),
        (("暗黑破坏神4", "暗黑破坏神 iv", "diablo iv", "diablo 4"), "Fen", "暗黑破坏神 IV"),
        (("暗黑破坏神3", "暗黑破坏神 iii", "diablo iii"), "D3", "暗黑破坏神 III"),
        (("暗黑破坏神2", "diablo ii"), "OSI", "暗黑破坏神 II"),
        (("炉石传说", "hearthstone"), "WTCG", "炉石传说"),
        (("星际争霸2", "starcraft ii"), "S2", "星际争霸 II"),
    )
    if "battlenet" in launchers:
        for kws, code, _lbl in bnet_codes:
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
    return {
        "id": pid,
        "label": label,
        "server": server,
        "platform": plat,
        "kind": kind,
        "target": target,
        "args": args,
        "install_dir": str(raw.get("install_dir") or "").strip(),
        "auto": False,
    }


def resolve_launch_info(game_id: int) -> dict[str, Any]:
    """Resolve ALL available launch options (multi-server, platform launchers, custom, direct EXE, ROM) & Explorer folder."""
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
            install_dir = os.path.normpath(cand_dir)
            try:
                db.update_game_launch_prefs(game_id, install_dir=install_dir)
            except Exception:
                pass

    launchers = detect_installed_launchers()
    options: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add_opt(opt: dict[str, Any]) -> None:
        oid = str(opt.get("id") or "")
        if not oid or oid in seen_ids:
            return
        seen_ids.add(oid)
        options.append(opt)

    # 1. User-saved custom server / platform profiles (highest priority!)
    saved_profiles = g.get("launch_profiles") or []
    for idx, raw in enumerate(saved_profiles):
        norm = _normalize_profile(raw, idx)
        if norm:
            _add_opt(norm)

    # 2. Legacy custom launch_cmd (if not already covered)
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

    # 3. Auto-detected platform-launched & multi-server games (LoL, VALORANT, HoYoPlay, Battle.net, etc.)
    plat_opts, suppress_direct_exe = _build_platform_game_options(g, launchers)
    for po in plat_opts:
        _add_opt(po)

    # 4. Steam URI
    if g.get("steam_appid"):
        _add_opt({
            "id": f"auto:steam_{g['steam_appid']}",
            "label": "Steam 启动",
            "server": "",
            "platform": "Steam",
            "kind": "uri",
            "target": f"steam://rungameid/{g['steam_appid']}",
            "args": [],
            "install_dir": install_dir,
            "auto": True,
        })

    # 5. Epic Games URI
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

    # 6. GOG Galaxy URI
    if ext_id.startswith("gog:") and "gog" in launchers:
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

    # 7. Direct EXE (when not a launcher-mandatory game like LoL/VALORANT)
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

    # 8. Emulator ROM editions (support multiple editions / platforms!)
    rom_eds = [e for e in (g.get("editions") or []) if e.get("rom_path") and Path(str(e["rom_path"])).exists()]
    rom_path = str(rom_eds[0]["rom_path"]) if rom_eds else ""
    for ed in rom_eds:
        sub_p = str(ed.get("sub_platform") or g.get("sub_platform") or "")
        emu_exe = _find_emulator_exe(sub_p, str(ed.get("emulator_name") or ""))
        if emu_exe:
            lbl_extra = str(ed.get("edition_label") or sub_p or emu_exe.stem)
            _add_opt({
                "id": f"auto:emu_{ed['id']}",
                "label": f"{emu_exe.stem} · {lbl_extra}",
                "server": sub_p,
                "platform": "模拟器",
                "kind": "emulator",
                "target": os.path.normpath(str(ed["rom_path"])),
                "emulator_exe": os.path.normpath(str(emu_exe)),
                "args": [],
                "install_dir": os.path.normpath(str(Path(str(ed["rom_path"])).parent)),
                "rom_path": os.path.normpath(str(ed["rom_path"])),
                "auto": True,
            })

    # Pick active option honoring user's saved default_launch_id
    def_id = str(g.get("default_launch_id") or "").strip()
    active = next((o for o in options if o["id"] == def_id), None) or (options[0] if options else None)

    can_launch = active is not None
    launch_kind = active["kind"] if active else ""
    launch_target = active["target"] if active else ""
    launch_label = f"🚀 {active['label']}" if active else "🚀 启动游戏"
    emu_exe_path = active.get("emulator_exe", "") if active else ""

    # Determine best directory / file to open in Windows Explorer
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
        "can_launch": can_launch,
        "launch_kind": launch_kind,
        "launch_target": launch_target,
        "launch_label": launch_label,
        "active_option": active,
        "active_option_id": active["id"] if active else "",
        "options": options,
        "custom_profiles": saved_profiles,
        "installed_launchers": list(launchers.values()),
        "is_launcher_based": launch_kind in ("launcher", "uri") or suppress_direct_exe,
        "emulator_exe": emu_exe_path,
        "install_dir": active_dir or install_dir,
        "rom_path": active_rom or rom_path,
        "open_dir_target": open_dir_target,
        "open_dir_is_file": open_dir_is_file,
        "can_open_dir": bool(open_dir_target),
    }


def launch_game(game_id: int, profile_id: str = "") -> dict[str, Any]:
    """Launch the chosen server/platform profile or default game launch target cleanly on Windows."""
    info = resolve_launch_info(game_id)
    options = info.get("options") or []
    opt = None
    if profile_id:
        opt = next((o for o in options if o["id"] == profile_id), None)
        if not opt:
            raise RuntimeError("未找到指定的启动配置")
        # Remember user's chosen server / launcher for next time
        try:
            db.update_game_launch_prefs(game_id, default_launch_id=profile_id)
        except Exception:
            pass
    else:
        opt = info.get("active_option")

    if not opt:
        raise RuntimeError("暂未定位到此游戏的本机启动路径，请点启动旁「▾」管理启动项或在编辑设置中填写目录/命令。")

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
            proc = subprocess.Popen([str(emu_p), target, *args], cwd=str(emu_p.parent), creationflags=flags)
        elif kind in ("launcher", "exe"):
            exe_p = Path(target.strip('"'))
            if not exe_p.is_file():
                raise RuntimeError(f"启动程序不存在：{exe_p}")
            proc = subprocess.Popen([str(exe_p), *args], cwd=str(exe_p.parent), creationflags=flags)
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
                proc = subprocess.Popen([exe_str, *parts[1:], *args], cwd=cwd, creationflags=flags)
    except OSError as exc:
        raise RuntimeError(f"启动失败：{exc}") from exc

    # Verify direct EXE didn't immediately crash/exit with an error (e.g. DRM / missing launcher)
    if proc is not None and kind in ("exe", "custom"):
        time.sleep(0.45)
        rc = proc.poll()
        if rc is not None and rc != 0:
            raise RuntimeError(
                f"直接启动失败（进程立即退出，代码 {rc}）。该游戏可能需要通过对应平台启动器运行，请点启动旁「▾」配置平台/分服启动。"
            )

    # Smart auto-tracking handoff:
    # - Platform launchers (WeGame / Riot Client / Battle.net / Steam / Epic / HoYoPlay) & games that
    #   already have monitored process_names should rely on the background auto-tracker so we NEVER
    #   spawn bogus empty sessions while waiting at a launcher / login screen!
    # - Standalone emulator ROM launches or EXEs without process_names can attach manual tracking cleanly.
    has_monitored_procs = bool([p for p in (g.get("process_names") or []) if str(p).strip()])
    should_manual_track = (kind == "emulator") or (kind == "exe" and not has_monitored_procs)

    if kind in ("launcher", "uri"):
        msg = f"已唤起「{opt['label']}」，进入游戏后自动追踪将自动接管记录"
    elif should_manual_track:
        msg = f"已通过「{opt['label']}」启动并开始记录"
    else:
        msg = f"已通过「{opt['label']}」启动游戏（自动追踪监测中）"

    return {
        "ok": True,
        "message": msg,
        "option": opt,
        "should_manual_track": should_manual_track,
        "info": resolve_launch_info(game_id),
    }


def _allow_foreground() -> None:
    try:
        # ASFW_ANY = -1 (0xFFFFFFFF) lets the newly launched Explorer window steal focus cleanly
        ctypes.windll.user32.AllowSetForegroundWindow(ctypes.c_uint(-1))
    except Exception:
        pass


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
    """Open the game's install folder directly in Windows Explorer, or highlight its ROM / file."""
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
                raise FileNotFoundError("未找到该游戏的本机安装目录或 ROM 路径（主机云端游戏可先在编辑设置中指定目录）。")
            p = Path(info["open_dir_target"])
            if not p.exists():
                raise FileNotFoundError(f"目录已不存在：{p}")
            target = os.path.normpath(str(p.resolve()))
            is_file = p.is_file()

    _allow_foreground()
    if is_file:
        if not _select_file_in_explorer(target):
            # Pass raw Windows command string so quotes wrap ONLY the path, never /select,
            subprocess.Popen(f'explorer.exe /select,"{target}"')
    else:
        # Open directly INTO the target directory in a foreground Explorer window
        subprocess.Popen(f'explorer.exe "{target}"')
    return {"ok": True, "opened": target, "is_file": is_file}
