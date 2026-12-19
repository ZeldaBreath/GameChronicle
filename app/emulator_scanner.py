"""Emulator library scanner, Pegasus Frontend G catalog indexer, and multi-version deduplicator.

Supports:
- Pegasus Frontend G (`metadata.pegasus.txt`, `config/stats.db`, `config/favorites.txt`,
  `RetroArch/saves`, `RetroArch/states`, and local `media/<stem>/boxFront.*` boxart)
- Standalone emulators discovered via `.lnk` shortcut folders or direct paths:
  DuckStation (PS1 + playtime.dat), PCSX2 (PS2), Dolphin (NGC/Wii), Cemu (Wii U + settings.xml),
  Flycast (DC), MedSat/BizHawk (SS), RPCS3 (PS3), Xenia (Xbox 360 + recent.toml),
  Citra/Lime3DS (3DS), BGB/SameBoy (GB/GBC), Ares/Project64 (N64), PPSSPP (PSP),
  RetroArch (content_history.lpl + saves), xemu (Xbox).
- 2-level deduplication:
  1) Duplicate downloads & multi-disc sets -> collapsed into a single edition.
  2) Multi-versions (e.g. 原版 vs HD / Hack / 刻盘版 / 模拟版 / cross-platform editions) ->
     grouped under ONE master game with independent per-edition progress in `game_editions`.
- Tiered import:
  Standalone emulator games + Pegasus G played/saved/favorited games import directly into the
  main library; all 6,500+ Pegasus G ROMs are indexed into `data/pegasus_catalog.json` for
  instant search and one-click add-to-library.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import sqlite3
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from app import db
from app.config import COVERS_DIR, DATA_DIR, EMULATOR_SUBPLATFORMS, is_non_game_or_launcher

CREATE_NO_WINDOW = 0x08000000
PEGASUS_CATALOG_FILE = DATA_DIR / "pegasus_catalog.json"
_EMU_SCAN_LOCK = threading.Lock()

# Default auto-detected root candidates (only included if they actually exist on this PC)
_DEFAULT_ROOT_CANDIDATES = (
    str(Path.home() / "Desktop" / "模拟器"),
    str(Path.home() / "Emulators"),
)

# Extensions recognized as playable ROMs / disc images
_ROM_EXTS_BY_SYSTEM: dict[str, set[str]] = {
    "PS1": {".bin", ".cue", ".chd", ".pbp", ".iso", ".img", ".m3u", ".ccd"},
    "PS2": {".iso", ".chd", ".cso", ".bin", ".gz", ".mdf"},
    "PS3": {".iso", ".pkg"},
    "PSP": {".iso", ".cso", ".chd", ".pbp"},
    "DC": {".cdi", ".gdi", ".chd", ".cue", ".iso"},
    "SS": {".cue", ".chd", ".iso", ".bin", ".ccd", ".mdf", ".m3u"},
    "NGC": {".iso", ".gcm", ".rvz", ".gcz", ".ciso", ".wbfs"},
    "Wii": {".iso", ".rvz", ".wbfs", ".gcz", ".ciso", ".wad", ".gcm"},
    "Wii U": {".wux", ".wud", ".wua", ".rpx"},
    "3DS": {".3ds", ".cia", ".cci", ".cxi"},
    "NDS": {".nds", ".dsi", ".zip", ".7z"},
    "N64": {".z64", ".n64", ".v64", ".zip", ".7z"},
    "GB / GBC": {".gb", ".gbc", ".sgb"},
    "GBA": {".gba", ".zip", ".7z"},
    "FC": {".nes", ".fds", ".unf", ".zip", ".7z"},
    "SFC": {".sfc", ".smc", ".zip", ".7z"},
    "MD": {".md", ".smd", ".gen", ".bin", ".32x", ".zip", ".7z"},
    "Xbox / 360": {".iso", ".xex", ".zar", ".xiso"},
}
_ALL_DISC_OR_ROM_EXTS = {ext for s in _ROM_EXTS_BY_SYSTEM.values() for ext in s}

# Skip obvious non-game helper folders, emulator install dirs, BIOS/firmware, or massive raw rompacks
_SKIP_DIR_PATTERNS = re.compile(
    r"^(?:bios|data|cache\d*|cheats.*|config|cores|database|docs|downloads|dump|firmware|filters|"
    r"gameprofiles|gamesettings|guiconfigs|icons|inis.*|inputprofiles|lang|load|logs?|memcards?|"
    r"nand|palettes|plugin|plugins|resources?|saves?|savestates?|screenshots?|shaders?|snaps?|"
    r"sstates?|states?|sys|systems|textures?|user|userprofiles|zips?|dev_flash\d*|dev_bdvd|"
    r"pcsx2.*|duckstation.*|retroarch.*|bizhawk.*|medsat.*|dolphin.*|cemu.*|citra.*|rpcs3.*|"
    r"bgb.*|sameboy.*|ares.*|project64.*|simple64.*|flycast.*|xenia.*|xemu.*|epsxe.*|"
    r"gb游戏全集.*|gbc游戏全集.*|gba游戏全集.*|fc游戏全集.*|sfc游戏全集.*|md游戏全集.*|"
    r"\.accelerate|\.tmp.*|bakrom|master_version|content|hiro|lua|overlay|gamedb)$",
    re.IGNORECASE,
)

_SKIP_FILE_PATTERNS = re.compile(
    r"(?:bios|scph\d*|firmware|syscard|duckstation|pcsx2|epsxe|flycast|retroarch|bizhawk|medsat|dolphin|cemu|"
    r"citra|rpcs3|bgb|sameboy|cheatmaster|de-recovery|omegade|updater|unins|readme|license|"
    r"sega saturn bios|dc_bios|bgbtest|ps3updat|^\d{4,6}$)",
    re.IGNORECASE,
)

_CONTAINER_DIR_NAMES = {"roms", "rom", "isos", "iso", "games", "game", "wbfs", "chd", "disc", "discs"}
_DISC_SYSTEMS = {"PS1", "PS2", "SS", "DC", "PSP", "NGC", "Wii", "PCE", "Xbox / 360"}
_DISC_EXT_PRIORITY: dict[str, int] = {
    ".m3u": 60,
    ".cue": 50,
    ".gdi": 50,
    ".ccd": 48,
    ".chd": 42,
    ".rvz": 42,
    ".wbfs": 42,
    ".iso": 40,
    ".cso": 38,
    ".pbp": 38,
    ".rpx": 38,
    ".img": 25,
    ".mdf": 25,
    ".cdi": 25,
    ".bin": 10,
}

_SERIAL_RE = re.compile(r"\b([A-Z]{4}[-_]\d{5})\b", re.IGNORECASE)
_DISC_RE = re.compile(r"(?:\(\s*(?:disc|disk|cd)\s*(\d+|[a-z])[^)]*\)|\[\s*(?:disc|disk|cd)\s*(\d+|[a-z])[^\]]*\]|\b(?:disc|disk|cd)\s*(\d+)\b)", re.IGNORECASE)
_LEAD_NUM_RE = re.compile(r"^\s*(?:\d{3,5}\s*[-_.]+\s*)+")
_BRACKET_TAG_RE = re.compile(r"(\[[^\]]*\]|\([^)]*\)|【[^】]*】|（[^）]*）)")

# Known Pegasus folder name -> (canonical sub_platform, folder_variant_tag, default_emulator_label)
_PEGASUS_FOLDER_RULES: list[tuple[re.Pattern[str], str, str, str]] = [
    (re.compile(r"^fc[-_\s]*hd$", re.I), "FC", "HD 高清版", "RetroArch (Mesen HD)"),
    (re.compile(r"^fc[-_\s]*hack", re.I), "FC", "Hack 改版", "RetroArch (FC)"),
    (re.compile(r"^fc$|^nes$", re.I), "FC", "", "RetroArch (FC)"),
    (re.compile(r"^sfc[-_\s]*hack", re.I), "SFC", "Hack 改版", "RetroArch (SFC)"),
    (re.compile(r"^sfc$|^snes$", re.I), "SFC", "", "RetroArch (SFC)"),
    (re.compile(r"^md[-_\s]*32x$", re.I), "MD", "32X", "RetroArch (MD-32X)"),
    (re.compile(r"^md[-_\s]*hack", re.I), "MD", "Hack 改版", "RetroArch (MD)"),
    (re.compile(r"^md$|^genesis$", re.I), "MD", "", "RetroArch (MD)"),
    (re.compile(r"^gbc$", re.I), "GB / GBC", "GBC", "RetroArch (GBC)"),
    (re.compile(r"^gb$", re.I), "GB / GBC", "GB", "RetroArch (GB)"),
    (re.compile(r"^gba", re.I), "GBA", "", "RetroArch (GBA)"),
    (re.compile(r"^nds|^ds$", re.I), "NDS", "", "DeSmuME / RetroArch"),
    (re.compile(r"^3ds", re.I), "3DS", "", "Citra"),
    (re.compile(r"^n64", re.I), "N64", "", "RetroArch (N64)"),
    (re.compile(r"^ngc|^gc$|^gamecube", re.I), "NGC", "", "Dolphin"),
    (re.compile(r"^wii\s*ware", re.I), "Wii", "WiiWare", "Dolphin"),
    (re.compile(r"^wii\s*u|^wiiu", re.I), "Wii U", "", "Cemu"),
    (re.compile(r"^wii$", re.I), "Wii", "", "Dolphin"),
    (re.compile(r"^ps1|^psx", re.I), "PS1", "", "DuckStation / RetroArch"),
    (re.compile(r"^ps2", re.I), "PS2", "", "PCSX2"),
    (re.compile(r"^ps3", re.I), "PS3", "", "RPCS3"),
    (re.compile(r"^psp", re.I), "PSP", "", "PPSSPP"),
    (re.compile(r"^psv|^vita", re.I), "PSV", "", "Vita3K"),
    (re.compile(r"^dc$|^dreamcast", re.I), "DC", "", "Flycast"),
    (re.compile(r"^ss\s*plus", re.I), "SS", "Plus 加强版", "RetroArch (SS)"),
    (re.compile(r"^ss$|^saturn", re.I), "SS", "", "RetroArch (SS)"),
    (re.compile(r"^fbneo.*hack|^mame.*hack", re.I), "街机 Arcade", "街机 Hack", "RetroArch (FBNeo/MAME)"),
    (re.compile(r"^fbneo|^mame|^arcade|^light\s*gun|^teknoparrot|^openbor|^model[23]|^hbmame", re.I), "街机 Arcade", "", "RetroArch (Arcade)"),
    (re.compile(r"^atari\s*2600", re.I), "Atari / 其它", "Atari 2600", "RetroArch (Stella)"),
    (re.compile(r"^atari\s*5200", re.I), "Atari / 其它", "Atari 5200", "RetroArch (Atari)"),
    (re.compile(r"^atari\s*7800", re.I), "Atari / 其它", "Atari 7800", "RetroArch (Atari)"),
    (re.compile(r"^lynx", re.I), "Atari / 其它", "Atari Lynx", "RetroArch (Lynx)"),
    (re.compile(r"^xbox\s*360", re.I), "Xbox / 360", "Xbox 360", "Xenia"),
    (re.compile(r"^xbox", re.I), "Xbox / 360", "Xbox", "xemu"),
    (re.compile(r"^ns$|^switch", re.I), "Switch 模拟", "", "yuzu / Ryujinx"),
]


def classify_pegasus_folder(folder_name: str) -> tuple[str, str, str]:
    fn = (folder_name or "").strip()
    for rx, sub, var, emu in _PEGASUS_FOLDER_RULES:
        if rx.search(fn):
            return sub, var, emu
    return "Atari / 其它", fn, "RetroArch"


def _canon_key(name: str) -> str:
    s = (name or "").strip().lower()
    s = s.replace("™", "").replace("®", "").replace("©", "")
    # Normalize common Roman numerals at word ends for better cross-edition grouping (only safe trailing ones)
    s = re.sub(r"[\s_\-:：·'’\".,!?()\[\]【】（）/\\+&]+", "", s)
    return s


def _strip_cn_edition_suffixes(s: str) -> str:
    out = s.strip()
    out = re.sub(r"(?:_chn|_chs|_cht|_cn)$", "", out, flags=re.IGNORECASE).strip()
    out = re.sub(
        r"(?:\s*[-_]?\s*(?:简中|繁中|中文|完全汉化|完全中文|汉化补完|汉化最终测试修正|汉化|官中|刻盘|模拟|高清|重制|加强|完美|修正|测试)?(?:版|v\d[\d.]*))$",
        "",
        out,
        flags=re.IGNORECASE,
    ).strip(" -_.")
    return out


def parse_rom_identity(
    raw_name: str,
    sub_platform: str,
    folder_variant: str = "",
) -> dict[str, str]:
    """Normalize a ROM filename or Pegasus display name into master title + edition/variant metadata."""
    raw = (raw_name or "").strip()
    # Remove file extension if it looks like a ROM ext
    stem = raw
    p_tmp = Path(raw)
    if p_tmp.suffix.lower() in _ALL_DISC_OR_ROM_EXTS or p_tmp.suffix.lower() in {".zip", ".7z", ".rar"}:
        stem = p_tmp.stem

    serial = ""
    ms = _SERIAL_RE.search(stem)
    if ms:
        serial = ms.group(1).upper().replace("_", "-")

    # Collect tags from brackets before stripping
    tags = [m.group(0) for m in _BRACKET_TAG_RE.finditer(stem)]
    tags_joined = " ".join(tags).lower()

    region_bits: list[str] = []
    if any(k in tags_joined or k in stem.lower() for k in ("[简]", "(简)", "简中", "chs", "_chn", "汉化", "官中", "中文")):
        region_bits.append("简中汉化" if "官中" not in tags_joined else "官方中文")
    elif any(k in tags_joined for k in ("[繁]", "(繁)", "繁中", "cht")):
        region_bits.append("繁中汉化")
    elif any(k in tags_joined for k in ("(japan)", "[japan]", "(jp)", "[jp]")):
        region_bits.append("日版")
    elif any(k in tags_joined for k in ("(usa)", "[usa]", "(us)", "[us]")):
        region_bits.append("美版")
    elif any(k in tags_joined for k in ("(europe)", "[europe]", "(eu)", "[eu]")):
        region_bits.append("欧版")

    variant_bits: list[str] = []
    if folder_variant:
        variant_bits.append(folder_variant)
    if "刻盘版" in stem:
        variant_bits.append("刻盘版")
    elif "模拟版" in stem:
        variant_bits.append("模拟版")
    if "大字体" in stem:
        variant_bits.append("大字体")
    elif "小字体" in stem:
        variant_bits.append("小字体")
    if re.search(r"\bhd\b", stem, re.IGNORECASE) and "HD" not in " ".join(variant_bits):
        variant_bits.append("HD")
    if "loadiine" in stem.lower():
        pass

    # Strip leading numeric index (e.g. "0140_-_" or "1918 - ")
    cleaned = _LEAD_NUM_RE.sub("", stem)
    # Remove disc markers first
    cleaned = _DISC_RE.sub(" ", cleaned)

    # Bilingual case like "Tenchu San [Japan][SLPS-25234]天诛 叁" -> extract Chinese tail ONLY if head has no CJK
    # and tail is not itself a parenthetical tag like "(仅限模拟器运行)"!
    after_brackets = ""
    if "]" in cleaned:
        en_head_raw = _BRACKET_TAG_RE.sub(" ", cleaned.split("[", 1)[0]).strip(" -_.")
        tail_raw = cleaned.rsplit("]", 1)[-1].strip(" -_.")
        tail_clean = _BRACKET_TAG_RE.sub(" ", tail_raw).strip(" -_.")
        if (
            tail_clean
            and not re.search(r"[\u4e00-\u9fff]", en_head_raw)
            and re.search(r"[\u4e00-\u9fff]", tail_clean)
            and not re.match(r"^(?:版|汉化|中文|简|繁|仅限)", tail_clean)
        ):
            after_brackets = tail_clean

    # Remove all bracketed tags
    no_brackets = _BRACKET_TAG_RE.sub(" ", cleaned)
    # Remove known technical suffixes like EUR_LoadiineGX2_WiiU / _chn / (DecryptFiles)
    no_brackets = re.sub(r"\b(?:EUR|USA|JPN)[-_]?(?:Loadiine\w*|WiiU)\b", "", no_brackets, flags=re.IGNORECASE)
    no_brackets = re.sub(r"大字体|小字体", "", no_brackets)
    no_brackets = re.sub(r"\s+", " ", no_brackets).strip(" -_.")

    # Prefer clean Chinese name when both EN and CN appear (e.g. "Tenchu San 天诛 叁" -> keep clean title)
    if after_brackets:
        en_head = _BRACKET_TAG_RE.sub(" ", cleaned.split("[", 1)[0]).strip(" -_.")
        display = after_brackets
        alt_title = en_head
    else:
        display = _strip_cn_edition_suffixes(no_brackets) or no_brackets or stem
        alt_title = ""

    # Normalize spacing around underscores
    display = re.sub(r"[_]+", " ", display)
    display = re.sub(r"\s+", " ", display).strip(" -_.")
    if not display:
        display = stem

    # Canonical grouping key strips trailing "HD" / "Remastered" only if needed? Keep "HD" inside variant so
    # "The Wind Waker HD" groups with "The Wind Waker" as multi-edition!
    base_for_canon = re.sub(r"\b(?:hd|remastered|definitive\s+edition|anniversary)\b", "", display, flags=re.IGNORECASE).strip()
    canon = _canon_key(base_for_canon) or _canon_key(display)
    alt_canon = _canon_key(alt_title) if alt_title else ""

    # Build concise edition_label (e.g. "DC · 简中刻盘版", "PS2 · 日版", "FC · Hack 改版")
    ed_parts: list[str] = []
    if sub_platform:
        ed_parts.append(sub_platform)
    detail_bits = list(dict.fromkeys([*variant_bits, *region_bits]))
    if detail_bits:
        ed_parts.append(" ".join(detail_bits))
    elif sub_platform:
        ed_parts.append("原版")
    edition_label = " · ".join(ed_parts) if ed_parts else "原版"

    variant_sig = "|".join([sub_platform.lower(), ",".join(v.lower() for v in variant_bits)])
    return {
        "display_title": display,
        "alt_title": alt_title,
        "canon_key": canon,
        "alt_canon_key": alt_canon,
        "serial": serial,
        "region_tag": " / ".join(region_bits),
        "variant_tag": " / ".join(variant_bits),
        "edition_label": edition_label,
        "variant_sig": variant_sig,
    }


def get_configured_emulator_roots() -> list[str]:
    """Return user-configured emulator directories, auto-seeding detected default folders if empty."""
    settings = db.get_all_settings()
    roots = settings.get("emulator_scan_roots")
    if isinstance(roots, list) and roots:
        return [str(r).strip() for r in roots if str(r).strip()]
    detected = [p for p in _DEFAULT_ROOT_CANDIDATES if Path(p).exists()]
    if detected:
        db.update_settings({"emulator_scan_roots": detected})
    return detected


def set_configured_emulator_roots(roots: list[str]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for r in roots:
        s = str(r or "").strip().strip('"')
        if not s:
            continue
        k = s.lower()
        if k not in seen:
            seen.add(k)
            clean.append(s)
    db.update_settings({"emulator_scan_roots": clean})
    return clean


def _resolve_lnk_targets(folder: Path) -> list[dict[str, str]]:
    """Resolve all Windows `.lnk` shortcuts inside `folder` in one fast PowerShell batch."""
    lnks = list(folder.glob("*.lnk"))
    if not lnks:
        return []
    ps_script = (
        "$OutputEncoding=[System.Text.UTF8Encoding]::new($false);"
        "[Console]::OutputEncoding=$OutputEncoding;"
        "$ws=New-Object -ComObject WScript.Shell;"
        "$arr=@();"
        f"Get-ChildItem -LiteralPath '{str(folder).replace(chr(39), chr(39)*2)}' -Filter '*.lnk' | ForEach-Object {{"
        "$sc=$ws.CreateShortcut($_.FullName);"
        "$arr+=[PSCustomObject]@{Name=$_.Name;Target=$sc.TargetPath;WorkDir=$sc.WorkingDirectory}"
        "};"
        "$arr | ConvertTo-Json -Depth 3 -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=12,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed = [parsed]
        return [x for x in parsed if isinstance(x, dict) and x.get("Target")]
    except Exception:
        return []


def _copy_local_cover_to_store(src_path: Path, game_id: int) -> str:
    """Convert a local Pegasus boxFront image to WebP inside data/covers/ and return its filename."""
    try:
        if not src_path.exists() or not src_path.is_file():
            return ""
        with Image.open(src_path) as im:
            if im.mode in ("P", "LA", "RGBA"):
                im = im.convert("RGBA").convert("RGB")
            else:
                im = im.convert("RGB")
            im.thumbnail((640, 960), Image.Resampling.LANCZOS)
            fname = f"emu_{game_id}_{secrets.token_hex(3)}.webp"
            im.save(COVERS_DIR / fname, format="WEBP", quality=84)
            return fname
    except Exception:
        return ""


def _find_pegasus_cover(rom_dir: Path, rom_file_name: str, game_title: str) -> str:
    media_dir = rom_dir / "media"
    if not media_dir.exists():
        return ""
    stem = Path(rom_file_name).stem
    for cand_dir in (media_dir / stem, media_dir / game_title):
        if cand_dir.is_dir():
            for fname in ("boxFront.jpg", "boxFront.png", "boxFront.webp", "boxfront.jpg", "logo.png", "screenshot.jpg"):
                fp = cand_dir / fname
                if fp.exists():
                    return str(fp)
    return ""


def find_pegasus_frontend_exe(peg_root: Path) -> str:
    """Locate the Pegasus Frontend G executable inside a Pegasus root directory (e.g. 天马G 极速版.exe / pegasus-fe.exe)."""
    if not peg_root.is_dir():
        return ""
    bad_kw = ("unins", "update", "setup", "install", "crash", "vc_redist", "helper", "7z")
    scored: list[tuple[int, str]] = []
    try:
        for fp in peg_root.glob("*.exe"):
            if not fp.is_file():
                continue
            nl = fp.name.lower()
            if any(b in nl for b in bad_kw):
                continue
            if "天马" in fp.name:
                scored.append((0, os.path.normpath(str(fp))))
            elif nl.startswith("pegasus"):
                scored.append((1, os.path.normpath(str(fp))))
    except OSError:
        return ""
    if not scored:
        return ""
    scored.sort(key=lambda x: (x[0], len(Path(x[1]).name)))
    return scored[0][1]


def is_pegasus_root(path: Path) -> bool:
    """Return True if `path` looks like a Pegasus Frontend G root directory."""
    if not path.is_dir():
        return False
    if (path / "config" / "game_dirs.txt").is_file():
        return True
    if (path / "Roms").is_dir() and (path / "RetroArch").is_dir():
        return True
    if (path / "Roms").is_dir() and bool(find_pegasus_frontend_exe(path)):
        return True
    return False


def _strip_cli_quotes(tok: str) -> str:
    s = (tok or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1]
    return s


def parse_pegasus_launch_template(
    template: str,
    peg_root: Path,
    rom_path: Path | None = None,
) -> dict[str, Any] | None:
    """Resolve a Pegasus Frontend `launch:` / `command:` template into a verified executable + args recipe.

    Handles `{env.appdir}`, `{file.path}`, `{file.dir}`, `{file.name}`, `{file.basename}`, `{file.uri}`,
    both `/` and `\\` Windows paths, relative RetroArch `-L <core>.dll` names, and profile-based commands
    like TeknoParrot (`--profile=Ikaruga.xml`, where `append_rom=False`).
    """
    raw = str(template or "").strip()
    if not raw or len(raw) < 4:
        return None
    appdir = os.path.normpath(str(peg_root))
    uses_file_var = any(
        v in raw.lower() for v in ("{file.path}", "{file.uri}", "{file.name}", "{file.basename}", "{file.dir}")
    )

    resolved = re.sub(r"\{env\.appdir\}", lambda _m: appdir, raw, flags=re.IGNORECASE)
    rom_norm = ""
    if rom_path is not None:
        rom_norm = os.path.normpath(str(rom_path))
        rom_dir = os.path.normpath(str(rom_path.parent))
        rom_name = rom_path.name
        rom_base = rom_path.stem
        try:
            rom_uri = rom_path.resolve().as_uri()
        except Exception:
            rom_uri = rom_norm
        resolved = re.sub(r"\{file\.path\}", lambda _m: rom_norm, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.dir\}", lambda _m: rom_dir, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.name\}", lambda _m: rom_name, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.basename\}", lambda _m: rom_base, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.uri\}", lambda _m: rom_uri, resolved, flags=re.IGNORECASE)
    else:
        # Placeholder sentinel when probing collection-level template without a concrete ROM yet
        rom_norm = "__PEGASUS_FILE_PATH__"
        resolved = re.sub(r"\{file\.path\}", lambda _m: rom_norm, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.uri\}", lambda _m: rom_norm, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.dir\}", lambda _m: appdir, resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.name\}", "rom.bin", resolved, flags=re.IGNORECASE)
        resolved = re.sub(r"\{file\.basename\}", "rom", resolved, flags=re.IGNORECASE)

    # Windows double-quote-only splitter (preserves apostrophes in ROM/game names like Link's Awakening)
    tokens: list[str] = []
    cur_t: list[str] = []
    in_q = False
    idx_c = 0
    n_c = len(resolved)
    while idx_c < n_c:
        ch = resolved[idx_c]
        if ch == "\\" and idx_c + 1 < n_c and resolved[idx_c + 1] == '"':
            cur_t.append('"')
            idx_c += 2
            continue
        if ch == '"':
            in_q = not in_q
            idx_c += 1
            continue
        if ch.isspace() and not in_q:
            if cur_t:
                tokens.append("".join(cur_t))
                cur_t = []
            idx_c += 1
            continue
        cur_t.append(ch)
        idx_c += 1
    if cur_t:
        tokens.append("".join(cur_t))
    tokens = [t for t in tokens if t]
    if not tokens:
        return None

    exe_cand = os.path.normpath(tokens[0].replace("/", "\\"))
    exe_p = Path(exe_cand)
    if not exe_p.suffix.lower().endswith(".exe") or not exe_p.is_file():
        return None

    exe_norm = os.path.normpath(str(exe_p))
    exe_stem_l = exe_p.stem.lower()
    raw_args = tokens[1:]

    # Resolve RetroArch `-L <core>.dll` (both full paths with forward slashes and bare DLL filenames)
    core_stem = ""
    norm_args: list[str] = []
    i = 0
    while i < len(raw_args):
        tok = raw_args[i]
        if exe_stem_l == "retroarch" and tok in ("-L", "--libretro") and i + 1 < len(raw_args):
            core_raw = raw_args[i + 1].replace("/", "\\")
            core_p = Path(core_raw)
            if not core_p.is_file():
                alt_core = exe_p.parent / "cores" / core_p.name
                if alt_core.is_file():
                    core_p = alt_core
            if not core_p.is_file():
                return None
            core_norm = os.path.normpath(str(core_p))
            core_stem = core_p.stem.removesuffix("_libretro")
            norm_args.extend(["-L", core_norm])
            i += 2
            continue
        norm_args.append(tok)
        i += 1

    # Decide whether launch_game appends rom_path (standard emulator launch) or runs args verbatim (e.g. TeknoParrot)
    append_rom = False
    final_args = list(norm_args)
    if uses_file_var and final_args and os.path.normcase(final_args[-1].replace("/", "\\")) == os.path.normcase(rom_norm):
        final_args = final_args[:-1]
        append_rom = True
    elif not uses_file_var:
        append_rom = False
    else:
        # `{file.path}` appeared mid-argument (e.g. --rom=...); normalize slashes and pass verbatim
        append_rom = False

    if exe_stem_l == "retroarch":
        engine_label = f"RetroArch ({core_stem})" if core_stem else "RetroArch"
    elif "teknoparrot" in exe_stem_l:
        engine_label = "TeknoParrot"
    elif exe_stem_l.startswith("dolphin"):
        engine_label = "Dolphin"
    elif exe_stem_l.startswith("pcsx2"):
        engine_label = "PCSX2"
    elif exe_stem_l.startswith("duckstation"):
        engine_label = "DuckStation"
    elif exe_stem_l.startswith("ppsspp"):
        engine_label = "PPSSPP"
    elif exe_stem_l.startswith("citra") or exe_stem_l.startswith("azahar"):
        engine_label = "Citra" if exe_stem_l.startswith("citra") else "Azahar"
    elif exe_stem_l.startswith("desmume"):
        engine_label = "DeSmuME"
    elif exe_stem_l.startswith("cemu"):
        engine_label = "Cemu"
    else:
        engine_label = exe_p.stem

    return {
        "exe": exe_norm,
        "exe_name": exe_p.name.lower(),
        "args": final_args,
        "append_rom": append_rom,
        "core_stem": core_stem,
        "engine_label": engine_label,
        "uses_file_var": uses_file_var,
    }


def parse_pegasus_metadata_with_launch(meta_path: Path) -> tuple[str, str, list[dict[str, str]]]:
    """Parse a Pegasus Frontend `metadata.pegasus.txt` into `(collection_name, collection_launch, entries)`."""
    collection = ""
    collection_launch = ""
    entries: list[dict[str, str]] = []
    cur: dict[str, str] | None = None
    last_key = ""
    try:
        lines = meta_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return collection, collection_launch, entries

    for raw in lines:
        if not raw.strip():
            continue
        if raw.startswith((" ", "\t")):
            if cur is not None and last_key == "description":
                cur["description"] = (cur.get("description") or "") + "\n" + raw.strip()
            elif cur is not None and last_key == "files" and not cur.get("file"):
                cur["file"] = raw.strip()
            continue
        if ":" not in raw:
            continue
        k, v = raw.split(":", 1)
        kl = k.strip().lower()
        val = v.strip()
        if kl == "collection":
            collection = val
            last_key = kl
        elif kl in ("launch", "command"):
            if cur is None:
                if val:
                    collection_launch = val
            else:
                if val:
                    cur["launch"] = val
            last_key = kl
        elif kl == "game":
            if cur and cur.get("file"):
                if not cur.get("launch") and collection_launch:
                    cur["launch"] = collection_launch
                entries.append(cur)
            cur = {"game": val, "file": "", "developer": "", "description": "", "launch": ""}
            last_key = kl
        elif cur is not None and kl in ("file", "developer", "description", "files"):
            if kl == "files":
                if val:
                    cur["file"] = val
            else:
                cur[kl] = val
            last_key = kl
        else:
            last_key = kl
    if cur and cur.get("file"):
        if not cur.get("launch") and collection_launch:
            cur["launch"] = collection_launch
        entries.append(cur)
    return collection, collection_launch, entries


def _parse_pegasus_metadata_file(meta_path: Path) -> tuple[str, list[dict[str, str]]]:
    """Parse a Pegasus Frontend `metadata.pegasus.txt` into (collection_name, entries)."""
    collection, _col_launch, entries = parse_pegasus_metadata_with_launch(meta_path)
    return collection, entries


def _classify_pegasus_rel_path(rel_path: str) -> tuple[str, str, bool]:
    """Classify a `Roms/`-relative path into `(sub_platform, folder_variant, is_hack)`."""
    parts = [p for p in Path(rel_path.replace("\\", "/")).parts[:-1] if p]
    is_hack = any("hack" in p.lower() for p in parts)
    for part in reversed(parts):
        sub, var, _emu = classify_pegasus_folder(part)
        if sub != "Atari / 其它":
            return sub, var, is_hack
    if parts:
        sub, var, _emu = classify_pegasus_folder(parts[-1])
        return sub, var, is_hack
    return "Atari / 其它", "", is_hack


def _infer_save_subdir_platform(rel_dir_parts: tuple[str, ...]) -> str:
    """Map RetroArch core save/state subfolder names to canonical sub_platform, or '' if flat/generic."""
    if not rel_dir_parts:
        return ""
    joined = "/".join(p.lower() for p in rel_dir_parts)
    if any(k in joined for k in ("fbneo", "mame", "fba", "arcade")):
        return "街机 Arcade"
    if any(k in joined for k in ("reicast", "flycast")):
        return "DC"
    if any(k in joined for k in ("yabasanshiro", "yabause", "kronos", "saturn")):
        return "SS"
    if any(k in joined for k in ("duckstation", "swanstation", "pcsx_rearmed", "beetle_psx", "mednafen_psx")):
        return "PS1"
    if any(k in joined for k in ("pcsx2", "lrps2")):
        return "PS2"
    if "ppsspp" in joined:
        return "PSP"
    if any(k in joined for k in ("citra", "lime3ds")):
        return "3DS"
    if any(k in joined for k in ("desmume", "melonds")):
        return "NDS"
    if any(k in joined for k in ("mupen64", "parallel_n64")):
        return "N64"
    if any(k in joined for k in ("mgba", "vba", "gpsp")):
        return "GBA"
    if any(k in joined for k in ("gambatte", "sameboy", "bgb")):
        return "GB / GBC"
    if any(k in joined for k in ("snes9x", "bsnes", "mesen-s")):
        return "SFC"
    if any(k in joined for k in ("fceumm", "nestopia", "mesen")):
        return "FC"
    if any(k in joined for k in ("genesis_plus", "picodrive")):
        return "MD"
    return ""


def _merge_stat_rec(dst: dict[str, Any] | None, dur: int, cnt: int, lp_iso: str) -> dict[str, Any]:
    if not dst:
        return {
            "playtime_seconds": max(0, int(dur or 0)),
            "play_count": max(0, int(cnt or 0)),
            "last_played": lp_iso,
        }
    return {
        "playtime_seconds": int(dst["playtime_seconds"]) + max(0, int(dur or 0)),
        "play_count": int(dst["play_count"]) + max(0, int(cnt or 0)),
        "last_played": max(str(dst.get("last_played") or ""), lp_iso),
    }


def _load_pegasus_activity(peg_root: Path) -> dict[str, Any]:
    """Read Pegasus G `config/stats.db`, `config/favorites.txt`, and `RetroArch/saves|states`.

    Key guarantees:
    - Multi-drive aggregation: identical `Roms/...` relative paths from moved drives (D:/, I:/, F:/) are SUMMED.
    - Platform isolation: filename fallbacks & favorites are strictly scoped to `(sub_platform, filename_lower)` so
      same-name ROMs across consoles (e.g. Arcade `1943.zip` vs FC `1943.zip`, PS2 `076.chd` vs SS `076.chd`) never collide.
    - Save isolation: core subfolders bind to their console, DOSBox Pure pre-shipped `.save.zip`/`.pure.zip` templates
      are excluded from console matching, and flat `states/*.state` files respect `stats.db` platform ownership.
    """
    stats_by_rel: dict[str, dict[str, Any]] = {}
    stats_by_plat_fn: dict[tuple[str, str, str], dict[str, Any]] = {}
    stats_plats_by_stem: dict[str, set[str]] = {}
    stats_db = peg_root / "config" / "stats.db"
    if stats_db.exists():
        conn = None
        try:
            conn = sqlite3.connect(f"{stats_db.resolve().as_uri()}?mode=ro", uri=True)
            rows = conn.execute(
                """
                SELECT p.path, COUNT(pl.id) AS cnt, COALESCE(SUM(pl.duration), 0) AS dur, MAX(pl.start_time) AS lp
                FROM paths p
                LEFT JOIN plays pl ON pl.path_id = p.id
                GROUP BY p.id
                """
            ).fetchall()
            for rpath, cnt, dur, lp in rows:
                s = str(rpath or "").replace("\\", "/")
                lp_iso = datetime.fromtimestamp(int(lp)).strftime("%Y-%m-%d %H:%M:%S") if lp else ""
                dur_i = max(0, int(dur or 0))
                cnt_i = max(1, int(cnt or 0)) if (cnt or dur_i) else 0
                if dur_i <= 0 and cnt_i <= 0:
                    continue
                idx_r = s.lower().find("/roms/")
                if idx_r >= 0:
                    rk = s[idx_r + 6 :].lower()
                    stats_by_rel[rk] = _merge_stat_rec(stats_by_rel.get(rk), dur_i, cnt_i, lp_iso)
                    sub_p, fvar, is_hack = _classify_pegasus_rel_path(rk)
                    stem_l = Path(rk).stem.lower()
                    if stem_l:
                        stats_plats_by_stem.setdefault(stem_l, set()).add(sub_p)
                    fname = Path(rk).name.lower()
                    if fname and not is_hack:
                        pk = (sub_p, fvar.lower(), fname)
                        stats_by_plat_fn[pk] = _merge_stat_rec(stats_by_plat_fn.get(pk), dur_i, cnt_i, lp_iso)
        except Exception:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    fav_rel_keys: set[str] = set()
    fav_plat_fn: set[tuple[str, str, str]] = set()
    fav_file = peg_root / "config" / "favorites.txt"
    if fav_file.exists():
        try:
            for ln in fav_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = ln.strip().replace("\\", "/")
                if not s or s.startswith("#"):
                    continue
                idx_r = s.lower().find("roms/")
                if idx_r >= 0:
                    rk = s[idx_r + 5 :].lower()
                    fav_rel_keys.add(rk)
                    sub_p, fvar, is_hack = _classify_pegasus_rel_path(rk)
                    fname = Path(rk).name.lower()
                    if fname and not is_hack:
                        fav_plat_fn.add((sub_p, fvar.lower(), fname))
        except Exception:
            pass

    saves_by_plat_stem: dict[tuple[str, str], tuple[str, str]] = {}
    saves_flat_by_stem: dict[str, tuple[str, str]] = {}
    ra_dir = peg_root / "RetroArch"
    for sub in ("saves", "states"):
        sd = ra_dir / sub
        if not sd.exists():
            continue
        try:
            for root_d, dirnames, files in os.walk(sd):
                # Skip Dolphin / cache / shader internal trees inside RetroArch/saves
                dirnames[:] = [
                    d for d in dirnames
                    if d.lower() not in ("user", "duckstation_cache", "cache", "shaders", "config", "logs", "same_cdi")
                ]
                rel_parts = Path(root_d).relative_to(sd).parts
                core_plat = _infer_save_subdir_platform(rel_parts)
                for fn in files:
                    fn_l = fn.lower()
                    # Skip DOSBox Pure pre-shipped template zips so they never falsely match console ROMs
                    if fn_l.endswith((".save.zip", ".pure.zip")):
                        continue
                    ext = Path(fn).suffix.lower()
                    if ext in (".srm", ".sav", ".state", ".nv", ".mcr", ".eep", ".fla") or ".state" in fn_l:
                        fp = Path(root_d) / fn
                        stem = fn
                        for suf in (".state.auto", ".state", ".srm", ".sav", ".nv", ".mcr", ".eep", ".fla"):
                            if stem.lower().endswith(suf):
                                stem = stem[: -len(suf)]
                                break
                        else:
                            stem = Path(fn).stem
                        k = stem.strip().lower()
                        if not k or len(k) < 2 or k in ("backup", "mednafen_saturn_libretro_shared"):
                            continue
                        mt = datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                        if core_plat:
                            pk = (core_plat, k)
                            old = saves_by_plat_stem.get(pk)
                            if not old or mt > old[1]:
                                saves_by_plat_stem[pk] = (str(fp), mt)
                        elif not rel_parts:
                            old = saves_flat_by_stem.get(k)
                            if not old or mt > old[1]:
                                saves_flat_by_stem[k] = (str(fp), mt)
        except Exception:
            pass

    return {
        "stats_by_rel": stats_by_rel,
        "stats_by_plat_fn": stats_by_plat_fn,
        "stats_plats_by_stem": stats_plats_by_stem,
        "fav_rel_keys": fav_rel_keys,
        "fav_plat_fn": fav_plat_fn,
        "saves_by_plat_stem": saves_by_plat_stem,
        "saves_flat_by_stem": saves_flat_by_stem,
    }


def scan_pegasus_root(
    peg_root: Path,
    progress_cb: Callable[[int, str], None] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Scan a Pegasus Frontend G root.

    Returns:
        active_items: played / saved / favorited items to import directly into the main library
        catalog_items: ALL verified on-disk ROMs for the instant searchable Pegasus ROM catalog
        summary: stats dict
    """
    gd = peg_root / "config" / "game_dirs.txt"
    rom_dirs: list[Path] = []
    if gd.exists():
        for ln in gd.read_text(encoding="utf-8", errors="ignore").splitlines():
            p = Path(ln.strip())
            if p.exists() and p.is_dir():
                rom_dirs.append(p)
    if not rom_dirs and (peg_root / "Roms").is_dir():
        rom_dirs = [Path(e.path) for e in os.scandir(peg_root / "Roms") if e.is_dir()]

    activity = _load_pegasus_activity(peg_root)
    stats_by_rel: dict[str, dict[str, Any]] = activity["stats_by_rel"]
    stats_by_plat_fn: dict[tuple[str, str, str], dict[str, Any]] = activity["stats_by_plat_fn"]
    stats_plats_by_stem: dict[str, set[str]] = activity["stats_plats_by_stem"]
    fav_rel_keys: set[str] = activity["fav_rel_keys"]
    fav_plat_fn: set[tuple[str, str, str]] = activity["fav_plat_fn"]
    saves_by_plat_stem: dict[tuple[str, str], tuple[str, str]] = activity["saves_by_plat_stem"]
    saves_flat_by_stem: dict[str, tuple[str, str]] = activity["saves_flat_by_stem"]

    active_items: list[dict[str, Any]] = []
    catalog_items: list[dict[str, Any]] = []
    seen_catalog_idx: dict[tuple[str, str, str], int] = {}
    roms_base = (peg_root / "Roms").resolve()

    total_dirs = max(1, len(rom_dirs))
    for idx, rdir in enumerate(rom_dirs):
        if progress_cb and idx % 4 == 0:
            progress_cb(int(5 + idx * 45 / total_dirs), f"正在索引天马 G 目录：{rdir.name} ({idx + 1}/{total_dirs})")
        meta_path = rdir / "metadata.pegasus.txt"
        if not meta_path.exists():
            continue
        sub_plat, folder_var, emu_lbl = classify_pegasus_folder(rdir.name)
        try:
            existing_files = {e.name.lower(): e.name for e in os.scandir(rdir) if e.is_file()}
        except Exception:
            continue

        _, col_launch, entries = parse_pegasus_metadata_with_launch(meta_path)
        for ent in entries:
            fn = (ent.get("file") or "").strip()
            if not fn:
                continue
            fn_clean = fn.rstrip("\\/")
            real_fn = existing_files.get(fn_clean.lower())
            rom_fp = (rdir / real_fn) if real_fn else (rdir / fn_clean)
            if not real_fn and not rom_fp.exists():
                continue

            launch_tpl = (ent.get("launch") or col_launch or "").strip()
            parsed_launch = parse_pegasus_launch_template(launch_tpl, peg_root, rom_fp) if launch_tpl else None
            eff_emu_lbl = parsed_launch["engine_label"] if parsed_launch else emu_lbl
            eff_procs = [parsed_launch["exe_name"]] if parsed_launch else ["retroarch.exe"]

            title_raw = (ent.get("game") or Path(fn).stem).strip()
            ident = parse_rom_identity(title_raw, sub_platform=sub_plat, folder_variant=folder_var)
            # Also extract clean region from ROM filename (e.g. "(USA)" / "(Japan)")
            fn_ident = parse_rom_identity(fn, sub_platform=sub_plat, folder_variant=folder_var)
            if not ident["region_tag"] and fn_ident["region_tag"]:
                ident["region_tag"] = fn_ident["region_tag"]

            # Match Pegasus activity strictly within the same sub-platform:
            # 1. Exact `Roms/...` relative path (handles multi-drive summed history & hack folders precisely).
            # 2. Same-platform filename fallback ONLY for non-hack folders (handles Arcade curated copies like
            #    `Arcade/FBNEO ACT HOT/captcomm.zip` vs `FBNEO ACT/captcomm.zip`, while preventing cross-console leaks).
            try:
                rel_key = rom_fp.resolve().relative_to(roms_base).as_posix().lower()
            except Exception:
                rel_key = f"{rdir.name}/{fn}".lower()
            fn_low = Path(fn).name.lower()
            stem_low = Path(fn).stem.lower()
            title_low = title_raw.lower()
            is_hack_dir = "hack" in folder_var.lower() or "hack" in rdir.name.lower()

            st_rec = stats_by_rel.get(rel_key) or (None if is_hack_dir else stats_by_plat_fn.get((sub_plat, folder_var.lower(), fn_low)))
            is_fav = (rel_key in fav_rel_keys) or (not is_hack_dir and (sub_plat, folder_var.lower(), fn_low) in fav_plat_fn)

            save_hit = None
            if not is_hack_dir:
                save_hit = saves_by_plat_stem.get((sub_plat, stem_low))
                if not save_hit:
                    # Only bind a flat RetroArch save/state when stats.db does not attribute that stem exclusively to another console
                    for cand_k in (stem_low, title_low):
                        cand_sv = saves_flat_by_stem.get(cand_k)
                        if not cand_sv:
                            continue
                        owned_plats = stats_plats_by_stem.get(cand_k)
                        if not owned_plats or sub_plat in owned_plats:
                            save_hit = cand_sv
                            break

            cover_path = _find_pegasus_cover(rdir, fn, title_raw)
            pt_sec = int(st_rec["playtime_seconds"]) if st_rec else 0
            play_cnt = int(st_rec["play_count"]) if st_rec else 0
            last_played = str(st_rec["last_played"]) if st_rec else ""
            save_p = save_hit[0] if save_hit else ""
            save_t = save_hit[1] if save_hit else ""

            item = {
                "title": ident["display_title"],
                "raw_title": title_raw,
                "alt_title": fn_ident["display_title"] if fn_ident["canon_key"] != ident["canon_key"] else "",
                "canon_key": ident["canon_key"],
                "alt_canon_key": fn_ident["canon_key"] if fn_ident["canon_key"] != ident["canon_key"] else "",
                "platform": "模拟器",
                "sub_platform": sub_plat,
                "edition_label": ident["edition_label"],
                "variant_sig": ident["variant_sig"],
                "region_tag": ident["region_tag"],
                "emulator_name": eff_emu_lbl,
                "rom_path": str(rom_fp),
                "launch_template": launch_tpl,
                "cover_local_path": cover_path,
                "description": (ent.get("description") or "")[:360],
                "playtime_seconds": pt_sec,
                "play_count": play_cnt,
                "last_played": last_played or save_t,
                "save_path": save_p,
                "save_updated_at": save_t,
                "is_favorite": is_fav,
                "source_label": f"天马 G · {rdir.name}",
                "serial": fn_ident["serial"],
                "process_names": eff_procs,
                "window_keywords": [
                    k for k in dict.fromkeys(x for x in (title_raw, Path(fn_clean).stem) if x)
                    if is_safe_emulator_keyword(k)
                ][:2],
            }

            ck_dedup = (ident["canon_key"], sub_plat, ident["variant_sig"])
            prev_idx = seen_catalog_idx.get(ck_dedup)
            if prev_idx is None:
                seen_catalog_idx[ck_dedup] = len(catalog_items)
                catalog_items.append(item)
            else:
                # Keep whichever duplicate copy carries richer activity / cover
                prev_it = catalog_items[prev_idx]
                new_score = (item["playtime_seconds"], 1 if item["save_path"] else 0, 1 if item["is_favorite"] else 0, 1 if item["cover_local_path"] else 0)
                old_score = (prev_it["playtime_seconds"], 1 if prev_it["save_path"] else 0, 1 if prev_it["is_favorite"] else 0, 1 if prev_it["cover_local_path"] else 0)
                if new_score > old_score:
                    catalog_items[prev_idx] = item

            if st_rec or is_fav or save_hit:
                active_items.append(item)

    # Sort catalog: played/saved/favorited first, then sub_platform & title
    catalog_items.sort(
        key=lambda x: (
            0 if (x["playtime_seconds"] > 0 or x["save_path"] or x["is_favorite"]) else 1,
            EMULATOR_SUBPLATFORMS.index(x["sub_platform"]) if x["sub_platform"] in EMULATOR_SUBPLATFORMS else 99,
            x["title"],
        )
    )
    return active_items, catalog_items, {
        "pegasus_root": str(peg_root),
        "dirs_scanned": len(rom_dirs),
        "catalog_total": len(catalog_items),
        "active_found": len(active_items),
    }


