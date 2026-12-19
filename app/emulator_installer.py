"""AI-Powered Emulator Recommendation & One-Click Custom-Directory Installer (Windows x64).

Provides:
- Curated catalog of 20 best-in-class open-source / official Windows x64 emulators covering
  PS1, PS2, PS3, PSP, PSV, NGC, Wii, Wii U, 3DS, NDS, GBA, GB/GBC, SFC, FC, N64, DC, SS, MD,
  Xbox/360, Arcade, and All-in-One RetroArch.
- Live release resolution directly from official GitHub Releases / RPCS3 / Dolphin / Libretro APIs
  (no stale hardcoded version URLs, respects `ai_proxy`).
- Local installation detection across `emulator_install_dir`, `emulator_scan_roots`, and `.lnk` shortcuts.
- AI personalized recommendation (reusing `ai_service._resolve_provider` + `_call_llm`, with instant
  expert rule-based fallback when AI isn't configured) for missing emulators or upgrading from old ones.
- Safe streaming download + cancellation + Zip-Slip protected `.zip` / `.7z` extraction into user-chosen
  directory + portable mode marker + automatic scan-root registration & game launch profile binding.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import httpx

from app import ai_service, db, emulator_scanner, game_launcher
from app.config import BASE_DIR

CREATE_NO_WINDOW = 0x08000000
_UA = "GameChronicle/1.0 (https://github.com/ZeldaBreath/GameChronicle)"
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

# Curated Windows x64 official emulator registry (verified live official release sources)
EMULATOR_CATALOG: list[dict[str, Any]] = [
    {
        "id": "duckstation",
        "name": "DuckStation",
        "tagline": "PS1 现代画质王者 · PGXP 去抖动 + 4K 升频",
        "platforms": ["PS1"],
        "tier": "top",
        "folder": "DuckStation",
        "exe_patterns": ["duckstation-qt-x64*.exe", "duckstation*.exe"],
        "portable_marker": "portable.txt",
        "needs_bios": True,
        "bios_hint": "需要 PS1 BIOS 文件（如 scph5501.bin）放入 bios 目录",
        "highlights": ["PGXP 消除多边形抖动", "Vulkan / DX12 高清渲染", "内置 RetroAchievements 成就与游玩时长统计"],
        "replaces": ["ePSXe", "PCSX-R", "旧版 PS1 模拟器"],
        "homepage": "https://github.com/stenzek/duckstation",
        "release_kind": "github",
        "repo": "stenzek/duckstation",
        "asset_include": [r"windows-x64-release\.zip$"],
        "asset_exclude": [r"sse2", r"installer", r"arm64"],
        "fallback_url": "https://github.com/stenzek/duckstation/releases",
    },
    {
        "id": "pcsx2",
        "name": "PCSX2 (Qt)",
        "tagline": "PS2 官方绝对标杆 · Vulkan 4K + 高清材质包",
        "platforms": ["PS2"],
        "tier": "top",
        "folder": "PCSX2",
        "exe_patterns": ["pcsx2-qt.exe", "pcsx2*.exe"],
        "portable_marker": "portable.txt",
        "needs_bios": True,
        "bios_hint": "需要 PS2 BIOS 文件放入 bios 目录",
        "highlights": ["全新 Qt 界面 + 自动每游戏补丁", "Vulkan / DX12 高清升频与宽屏补丁", "支持高清纹理替换与 RetroAchievements"],
        "replaces": ["PCSX2 1.6 老版", "Play!"],
        "homepage": "https://pcsx2.net/",
        "release_kind": "github",
        "repo": "PCSX2/pcsx2",
        "asset_include": [r"windows-x64-qt\.7z$", r"windows-x64.*\.zip$"],
        "asset_exclude": [r"symbols", r"pdb", r"arm64"],
        "fallback_url": "https://github.com/PCSX2/pcsx2/releases",
    },
    {
        "id": "rpcs3",
        "name": "RPCS3",
        "tagline": "PS3 唯一成熟高兼容模拟器 · Vulkan 极致加速",
        "platforms": ["PS3"],
        "tier": "top",
        "folder": "RPCS3",
        "exe_patterns": ["rpcs3.exe"],
        "portable_marker": "",
        "needs_bios": True,
        "bios_hint": "首次运行需从索尼官网下载 PS3UPDAT.PUP 官方固件并在菜单安装",
        "highlights": ["70%+ 商业游戏可流畅通关", "支持 4K 分辨率缩放与 60fps 补丁", "内置自动更新与每游戏配置库"],
        "replaces": ["旧版 RPCS3"],
        "homepage": "https://rpcs3.net/",
        "release_kind": "rpcs3_api",
        "repo": "RPCS3/rpcs3-binaries-win",
        "fallback_url": "https://rpcs3.net/download",
    },
    {
        "id": "ppsspp",
        "name": "PPSSPP",
        "tagline": "PSP 极速轻量神器 · 满帧 4K + 高清材质",
        "platforms": ["PSP"],
        "tier": "top",
        "folder": "PPSSPP",
        "exe_patterns": ["PPSSPPWindows64.exe", "PPSSPPWindows.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "免 BIOS 开箱即用",
        "highlights": ["极低硬件门槛即可 4K 满帧", "原生支持纹理替换与金手指", "支持 RetroAchievements 与即时存档"],
        "replaces": ["JPCSP", "旧版 PPSSPP"],
        "homepage": "https://www.ppsspp.org/",
        "release_kind": "github",
        "repo": "hrydgard/ppsspp",
        "asset_include": [r"windows-x64\.zip$", r"win64\.zip$"],
        "asset_exclude": [r"arm64", r"installer"],
        "fallback_url": "https://github.com/hrydgard/ppsspp/releases",
    },
    {
        "id": "vita3k",
        "name": "Vita3K",
        "tagline": "开源 PS Vita 模拟器 · Vulkan 高清渲染",
        "platforms": ["PSV"],
        "tier": "top",
        "folder": "Vita3K",
        "exe_patterns": ["Vita3K.exe"],
        "portable_marker": "",
        "needs_bios": True,
        "bios_hint": "首次运行需安装官方 PSV 固件（PSP2UPDAT.PUP）与字体包",
        "highlights": ["唯一活跃开源 PSV 模拟器", "支持 2x~8x 分辨率缩放", "支持 PKG / NoNpDrm 格式导入"],
        "replaces": [],
        "homepage": "https://vita3k.org/",
        "release_kind": "github",
        "repo": "Vita3K/Vita3K",
        "asset_include": [r"windows-latest\.zip$", r"windows-latest\.7z$"],
        "asset_exclude": [r"arm64", r"symbols"],
        "fallback_url": "https://github.com/Vita3K/Vita3K/releases",
    },
    {
        "id": "dolphin",
        "name": "Dolphin",
        "tagline": "NGC & Wii 教科书级模拟器 · 双平台通吃",
        "platforms": ["NGC", "Wii"],
        "tier": "top",
        "folder": "Dolphin",
        "exe_patterns": ["Dolphin.exe"],
        "portable_marker": "portable.txt",
        "needs_bios": False,
        "bios_hint": "免 BIOS 开箱即用，支持 ISO / RVZ / WBFS",
        "highlights": ["极高兼容度与极低延迟", "灵活键鼠/手柄映射 Wii 体感", "支持高清材质包与宽屏无拉伸补丁"],
        "replaces": ["旧版 Dolphin 5.0"],
        "homepage": "https://dolphin-emu.org/",
        "release_kind": "dolphin_cdn",
        "repo": "dolphin-emu/dolphin",
        "fallback_url": "https://dolphin-emu.org/download/",
    },
    {
        "id": "cemu",
        "name": "Cemu",
        "tagline": "Wii U 巅峰模拟器 · Vulkan 异步着色器 + 画面插件",
        "platforms": ["Wii U"],
        "tier": "top",
        "folder": "Cemu",
        "exe_patterns": ["Cemu.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "免 BIOS（加密 WUD/WUX 需 keys.txt，推荐无损 WUA / 解包 RPX）",
        "highlights": ["旷野之息 / 异度神剑 X 4K 60~120fps", "内置社区画面增强包一键下载", "原生 Vulkan 异步编译几乎零卡顿"],
        "replaces": ["旧版 Cemu 1.x"],
        "homepage": "https://cemu.info/",
        "release_kind": "github",
        "repo": "cemu-project/Cemu",
        "asset_include": [r"windows-x64\.zip$"],
        "asset_exclude": [r"arm64", r"symbols"],
        "fallback_url": "https://github.com/cemu-project/Cemu/releases",
    },
    {
        "id": "azahar",
        "name": "Azahar (Citra 现代继任)",
        "tagline": "3DS 现代主线继任者（Lime3DS + PabloMK7 合并）",
        "platforms": ["3DS"],
        "tier": "top",
        "folder": "Azahar",
        "exe_patterns": ["azahar.exe", "azahar-qt.exe", "lime3ds*.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "免 BIOS，支持解密 CCI / 3DS / CIA 格式",
        "highlights": ["Citra 停更后的官方社区主线继任者", "持续优化 Vulkan 渲染与着色器编译", "支持双屏自由布局与高清纹理包"],
        "replaces": ["旧版 Citra", "Lime3DS"],
        "homepage": "https://azahar-emu.org/",
        "release_kind": "github",
        "repo": "azahar-emu/azahar",
        "asset_include": [r"windows-msvc-.*\.zip$", r"windows-msys2-.*\.zip$"],
        "asset_exclude": [r"installer", r"libretro", r"arm64"],
        "fallback_url": "https://github.com/azahar-emu/azahar/releases",
    },
    {
        "id": "melonds",
        "name": "melonDS",
        "tagline": "NDS / DSi 高精度首选 · 高清 3D + 联机通信",
        "platforms": ["NDS"],
        "tier": "top",
        "folder": "melonDS",
        "exe_patterns": ["melonDS.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "内置 FreeBIOS 免配置直接运行 NDS（DSi 模式需额外固件）",
        "highlights": ["比老旧 DeSmuME 更精准、界面更现代", "支持 OpenGL 多倍 3D 分辨率增强", "支持本地 Wi-Fi / 红外通信联机"],
        "replaces": ["DeSmuME", "NO$GBA"],
        "homepage": "https://melonds.kuribo64.net/",
        "release_kind": "github",
        "repo": "melonDS-emu/melonDS",
        "asset_include": [r"windows-x86_64\.zip$", r"win64\.zip$"],
        "asset_exclude": [r"aarch64", r"arm64"],
        "fallback_url": "https://github.com/melonDS-emu/melonDS/releases",
    },
    {
        "id": "mgba",
        "name": "mGBA",
        "tagline": "GBA / GBC / GB 公认最稳主力 · 极低占用高兼容",
        "platforms": ["GBA", "GB / GBC"],
        "tier": "top",
        "folder": "mGBA",
        "exe_patterns": ["mGBA.exe"],
        "portable_marker": "portable.ini",
        "needs_bios": False,
        "bios_hint": "免 BIOS 开箱即用",
        "highlights": ["公认综合最稳 GBA 模拟器，全面替代老旧 VBA", "支持多开联机交换精灵、太阳传感器与震动卡", "内置录像、金手指与 LCD 像素着色器"],
        "replaces": ["VisualBoyAdvance", "VBA-M", "NO$GBA"],
        "homepage": "https://mgba.io/",
        "release_kind": "github",
        "repo": "mgba-emu/mgba",
        "asset_include": [r"win64\.7z$", r"win64\.zip$"],
        "asset_exclude": [r"installer", r"win32", r"3ds", r"switch", r"vita", r"wii"],
        "fallback_url": "https://github.com/mgba-emu/mgba/releases",
    },
    {
        "id": "sameboy",
        "name": "SameBoy",
        "tagline": "GB / GBC 周期级精度巅峰 · SGB 边框 + 完美音色",
        "platforms": ["GB / GBC"],
        "tier": "top",
        "folder": "SameBoy",
        "exe_patterns": ["sameboy.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "自带高精度开源 Boot ROM，开箱即用",
        "highlights": ["硬件级精确还原 GBC 液晶显色与精准音效", "完美支持 Super Game Boy 边框与联机", "汉化改版与自制 ROM 测试首选"],
        "replaces": ["BGB", "VBA"],
        "homepage": "https://sameboy.github.io/",
        "release_kind": "github",
        "repo": "LIJI32/SameBoy",
        "asset_include": [r"winsdl.*\.zip$"],
        "asset_exclude": [r"cocoa", r"mac"],
        "fallback_url": "https://github.com/LIJI32/SameBoy/releases",
    },
    {
        "id": "mesen",
        "name": "Mesen 2",
        "tagline": "FC / SFC / GB / GBA 发烧级多机种精度神器",
        "platforms": ["FC", "SFC", "GB / GBC", "GBA", "PCE"],
        "tier": "top",
        "folder": "Mesen",
        "exe_patterns": ["Mesen.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "FC/SFC/GB/GBA 均免 BIOS 直接游玩",
        "highlights": ["FC / SFC 精度与体验双第一，支持 HD 高清重绘包", "超低输入延迟、倒带、Runahead 与完美音频", "一套软件通吃 FC/SFC/GB/GBC/GBA/PCE"],
        "replaces": ["FCEUX", "VirtuaNES", "Nestopia", "Snes9x"],
        "homepage": "https://www.mesen.ca/",
        "release_kind": "github",
        "repo": "SourMesen/Mesen2",
        "asset_include": [r"windows\.zip$", r"win.*\.zip$"],
        "asset_exclude": [r"linux", r"mac", r"arm64"],
        "fallback_url": "https://github.com/SourMesen/Mesen2/releases",
    },
    {
        "id": "rmg",
        "name": "RMG (Rosalie's Mupen GUI)",
        "tagline": "N64 现代 Qt 首选 · 开箱即用告别老旧 PJ64",
        "platforms": ["N64"],
        "tier": "top",
        "folder": "RMG",
        "exe_patterns": ["RMG.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "免 BIOS，支持 z64 / n64 / v64 与 64DD",
        "highlights": ["现代干净 Qt 界面，彻底告别带广告的老旧 Project64", "内置 GlideN64 与 ParaLLEl-RDP 双插件自由切换", "自带手柄映射与 64DD 扩展支持"],
        "replaces": ["Project64", "Mupen64Plus 命令行版"],
        "homepage": "https://github.com/Rosalie241/RMG",
        "release_kind": "github",
        "repo": "Rosalie241/RMG",
        "asset_include": [r"portable-windows64.*\.zip$"],
        "asset_exclude": [r"setup", r"installer", r"arm64"],
        "fallback_url": "https://github.com/Rosalie241/RMG/releases",
    },
    {
        "id": "ares",
        "name": "ares",
        "tagline": "N64 / MD / SFC / PCE 硬件保存级多机种模拟器",
        "platforms": ["MD", "N64", "SFC", "FC", "PCE", "PS1"],
        "tier": "alt",
        "folder": "ares",
        "exe_patterns": ["ares.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "卡带机种免 BIOS（光盘机种按需放固件）",
        "highlights": ["由传奇作者 Near 发起，MD / N64 硬件精度极高", "原生支持 ParaLLEl-RDP 精准像素级 N64 渲染", "界面极简清爽，支持数十种怀旧主机"],
        "replaces": ["Kega Fusion", "Gens", "Project64"],
        "homepage": "https://ares-emu.net/",
        "release_kind": "github",
        "repo": "ares-emulator/ares",
        "asset_include": [r"windows-x64\.zip$"],
        "asset_exclude": [r"arm64", r"symbols"],
        "fallback_url": "https://github.com/ares-emulator/ares/releases",
    },
    {
        "id": "flycast",
        "name": "Flycast",
        "tagline": "Dreamcast & NAOMI 街机最佳模拟器 · 宽屏 + 联机",
        "platforms": ["DC", "街机 Arcade"],
        "tier": "top",
        "folder": "Flycast",
        "exe_patterns": ["flycast.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "内置 HLE BIOS 免配置游玩 DC（放入 dc_boot.bin 兼容性更佳）",
        "highlights": ["原生支持 DC / NAOMI / Atomiswave 街机基板", "支持 4K 升频、宽屏补丁与 GGPO 格斗联机", "持续维护更新，兼容率超越老旧 NullDC / Demul"],
        "replaces": ["NullDC", "Demul", "旧版 Redream"],
        "homepage": "https://github.com/flyinghead/flycast",
        "release_kind": "github",
        "repo": "flyinghead/flycast",
        "asset_include": [r"win64.*\.zip$"],
        "asset_exclude": [r"arm64", r"uwp"],
        "fallback_url": "https://github.com/flyinghead/flycast/releases",
    },
    {
        "id": "bizhawk",
        "name": "BizHawk",
        "tagline": "世嘉土星 (SS) & 多平台高精度全能独立版",
        "platforms": ["SS", "PS1", "N64", "SFC", "MD", "GB / GBC", "GBA", "FC"],
        "tier": "top",
        "folder": "BizHawk",
        "exe_patterns": ["EmuHawk.exe"],
        "portable_marker": "",
        "needs_bios": True,
        "bios_hint": "世嘉土星等光盘机种需将 BIOS 放入 Firmware 目录",
        "highlights": ["内置高精度 Mednafen Saturn 核心，土星游戏极稳", "支持倒带、即时存档、Lua 脚本与多平台通吃", "图形化界面比纯命令行 Mednafen 友好得多"],
        "replaces": ["SSF", "Yabause", "纯命令行 Mednafen"],
        "homepage": "https://tasvideos.org/BizHawk",
        "release_kind": "github",
        "repo": "TASEmulators/BizHawk",
        "asset_include": [r"win-x64\.zip$"],
        "asset_exclude": [r"arm64", r"linux"],
        "fallback_url": "https://github.com/TASEmulators/BizHawk/releases",
    },
    {
        "id": "xenia_canary",
        "name": "Xenia Canary",
        "tagline": "Xbox 360 社区主力分支 · 60fps 补丁 + 高兼容",
        "platforms": ["Xbox / 360"],
        "tier": "top",
        "folder": "XeniaCanary",
        "exe_patterns": ["xenia_canary.exe", "xenia*.exe"],
        "portable_marker": "portable.txt",
        "needs_bios": False,
        "bios_hint": "免 BIOS，直接加载 ISO / XEX / GOD 格式",
        "highlights": ["比 Master 分支更新更勤、支持社区 60fps/分辨率补丁", "DX12 / Vulkan 原生高帧率渲染", "绿便携解压即用"],
        "replaces": ["Xenia Master 老版"],
        "homepage": "https://github.com/xenia-canary/xenia-canary",
        "release_kind": "github",
        "repo": "xenia-canary/xenia-canary-releases",
        "asset_include": [r"xenia_canary_windows\.zip$"],
        "asset_exclude": [r"linux", r"netplay"],
        "fallback_url": "https://github.com/xenia-canary/xenia-canary-releases/releases",
    },
    {
        "id": "xemu",
        "name": "xemu",
        "tagline": "初代 Xbox 开源高兼容模拟器 · 4K 宽屏重温经典",
        "platforms": ["Xbox / 360"],
        "tier": "alt",
        "folder": "xemu",
        "exe_patterns": ["xemu.exe"],
        "portable_marker": "",
        "needs_bios": True,
        "bios_hint": "首次需配置 MCPX Boot ROM、Flash BIOS 与虚拟硬盘镜像",
        "highlights": ["目前初代 Xbox 综合兼容性最高", "支持高达 10x 渲染分辨率缩放与本地联机", "支持 xiso 格式直接加载"],
        "replaces": ["Cxbx-Reloaded"],
        "homepage": "https://xemu.app/",
        "release_kind": "github",
        "repo": "xemu-project/xemu",
        "asset_include": [r"win-x86_64-release\.zip$", r"windows-x86_64\.zip$"],
        "asset_exclude": [r"dbg", r"aarch64", r"arm64"],
        "fallback_url": "https://github.com/xemu-project/xemu/releases",
    },
    {
        "id": "fbneo",
        "name": "FinalBurn Neo (FBNeo)",
        "tagline": "经典街机格斗/清版超低延迟独立版（CPS/NEOGEO/PGM）",
        "platforms": ["街机 Arcade"],
        "tier": "top",
        "folder": "FBNeo",
        "exe_patterns": ["fbneo64.exe", "fbneo.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "NEOGEO / PGM 需对应 neogeo.zip / pgm.zip 放于 roms 目录",
        "highlights": ["拳皇 / 合金弹头 / 恐龙快打 / 三国战纪极速满帧", "支持 Run-Ahead 零延迟手感与高清滤镜", "体积极小、启动秒开"],
        "replaces": ["Kawaks", "Nebula", "旧版 FBA"],
        "homepage": "https://github.com/finalburnneo/FBNeo",
        "release_kind": "github",
        "repo": "finalburnneo/FBNeo",
        "asset_include": [r"windows-x86_64\.zip$"],
        "asset_exclude": [r"debug", r"arm64", r"x86_32"],
        "fallback_url": "https://github.com/finalburnneo/FBNeo/releases",
    },
    {
        "id": "retroarch",
        "name": "RetroArch 全能前端",
        "tagline": "一站式全平台核心 + CRT 滤镜 + 复古成就",
        "platforms": ["全平台", "FC", "SFC", "MD", "GB / GBC", "GBA", "NDS", "PS1", "SS", "DC", "N64", "PSP", "街机 Arcade"],
        "tier": "all",
        "folder": "RetroArch",
        "exe_patterns": ["retroarch.exe"],
        "portable_marker": "",
        "needs_bios": False,
        "bios_hint": "在内置「在线更新器」中按需一键下载各主机核心，光盘主机 BIOS 放 system 目录",
        "highlights": ["统一手柄热键、云存档思路与华丽 CRT 显像管着色器", "一站式打通 RetroAchievements 全平台复古奖杯", "可直接与 GameChronicle 启动器联动按核心启动"],
        "replaces": ["零散老旧 8/16 位模拟器"],
        "homepage": "https://www.retroarch.com/",
        "release_kind": "retroarch_buildbot",
        "repo": "libretro/RetroArch",
        "fallback_url": "https://www.retroarch.com/?page=platforms",
    },
]

_CATALOG_BY_ID: dict[str, dict[str, Any]] = {e["id"]: e for e in EMULATOR_CATALOG}


def _route_client_configs(timeout: float = 15.0) -> list[tuple[str, dict[str, Any]]]:
    """Return deduplicated proxy + strict-direct (trust_env=False) httpx client configs."""
    raw_proxy = str(db.get_all_settings().get("ai_proxy") or "").strip()
    proxy = (raw_proxy if "://" in raw_proxy else f"http://{raw_proxy}") if raw_proxy else None
    sys_has_proxy = False
    try:
        import urllib.request
        sys_has_proxy = bool(urllib.request.getproxies())
    except Exception:
        sys_has_proxy = False
    base: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=min(12.0, timeout)),
        "follow_redirects": True,
        "headers": {"User-Agent": _UA, "Accept": "application/vnd.github+json"},
    }
    routes: list[tuple[str, dict[str, Any]]] = []
    if proxy:
        routes.append(("应用代理", {**base, "trust_env": False, "proxy": proxy}))
    if sys_has_proxy:
        routes.append(("系统代理", {**base, "trust_env": True}))
    routes.append(("直连", {**base, "trust_env": False}))
    return routes


def _http_client(timeout: float = 15.0, *, trust_env: bool = True, proxy_override: str | None = None) -> httpx.Client:
    raw_proxy = str(db.get_all_settings().get("ai_proxy") or "").strip() if proxy_override is None else proxy_override
    proxy = (raw_proxy if "://" in raw_proxy else f"http://{raw_proxy}") if raw_proxy else None
    kw: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=min(12.0, timeout)),
        "follow_redirects": True,
        "trust_env": trust_env if not proxy else False,
        "headers": {"User-Agent": _UA, "Accept": "application/vnd.github+json"},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


def _match_exe_in_dir(root: Path, patterns: list[str]) -> str:
    if not root.exists() or not root.is_dir():
        return ""
    for pat in patterns:
        # Check direct folder first, then 1 level nested
        for hit in root.glob(pat):
            if hit.is_file():
                return os.path.normpath(str(hit))
        for hit in root.glob(f"*/{pat}"):
            if hit.is_file():
                return os.path.normpath(str(hit))
    return ""


def _default_install_dir() -> str:
    s = db.get_all_settings()
    saved = str(s.get("emulator_install_dir") or "").strip()
    if saved:
        return saved
    # Prefer existing non-Pegasus emulator scan root (e.g. Desktop\模拟器) if user already has one
    for r in emulator_scanner.get_configured_emulator_roots():
        rp = Path(r)
        if rp.exists() and rp.is_dir() and not (rp / "metadata.pegasus.txt").exists() and not (rp / "roms").exists():
            return os.path.normpath(str(rp))
    # Otherwise prefer a clean Emulators folder on the same non-system drive as GameChronicle,
    # falling back to the user's home directory (always writable on single-drive C: PCs).
    sys_drive = (os.environ.get("SystemDrive") or "C:").rstrip("\\/").upper()
    base_drive = BASE_DIR.drive.upper()
    if base_drive and base_drive != sys_drive and Path(f"{base_drive}\\").exists():
        return f"{base_drive}\\Emulators"
    return str(Path.home() / "Emulators")


def _detect_installed_map() -> dict[str, str]:
    """Return {emu_id: exe_path} by checking emulator_install_dir, scan roots, and game_launcher cache."""
    found: dict[str, str] = {}
    s = db.get_all_settings()
    search_roots: list[Path] = []
    for raw in [s.get("emulator_install_dir") or "", *emulator_scanner.get_configured_emulator_roots()]:
        raw = str(raw or "").strip()
        if not raw:
            continue
        p = Path(raw)
        if p.exists() and p.is_dir() and p not in search_roots:
            search_roots.append(p)

    # 1. Check direct subfolders of install/scan roots
    for emu in EMULATOR_CATALOG:
        eid = emu["id"]
        for sr in search_roots:
            sub = sr / emu["folder"]
            hit = _match_exe_in_dir(sub, emu["exe_patterns"])
            if hit:
                found[eid] = hit
                break
        if eid in found:
            continue
        # Check flat root or shortcut targets
        for sr in search_roots:
            hit = _match_exe_in_dir(sr, emu["exe_patterns"])
            if hit:
                found[eid] = hit
                break

    # 2. Merge with game_launcher's discovered executables (covers .lnk shortcut targets anywhere on disk!)
    cache = game_launcher._discover_emulator_exes()
    all_exes: list[str] = []
    if cache.get("retroarch"):
        all_exes.append(cache["retroarch"])
    for lst in (cache.get("by_sub") or {}).values():
        for exe, _args, _lbl in lst:
            if exe and exe not in all_exes:
                all_exes.append(exe)

    for emu in EMULATOR_CATALOG:
        eid = emu["id"]
        if eid in found:
            continue
        for exe in all_exes:
            bn = Path(exe).name.lower()
            for pat in emu["exe_patterns"]:
                rx = "^" + re.escape(pat.lower()).replace(r"\*", ".*") + "$"
                if re.match(rx, bn):
                    found[eid] = os.path.normpath(exe)
                    break
            if eid in found:
                break
    return found


def _norm_platform_filter(sub_platform: str) -> str:
    sp = (sub_platform or "").strip()
    if not sp:
        return ""
    up = sp.upper()
    alias = {
        "GB": "GB / GBC",
        "GBC": "GB / GBC",
        "NES": "FC",
        "SNES": "SFC",
        "GENESIS": "MD",
        "SATURN": "SS",
        "DREAMCAST": "DC",
        "GC": "NGC",
        "GAMECUBE": "NGC",
        "WIIU": "Wii U",
        "ARCADE": "街机 Arcade",
        "街机 ARCADE": "街机 Arcade",
        "XBOX": "Xbox / 360",
        "XBOX 360": "Xbox / 360",
        "XBOX / 360": "Xbox / 360",
    }
    return alias.get(up, sp)


def list_catalog_with_status(sub_platform: str = "") -> dict[str, Any]:
    """List curated emulators with real-time local install detection and platform filtering."""
    installed_map = _detect_installed_map()
    target = _norm_platform_filter(sub_platform)
    items: list[dict[str, Any]] = []
    for emu in EMULATOR_CATALOG:
        plats = emu["platforms"]
        matched = (not target) or (target in plats) or ("全平台" in plats and target not in ("Switch / NS2", "Switch 模拟"))
        exe_path = installed_map.get(emu["id"], "")
        rec = {
            "id": emu["id"],
            "name": emu["name"],
            "tagline": emu["tagline"],
            "platforms": plats,
            "tier": emu["tier"],
            "folder": emu["folder"],
            "needs_bios": emu["needs_bios"],
            "bios_hint": emu["bios_hint"],
            "highlights": emu["highlights"],
            "replaces": emu["replaces"],
            "homepage": emu["homepage"],
            "fallback_url": emu["fallback_url"],
            "installed": bool(exe_path),
            "installed_exe": exe_path,
            "installed_dir": str(Path(exe_path).parent) if exe_path else "",
            "matches_filter": matched,
        }
        items.append(rec)

    if target:
        items = [x for x in items if x["matches_filter"]]
        # Sort dedicated top picks for this platform ahead of RetroArch all-in-one
        tier_rank = {"top": 0, "alt": 1, "all": 2}
        items.sort(key=lambda x: (tier_rank.get(x["tier"], 3), 0 if x["platforms"][0] == target else 1))

    all_platforms = [
        "PS1", "PS2", "PS3", "PSP", "PSV",
        "NGC", "Wii", "Wii U", "3DS", "NDS",
        "GBA", "GB / GBC", "SFC", "FC", "N64",
        "DC", "SS", "MD", "Xbox / 360", "街机 Arcade",
    ]
    return {
        "ok": True,
        "filter_platform": target,
        "default_install_dir": _default_install_dir(),
        "platforms": all_platforms,
        "total_catalog_count": len(EMULATOR_CATALOG),
        "installed_count": sum(1 for v in installed_map.values() if v),
        "items": items,
    }


def _fallback_recommendation(
    target_plat: str,
    game_name: str,
    preference: str,
    cands: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic expert recommendation when AI isn't configured or unreachable."""
    pref_l = (preference or "").lower()
    ranked = list(cands)
    if any(k in pref_l for k in ("全能", "统一", "成就", "滤镜", "crt", "retroarch")):
        ranked.sort(key=lambda x: (0 if x["id"] == "retroarch" else 1))
    top_picks = ranked[:3]
    recs = []
    for idx, emu in enumerate(top_picks):
        badge = "首选推荐" if idx == 0 else ("进阶替代" if idx == 1 else "一站式备选")
        if emu["installed"]:
            badge = "已安装 · " + badge
        tips = [emu["bios_hint"]]
        if emu["id"] in ("duckstation", "pcsx2", "rpcs3", "cemu", "azahar", "flycast"):
            tips.append("渲染后端优先选 Vulkan（老显卡可回退 DX12 / OpenGL），可按需开启 2x~4x 分辨率增强")
        elif emu["id"] == "retroarch":
            tips.append("安装后在菜单「在线更新器 → 核心下载器」一键拉取对应主机核心")
        else:
            tips.append("解压为纯绿色便携版，首次打开设置手柄键位即可直接运行")
        up_note = f"可平滑替代 {' / '.join(emu['replaces'])}" if emu.get("replaces") else "当前该平台主流活跃开源方案"
        recs.append(
            {
                "id": emu["id"],
                "badge": badge,
                "reason": f"{emu['tagline']}。" + "；".join(emu["highlights"][:2]) + "。",
                "setup_tips": tips,
                "upgrade_note": up_note,
            }
        )
    scope = f"《{game_name}》({target_plat})" if (game_name and target_plat) else (target_plat or game_name or "复古多平台")
    return {
        "ok": True,
        "used_ai": False,
        "headline": f"针对 {scope} 的推荐模拟器方案",
        "summary": "以下结合平台兼容性、画质增强、维护活跃度与开箱体验精选排序，支持直接选择目录一键绿色安装。",
        "recommendations": recs,
    }