def _scan_rom_directory_entries(
    base_dir: Path,
    sub_platform: str,
    emulator_name: str,
    process_names: list[str],
    source_label: str,
    max_items_guard: int = 500,
    _depth: int = 0,
) -> list[dict[str, Any]]:
    """Scan a standalone emulator ROM folder (handling unpacked game dirs + loose ROMs + skipping dupes/BIOS)."""
    if not base_dir.exists() or not base_dir.is_dir():
        return []
    allowed_exts = _ROM_EXTS_BY_SYSTEM.get(sub_platform, _ALL_DISC_OR_ROM_EXTS)
    raw_entries = list(os.scandir(base_dir))
    # Guard against accidental 4,000-ROM raw No-Intro dump folders flooding the library
    if len(raw_entries) > max_items_guard:
        return []

    found_dirs: dict[str, Path] = {}
    found_files: list[Path] = []
    nested_items: list[dict[str, Any]] = []
    is_disc_sys = sub_platform in _DISC_SYSTEMS
    for e in raw_entries:
        nl = e.name.lower()
        stem_l = Path(e.name).stem
        if _SKIP_DIR_PATTERNS.match(e.name) or _SKIP_FILE_PATTERNS.search(e.name) or _SKIP_FILE_PATTERNS.search(stem_l):
            continue
        if e.is_dir():
            # Generic container folders like "roms/" hold multiple games — recurse instead of naming a game "roms"!
            if nl in _CONTAINER_DIR_NAMES:
                if _depth < 1:
                    nested_items.extend(
                        _scan_rom_directory_entries(
                            Path(e.path),
                            sub_platform=sub_platform,
                            emulator_name=emulator_name,
                            process_names=process_names,
                            source_label=source_label,
                            max_items_guard=max_items_guard,
                            _depth=_depth + 1,
                        )
                    )
                continue
            # Verify folder actually holds at least one playable ROM/disc image (depth <= 2)
            has_rom = False
            best_rom: Path | None = None
            best_rank: tuple[int, int] = (-1, -1)
            try:
                for sub_e in os.scandir(e.path):
                    if sub_e.is_file():
                        sub_ext = Path(sub_e.name).suffix.lower()
                        if sub_ext not in allowed_exts:
                            continue
                        sub_stem = Path(sub_e.name).stem
                        if _SKIP_FILE_PATTERNS.search(sub_e.name) or _SKIP_FILE_PATTERNS.search(sub_stem):
                            continue
                        try:
                            f_sz = sub_e.stat().st_size
                        except Exception:
                            f_sz = 0
                        # Skip 512KB PS1/SS BIOS dumps or tiny helper .bin/.img on disc-based consoles
                        if is_disc_sys and sub_ext in (".bin", ".img") and 0 < f_sz < 1_048_576:
                            continue
                        has_rom = True
                        rank = (_DISC_EXT_PRIORITY.get(sub_ext, 20), f_sz)
                        if best_rom is None or rank > best_rank:
                            best_rom = Path(sub_e.path)
                            best_rank = rank
                    elif sub_e.is_dir() and sub_e.name.lower() in ("code", "content", "decryptfiles", "ps3_game"):
                        has_rom = True
                        best_rom = Path(e.path)
                        best_rank = (99, 0)
                        break
            except Exception:
                continue
            if has_rom:
                found_dirs[nl] = best_rom or Path(e.path)
        elif e.is_file():
            ext = Path(e.name).suffix.lower()
            if ext in allowed_exts or (sub_platform in ("PS2", "PS1", "DC", "SS") and ext in (".7z", ".zip")):
                if is_disc_sys and ext in (".bin", ".img"):
                    try:
                        if 0 < e.stat().st_size < 1_048_576:
                            continue
                    except Exception:
                        pass
                found_files.append(Path(e.path))

    # Deduplicate unpacked folder vs same-stem archive (e.g. "Sly Cooper (USA)/" + "Sly Cooper (USA).7z")
    items: list[dict[str, Any]] = list(nested_items)
    seen_stems: set[str] = {str(x.get("canon_key") or "").lower() for x in nested_items if x.get("canon_key")}

    def _emit(entry_name: str, rom_path: Path) -> None:
        eff_sub = sub_platform
        # Distinguish NGC vs Wii inside shared Dolphin directories
        if sub_platform == "Wii":
            rp_l = str(rom_path).lower()
            if rom_path.suffix.lower() == ".gcm" or any(k in rp_l for k in ("\\ngc\\", "/ngc/", "gamecube", "(gc)", "[ngc]", "[gc]")):
                eff_sub = "NGC"
        ident = parse_rom_identity(entry_name, sub_platform=eff_sub)
        disp = (ident["display_title"] or "").strip()
        if not disp or disp.lower() in _CONTAINER_DIR_NAMES or is_non_game_or_launcher(name=disp):
            return
        if re.fullmatch(r"[\(\[（【][^)\]）】]+[\)\]）】]", disp):
            return
        kw_list = [ident["display_title"]]
        if ident["alt_title"] and ident["alt_title"] not in kw_list:
            kw_list.append(ident["alt_title"])
        if ident["serial"]:
            kw_list.append(ident["serial"])
        items.append(
            {
                "title": ident["display_title"],
                "raw_title": entry_name,
                "alt_title": ident["alt_title"],
                "canon_key": ident["canon_key"],
                "alt_canon_key": ident["alt_canon_key"],
                "platform": "模拟器",
                "sub_platform": eff_sub,
                "edition_label": ident["edition_label"],
                "variant_sig": ident["variant_sig"],
                "region_tag": ident["region_tag"],
                "emulator_name": emulator_name,
                "rom_path": str(rom_path),
                "cover_local_path": "",
                "description": "",
                "playtime_seconds": 0,
                "play_count": 0,
                "last_played": "",
                "save_path": "",
                "save_updated_at": "",
                "is_favorite": False,
                "source_label": source_label,
                "serial": ident["serial"],
                "process_names": list(process_names),
                "window_keywords": [k for k in kw_list if is_safe_emulator_keyword(k)][:3],
            }
        )

    for nl, rp in sorted(found_dirs.items()):
        seen_stems.add(nl)
        dir_name = rp.parent.name if rp.is_file() and rp.parent.parent == base_dir else rp.name
        _emit(dir_name, rp)

    for fp in sorted(found_files, key=lambda x: x.name.lower()):
        st_l = fp.stem.lower()
        if st_l in seen_stems:
            continue
        # Skip raw archives if they don't look like valid standalone ROMs
        if fp.suffix.lower() in (".7z", ".zip") and sub_platform in ("PS1", "PS2", "DC", "SS"):
            # Only keep archive if not already unpacked
            if any(st_l in dk or dk in st_l for dk in seen_stems):
                continue
        seen_stems.add(st_l)
        _emit(fp.name, fp)

    return items


def _roaming_appdata_dirs(sub: str) -> list[Path]:
    dirs: list[Path] = []
    ad = os.environ.get("APPDATA", "").strip()
    if ad:
        dirs.append(Path(ad) / sub)
    fallback = Path.home() / "AppData" / "Roaming" / sub
    if fallback not in dirs:
        dirs.append(fallback)
    return dirs


def _read_duckstation_playtimes() -> dict[str, tuple[int, str]]:
    """Read DuckStation `playtime.dat` -> {serial_upper: (seconds, last_played_iso)}."""
    out: dict[str, tuple[int, str]] = {}
    for base in (Path.home() / "Documents" / "DuckStation", *_roaming_appdata_dirs("DuckStation")):
        pt = base / "playtime.dat"
        if not pt.exists():
            continue
        try:
            for ln in pt.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = ln.split()
                if len(parts) >= 3:
                    code = parts[0].strip().upper()
                    sec = int(parts[1])
                    ts = int(parts[2])
                    lp = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts > 0 else ""
                    if code and sec > 0:
                        out[code] = (sec, lp)
        except Exception:
            pass
    return out


def _read_cemu_games() -> list[dict[str, Any]]:
    """Read Cemu Wii U games & playtime from `AppData/Roaming/Cemu/settings.xml`."""
    items: list[dict[str, Any]] = []
    for base in _roaming_appdata_dirs("Cemu"):
        sxml = base / "settings.xml"
        if not sxml.exists():
            continue
        try:
            txt = sxml.read_text(encoding="utf-8", errors="ignore")
            seen_p: set[str] = set()
            for m in re.finditer(r"<Entry>([^<]+)</Entry>", txt):
                raw_p = m.group(1).strip()
                p = Path(raw_p)
                if not p.exists():
                    continue
                # Walk up from /code/xxx.rpx or /DecryptFiles to get the game folder name
                gdir = p.parent.parent if p.is_file() and p.parent.name.lower() == "code" else (p.parent if p.name.lower() == "decryptfiles" else p)
                gk = str(gdir).lower()
                if gk in seen_p:
                    continue
                seen_p.add(gk)
                ident = parse_rom_identity(gdir.name, sub_platform="Wii U")
                items.append(
                    {
                        "title": ident["display_title"],
                        "raw_title": gdir.name,
                        "alt_title": ident["alt_title"],
                        "canon_key": ident["canon_key"],
                        "alt_canon_key": ident["alt_canon_key"],
                        "platform": "模拟器",
                        "sub_platform": "Wii U",
                        "edition_label": ident["edition_label"],
                        "variant_sig": ident["variant_sig"],
                        "region_tag": ident["region_tag"],
                        "emulator_name": "Cemu",
                        "rom_path": str(p),
                        "cover_local_path": "",
                        "description": "",
                        "playtime_seconds": 0,
                        "play_count": 1,
                        "last_played": "",
                        "save_path": "",
                        "save_updated_at": "",
                        "is_favorite": False,
                        "source_label": "Cemu (Wii U)",
                        "serial": "",
                        "process_names": ["cemu.exe"],
                        "window_keywords": [ident["display_title"]],
                    }
                )
        except Exception:
            pass
    return items