def ai_recommend_emulators(
    sub_platform: str = "",
    game_id: int | None = None,
    game_name: str = "",
    preference: str = "",
    current_emulator: str = "",
) -> dict[str, Any]:
    """Use configured AI model (or instant expert fallback) to recommend the best emulators & upgrade advice."""
    g = db.get_game(game_id) if game_id else None
    if g:
        if not game_name:
            game_name = str(g.get("name") or "")
        if not sub_platform:
            sub_platform = str(g.get("sub_platform") or "")
            if not sub_platform:
                for ed in (g.get("editions") or []):
                    if ed.get("sub_platform"):
                        sub_platform = str(ed["sub_platform"])
                        break
        if not current_emulator:
            for ed in (g.get("editions") or []):
                if ed.get("emulator_name"):
                    current_emulator = str(ed["emulator_name"])
                    break

    target_plat = _norm_platform_filter(sub_platform)
    cat = list_catalog_with_status(target_plat)
    cands = cat["items"]
    if not cands:
        cands = list_catalog_with_status("")["items"]

    fallback = _fallback_recommendation(target_plat, game_name, preference, cands)

    settings = db.get_all_settings()
    try:
        cfg = ai_service._resolve_provider(settings, tier="vision")
        if cfg.get("thinking_level") in ("HIGH", "XHIGH", "MEDIUM"):
            cfg["thinking_level"] = "LOW"
    except Exception:
        return fallback
    if cfg.get("requires_key", True) and not cfg.get("api_key"):
        return fallback

    cand_brief = [
        {
            "id": c["id"],
            "name": c["name"],
            "platforms": c["platforms"],
            "installed": c["installed"],
            "tagline": c["tagline"],
            "highlights": c["highlights"],
            "replaces": c["replaces"],
            "bios_hint": c["bios_hint"],
        }
        for c in cands[:12]
    ]
    prompt = (
        "你是资深复古与主机模拟器工程专家。请根据用户的目标平台、游戏与需求，从下面的【官方安全候选列表】中挑选最合适的 2~3 款模拟器并排序。\n"
        f"- 目标平台：{target_plat or '未指定（请结合游戏名或需求判断）'}\n"
        f"- 目标游戏：{game_name or '通用平台推荐'}\n"
        f"- 当前已用模拟器：{current_emulator or '未安装 / 未指定'}\n"
        f"- 用户偏好/换模拟器诉求：{preference or '希望综合体验最好、画质/稳定性兼顾、易用'}\n"
        f"- 官方候选列表（只能从这些 id 中挑选）：\n{json.dumps(cand_brief, ensure_ascii=False)}\n\n"
        "请严格输出合法 JSON（不要 Markdown 代码块），字段如下：\n"
        "{\n"
        '  "headline": "简短标题（20字以内）",\n'
        '  "summary": "一两句总评建议（直白实用，说明为什么推荐首选以及换用收益）",\n'
        '  "recommendations": [\n'
        "    {\n"
        '      "id": "必须是候选列表里的 id",\n'
        '      "badge": "如：首选推荐 / 极客画质 / 全能一站式 / 已安装推荐",\n'
        '      "reason": "2句以内说明为什么最适合当前场景或这款具体游戏",\n'
        '      "setup_tips": ["关键设置建议1（如渲染后端/帧率/补丁）", "关键提示2（如 BIOS 要求）"],\n'
        '      "upgrade_note": "相对旧模拟器或竞品的升级亮点（1句）"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    try:
        raw = ai_service._call_llm(
            cfg,
            [{"type": "text", "text": prompt}],
            expect_json=True,
            temperature=0.35,
        )
        txt = str(raw.get("text") or "").strip()
        m = re.search(r"\{[\s\S]*\}", txt)
        if not m:
            return fallback
        parsed = json.loads(m.group(0))
        valid_ids = {c["id"] for c in cands}
        clean_recs = []
        seen = set()
        for r in (parsed.get("recommendations") or []):
            rid = str(r.get("id") or "").strip()
            if rid in valid_ids and rid not in seen:
                seen.add(rid)
                tips = [str(t).strip() for t in (r.get("setup_tips") or []) if str(t).strip()][:3]
                clean_recs.append(
                    {
                        "id": rid,
                        "badge": str(r.get("badge") or ("首选推荐" if not clean_recs else "优质备选"))[:18],
                        "reason": str(r.get("reason") or "")[:240],
                        "setup_tips": tips,
                        "upgrade_note": str(r.get("upgrade_note") or "")[:160],
                    }
                )
        if not clean_recs:
            return fallback
        return {
            "ok": True,
            "used_ai": True,
            "model_used": cfg.get("model") or "",
            "headline": str(parsed.get("headline") or fallback["headline"])[:60],
            "summary": str(parsed.get("summary") or fallback["summary"])[:320],
            "recommendations": clean_recs[:3],
        }
    except Exception:
        return fallback


def resolve_latest_release(emu_id: str, client: httpx.Client | None = None) -> dict[str, Any]:
    """Resolve the live official Windows x64 download URL and version tag for an emulator."""
    emu = _CATALOG_BY_ID.get(emu_id)
    if not emu:
        raise ValueError(f"未知的模拟器 ID：{emu_id}")

    own_cli = client is None
    cli = client or _http_client(timeout=15.0)
    try:
        kind = emu["release_kind"]
        if kind == "rpcs3_api":
            r = cli.get("https://update.rpcs3.net/", params={"api": "v2", "c": "00000000"})
            r.raise_for_status()
            jb = (r.json() or {}).get("latest_build") or {}
            win = jb.get("windows") or {}
            url = str(win.get("download") or "").strip()
            if not url:
                raise RuntimeError("RPCS3 官方接口未返回 Windows 下载链接")
            return {
                "version": str(jb.get("version") or "latest"),
                "url": url,
                "filename": Path(url.split("?", 1)[0]).name or "rpcs3_win64.7z",
                "size": int(win.get("size") or 0),
            }

        if kind == "dolphin_cdn":
            rg = cli.get(f"https://api.github.com/repos/{emu['repo']}/tags", params={"per_page": 10})
            rg.raise_for_status()
            for t in (rg.json() or []):
                tag = str(t.get("name") or "").strip()
                if not re.match(r"^\d{4}[a-z]?$", tag):
                    continue
                url = f"https://dl.dolphin-emu.org/releases/{tag}/dolphin-{tag}-x64.7z"
                rh = cli.head(url, headers={"User-Agent": _BROWSER_UA})
                if rh.status_code == 200:
                    return {
                        "version": tag,
                        "url": url,
                        "filename": f"dolphin-{tag}-x64.7z",
                        "size": int(rh.headers.get("content-length") or 0),
                    }
            raise RuntimeError("未能解析到 Dolphin 官方最新 Windows x64 安装包")

        if kind == "retroarch_buildbot":
            rg = cli.get(f"https://api.github.com/repos/{emu['repo']}/releases/latest")
            rg.raise_for_status()
            tag = str((rg.json() or {}).get("tag_name") or "").strip().lstrip("v")
            if not tag:
                raise RuntimeError("未能获取 RetroArch 最新版本号")
            url = f"https://buildbot.libretro.com/stable/{tag}/windows/x86_64/RetroArch.7z"
            rh = cli.head(url, headers={"User-Agent": _BROWSER_UA})
            if rh.status_code != 200:
                raise RuntimeError(f"RetroArch 官方服务器返回 HTTP {rh.status_code}")
            return {
                "version": f"v{tag}",
                "url": url,
                "filename": f"RetroArch-{tag}-win64.7z",
                "size": int(rh.headers.get("content-length") or 0),
            }

        # Standard GitHub Releases lookup (inspects latest 5 releases for first matching Windows x64 archive)
        r = cli.get(f"https://api.github.com/repos/{emu['repo']}/releases", params={"per_page": 5})
        r.raise_for_status()
        rels = r.json() or []
        inc_pats = [re.compile(p, re.I) for p in emu.get("asset_include", [])]
        exc_pats = [re.compile(p, re.I) for p in emu.get("asset_exclude", [])]
        for rel in rels:
            assets = rel.get("assets") or []
            for inc in inc_pats:
                for a in assets:
                    nm = str(a.get("name") or "")
                    if not nm.lower().endswith((".zip", ".7z")):
                        continue
                    if any(ex.search(nm) for ex in exc_pats):
                        continue
                    if inc.search(nm):
                        return {
                            "version": str(rel.get("tag_name") or rel.get("name") or "latest"),
                            "url": str(a.get("browser_download_url") or ""),
                            "filename": nm,
                            "size": int(a.get("size") or 0),
                        }
        raise RuntimeError(f"未在 {emu['repo']} 最新版本中找到匹配的 Windows x64 便携压缩包")
    finally:
        if own_cli:
            cli.close()


def _find_7z_extractor() -> tuple[str, str]:
    """Locate 7z.exe / 7za.exe or Windows built-in tar.exe (libarchive supports .7z!)."""
    pf = os.environ.get("ProgramFiles") or r"C:\Program Files"
    pf86 = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    sys_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    for cand in (
        str(Path(pf) / "7-Zip" / "7z.exe"),
        str(Path(pf86) / "7-Zip" / "7z.exe"),
        shutil.which("7z") or "",
        shutil.which("7za") or "",
    ):
        if cand and Path(cand).is_file():
            return "7z", cand
    tar = shutil.which("tar") or str(Path(sys_root) / "System32" / "tar.exe")
    if tar and Path(tar).is_file():
        return "tar", tar
    return "", ""


def _safe_extract_archive(archive_path: Path, target_dir: Path) -> None:
    """Safely extract .zip or .7z into target_dir, flattening single-wrapper root folder if present."""
    stage_dir = target_dir / f".extract_{int(time.time())}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    try:
        low = archive_path.name.lower()
        if low.endswith(".zip"):
            base_resolved = stage_dir.resolve()
            with zipfile.ZipFile(archive_path, "r") as zf:
                for member in zf.infolist():
                    rel = Path(member.filename)
                    if rel.is_absolute() or ".." in rel.parts:
                        raise RuntimeError(f"压缩包包含非法路径：{member.filename}")
                    dest = (stage_dir / rel).resolve()
                    if not dest.is_relative_to(base_resolved):
                        raise RuntimeError(f"压缩包包含非法路径：{member.filename}")
                zf.extractall(stage_dir)
        elif low.endswith(".7z"):
            kind, exe = _find_7z_extractor()
            if not kind:
                raise RuntimeError("本机未找到 7-Zip 或系统 tar.exe，无法解压 .7z 压缩包")
            # Pre-inspect archive entry paths before extraction to prevent zip-slip
            list_cmd = [exe, "l", "-slt", str(archive_path)] if kind == "7z" else [exe, "-tf", str(archive_path)]
            lp = subprocess.run(
                list_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=30,
            )
            if lp.returncode == 0:
                for ln in (lp.stdout or "").splitlines():
                    p_str = ln.split("=", 1)[1].strip() if (kind == "7z" and ln.startswith("Path = ")) else (ln.strip() if kind != "7z" else "")
                    if not p_str:
                        continue
                    rel = Path(p_str)
                    if rel.is_absolute() or ".." in rel.parts:
                        raise RuntimeError(f"压缩包包含非法路径：{p_str}")
            if kind == "7z":
                cmd = [exe, "x", "-y", f"-o{stage_dir}", str(archive_path)]
            else:
                cmd = [exe, "-xf", str(archive_path), "-C", str(stage_dir)]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=180,
            )
            if proc.returncode != 0:
                err_tail = (proc.stderr or proc.stdout or "").strip()[-240:]
                raise RuntimeError(f"解压 .7z 失败：{err_tail}")
        else:
            raise RuntimeError(f"不支持的压缩格式：{archive_path.suffix}")

        # Flatten redundant single top-level directory (e.g. DuckStation/DuckStation/... -> DuckStation/...)
        entries = list(stage_dir.iterdir())
        src_root = entries[0] if (len(entries) == 1 and entries[0].is_dir()) else stage_dir

        for item in src_root.iterdir():
            dst = target_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def bind_emulator_to_game(emu_id: str, game_id: int, explicit_exe: str = "") -> dict[str, Any]:
    """Bind an installed emulator executable onto a game's launch profiles (and make it active)."""
    emu = _CATALOG_BY_ID.get(emu_id)
    if not emu:
        raise ValueError(f"未知模拟器：{emu_id}")
    g = db.get_game(game_id)
    if not g:
        raise ValueError("未找到目标游戏")

    exe_path = explicit_exe.strip()
    if not exe_path:
        exe_path = _detect_installed_map().get(emu_id, "")
    if not exe_path or not Path(exe_path).is_file():
        raise RuntimeError(f"尚未检测到已安装的 {emu['name']} 可执行文件，请先安装")

    # Find best existing ROM path from the game's editions or launch_profiles
    rom_path = ""
    sub_plat = str(g.get("sub_platform") or "")
    for ed in (g.get("editions") or []):
        rp = str(ed.get("rom_path") or "").strip()
        if rp and Path(rp).exists():
            rom_path = rp
            if not sub_plat and ed.get("sub_platform"):
                sub_plat = str(ed["sub_platform"])
            break
    if not rom_path:
        for lp in (g.get("launch_profiles") or []):
            if isinstance(lp, dict) and lp.get("rom_path") and Path(str(lp["rom_path"])).exists():
                rom_path = str(lp["rom_path"])
                break

    # Resolve unpacked Wii U directory ROMs (code/*.rpx) so Cemu launches cleanly
    if rom_path and Path(rom_path).is_dir() and emu_id == "cemu":
        rpx = next(Path(rom_path).glob("code/*.rpx"), None) or next(Path(rom_path).rglob("*.rpx"), None)
        if rpx and rpx.is_file():
            rom_path = str(rpx)

    # Resolve RetroArch core `-L <core>.dll` when binding RetroArch
    bind_args: list[str] = []
    if emu_id == "retroarch" and sub_plat:
        try:
            emu_map = game_launcher._discover_emulator_exes(force=True)
            for cand_info in emu_map.get(sub_plat, []):
                if "retroarch" in str(cand_info.get("exe") or "").lower() and cand_info.get("args"):
                    bind_args = list(cand_info["args"])
                    break
        except Exception:
            pass

    existing = [p for p in (g.get("launch_profiles") or []) if isinstance(p, dict)]
    pid = f"emu_{emu_id}"
    new_prof: dict[str, Any] = {
        "id": pid,
        "label": f"{emu['name']} 启动" + (f" ({sub_plat})" if sub_plat else ""),
        "kind": "emulator" if rom_path else "exe",
        "emulator_exe": os.path.normpath(exe_path),
        "target": rom_path if rom_path else os.path.normpath(exe_path),
        "path": rom_path if rom_path else os.path.normpath(exe_path),
        "rom_path": rom_path,
        "args": bind_args,
        "server": emu["name"],
        "is_default": True,
    }
    updated_profiles: list[dict[str, Any]] = []
    replaced = False
    for p in existing:
        cp = dict(p)
        cp["is_default"] = False
        if cp.get("id") == pid:
            updated_profiles.append(new_prof)
            replaced = True
        else:
            updated_profiles.append(cp)
    if not replaced:
        updated_profiles.insert(0, new_prof)

    patch: dict[str, Any] = {"launch_profiles": updated_profiles, "default_launch_id": pid}
    if not g.get("install_dir"):
        patch["install_dir"] = str(Path(rom_path).parent if rom_path else Path(exe_path).parent)
    updated_game = db.update_game(game_id, patch)
    game_launcher._discover_emulator_exes(force=True)
    return {
        "ok": True,
        "game_id": game_id,
        "emulator_id": emu_id,
        "emulator_name": emu["name"],
        "emulator_exe": os.path.normpath(exe_path),
        "rom_path": rom_path,
        "game": updated_game,
    }


def install_emulator(
    emu_id: str,
    install_root: str = "",
    bind_game_id: int | None = None,
    add_to_scan_roots: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Download, verify, extract, and register an official Windows x64 emulator into user's chosen folder."""
    emu = _CATALOG_BY_ID.get(emu_id)
    if not emu:
        raise ValueError(f"未知的模拟器：{emu_id}")

    root_str = str(install_root or "").strip() or _default_install_dir()
    root_path = Path(root_str)
    if not root_path.is_absolute():
        raise ValueError("安装目录必须是完整的绝对路径（例如 D:\\Emulators）")
    root_path.mkdir(parents=True, exist_ok=True)
    target_dir = root_path / emu["folder"]
    target_dir.mkdir(parents=True, exist_ok=True)

    # Persist user's chosen emulator_install_dir for convenience
    db.update_settings({"emulator_install_dir": os.path.normpath(str(root_path))})

    def _rep(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    _rep(4, f"正在从官方源解析 {emu['name']} 最新 Windows x64 版本...")
    routes = _route_client_configs(timeout=30.0)
    rel: dict[str, Any] | None = None
    win_route_idx = 0
    last_rel_err: Exception | None = None
    for idx_r, (r_lbl, r_kw) in enumerate(routes):
        if cancel_check and cancel_check():
            raise RuntimeError("安装已撤销")
        if idx_r > 0:
            _rep(5, f"上一通道超时，自动切换{r_lbl}解析 {emu['name']} 官方版本...")
        try:
            with httpx.Client(**r_kw) as cli_r:
                rel = resolve_latest_release(emu_id, client=cli_r)
                win_route_idx = idx_r
                break
        except Exception as exc:
            last_rel_err = exc
            continue
    if not rel:
        raise RuntimeError(f"解析 {emu['name']} 下载源失败（已尝试代理与直连）：{last_rel_err}")

    if cancel_check and cancel_check():
        raise RuntimeError("安装已撤销")

    url = rel["url"]
    ver = rel["version"]
    fname = rel["filename"]
    total_bytes = int(rel.get("size") or 0)
    tmp_archive = target_dir / f".gc_dl_{fname}"

    dl_routes = [routes[win_route_idx]] + [x for j, x in enumerate(routes) if j != win_route_idx]
    try:
        last_dl_err: Exception | None = None
        dl_ok = False
        for idx_d, (r_lbl, r_kw) in enumerate(dl_routes):
            if cancel_check and cancel_check():
                raise RuntimeError("安装已撤销")
            _rep(10, f"开始下载 {emu['name']} ({ver} · {r_lbl})..." if idx_d == 0 else f"上一通道失败，自动切换{r_lbl}重试下载 {emu['name']} ({ver})...")
            downloaded = 0
            last_ui_ts = 0.0
            try:
                dl_kw = {**r_kw, "timeout": httpx.Timeout(120.0, connect=15.0)}
                with httpx.Client(**dl_kw) as cli:
                    with cli.stream("GET", url, headers={"User-Agent": _BROWSER_UA}) as resp:
                        resp.raise_for_status()
                        if not total_bytes:
                            total_bytes = int(resp.headers.get("content-length") or 0)
                        with open(tmp_archive, "wb") as f:
                            for chunk in resp.iter_bytes(chunk_size=131072):
                                if cancel_check and cancel_check():
                                    raise RuntimeError("安装已撤销")
                                if not chunk:
                                    continue
                                f.write(chunk)
                                downloaded += len(chunk)
                                now = time.monotonic()
                                if now - last_ui_ts >= 0.25:
                                    last_ui_ts = now
                                    mb_done = downloaded / (1024 * 1024)
                                    if total_bytes > 0:
                                        mb_tot = total_bytes / (1024 * 1024)
                                        pct = 10 + int(min(1.0, downloaded / total_bytes) * 65)
                                        _rep(pct, f"下载 {emu['name']} {ver}（{r_lbl}）：{mb_done:.1f} / {mb_tot:.1f} MB")
                                    else:
                                        _rep(45, f"下载 {emu['name']} {ver}（{r_lbl}）：已接收 {mb_done:.1f} MB...")
                dl_ok = True
                break
            except Exception as exc:
                if cancel_check and cancel_check():
                    raise
                last_dl_err = exc
                if tmp_archive.exists():
                    try:
                        tmp_archive.unlink()
                    except Exception:
                        pass
                continue
        if not dl_ok:
            raise RuntimeError(f"下载 {emu['name']} 失败（已尝试代理与直连）：{last_dl_err}")

        if cancel_check and cancel_check():
            raise RuntimeError("安装已撤销")

        _rep(78, f"正在解压 {fname} 到 {target_dir}...")
        _safe_extract_archive(tmp_archive, target_dir)
    finally:
        if tmp_archive.exists():
            try:
                tmp_archive.unlink()
            except Exception:
                pass

    # Enable portable mode when supported so configs live cleanly inside the user's chosen directory
    pm = str(emu.get("portable_marker") or "").strip()
    if pm:
        try:
            (target_dir / pm).touch(exist_ok=True)
        except Exception:
            pass

    _rep(90, f"正在定位 {emu['name']} 主程序并更新模拟器索引...")
    exe_path = _match_exe_in_dir(target_dir, emu["exe_patterns"])
    if not exe_path:
        # Fallback: first non-uninstaller exe inside target_dir
        for hit in sorted(target_dir.rglob("*.exe")):
            if not re.search(r"unins|crash|update|vc_redist|helper", hit.name, re.I):
                exe_path = os.path.normpath(str(hit))
                break

    # Register install_root into emulator_scan_roots so scanner & direct launcher automatically discover it
    if add_to_scan_roots:
        s = db.get_all_settings()
        roots = list(s.get("emulator_scan_roots") or [])
        norm_root = os.path.normpath(str(root_path))
        if not any(os.path.normcase(r) == os.path.normcase(norm_root) for r in roots):
            roots.append(norm_root)
            db.update_settings({"emulator_scan_roots": roots})

    game_launcher._discover_emulator_exes(force=True)

    bound_info = None
    if bind_game_id and exe_path:
        try:
            _rep(95, f"正在将 {emu['name']} 自动设为当前游戏启动器...")
            bound_info = bind_emulator_to_game(emu_id, bind_game_id, explicit_exe=exe_path)
        except Exception:
            bound_info = None

    summary = f"{emu['name']} ({ver}) 已安装到 {target_dir}" + ("，并已自动关联启动！" if bound_info else "！")
    _rep(100, summary)
    return {
        "ok": True,
        "emulator_id": emu_id,
        "emulator_name": emu["name"],
        "version": ver,
        "install_dir": os.path.normpath(str(target_dir)),
        "emulator_exe": exe_path,
        "needs_bios": emu["needs_bios"],
        "bios_hint": emu["bios_hint"],
        "bound_game": bool(bound_info),
        "summary_text": summary,
    }