def _read_xenia_games(xenia_dir: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    rec_toml = xenia_dir / "recent.toml"
    seen: set[str] = set()
    if rec_toml.exists():
        try:
            txt = rec_toml.read_text(encoding="utf-8", errors="ignore")
            blocks = re.split(r"(?m)^\[\d+\]\s*$", txt)
            for b in blocks:
                tm = re.search(r"title_name\s*=\s*['\"]([^'\"]+)['\"]", b)
                pm = re.search(r"path\s*=\s*['\"]([^'\"]+)['\"]", b)
                lm = re.search(r"last_run_time\s*=\s*(\d+)", b)
                if not tm:
                    continue
                tname = tm.group(1).strip()
                rpath = pm.group(1).strip() if pm else ""
                lp = ""
                if lm:
                    try:
                        # Xenia writes Windows FILETIME or Unix timestamp
                        val = int(lm.group(1))
                        if val > 10**12:
                            val = (val - 116444736000000000) // 10000000
                        if 10**9 < val < 2 * 10**9:
                            lp = datetime.fromtimestamp(val).strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        pass
                ident = parse_rom_identity(tname, sub_platform="Xbox / 360", folder_variant="Xbox 360")
                seen.add(ident["canon_key"])
                items.append(
                    {
                        "title": ident["display_title"],
                        "raw_title": tname,
                        "alt_title": "",
                        "canon_key": ident["canon_key"],
                        "alt_canon_key": "",
                        "platform": "模拟器",
                        "sub_platform": "Xbox / 360",
                        "edition_label": ident["edition_label"],
                        "variant_sig": ident["variant_sig"],
                        "region_tag": ident["region_tag"],
                        "emulator_name": "Xenia",
                        "rom_path": rpath,
                        "cover_local_path": "",
                        "description": "",
                        "playtime_seconds": 0,
                        "play_count": 1,
                        "last_played": lp,
                        "save_path": "",
                        "save_updated_at": "",
                        "is_favorite": False,
                        "source_label": "Xenia (Xbox 360)",
                        "serial": "",
                        "process_names": ["xenia_canary.exe", "xenia.exe"],
                        "window_keywords": [ident["display_title"]],
                    }
                )
        except Exception:
            pass
    gdir = xenia_dir / "games"
    if gdir.is_dir() and not items:
        for e in os.scandir(gdir):
            if e.is_dir():
                ident = parse_rom_identity(e.name, sub_platform="Xbox / 360", folder_variant="Xbox 360")
                if ident["canon_key"] not in seen:
                    items.append(
                        {
                            "title": ident["display_title"],
                            "raw_title": e.name,
                            "alt_title": "",
                            "canon_key": ident["canon_key"],
                            "alt_canon_key": "",
                            "platform": "模拟器",
                            "sub_platform": "Xbox / 360",
                            "edition_label": ident["edition_label"],
                            "variant_sig": ident["variant_sig"],
                            "region_tag": ident["region_tag"],
                            "emulator_name": "Xenia",
                            "rom_path": str(Path(e.path)),
                            "cover_local_path": "",
                            "description": "",
                            "playtime_seconds": 0,
                            "play_count": 0,
                            "last_played": "",
                            "save_path": "",
                            "save_updated_at": "",
                            "is_favorite": False,
                            "source_label": "Xenia (Xbox 360)",
                            "serial": "",
                            "process_names": ["xenia_canary.exe", "xenia.exe"],
                            "window_keywords": [ident["display_title"]],
                        }
                    )
    return items


def _read_retroarch_history(ra_dir: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    hp = ra_dir / "content_history.lpl"
    if not hp.exists():
        return items
    try:
        data = json.loads(hp.read_text(encoding="utf-8", errors="ignore"))
        for ent in data.get("items") or []:
            p_str = str(ent.get("path") or "").strip()
            if not p_str:
                continue
            rp = Path(p_str)
            core = str(ent.get("core_name") or ent.get("core_path") or "").lower()
            ext = rp.suffix.lower()
            parent_l = rp.parent.name.lower()
            if "md" in parent_l or ext in (".md", ".smd", ".gen") or "genesis" in core or "pico" in core:
                sub = "MD"
            elif "sfc" in parent_l or "snes" in core or ext in (".sfc", ".smc"):
                sub = "SFC"
            elif "fc" in parent_l or "nes" in core or ext == ".nes":
                sub = "FC"
            elif "gba" in core or ext == ".gba":
                sub = "GBA"
            elif "gambatte" in core or "sameboy" in core or ext in (".gb", ".gbc"):
                sub = "GB / GBC"
            elif "saturn" in core or "yabause" in core or "ss" in parent_l:
                sub = "SS"
            elif "psx" in core or "swanstation" in core or "pcsx" in core:
                sub = "PS1"
            elif "fbneo" in core or "mame" in core:
                sub = "街机 Arcade"
            else:
                sub = "Atari / 其它"
            lbl = str(ent.get("label") or "").strip() or rp.stem
            # Skip cryptic pure-number filenames like "167.smd" or "076.chd"
            if re.match(r"^\d+$", lbl) or (not ent.get("label") and re.match(r"^\d+$", rp.stem)):
                continue
            ident = parse_rom_identity(lbl, sub_platform=sub)
            items.append(
                {
                    "title": ident["display_title"],
                    "raw_title": lbl,
                    "alt_title": ident["alt_title"],
                    "canon_key": ident["canon_key"],
                    "alt_canon_key": ident["alt_canon_key"],
                    "platform": "模拟器",
                    "sub_platform": sub,
                    "edition_label": ident["edition_label"],
                    "variant_sig": ident["variant_sig"],
                    "region_tag": ident["region_tag"],
                    "emulator_name": "RetroArch",
                    "rom_path": p_str,
                    "cover_local_path": "",
                    "description": "",
                    "playtime_seconds": 0,
                    "play_count": 1,
                    "last_played": "",
                    "save_path": "",
                    "save_updated_at": "",
                    "is_favorite": False,
                    "source_label": "RetroArch 游玩历史",
                    "serial": ident["serial"],
                    "process_names": ["retroarch.exe"],
                    "window_keywords": [rp.stem, ident["display_title"]],
                }
            )
    except Exception:
        pass
    return items


def scan_standalone_emulators_root(
    root: Path,
    progress_cb: Callable[[int, str], None] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan a shortcut folder (like `Desktop/模拟器`) or direct standalone emulator/ROM folder."""
    items: list[dict[str, Any]] = []
    reports: list[dict[str, Any]] = []
    lnks = _resolve_lnk_targets(root)
    if not lnks:
        # Maybe the user added a direct ROM folder (e.g. F:\games\psp) -> classify by folder name
        sub, var, emu = classify_pegasus_folder(root.name)
        found = _scan_rom_directory_entries(root, sub, emu, [], f"本地目录 · {root.name}")
        return found, [{"source": root.name, "sub_platform": sub, "found": len(found)}]

    scanned_dirs: set[str] = set()

    def _add_rom_dir(path_str: str, sub: str, emu: str, procs: list[str], src_lbl: str) -> int:
        p = Path(path_str)
        if not p.exists() or not p.is_dir():
            return 0
        key = f"{str(p.resolve()).lower()}|{sub}"
        if key in scanned_dirs:
            return 0
        scanned_dirs.add(key)
        found = _scan_rom_directory_entries(p, sub, emu, procs, src_lbl)
        items.extend(found)
        return len(found)

    ds_playtimes = _read_duckstation_playtimes()

    for idx, lnk in enumerate(lnks):
        target = Path(lnk["Target"])
        exe_l = target.name.lower()
        tdir = target.parent
        if progress_cb:
            progress_cb(int(52 + idx * 25 / max(1, len(lnks))), f"正在解析独立模拟器：{lnk['Name']}")

        # 1. DuckStation (PS1)
        if "duckstation" in exe_l:
            rom_dirs: list[Path] = []
            for ds_cfg_dir in (Path.home() / "Documents" / "DuckStation", *_roaming_appdata_dirs("DuckStation"), tdir):
                ini = ds_cfg_dir / "settings.ini"
                if ini.exists():
                    for line in ini.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if line.strip().startswith("RecursivePaths"):
                            val = line.split("=", 1)[1].strip()
                            if val and Path(val).is_dir():
                                rom_dirs.append(Path(val))
            if not rom_dirs and tdir.parent.is_dir():
                rom_dirs.append(tdir.parent)
            cnt = 0
            for rd in rom_dirs:
                found = _scan_rom_directory_entries(
                    rd, "PS1", "DuckStation",
                    ["duckstation-qt-x64-releaseltcg.exe", "duckstation-qt-x64-release.exe"],
                    "DuckStation (PS1)",
                )
                for it in found:
                    if it["serial"] and it["serial"] in ds_playtimes:
                        it["playtime_seconds"], it["last_played"] = ds_playtimes[it["serial"]]
                        it["play_count"] = max(1, it["play_count"])
                items.extend(found)
                cnt += len(found)
                scanned_dirs.add(f"{str(rd.resolve()).lower()}|PS1")
            reports.append({"source": "DuckStation (PS1)", "sub_platform": "PS1", "found": cnt})

        # 2. PCSX2 (PS2)
        elif "pcsx2" in exe_l:
            rom_dirs = []
            ini = tdir / "inis" / "PCSX2.ini"
            if ini.exists():
                for line in ini.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.strip().startswith("RecursivePaths"):
                        val = line.split("=", 1)[1].strip()
                        if val and Path(val).is_dir():
                            rom_dirs.append(Path(val))
            if not rom_dirs and tdir.parent.is_dir():
                rom_dirs.append(tdir.parent)
            cnt = sum(
                _add_rom_dir(
                    str(rd), "PS2", "PCSX2",
                    ["pcsx2-qtx64-avx2.exe", "pcsx2-qtx64.exe", "pcsx2x64.exe", "pcsx2.exe"],
                    "PCSX2 (PS2)",
                )
                for rd in rom_dirs
            )
            reports.append({"source": "PCSX2 (PS2)", "sub_platform": "PS2", "found": cnt})

        # 3. Flycast (DC)
        elif "flycast" in exe_l:
            cnt = _add_rom_dir(str(tdir), "DC", "Flycast", ["flycast.exe"], "Flycast (DC)")
            reports.append({"source": "Flycast (DC)", "sub_platform": "DC", "found": cnt})

        # 4. Dolphin (NGC / Wii)
        elif "dolphin" in exe_l:
            rom_dirs = []
            for d_cfg in (
                tdir / "User" / "Config" / "Dolphin.ini",
                Path.home() / "Documents" / "Dolphin Emulator" / "Config" / "Dolphin.ini",
                *(p / "Config" / "Dolphin.ini" for p in _roaming_appdata_dirs("Dolphin Emulator")),
            ):
                if d_cfg.exists():
                    for line in d_cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if re.match(r"^\s*ISOPath\d+\s*=", line):
                            val = line.split("=", 1)[1].strip()
                            if val and Path(val).is_dir():
                                rom_dirs.append(Path(val))
            if (tdir.parent / "roms").is_dir():
                rom_dirs.append(tdir.parent / "roms")
            cnt = 0
            for rd in rom_dirs:
                sub_roms = [rd]
                if (rd / "roms").is_dir():
                    sub_roms.append(rd / "roms")
                for sr in sub_roms:
                    cnt += _add_rom_dir(str(sr), "Wii", "Dolphin", ["dolphin.exe"], "Dolphin (NGC/Wii)")
            reports.append({"source": "Dolphin (NGC/Wii)", "sub_platform": "Wii", "found": cnt})

        # 5. Cemu (Wii U)
        elif "cemu" in exe_l:
            cemu_items = _read_cemu_games()
            items.extend(cemu_items)
            cnt = len(cemu_items)
            if (tdir.parent / "games").is_dir():
                cnt += _add_rom_dir(str(tdir.parent / "games"), "Wii U", "Cemu", ["cemu.exe"], "Cemu (Wii U)")
            reports.append({"source": "Cemu (Wii U)", "sub_platform": "Wii U", "found": cnt})

        # 6. Xenia (Xbox 360)
        elif "xenia" in exe_l:
            x_items = _read_xenia_games(tdir)
            items.extend(x_items)
            reports.append({"source": "Xenia (Xbox 360)", "sub_platform": "Xbox / 360", "found": len(x_items)})

        # 7. MedSat / BizHawk (SS)
        elif "medsat" in exe_l or "emuhawk" in exe_l:
            ss_dir = tdir.parent if tdir.parent.name.lower() == "ss" else (tdir.parent.parent if tdir.parent.parent.name.lower() == "ss" else tdir)
            cnt = _add_rom_dir(str(ss_dir), "SS", "BizHawk / MedSat", ["emuhawk.exe", "medsat.exe"], "Saturn 模拟器 (SS)")
            reports.append({"source": "Saturn 模拟器 (SS)", "sub_platform": "SS", "found": cnt})

        # 8. BGB / SameBoy (GB / GBC)
        elif "bgb" in exe_l or "sameboy" in exe_l:
            gb_dir = tdir.parent if tdir.parent.name.lower() in ("gb", "gbc") else tdir
            cnt = _add_rom_dir(str(gb_dir), "GB / GBC", "BGB / SameBoy", ["sameboy.exe", "bgb64.exe", "bgb.exe"], "GB/GBC 模拟器")
            reports.append({"source": "GB/GBC 模拟器", "sub_platform": "GB / GBC", "found": cnt})

        # 9. Standalone RetroArch
        elif "retroarch" in exe_l:
            ra_items = _read_retroarch_history(tdir)
            items.extend(ra_items)
            reports.append({"source": "独立 RetroArch", "sub_platform": "多平台", "found": len(ra_items)})

    if reports:
        # Collapse duplicate zero-count reports from twin shortcuts (e.g. pcsx2 Qt + old pcsx2, bgb + sameboy)
        merged_reps: dict[str, dict[str, Any]] = {}
        for r in reports:
            k = r["source"]
            if k not in merged_reps:
                merged_reps[k] = dict(r)
            else:
                merged_reps[k]["found"] = int(merged_reps[k].get("found") or 0) + int(r.get("found") or 0)
        reports = list(merged_reps.values())
    return items, reports


def _deduplicate_scanned_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Level-1 Deduplication: collapse duplicate downloads & multi-disc entries into one edition record."""
    by_slot: dict[tuple[str, str], dict[str, Any]] = {}
    for it in items:
        key = (it["canon_key"], it["variant_sig"])
        if not it["canon_key"]:
            continue
        cur = by_slot.get(key)
        if cur is None:
            by_slot[key] = dict(it)
            continue
        # Merge duplicate downloads: keep best playtime, save, cover, and prefer Chinese display title
        cur["playtime_seconds"] = max(int(cur.get("playtime_seconds") or 0), int(it.get("playtime_seconds") or 0))
        cur["play_count"] = max(int(cur.get("play_count") or 0), int(it.get("play_count") or 0))
        cur["last_played"] = max(str(cur.get("last_played") or ""), str(it.get("last_played") or ""))
        if not cur.get("save_path") and it.get("save_path"):
            cur["save_path"] = it["save_path"]
            cur["save_updated_at"] = it.get("save_updated_at") or ""
        if not cur.get("cover_local_path") and it.get("cover_local_path"):
            cur["cover_local_path"] = it["cover_local_path"]
        if not cur.get("description") and it.get("description"):
            cur["description"] = it["description"]
        if not cur.get("serial") and it.get("serial"):
            cur["serial"] = it["serial"]
        # Prefer Chinese display title over pure ASCII when deduplicating same edition
        if not re.search(r"[\u4e00-\u9fff]", cur["title"]) and re.search(r"[\u4e00-\u9fff]", it["title"]):
            cur["alt_title"] = cur["title"]
            cur["title"] = it["title"]
        # Union process_names and window_keywords
        for p in it.get("process_names") or []:
            if p not in cur["process_names"]:
                cur["process_names"].append(p)
        for kw in it.get("window_keywords") or []:
            if kw and kw not in cur["window_keywords"]:
                cur["window_keywords"].append(kw)
    return list(by_slot.values())


_PEGASUS_CAT_LOCK = threading.Lock()
_PEGASUS_CAT_CACHE: tuple[tuple[int, int], dict[str, Any]] | None = None


def _save_pegasus_catalog(catalog_items: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    global _PEGASUS_CAT_CACHE
    payload = {
        "updated_at": db.now_iso(),
        "meta": meta,
        "count": len(catalog_items),
        "items": [
            {
                "id": f"peg_{idx}",
                "title": it["title"],
                "raw_title": it["raw_title"],
                "alt_title": it.get("alt_title") or "",
                "canon_key": it["canon_key"],
                "sub_platform": it["sub_platform"],
                "edition_label": it["edition_label"],
                "region_tag": it.get("region_tag") or "",
                "emulator_name": it.get("emulator_name") or "",
                "rom_path": it["rom_path"],
                "launch_template": it.get("launch_template") or "",
                "cover_local_path": it.get("cover_local_path") or "",
                "description": it.get("description") or "",
                "playtime_seconds": int(it.get("playtime_seconds") or 0),
                "play_count": int(it.get("play_count") or 0),
                "last_played": it.get("last_played") or "",
                "save_path": it.get("save_path") or "",
                "save_updated_at": it.get("save_updated_at") or "",
                "is_favorite": bool(it.get("is_favorite")),
                "source_label": it.get("source_label") or "",
            }
            for idx, it in enumerate(catalog_items)
        ],
    }
    PEGASUS_CATALOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_f = PEGASUS_CATALOG_FILE.with_name(
        f".{PEGASUS_CATALOG_FILE.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        tmp_f.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_f, PEGASUS_CATALOG_FILE)
    finally:
        if tmp_f.exists():
            try:
                tmp_f.unlink()
            except Exception:
                pass
    try:
        st = PEGASUS_CATALOG_FILE.stat()
        with _PEGASUS_CAT_LOCK:
            _PEGASUS_CAT_CACHE = ((st.st_mtime_ns, st.st_size), payload)
    except Exception:
        with _PEGASUS_CAT_LOCK:
            _PEGASUS_CAT_CACHE = None


def load_pegasus_catalog() -> dict[str, Any]:
    global _PEGASUS_CAT_CACHE
    if not PEGASUS_CATALOG_FILE.exists():
        return {"updated_at": "", "meta": {}, "count": 0, "items": []}
    try:
        st = PEGASUS_CATALOG_FILE.stat()
        sig = (st.st_mtime_ns, st.st_size)
        with _PEGASUS_CAT_LOCK:
            if _PEGASUS_CAT_CACHE is not None and _PEGASUS_CAT_CACHE[0] == sig:
                return _PEGASUS_CAT_CACHE[1]
        data = json.loads(PEGASUS_CATALOG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            with _PEGASUS_CAT_LOCK:
                _PEGASUS_CAT_CACHE = (sig, data)
            return data
        return {"updated_at": "", "meta": {}, "count": 0, "items": []}
    except Exception:
        return {"updated_at": "", "meta": {}, "count": 0, "items": []}


def query_pegasus_catalog(
    sub_platform: str = "",
    q: str = "",
    only_played: bool = False,
    page: int = 1,
    page_size: int = 48,
) -> dict[str, Any]:
    cat = load_pegasus_catalog()
    all_items = cat.get("items") or []

    # Build sub-platform summary counts across entire catalog
    sub_counts: dict[str, int] = {}
    for it in all_items:
        sp = it.get("sub_platform") or "Atari / 其它"
        sub_counts[sp] = sub_counts.get(sp, 0) + 1

    # Check which ROMs are already imported into the main library
    existing_roms: set[str] = set()
    for g in db.list_games():
        for ed in g.get("editions") or []:
            if ed.get("rom_path"):
                existing_roms.add(ed["rom_path"].lower())

    ql = (q or "").strip().lower()
    filtered = []
    for it in all_items:
        if sub_platform and it.get("sub_platform") != sub_platform:
            continue
        if only_played and not (it.get("playtime_seconds") or it.get("save_path") or it.get("is_favorite")):
            continue
        if ql:
            hay = f"{it.get('title','')} {it.get('raw_title','')} {it.get('alt_title','')} {it.get('sub_platform','')}".lower()
            if ql not in hay:
                continue
        filtered.append(it)

    total = len(filtered)
    p = max(1, int(page))
    ps = max(12, min(120, int(page_size)))
    start = (p - 1) * ps
    page_items = []
    for it in filtered[start : start + ps]:
        row = dict(it)
        row["in_library"] = (it.get("rom_path") or "").lower() in existing_roms
        page_items.append(row)

    ordered_subs = [
        {"sub_platform": sp, "count": sub_counts[sp]}
        for sp in EMULATOR_SUBPLATFORMS
        if sp in sub_counts
    ]
    for sp, cnt in sub_counts.items():
        if sp not in EMULATOR_SUBPLATFORMS:
            ordered_subs.append({"sub_platform": sp, "count": cnt})

    return {
        "updated_at": cat.get("updated_at") or "",
        "catalog_total": len(all_items),
        "total": total,
        "page": p,
        "page_size": ps,
        "sub_platforms": ordered_subs,
        "items": page_items,
    }


def _import_item_into_library(
    item: dict[str, Any],
    existing_by_canon: dict[str, dict[str, Any]],
    fetch_fresh: bool = False,
) -> tuple[dict[str, Any], bool, bool]:
    """Attach one scanned emulator item to an existing master game (as an edition) or create a new master game.

    Returns (game_dict, created_new_game, created_or_updated_edition).
    """
    ck = item.get("canon_key") or _canon_key(item.get("title") or "")
    alt_ck = item.get("alt_canon_key") or ""
    target = existing_by_canon.get(ck) or (existing_by_canon.get(alt_ck) if alt_ck else None)
    created_game = False

    if target is None:
        # Use atomic find_or_create_game so concurrent scans/imports can NEVER create duplicate game rows
        status = "playing" if (item.get("playtime_seconds") or item.get("save_path") or item.get("play_count")) else "wishlist"
        g_data = {
            "name": item["title"],
            "en_name": item.get("en_name") or "",
            "aliases": item.get("aliases") or [],
            "genres": item.get("genres") or [],
            "release_year": item.get("release_year"),
            "platform": "模拟器",
            "sub_platform": item.get("sub_platform") or "",
            "status": status,
            "process_names": item.get("process_names") or [],
            "window_keywords": [
                k for k in (item.get("window_keywords") or [item["title"]]) if is_safe_emulator_keyword(k)
            ] or ([item["title"]] if is_safe_emulator_keyword(item["title"]) else []),
            "auto_capture": True,
            "notes": item.get("description") or f"由模拟器目录扫描导入（{item.get('source_label') or item.get('emulator_name') or '模拟器'}）",
        }
        target, created_game = db.find_or_create_game(g_data)
        if ck:
            existing_by_canon[ck] = target
        if alt_ck and alt_ck not in existing_by_canon:
            existing_by_canon[alt_ck] = target
    else:
        # Merge tracking process_names & window_keywords so live auto-tracker recognizes this emulator edition too!
        cur_procs = list(target.get("process_names") or [])
        cur_kws = list(target.get("window_keywords") or [])
        changed = False
        for p in item.get("process_names") or []:
            if p and p.lower() not in [x.lower() for x in cur_procs]:
                cur_procs.append(p.lower())
                changed = True
        for kw in item.get("window_keywords") or []:
            if kw and is_safe_emulator_keyword(kw) and kw.lower() not in [x.lower() for x in cur_kws]:
                cur_kws.append(kw)
                changed = True
        patch: dict[str, Any] = {}
        if changed:
            patch["process_names"] = cur_procs
            patch["window_keywords"] = cur_kws
        if not target.get("sub_platform") and target.get("platform") == "模拟器" and item.get("sub_platform"):
            patch["sub_platform"] = item["sub_platform"]
        if patch:
            target = db.update_game(target["id"], patch) or target

    # Enrich multilingual search aliases / en_name / genres / release_year when AI smart scan provided them
    if item.get("aliases"):
        try:
            db.add_game_aliases(int(target["id"]), item["aliases"])
        except Exception:
            pass
    if item.get("en_name") and not target.get("en_name"):
        try:
            db.update_game_rating_meta(int(target["id"]), {"en_name": item["en_name"]})
        except Exception:
            pass
    tag_meta_kwargs: dict[str, Any] = {}
    if item.get("genres") and not (target.get("genres") or []):
        tag_meta_kwargs["genres"] = item["genres"]
    if item.get("release_year") and not target.get("release_year"):
        tag_meta_kwargs["release_year"] = item["release_year"]
    if tag_meta_kwargs:
        try:
            db.update_game_tags(int(target["id"]), **tag_meta_kwargs)
        except Exception:
            pass

    # Ensure an existing non-emulator master game (e.g. Steam / Switch) also gets an edition row for itself
    # before attaching a new emulator edition, so both versions show independent progress side-by-side!
    if not target.get("editions") and target.get("platform") != "模拟器":
        db.upsert_game_edition(
            target["id"],
            {
                "edition_label": f"{target.get('platform') or '主平台'} 原版",
                "platform": target.get("platform") or "Windows",
                "sub_platform": target.get("sub_platform") or "",
                "status": target.get("status") or "playing",
                "playtime_seconds": int(target.get("total_seconds") or 0),
                "play_count": int(target.get("session_count") or 0),
                "last_played": target.get("last_played_at") or "",
                "source_label": target.get("playtime_source") or target.get("platform") or "",
            },
        )
        target = db.get_game(int(target["id"])) or target
        if ck:
            existing_by_canon[ck] = target
        if alt_ck:
            existing_by_canon[alt_ck] = target

    # Copy Pegasus local boxart cover offline if game has no cover yet
    cov_src = item.get("cover_local_path") or ""
    if cov_src and not target.get("cover_path"):
        saved_cov = _copy_local_cover_to_store(Path(cov_src), int(target["id"]))
        if saved_cov:
            target = db.update_game(int(target["id"]), {"cover_path": saved_cov, "cover_source": "local"}) or target
            if ck:
                existing_by_canon[ck] = target
            if alt_ck:
                existing_by_canon[alt_ck] = target

    ed_status = "playing" if (item.get("playtime_seconds") or item.get("save_path") or item.get("play_count")) else "wishlist"
    db.upsert_game_edition(
        int(target["id"]),
        {
            "edition_label": item.get("edition_label") or f"{item.get('sub_platform') or '模拟器'} 版",
            "platform": "模拟器",
            "sub_platform": item.get("sub_platform") or "",
            "emulator_name": item.get("emulator_name") or "",
            "rom_path": item.get("rom_path") or "",
            "region_tag": item.get("region_tag") or "",
            "status": ed_status,
            "playtime_seconds": int(item.get("playtime_seconds") or 0),
            "play_count": int(item.get("play_count") or 0),
            "last_played": item.get("last_played") or "",
            "save_path": item.get("save_path") or "",
            "save_updated_at": item.get("save_updated_at") or "",
            "source_label": item.get("source_label") or "",
        },
    )
    return (db.get_game(int(target["id"])) or target) if fetch_fresh else target, created_game, True


def import_catalog_items(catalog_ids: list[str]) -> dict[str, Any]:
    """One-click import selected entries from the built-in Pegasus ROM Catalog into the main library."""
    cat = load_pegasus_catalog()
    by_id = {it["id"]: it for it in (cat.get("items") or []) if it.get("id")}
    existing_by_canon: dict[str, dict[str, Any]] = {}
    for g in db.list_games():
        ck = _canon_key(g["name"])
        if ck:
            existing_by_canon[ck] = g

    created_games = 0
    attached_editions = 0
    imported_games: list[dict[str, Any]] = []
    peg_root_str = str((cat.get("meta") or {}).get("pegasus_root") or "").strip()
    peg_root_p = Path(peg_root_str) if peg_root_str else None
    for cid in catalog_ids:
        it = by_id.get(cid)
        if not it:
            continue
        it_full = dict(it)
        rp_str = str(it.get("rom_path") or "")
        ltpl = str(it.get("launch_template") or "")
        parsed_l = (
            parse_pegasus_launch_template(ltpl, peg_root_p, Path(rp_str))
            if (ltpl and peg_root_p and rp_str)
            else None
        )
        it_full["process_names"] = [parsed_l["exe_name"]] if parsed_l else ["retroarch.exe"]
        it_full["window_keywords"] = [
            k for k in dict.fromkeys(x for x in (it.get("title") or "", Path(rp_str).stem) if x)
            if is_safe_emulator_keyword(k)
        ][:2]
        g, is_new, _ = _import_item_into_library(it_full, existing_by_canon, fetch_fresh=True)
        if is_new:
            created_games += 1
        else:
            attached_editions += 1
        imported_games.append(g)
    return {
        "ok": True,
        "created_games": created_games,
        "attached_editions": attached_editions,
        "games": imported_games,
    }


def scan_emulator_libraries(
    roots: list[str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    use_ai: bool = False,
    workers: int = 8,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Run tiered scan across configured Pegasus G & standalone emulator directories (serialized by lock)."""
    with _EMU_SCAN_LOCK:
        return _scan_emulator_libraries_locked(
            roots=roots,
            progress_cb=progress_cb,
            use_ai=use_ai,
            workers=workers,
            cancel_event=cancel_event,
        )


def _scan_emulator_libraries_locked(
    roots: list[str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    use_ai: bool = False,
    workers: int = 8,
    cancel_event: Any = None,
) -> dict[str, Any]:
    def _rep(pct: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    scan_roots = roots if roots is not None else get_configured_emulator_roots()
    if not scan_roots:
        return {"ok": False, "error": "未配置任何模拟器目录"}

    all_import_items: list[dict[str, Any]] = []
    all_catalog_items: list[dict[str, Any]] = []
    source_reports: list[dict[str, Any]] = []
    pegasus_meta: dict[str, Any] = {}

    for r_str in scan_roots:
        rp = Path(str(r_str).strip().strip('"'))
        if not rp.exists() or not rp.is_dir():
            source_reports.append({"source": str(rp), "sub_platform": "-", "found": 0, "error": "目录不存在"})
            continue

        # Detect Pegasus Frontend G root
        if is_pegasus_root(rp):
            _rep(5, f"正在扫描天马 G 前端目录：{rp.name}...")
            active_items, cat_items, pmeta = scan_pegasus_root(rp, progress_cb=_rep)
            all_import_items.extend(active_items)
            all_catalog_items.extend(cat_items)
            pegasus_meta = pmeta
            source_reports.append(
                {
                    "source": f"天马 G（已玩/有存档/收藏）",
                    "sub_platform": "多平台",
                    "found": len(active_items),
                    "catalog_total": len(cat_items),
                }
            )
        else:
            _rep(50, f"正在扫描独立模拟器目录：{rp.name}...")
            s_items, s_reps = scan_standalone_emulators_root(rp, progress_cb=_rep)
            all_import_items.extend(s_items)
            source_reports.extend(s_reps)

    if all_catalog_items:
        _rep(78, f"正在保存天马 ROM 图鉴索引（{len(all_catalog_items)} 款去重 ROM）...")
        _save_pegasus_catalog(all_catalog_items, pegasus_meta)

    _rep(74, f"正在对 {len(all_import_items)} 条记录执行重复资源去重与多版本聚合...")
    deduped = _deduplicate_scanned_items(all_import_items)
    duplicates_collapsed = max(0, len(all_import_items) - len(deduped))

    ai_stats = {"cleaned": 0, "filtered": 0}
    if use_ai and deduped:
        from app import ai_service
        _rep(76, f"AI 智能识别清洗 {len(deduped)} 款模拟器游戏（{workers}路并发）...")
        deduped, ai_stats = ai_service.ai_clean_emulator_items(
            deduped,
            workers=workers,
            progress_cb=lambda p, d: _rep(int(76 + p * 0.14), d),
            cancel_event=cancel_event,
        )

    existing_by_canon: dict[str, dict[str, Any]] = {}
    for g in db.list_games():
        ck = _canon_key(g["name"])
        if ck:
            existing_by_canon[ck] = g

    created_games = 0
    merged_multi_editions = 0
    total_editions_synced = 0
    n_dedup = max(1, len(deduped))
    for i, it in enumerate(deduped):
        if cancel_event and cancel_event.is_set():
            from app.task_manager import TaskCancelledError
            raise TaskCancelledError("任务已被用户撤销")
        if i % 15 == 0:
            _rep(int(90 + i * 9 / n_dedup), f"正在写入游戏库与独立版本进度 ({i + 1}/{n_dedup})...")
        _, is_new, _ = _import_item_into_library(it, existing_by_canon)
        total_editions_synced += 1
        if is_new:
            created_games += 1
        else:
            merged_multi_editions += 1

    cat_hint = f" · 图鉴收录 {len(all_catalog_items)} 款" if all_catalog_items else ""
    ai_hint = ""
    if use_ai:
        if ai_stats.get("skipped_no_key"):
            ai_hint = " · 未配置 AI Key（已按常规扫描）"
        else:
            ai_hint = f" · AI 规范 {ai_stats.get('cleaned', 0)} 款" + (f"/过滤 {ai_stats.get('filtered', 0)} 项非游戏" if ai_stats.get("filtered") else "")
    summary = (
        f"新增 {created_games} 款主游戏 · 聚合 {merged_multi_editions} 个多版本 · "
        f"去重 {duplicates_collapsed} 项重复资源{ai_hint}{cat_hint}"
    )
    _rep(100, summary)
    return {
        "ok": True,
        "roots": scan_roots,
        "raw_found": len(all_import_items),
        "deduped_editions": total_editions_synced,
        "duplicates_collapsed": duplicates_collapsed,
        "created_games": created_games,
        "merged_multi_editions": merged_multi_editions,
        "catalog_total": len(all_catalog_items),
        "ai_stats": ai_stats,
        "source_reports": source_reports,
        "summary_text": summary,
    }


def is_safe_emulator_keyword(kw: str) -> bool:
    """Reject pure-numeric short ROM stems ('1', '001', '192', '22') and 1-2 char ASCII strings that
    falsely match emulator window titles like 'RetroArch Beetle Saturn 1.29.0'."""
    s = str(kw or "").strip()
    if not s:
        return False
    compact = re.sub(r"[\s_\-]+", "", s)
    if not compact:
        return False
    # Pure digits of length <= 3 (e.g. '1', '22', '001', '192') always collide with emulator versions / FPS
    if compact.isdigit() and len(compact) <= 3:
        return False
    # Allow CJK titles of length >= 2 (e.g. '斑鸠', '名将', '上海'), require >= 3 chars for pure ASCII
    has_cjk = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", compact))
    if has_cjk:
        return len(compact) >= 2
    return len(compact) >= 3


def record_pegasus_playtime(
    pegasus_root: str,
    rom_path: str,
    start_ts: int,
    duration_seconds: int,
) -> bool:
    """Write a completed direct-launched Pegasus G session back into `<pegasus_root>/config/stats.db`
    so Pegasus Frontend G's own play count and play time stay in sync with GameChronicle.

    Only called when GameChronicle itself direct-launched the emulator via a Pegasus recipe (never when
    launched from inside Pegasus Frontend G, which already writes its own stats.db entry).
    """
    if not pegasus_root or not rom_path or int(duration_seconds or 0) < 1:
        return False
    stats_db = Path(pegasus_root) / "config" / "stats.db"
    if not stats_db.is_file():
        return False
    peg_path = os.path.normpath(str(rom_path)).replace("\\", "/")
    try:
        conn = sqlite3.connect(str(stats_db), timeout=3.0)
        try:
            # Note: leave PRAGMA foreign_keys OFF (default) because upstream Pegasus stats.db DDL
            # has `path_id REFERENCES plays(id)` rather than `paths(id)`.
            cur = conn.execute("SELECT id FROM paths WHERE LOWER(path) = LOWER(?) LIMIT 1", (peg_path,))
            row = cur.fetchone()
            if row is not None:
                path_id = int(row[0])
            else:
                cur2 = conn.execute("INSERT INTO paths(path) VALUES (?)", (peg_path,))
                path_id = int(cur2.lastrowid)
            conn.execute(
                "INSERT INTO plays(path_id, start_time, duration) VALUES (?, ?, ?)",
                (path_id, int(start_ts), int(duration_seconds)),
            )
            conn.commit()
            return True
        finally:
            conn.close()
    except Exception:
        return False
