"""Multi-Platform Game Data Calibration Engine (Scheme B: Local + Cloud APIs).

Calibrates authoritative playtime, achievements/trophies (including rare & platinum),
release years, genres, and last-played timestamps WITHOUT fabricating fake daily sessions:

Local Zero-Config Connectors:
1. `steam_local`  — Real-time Steam `userdata/<uid>/config/localconfig.vdf` (exact minutes & last played).
2. `gog_local`    — Read-only GOG Galaxy 2.0 `galaxy-2.0.db` (GOG/Steam/PSN/Epic/Xbox/Ubisoft/EA
                    metadata: release year, genres, achievements, rarity & non-Steam playtimes).
3. `steam_meta`   — Free Steam Store `appdetails` metadata enricher (fills missing release years & genres).

Online Real-Time Connectors (credentials stored strictly in local SQLite):
4. `steam_api`    — Official Steam Web API (cloud playtime + live achievements + global rarity).
5. `psn`          — Official PlayStation Network API via `npsso` cookie (PS4/PS5 exact playtime + trophies + Platinum).
6. `xbox`         — Xbox Live / PC Game Pass via OpenXBL (`xbl.io`) API Key (achievements + playtime stats).
7. `exophase`     — Public Exophase multi-platform aggregator profile (PSN / Xbox / Steam / GOG / Epic / Switch).
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from app import config, db, steam_import
from app.config import DATA_DIR, is_demo_or_trial_game, is_non_game_or_launcher

STEAM_META_CACHE_FILE = DATA_DIR / "steam_meta_cache.json"
CATALOG_CACHE_FILE = DATA_DIR / "platform_catalog_cache.json"
EPIC_META_CACHE_FILE = DATA_DIR / "epic_meta_cache.json"
GOG_GALAXY_DB_PATH = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "GOG.com" / "Galaxy" / "storage" / "galaxy-2.0.db"
_STEAMID64_BASE = 76561197960265728
_UA = "GameChronicle/1.0 (https://github.com/ZeldaBreath/GameChronicle)"

_GOG_PLATFORM_MAP = {
    "steam": "Steam",
    "psn": "PlayStation",
    "epic": "Epic Games",
    "gog": "GOG",
    "uplay": "Ubisoft",
    "xboxone": "Xbox / XGP",
    "origin": "EA App",
    "battlenet": "Battle.net",
}

_GENRE_MAP_RULES: list[tuple[tuple[str, ...], str]] = [
    (("rpg", "role-playing", "角色扮演", "jrpg", "arpg"), "角色扮演"),
    (("open world", "sandbox", "开放世界", "沙盒"), "开放世界"),
    (("moba", "esports", "competitive", "竞技", "战术竞技"), "MOBA / 电竞"),
    (("shooter", "fps", "tps", "射击", "第一人称射击"), "刷宝射击"),
    (("fighting", "beat 'em up", "格斗", "清版动作"), "格斗竞技"),
    (("roguelike", "roguelite", "card", "deckbuild", "肉鸽", "卡牌"), "肉鸽卡牌"),
    (("strategy", "tactical", "turn-based", "rts", "4x", "策略", "战棋", "即时战略"), "策略战棋"),
    (("simulation", "management", "city builder", "farming", "模拟", "经营", "建造"), "模拟经营"),
    (("racing", "sports", "竞速", "体育", "赛车"), "竞速体育"),
    (("indie", "puzzle", "platform", "point-and-click", "visual novel", "独立", "解谜", "休闲"), "独立解谜"),
    (("action", "adventure", "hack and slash", "souls", "动作", "冒险"), "动作冒险"),
]


def _platform_family(plat: str) -> str:
    p = (plat or "").strip().lower()
    if "playstation" in p or re.search(r"\bps(?:[1-5v]|p|n)?\b", p):
        return "psn"
    if "switch" in p or re.search(r"\bns2?\b", p) or "nintendo" in p:
        return "nintendo"
    if "xbox" in p or "xgp" in p:
        return "xbox"
    if "steam" in p:
        return "steam"
    if "gog" in p:
        return "gog"
    if "epic" in p:
        return "epic"
    if "ubisoft" in p or "uplay" in p:
        return "ubisoft"
    if p == "ea" or "ea " in p or "origin" in p:
        return "ea"
    if "battle" in p or "暴雪" in p or "战网" in p:
        return "battlenet"
    if "wegame" in p:
        return "wegame"
    if "模拟" in p or "emulator" in p:
        return "emulator"
    if "掌机" in p or "handheld" in p:
        return "handheld"
    if p in ("", "windows", "pc", "pc / windows", "windows pc", "独立", "其它", "独立 / 其它"):
        return "windows"
    return f"other:{p}"


def _canon_key(name: str) -> str:
    s = unicodedata.normalize("NFKC", str(name or "")).strip().lower()
    s = s.replace("™", "").replace("®", "").replace("©", "")
    # Fold Latin diacritics (e.g. ABZÛ -> abzu, Ōkami -> okami) while preserving CJK/Kana
    out_chars: list[str] = []
    for ch in s:
        if ord(ch) < 0x0300 or (0x00C0 <= ord(ch) <= 0x024F) or (0x1E00 <= ord(ch) <= 0x1EFF):
            decomposed = unicodedata.normalize("NFKD", ch)
            out_chars.extend(c for c in decomposed if not unicodedata.combining(c))
        else:
            out_chars.append(ch)
    s = "".join(out_chars)
    return re.sub(r"[\s_\-:：·'’\".,!?()\[\]【】（）《》/\\+&]+", "", s)


_TROPHY_EDITION_NOISE_RE = re.compile(
    r"(?:\s*[-:：/·|]?\s*(?:"
    r"奖杯组|獎盃組|奖杯|獎盃|trophy\s+set|trophies|trophy|"
    r"\((?:chn|kor|jpn?|asia|eng|us|eu|hk|tw|en|zh)[\s,/&a-z]*\)|"
    r"ps4\s*[&和/+]\s*ps5|ps[1-5]\s*版|"
    r"playstation\s*\(?r?\)?\s*[345]\s*(?:edition|版)|playstation\s*\(?r?\)?\s*vita\s*(?:edition|版)|"
    r"console\s+edition|主机版|主機版|一般版|通常版|标准版|標準版|"
    r"classic\s+edition|经典版|經典版|definitive\s+edition|决定版|決定版|"
    r"complete\s+edition|完全版|完整版|game\s+of\s+the\s+year(?:\s+edition)?|goty(?:\s+edition)?|"
    r"ultimate\s+edition|终极版|終極版|remastered|重制版|重製版|复刻版|復刻版|高清版|hd"
    r"))+$",
    re.IGNORECASE,
)


def _strip_trophy_edition_key(name: str) -> str:
    """Normalized key with trailing PSN trophy / edition noise removed for reliable duplicate reconciliation."""
    s = unicodedata.normalize("NFKC", str(name or "")).strip()
    s = s.replace("™", "").replace("®", "").replace("©", "").replace("《", " ").replace("》", " ")
    for _ in range(3):
        ns = _TROPHY_EDITION_NOISE_RE.sub("", s).strip(" -_:：·/|")
        if ns == s:
            break
        s = ns
    return _canon_key(s)


def _norm_ext_id(ext: str) -> str:
    """Normalize external_id across connector formats (`gog:123` == `gog_123`, `xboxone_123` == `xbox_123`)."""
    s = str(ext or "").strip().lower()
    if not s:
        return ""
    s = s.replace(":", "_")
    if s.startswith("xboxone_"):
        s = "xbox_" + s[8:]
    elif s.startswith("uplay_"):
        s = "ubi_" + s[6:]
    return s


def _ext_id_namespace(norm_ext: str) -> str:
    """Return strict platform-ID namespace for conflict detection (empty if cross-mergeable)."""
    if not norm_ext:
        return ""
    if norm_ext.startswith("steam_"):
        return "steam"
    if norm_ext.startswith("epic_"):
        return "epic"
    if norm_ext.startswith("gog_"):
        return "gog"
    if norm_ext.startswith("nintendo_hac_"):
        return "nintendo_hac"
    if norm_ext.startswith("nintendo_bee_"):
        return "nintendo_bee"
    if norm_ext.startswith("psn_ppsa"):
        return "psn_ppsa"
    if norm_ext.startswith("psn_cusa"):
        return "psn_cusa"
    # Note: psn_npwr* (Trophy ID) intentionally returns "" so it CAN merge with psn_ppsa*/psn_cusa*!
    return ""


def _ext_ids_conflict(ext_a: str, ext_b: str, aid_a: str = "", aid_b: str = "") -> bool:
    """Return True if two records carry distinct non-empty IDs in the same strict namespace
    (prevents fuzzy/alias merges of different games like Halo: Spartan Strike vs Assault or ASTRO BOT vs PLAYROOM)."""
    if aid_a and aid_b and str(aid_a).strip() != str(aid_b).strip():
        return True
    na = _norm_ext_id(ext_a)
    nb = _norm_ext_id(ext_b)
    if not na or not nb or na == nb:
        return False
    nsa = _ext_id_namespace(na)
    nsb = _ext_id_namespace(nb)
    return bool(nsa and nsa == nsb)


def _extract_edition_label_title(label: str) -> str:
    """Extract embedded original title from edition_label like 'PlayStation · 火影忍者 疾风传 终极风暴4'."""
    s = str(label or "").strip()
    if "·" in s:
        tail = s.split("·", 1)[1].strip()
        if tail and tail not in ("原版", "版") and not tail.endswith(" 版"):
            return tail
    return ""


def _build_existing_game_index(existing_games: list[dict[str, Any]]) -> dict[str, Any]:
    """Build multi-key matching index across existing games + their merged multi-platform editions."""
    by_appid: dict[str, dict[str, Any]] = {}
    by_ext: dict[str, dict[str, Any]] = {}
    by_canon_plat: dict[tuple[str, str], dict[str, Any]] = {}
    by_alias_plat: dict[tuple[str, str], dict[str, Any]] = {}
    by_loose_plat: dict[tuple[str, str], dict[str, Any]] = {}
    by_canon_all: dict[str, list[dict[str, Any]]] = {}
    by_edition_plat: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    by_edition_alias_plat: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    by_edition_pt_lp: dict[tuple[str, str, int, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    by_pt_lp: dict[tuple[str, str, int, str], dict[str, Any]] = {}

    for g in existing_games:
        pfam = _platform_family(g.get("platform") or "")
        aid = str(g.get("steam_appid") or "").strip()
        if aid and (g.get("platform") or "") in ("Steam", "Windows", ""):
            by_appid[aid] = g
        elif aid and any(_platform_family(e.get("platform") or "") == "steam" for e in (g.get("editions") or [])):
            by_appid.setdefault(aid, g)

        ext_k = _norm_ext_id(g.get("external_id") or "")
        if ext_k:
            by_ext[ext_k] = g

        pt = int(g.get("platform_playtime_seconds") or 0)
        lp = str(g.get("platform_last_played") or "").strip()
        sub_l = str(g.get("sub_platform") or "").strip().lower()
        if pt >= 60 and lp:
            by_pt_lp.setdefault((pfam, sub_l, pt, lp), g)
            if sub_l:
                by_pt_lp.setdefault((pfam, "", pt, lp), g)

        ck_main = _canon_key(g.get("name") or "")
        ck_en = _canon_key(g.get("en_name") or "")
        ck_loose = _strip_trophy_edition_key(g.get("name") or "")
        alias_cks: list[str] = []
        for a in (g.get("aliases") or []):
            ak = _canon_key(str(a or ""))
            if ak and ak not in (ck_main, ck_en):
                alias_cks.append(ak)

        if ck_main:
            by_canon_plat[(ck_main, pfam)] = g
            by_canon_all.setdefault(ck_main, []).append(g)
        if ck_en:
            by_canon_plat.setdefault((ck_en, pfam), g)
            by_canon_all.setdefault(ck_en, []).append(g)
        if ck_loose and len(ck_loose) >= 3:
            by_loose_plat.setdefault((ck_loose, pfam), g)
        for ak in alias_cks:
            if len(ak) >= 2:
                by_alias_plat.setdefault((ak, pfam), g)

        for ed in (g.get("editions") or []):
            ed_pf = _platform_family(ed.get("platform") or "")
            if not ed_pf:
                continue
            ed_lbl_title = _extract_edition_label_title(ed.get("edition_label") or "")
            ed_ck = _canon_key(ed_lbl_title)
            ed_pt = int(ed.get("playtime_seconds") or 0)
            ed_lp = str(ed.get("last_played") or "").strip()
            ed_sub_l = str(ed.get("sub_platform") or "").strip().lower()
            if ed_pt >= 60 and ed_lp:
                by_edition_pt_lp.setdefault((ed_pf, ed_sub_l, ed_pt, ed_lp), (g, ed))
                if ed_sub_l:
                    by_edition_pt_lp.setdefault((ed_pf, "", ed_pt, ed_lp), (g, ed))
            for k in (ck_main, ck_en, ed_ck):
                if k:
                    by_edition_plat.setdefault((k, ed_pf), (g, ed))
            for ak in alias_cks:
                if len(ak) >= 2:
                    by_edition_alias_plat.setdefault((ak, ed_pf), (g, ed))
            if ed_lbl_title:
                ed_loose = _strip_trophy_edition_key(ed_lbl_title)
                if ed_loose and len(ed_loose) >= 3:
                    by_edition_alias_plat.setdefault((ed_loose, ed_pf), (g, ed))
            if ck_loose and len(ck_loose) >= 3:
                by_edition_alias_plat.setdefault((ck_loose, ed_pf), (g, ed))

    return {
        "by_appid": by_appid,
        "by_ext": by_ext,
        "by_canon_plat": by_canon_plat,
        "by_alias_plat": by_alias_plat,
        "by_loose_plat": by_loose_plat,
        "by_canon_all": by_canon_all,
        "by_edition_plat": by_edition_plat,
        "by_edition_alias_plat": by_edition_alias_plat,
        "by_edition_pt_lp": by_edition_pt_lp,
        "by_pt_lp": by_pt_lp,
    }


def _match_existing_edition(idx: dict[str, Any], rec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Match an incoming platform record against an existing merged multi-platform game's explicit edition."""
    nm = str(rec.get("name") or "").strip()
    ck = _canon_key(nm)
    ck_loose = _strip_trophy_edition_key(nm)
    pfam = _platform_family(rec.get("platform") or "")
    sub_l = str(rec.get("sub_platform") or "").strip().lower()
    pt = int(rec.get("playtime_seconds") or 0)
    lp = str(rec.get("last_played") or "").strip()
    aid = str(rec.get("steam_appid") or "").strip()
    ext = str(rec.get("external_id") or "").strip()

    hit = None
    # 1. Exact edition (platform, sub_platform, playtime, last_played) match
    if pt >= 60 and lp:
        hit = idx["by_edition_pt_lp"].get((pfam, sub_l, pt, lp)) or idx["by_edition_pt_lp"].get((pfam, "", pt, lp))
    # 2. Steam AppID bound to a multi-platform game whose primary platform isn't Steam
    if not hit and aid and pfam == "steam":
        g_aid = idx["by_appid"].get(aid)
        if g_aid:
            ed_s = next((e for e in (g_aid.get("editions") or []) if _platform_family(e.get("platform") or "") == "steam"), None)
            if ed_s is not None:
                hit = (g_aid, ed_s)
    # 3. Title / alias / trophy-stripped edition match
    if not hit and (ck or ck_loose):
        hit = idx["by_edition_plat"].get((ck, pfam)) if ck else None
        if not hit and ck:
            hit = idx["by_edition_alias_plat"].get((ck, pfam))
        if not hit and ck_loose and len(ck_loose) >= 3:
            hit = idx["by_edition_plat"].get((ck_loose, pfam)) or idx["by_edition_alias_plat"].get((ck_loose, pfam))
    if not hit:
        return None
    g_hit, ed_hit = hit
    # Guard against merging distinct same-namespace platform IDs into the primary game (e.g. Halo Strike vs Assault)
    if _platform_family(g_hit.get("platform") or "") == pfam:
        if _ext_ids_conflict(ext, g_hit.get("external_id") or "", aid, g_hit.get("steam_appid") or ""):
            return None
    # If game has multiple editions in pfam, prefer the one matching rec's sub_platform
    if sub_l:
        ed_sub = str(ed_hit.get("sub_platform") or "").strip().lower()
        if ed_sub and ed_sub != sub_l:
            alt_ed = next(
                (
                    e for e in (g_hit.get("editions") or [])
                    if _platform_family(e.get("platform") or "") == pfam
                    and str(e.get("sub_platform") or "").strip().lower() in (sub_l, "")
                ),
                None,
            )
            if alt_ed is not None:
                ed_hit = alt_ed
            elif pfam in ("nintendo", "psn"):
                # Distinct console generation (e.g. Switch vs NS2, PS4 vs PS5) — don't overwrite the other console's edition
                return None
    return (g_hit, ed_hit)


def _match_existing_game(idx: dict[str, Any], rec: dict[str, Any]) -> dict[str, Any] | None:
    """Match an incoming platform record against an existing game row using AppID, normalized external_id,
    exact name / en_name / aliases, trophy/edition-stripped key, and exact (platform, playtime, last_played)."""
    aid = str(rec.get("steam_appid") or "").strip()
    ext_raw = str(rec.get("external_id") or "").strip()
    ext_k = _norm_ext_id(ext_raw)
    nm = str(rec.get("name") or "").strip()
    ck = _canon_key(nm)
    ck_loose = _strip_trophy_edition_key(nm)
    pfam = _platform_family(rec.get("platform") or "")
    pt = int(rec.get("playtime_seconds") or 0)
    lp = str(rec.get("last_played") or "").strip()
    sub_l = str(rec.get("sub_platform") or "").strip().lower()

    # Exact ID matches first (never blocked by conflict check)
    target = (idx["by_appid"].get(aid) if aid else None) or (idx["by_ext"].get(ext_k) if ext_k else None)
    exact_id_hit = target is not None
    if not target and pt >= 60 and lp:
        target = idx["by_pt_lp"].get((pfam, sub_l, pt, lp)) or idx["by_pt_lp"].get((pfam, "", pt, lp))
    if not target:
        cand = (
            (idx["by_canon_plat"].get((ck, pfam)) if ck else None)
            or (idx["by_alias_plat"].get((ck, pfam)) if ck else None)
            or (idx["by_loose_plat"].get((ck_loose, pfam)) if (ck_loose and len(ck_loose) >= 3) else None)
        )
        if cand is not None:
            t_sub_l = str(cand.get("sub_platform") or "").strip().lower()
            sub_conflict = bool(sub_l and t_sub_l and sub_l != t_sub_l and pfam in ("nintendo", "psn"))
            if not sub_conflict and not _ext_ids_conflict(ext_raw, cand.get("external_id") or "", aid, cand.get("steam_appid") or ""):
                target = cand
    if not target and ck and pfam == "windows":
        cands = [x for x in (idx["by_canon_all"].get(ck) or []) if _platform_family(x.get("platform") or "") == "windows"]
        if len(cands) == 1 and not _ext_ids_conflict(ext_raw, cands[0].get("external_id") or "", aid, cands[0].get("steam_appid") or ""):
            target = cands[0]
    if target:
        t_pfam = _platform_family(target.get("platform") or "")
        # Allow match if same platform family, generic Windows/Steam, OR target already holds an edition in pfam
        has_ed_pf = any(_platform_family(e.get("platform") or "") == pfam for e in (target.get("editions") or []))
        if not exact_id_hit and t_pfam != pfam and not has_ed_pf and not ({t_pfam, pfam} <= {"windows", "steam"}):
            return None
        if exact_id_hit and t_pfam != pfam and not has_ed_pf and not ({t_pfam, pfam} <= {"windows", "steam"}):
            # Guard against legacy cross-platform polluted external_id (e.g. PS5 game with stale xboxone_ id)
            return None
    return target


def _index_new_or_updated_game(idx: dict[str, Any], g: dict[str, Any]) -> None:
    """Keep incremental sync index fresh after creating/updating a game."""
    pfam = _platform_family(g.get("platform") or "")
    aid = str(g.get("steam_appid") or "").strip()
    if aid and (g.get("platform") or "") in ("Steam", "Windows", ""):
        idx["by_appid"][aid] = g
    ext_k = _norm_ext_id(g.get("external_id") or "")
    if ext_k:
        idx["by_ext"][ext_k] = g
    ck = _canon_key(g.get("name") or "")
    if ck:
        idx["by_canon_plat"][(ck, pfam)] = g
        idx["by_canon_all"].setdefault(ck, []).append(g)
    ck_en = _canon_key(g.get("en_name") or "")
    if ck_en:
        idx["by_canon_plat"].setdefault((ck_en, pfam), g)
    ck_loose = _strip_trophy_edition_key(g.get("name") or "")
    if ck_loose and len(ck_loose) >= 3:
        idx["by_loose_plat"].setdefault((ck_loose, pfam), g)
    for a in (g.get("aliases") or []):
        ak = _canon_key(str(a or ""))
        if ak and len(ak) >= 2:
            idx["by_alias_plat"].setdefault((ak, pfam), g)


def _map_genres(raw_list: list[str]) -> list[str]:
    out: list[str] = []
    for raw in raw_list or []:
        rl = str(raw or "").strip().lower()
        if not rl:
            continue
        for kws, preset in _GENRE_MAP_RULES:
            if any(k in rl for k in kws):
                if preset not in out:
                    out.append(preset)
                break
    return out[:4]


def _normalize_proxy_url(raw: Any) -> str | None:
    p = str(raw or "").strip()
    if not p:
        return None
    if "://" not in p:
        p = f"http://{p}"
    return p


def _atomic_write_json(path: Path, data: Any, indent: int | None = None) -> None:
    """Atomically persist JSON to disk via same-directory temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{secrets.token_hex(4)}.tmp"
    try:
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise


def _build_client(timeout: float = 12.0) -> httpx.Client:
    proxy = _normalize_proxy_url(db.get_all_settings().get("ai_proxy"))
    kw: dict[str, Any] = {
        "timeout": timeout,
        "follow_redirects": True,
        "headers": {"User-Agent": _UA},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


# --- Valve KeyValues (VDF) Stack Parser ---

_VDF_TOK_RE = re.compile(r'"((?:\\.|[^"\\])*)"|(\{)|(\})')


def _parse_vdf(text: str) -> dict[str, Any]:
    root: dict[str, Any] = {}
    stack: list[dict[str, Any]] = [root]
    pending_key: str | None = None
    for m in _VDF_TOK_RE.finditer(text):
        q, lb, rb = m.groups()
        if q is not None:
            val = q.replace('\\"', '"').replace("\\\\", "\\")
            if pending_key is None:
                pending_key = val
            else:
                stack[-1][pending_key] = val
                pending_key = None
        elif lb is not None:
            new_obj: dict[str, Any] = {}
            if pending_key is not None:
                # Merge if duplicate key appears
                cur = stack[-1].get(pending_key)
                if isinstance(cur, dict):
                    new_obj = cur
                else:
                    stack[-1][pending_key] = new_obj
                pending_key = None
            stack.append(new_obj)
        elif rb is not None:
            pending_key = None
            if len(stack) > 1:
                stack.pop()
    return root


def _find_vdf_case_insensitive(d: dict[str, Any], *keys: str) -> Any:
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        kl = k.lower()
        hit = None
        for ck, cv in cur.items():
            if str(ck).lower() == kl:
                hit = cv
                break
        if hit is None:
            return None
        cur = hit
    return cur


def _find_steam_localconfigs() -> list[tuple[str, Path]]:
    sp = steam_import.find_steam_path()
    if not sp:
        return []
    ud = sp / "userdata"
    if not ud.exists():
        return []
    out: list[tuple[str, Path]] = []
    for entry in ud.iterdir():
        if entry.is_dir() and entry.name.isdigit():
            vdf = entry / "config" / "localconfig.vdf"
            if vdf.exists():
                out.append((entry.name, vdf))
    out.sort(key=lambda x: x[1].stat().st_mtime, reverse=True)
    return out


def _detect_steam_id64() -> str:
    cfgs = _find_steam_localconfigs()
    if cfgs:
        try:
            return str(_STEAMID64_BASE + int(cfgs[0][0]))
        except Exception:
            pass
    return ""


def _parse_iso8601_duration(dur_str: str) -> int:
    """Parse PSN playDuration like 'PT45H30M12S' or 'PT120H5M' into integer seconds."""
    if not dur_str:
        return 0
    m = re.match(
        r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
        str(dur_str).strip(),
        re.IGNORECASE,
    )
    if not m:
        return 0
    days = int(m.group(1) or 0)
    hrs = int(m.group(2) or 0)
    mins = int(m.group(3) or 0)
    secs = float(m.group(4) or 0.0)
    return int(round(days * 86400 + hrs * 3600 + mins * 60 + secs))


def _unix_to_iso(ts: int | float | None) -> str:
    if not ts or ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _iso_utc_to_local(s: str | None) -> str:
    if not s:
        return ""
    raw = str(s).strip()
    try:
        if raw.endswith("Z"):
            dt = datetime.fromisoformat(raw[:-1]).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        dt = datetime.fromisoformat(raw[:19])
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return raw[:19].replace("T", " ")


# --- Status Discovery for UI ---

def get_sync_sources_status() -> dict[str, Any]:
    """Report availability & freshness of all local and cloud calibration sources."""
    settings = db.get_all_settings()
    steam_cfgs = _find_steam_localconfigs()
    auto_sid64 = _detect_steam_id64()

    steam_local_info: dict[str, Any] = {"available": False, "games_with_playtime": 0, "updated_at": "", "path": ""}
    if steam_cfgs:
        uid, vdf_path = steam_cfgs[0]
        try:
            txt = vdf_path.read_text(encoding="utf-8", errors="ignore")
            cnt = len(re.findall(r'"Playtime"\s*"[1-9]\d*"', txt, re.IGNORECASE))
            steam_local_info = {
                "available": True,
                "games_with_playtime": cnt,
                "updated_at": datetime.fromtimestamp(vdf_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "path": str(vdf_path),
                "account_id": uid,
            }
        except Exception:
            pass

    gog_info: dict[str, Any] = {"available": False, "total_games": 0, "updated_at": "", "path": ""}
    if GOG_GALAXY_DB_PATH.exists():
        gog_conn: sqlite3.Connection | None = None
        try:
            gog_conn = sqlite3.connect(f"{GOG_GALAXY_DB_PATH.resolve().as_uri()}?mode=ro", uri=True, timeout=3)
            cnt = gog_conn.execute("SELECT COUNT(*) FROM LibraryReleases").fetchone()[0]
            gog_info = {
                "available": True,
                "total_games": int(cnt),
                "updated_at": datetime.fromtimestamp(GOG_GALAXY_DB_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "path": str(GOG_GALAXY_DB_PATH),
            }
        except Exception:
            gog_info = {
                "available": True,
                "total_games": 0,
                "updated_at": datetime.fromtimestamp(GOG_GALAXY_DB_PATH.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "path": str(GOG_GALAXY_DB_PATH),
            }
        finally:
            if gog_conn is not None:
                try:
                    gog_conn.close()
                except Exception:
                    pass

    sw_cnt = db.count_games_by_platform("Switch / NS2")
    return {
        "steam_local": steam_local_info,
        "gog_local": gog_info,
        "steam_api": {
            "configured": bool(str(settings.get("sync_steam_api_key") or "").strip())
            and bool(str(settings.get("sync_steam_id") or auto_sid64).strip()),
            "detected_steam_id": auto_sid64,
        },
        "psn": {
            "configured": bool(str(settings.get("sync_psn_npsso") or "").strip()),
        },
        "xbox": {
            "configured": bool(str(settings.get("sync_xbox_refresh_token") or "").strip())
            or bool(str(settings.get("sync_xbox_api_key") or "").strip()),
            "oauth_configured": bool(str(settings.get("sync_xbox_refresh_token") or "").strip()),
            "openxbl_configured": bool(str(settings.get("sync_xbox_api_key") or "").strip()),
            "gamertag": str(settings.get("sync_xbox_gamertag") or "").strip(),
        },
        "epic": {
            "configured": bool(str(settings.get("sync_epic_refresh_token") or "").strip()),
            "oauth_configured": bool(str(settings.get("sync_epic_refresh_token") or "").strip()),
            "display_name": str(settings.get("sync_epic_display_name") or "").strip(),
        },
        "exophase": {
            "configured": bool(str(settings.get("sync_exophase_username") or "").strip()),
            "username": str(settings.get("sync_exophase_username") or "").strip(),
        },
        "switch": {
            "available": True,
            "oauth_configured": bool(str(settings.get("sync_nintendo_session_token") or "").strip()),
            "nickname": str(settings.get("sync_nintendo_nickname") or "").strip(),
            "locale": str(settings.get("sync_nintendo_locale") or "zh-HK").strip() or "zh-HK",
            "existing_games": sw_cnt,
            "ai_ready": bool(str(settings.get("ai_api_key") or "").strip()),
        },
        "auth_alerts": get_platform_auth_alerts(),
    }


_AUTH_EXPIRY_RE = re.compile(
    r"(?:401|403|过期|失效|无效|认证失败|授权失败|重新授权|重新登录|invalid_grant|unauthorized|expired|revoked|access denied|npsso)",
    re.I,
)
_AUTH_ALERTS_LOCK = threading.Lock()
_SOURCE_DISPLAY_LABELS = {
    "steam_local": "Steam 本地",
    "gog_local": "GOG Galaxy",
    "steam_api": "Steam 云端",
    "psn": "PlayStation",
    "xbox": "Xbox / XGP",
    "epic": "Epic Games",
    "exophase": "Exophase",
    "nintendo": "Nintendo Switch",
}
_AUTH_PROVIDER_META: dict[str, tuple[str, str]] = {
    "psn": ("PlayStation (PSN)", "psPsnNpsso"),
    "xbox": ("Xbox Live", "btnXboxOauthStart"),
    "nintendo": ("Nintendo Switch", "btnNsOauthStart"),
    "epic": ("Epic Games", "btnEpicOauthStart"),
    "steam_api": ("Steam Web API", "psSteamKey"),
}


def _provider_key_from_source(src_label: str) -> str:
    s = str(src_label or "").lower()
    if "playstation" in s or "psn" in s:
        return "psn"
    if "xbox" in s:
        return "xbox"
    if "nintendo" in s or "switch" in s or "任天堂" in s:
        return "nintendo"
    if "epic" in s:
        return "epic"
    if "steam web" in s or "steam 云端" in s or s == "steam_api":
        return "steam_api"
    return ""


def record_platform_auth_results(source_reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Persist expired/invalid credential alerts for failed platforms and auto-clear recovered ones."""
    with _AUTH_ALERTS_LOCK:
        cur_raw = db.get_all_settings().get("platform_auth_alerts")
        alerts: dict[str, dict[str, Any]] = dict(cur_raw) if isinstance(cur_raw, dict) else {}
        changed = False
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M")

        for rep in (source_reports or []):
            if not isinstance(rep, dict):
                continue
            pk = _provider_key_from_source(rep.get("source") or "")
            if not pk or pk not in _AUTH_PROVIDER_META:
                continue
            if rep.get("ok"):
                if pk in alerts:
                    alerts.pop(pk, None)
                    changed = True
                continue
            msg = str(rep.get("message") or "").strip()
            if "未配置" in msg or "未授权" in msg:
                continue
            if rep.get("auth_expired") or _AUTH_EXPIRY_RE.search(msg):
                lbl, focus_id = _AUTH_PROVIDER_META[pk]
                rep["auth_expired"] = True
                rep["auth_provider"] = pk
                alerts[pk] = {
                    "provider": pk,
                    "label": lbl,
                    "message": msg[:220],
                    "focus_id": focus_id,
                    "detected_at": now_s,
                }
                changed = True

        if changed:
            db.update_settings({"platform_auth_alerts": alerts})
        return list(alerts.values())


def _emit_source_report_now(
    src_key: str,
    rep: dict[str, Any],
    warn_cb: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Immediately persist auth-expiry alerts and push live warning log as soon as a single source finishes."""
    alerts = record_platform_auth_results([rep])
    if warn_cb and not rep.get("ok"):
        msg = str(rep.get("message") or "").strip()
        if msg and "未配置" not in msg and "未授权" not in msg and msg != "已取消":
            src_lbl = str(rep.get("source") or _SOURCE_DISPLAY_LABELS.get(src_key, src_key))
            if rep.get("auth_expired") or _AUTH_EXPIRY_RE.search(msg):
                warn_cb(f"🔑 {src_lbl} 凭证已过期或失效：{msg}")
            else:
                warn_cb(f"⚠️ {src_lbl}：{msg}")
    return alerts


def get_platform_auth_alerts() -> list[dict[str, Any]]:
    raw = db.get_all_settings().get("platform_auth_alerts")
    if not isinstance(raw, dict):
        return []
    return [v for v in raw.values() if isinstance(v, dict) and v.get("provider")]


def clear_platform_auth_alert(provider: str = "") -> list[dict[str, Any]]:
    with _AUTH_ALERTS_LOCK:
        raw = db.get_all_settings().get("platform_auth_alerts")
        alerts: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
        if not provider:
            if alerts:
                db.update_settings({"platform_auth_alerts": {}})
            return []
        if provider in alerts:
            alerts.pop(provider, None)
            db.update_settings({"platform_auth_alerts": alerts})
        return [v for v in alerts.values() if isinstance(v, dict) and v.get("provider")]


# --- Individual Platform Connectors ---

def _load_steam_appid_names() -> dict[str, str]:
    mapping: dict[str, str] = db.get_steam_appid_names()
    sp = steam_import.find_steam_path()
    if sp:
        for lib in steam_import.get_steam_library_folders(sp):
            sapps = lib / "steamapps"
            if not sapps.exists():
                continue
            for acf in sapps.glob("appmanifest_*.acf"):
                try:
                    kv = steam_import._parse_acf_kv(acf.read_text(encoding="utf-8", errors="ignore"))
                    if kv.get("appid") and kv.get("name"):
                        mapping.setdefault(kv["appid"].strip(), kv["name"].strip())
                except Exception:
                    continue
    cache_file = DATA_DIR / "steam_appid_cache.json"
    if cache_file.exists():
        try:
            for k, v in json.loads(cache_file.read_text(encoding="utf-8")).items():
                if v:
                    mapping.setdefault(str(k), str(v))
        except Exception:
            pass
    return mapping


def _collect_steam_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cfgs = _find_steam_localconfigs()
    if not cfgs:
        return [], {"ok": False, "source": "Steam 本地", "message": "未找到 Steam localconfig.vdf"}

    names_map = _load_steam_appid_names()
    records: list[dict[str, Any]] = []
    seen_appids: set[str] = set()

    for _uid, vdf_path in cfgs:
        try:
            raw = vdf_path.read_text(encoding="utf-8", errors="ignore")
            parsed = _parse_vdf(raw)
            apps = _find_vdf_case_insensitive(parsed, "UserLocalConfigStore", "Software", "Valve", "Steam", "apps")
            if not isinstance(apps, dict):
                continue
            for aid, info in apps.items():
                if not str(aid).isdigit() or not isinstance(info, dict):
                    continue
                aid_s = str(aid)
                if aid_s in seen_appids:
                    continue
                pt_min = 0
                lp_ts = 0
                for k, v in info.items():
                    kl = str(k).lower()
                    if kl == "playtime" and str(v).isdigit():
                        pt_min = max(pt_min, int(v))
                    elif kl == "lastplayed" and str(v).isdigit():
                        lp_ts = max(lp_ts, int(v))
                if pt_min <= 0 and lp_ts <= 0:
                    continue
                seen_appids.add(aid_s)
                records.append(
                    {
                        "name": names_map.get(aid_s, ""),
                        "platform": "Steam",
                        "steam_appid": aid_s,
                        "external_id": f"steam_{aid_s}",
                        "playtime_seconds": pt_min * 60,
                        "playtime_source": "Steam 本地",
                        "source_rank": 9,
                        "last_played": _unix_to_iso(lp_ts) if pt_min > 0 else "",
                        "achievements_unlocked": 0,
                        "achievements_total": 0,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": "",
                        "is_platinum": False,
                    }
                )
        except Exception:
            continue

    return records, {
        "ok": True,
        "source": "Steam 本地",
        "records": len(records),
        "message": f"从本地 localconfig.vdf 读取 {len(records)} 款 Steam 游玩记录",
    }


def _open_gog_db_readonly() -> tuple[sqlite3.Connection, Path | None]:
    """Open GOG Galaxy DB read-only; if locked by running client, copy to temp file cleanly."""
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"{GOG_GALAXY_DB_PATH.resolve().as_uri()}?mode=ro", uri=True, timeout=3)
        conn.execute("SELECT 1 FROM LibraryReleases LIMIT 1").fetchone()
        return conn, None
    except Exception:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        td = Path(tempfile.mkdtemp(prefix="gc_gog_"))
        try:
            tmp_db = td / "galaxy.db"
            shutil.copy2(GOG_GALAXY_DB_PATH, tmp_db)
            for ext in ("-wal", "-shm"):
                side = Path(str(GOG_GALAXY_DB_PATH) + ext)
                if side.exists():
                    try:
                        shutil.copy2(side, Path(str(tmp_db) + ext))
                    except Exception:
                        pass
            tmp_conn = sqlite3.connect(str(tmp_db), timeout=5)
            return tmp_conn, td
        except Exception:
            shutil.rmtree(td, ignore_errors=True)
            raise


def _collect_gog_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not GOG_GALAXY_DB_PATH.exists():
        return [], {"ok": False, "source": "GOG Galaxy 本地库", "message": "未检测到 GOG Galaxy 2.0 数据库"}

    conn = None
    tmp_dir = None
    try:
        conn, tmp_dir = _open_gog_db_readonly()
        conn.row_factory = sqlite3.Row

        # Map piece type names dynamically (schema IDs can differ across GOG Galaxy versions)
        type_map = {str(r["type"]): int(r["id"]) for r in conn.execute("SELECT id, type FROM GamePieceTypes").fetchall()}
        title_ids = [type_map[k] for k in ("title", "originalTitle") if k in type_map]
        meta_ids = [type_map[k] for k in ("meta", "originalMeta") if k in type_map]

        titles: dict[str, str] = {}
        if title_ids:
            ph = ",".join("?" for _ in title_ids)
            for r in conn.execute(f"SELECT releaseKey, gamePieceTypeId, value FROM GamePieces WHERE gamePieceTypeId IN ({ph})", title_ids).fetchall():
                rk = str(r["releaseKey"])
                try:
                    val = json.loads(r["value"] or "{}")
                    t = str(val.get("title") or "").strip()
                    if t and (rk not in titles or r["gamePieceTypeId"] == type_map.get("title")):
                        titles[rk] = t
                except Exception:
                    continue

        meta_map: dict[str, dict[str, Any]] = {}
        if meta_ids:
            ph = ",".join("?" for _ in meta_ids)
            for r in conn.execute(f"SELECT releaseKey, gamePieceTypeId, value FROM GamePieces WHERE gamePieceTypeId IN ({ph})", meta_ids).fetchall():
                rk = str(r["releaseKey"])
                try:
                    val = json.loads(r["value"] or "{}")
                    if isinstance(val, dict) and (rk not in meta_map or r["gamePieceTypeId"] == type_map.get("meta")):
                        meta_map[rk] = val
                except Exception:
                    continue

        times_map: dict[str, int] = {}
        for r in conn.execute("SELECT releaseKey, MAX(minutesInGame) AS m FROM GameTimes GROUP BY releaseKey").fetchall():
            if r["m"] and int(r["m"]) > 0:
                times_map[str(r["releaseKey"])] = int(r["m"])

        lp_map: dict[str, str] = {}
        for r in conn.execute("SELECT gameReleaseKey, MAX(lastPlayedDate) AS d FROM LastPlayedDates GROUP BY gameReleaseKey").fetchall():
            if r["d"]:
                lp_map[str(r["gameReleaseKey"])] = str(r["d"])[:19].replace("T", " ")

        # Achievements total + unlocked + rare (rarity <= 10.0%)
        ach_total_map: dict[str, int] = {}
        for r in conn.execute("SELECT gameReleaseKey, COUNT(*) AS c FROM Achievements GROUP BY gameReleaseKey").fetchall():
            ach_total_map[str(r["gameReleaseKey"])] = int(r["c"] or 0)

        ach_unlocked_map: dict[str, tuple[int, int]] = {}
        for r in conn.execute(
            """
            SELECT ua.gameReleaseKey AS rk,
                   COUNT(*) AS unlocked,
                   SUM(CASE WHEN a.rarity IS NOT NULL AND a.rarity > 0 AND a.rarity <= 10.0 THEN 1 ELSE 0 END) AS rare
            FROM UserAchievements ua
            LEFT JOIN Achievements a
              ON a.gameReleaseKey = ua.gameReleaseKey AND a.apikey = ua.apikey
            WHERE ua.isUnlocked = 1
            GROUP BY ua.gameReleaseKey
            """
        ).fetchall():
            ach_unlocked_map[str(r["rk"])] = (int(r["unlocked"] or 0), int(r["rare"] or 0))

        # Authoritative DLC detection from GOG Galaxy 2.0: ReleaseProperties.isDlc + GamePieces[dlcs]
        dlc_rks: set[str] = set()
        parent_dlcs_by_rk: dict[str, list[str]] = {}
        try:
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "ReleaseProperties" in tables:
                for r in conn.execute("SELECT releaseKey FROM ReleaseProperties WHERE isDlc = 1").fetchall():
                    if r["releaseKey"]:
                        dlc_rks.add(str(r["releaseKey"]))
            dlcs_tid = type_map.get("dlcs")
            if dlcs_tid is not None:
                for r in conn.execute("SELECT releaseKey, value FROM GamePieces WHERE gamePieceTypeId = ?", (dlcs_tid,)).fetchall():
                    prk = str(r["releaseKey"] or "")
                    try:
                        arr = json.loads(r["value"] or "{}").get("dlcs") or []
                        for crk in arr:
                            ck = str(crk or "")
                            if ck and ck != prk:
                                dlc_rks.add(ck)
                                if ck in titles:
                                    parent_dlcs_by_rk.setdefault(prk, []).append(titles[ck])
                    except Exception:
                        pass
        except Exception:
            pass

        # Union all releaseKeys across LibraryReleases, GameTimes & UserAchievements
        rel_keys: set[str] = set()
        for r in conn.execute("SELECT DISTINCT releaseKey FROM LibraryReleases").fetchall():
            rel_keys.add(str(r["releaseKey"]))
        rel_keys.update(times_map.keys())
        rel_keys.update(ach_unlocked_map.keys())

        records: list[dict[str, Any]] = []
        for rk in rel_keys:
            if "_" not in rk or rk in dlc_rks:
                continue
            prefix, raw_id = rk.split("_", 1)
            plat = _GOG_PLATFORM_MAP.get(prefix.lower(), prefix.upper())
            name = titles.get(rk, "")
            if not name and prefix.lower() != "steam":
                continue
            if name and config.split_dlc_title(name):
                continue

            mm = meta_map.get(rk) or {}
            rel_year = None
            rd = mm.get("releaseDate")
            if isinstance(rd, (int, float)) and rd > 0:
                try:
                    y = datetime.fromtimestamp(float(rd)).year
                    if 1975 <= y <= 2035:
                        rel_year = y
                except Exception:
                    pass

            raw_genres = list(mm.get("genres") or []) + list(mm.get("themes") or [])
            genres = _map_genres(raw_genres)

            mins = times_map.get(rk, 0)
            ach_u, ach_r = ach_unlocked_map.get(rk, (0, 0))
            ach_t = ach_total_map.get(rk, 0)
            if ach_u > ach_t:
                ach_t = ach_u

            owned_dlcs: list[str] = []
            for raw_dn in parent_dlcs_by_rk.get(rk, []):
                lbl = config.extract_dlc_short_label(raw_dn, name)
                if lbl and lbl not in owned_dlcs:
                    owned_dlcs.append(lbl)

            records.append(
                {
                    "name": name,
                    "platform": plat,
                    "steam_appid": raw_id if (prefix.lower() == "steam" and raw_id.isdigit()) else "",
                    "external_id": rk,
                    "playtime_seconds": mins * 60,
                    "playtime_source": f"GOG Galaxy ({plat})" if plat != "GOG" else "GOG Galaxy",
                    "source_rank": 5,  # Lower rank than live Steam Local / Cloud APIs so fresher data wins playtime
                    "last_played": lp_map.get(rk, ""),
                    "achievements_unlocked": ach_u,
                    "achievements_total": ach_t,
                    "rare_achievements": ach_r,
                    "release_year": rel_year,
                    "genres": genres,
                    "dlcs": owned_dlcs,
                    "cover_url": "",
                    "is_platinum": False,
                }
            )
        return records, {
            "ok": True,
            "source": "GOG Galaxy 本地库",
            "records": len(records),
            "message": f"从 GOG Galaxy 数据库读取 {len(records)} 条跨平台元数据与时长",
        }
    except Exception as exc:
        return [], {"ok": False, "source": "GOG Galaxy 本地库", "message": f"读取失败：{exc}"}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def _collect_steam_api(
    api_key: str,
    steam_id: str,
    matched_appids_hint: set[str],
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    key = (api_key or "").strip()
    sid = (steam_id or _detect_steam_id64()).strip()
    if not key or not sid:
        return [], {"ok": False, "source": "Steam Web API", "message": "未配置 Steam Web API Key 或 SteamID64"}

    records: list[dict[str, Any]] = []
    try:
        with _build_client(timeout=6.0) as client:
            r = client.get(
                "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/",
                params={
                    "key": key,
                    "steamid": sid,
                    "include_appinfo": "1",
                    "include_played_free_games": "1",
                    "format": "json",
                },
            )
            if r.status_code != 200:
                is_auth_err = r.status_code in (401, 403)
                return [], {
                    "ok": False,
                    "source": "Steam Web API",
                    "auth_expired": is_auth_err,
                    "message": (
                        f"Steam Web API Key 无效或已失效 (HTTP {r.status_code})，请重新核对或申请新的 Key"
                        if is_auth_err
                        else f"HTTP {r.status_code}（请检查 API Key 与资料公开设置）"
                    ),
                }
            games_raw = ((r.json() or {}).get("response") or {}).get("games") or []
    except Exception as exc:
        return [], {"ok": False, "source": "Steam Web API", "message": f"网络超时或连接失败：{exc}"}

    if not games_raw:
        return [], {"ok": False, "source": "Steam Web API", "message": "返回空库（请确认 Steam 隐私设置中「游戏详情」为公开）"}

    with _build_client(timeout=12.0) as client:
        for it in games_raw:
            aid = str(it.get("appid") or "")
            if not aid:
                continue
            pt_min = int(it.get("playtime_forever") or 0)
            lp = int(it.get("rtime_last_played") or 0)
            records.append(
                {
                    "name": str(it.get("name") or "").strip(),
                    "platform": "Steam",
                    "steam_appid": aid,
                    "external_id": f"steam_{aid}",
                    "playtime_seconds": pt_min * 60,
                    "playtime_source": "Steam API",
                    "source_rank": 10,
                    "last_played": _unix_to_iso(lp) if pt_min > 0 else "",
                    "achievements_unlocked": 0,
                    "achievements_total": 0,
                    "rare_achievements": 0,
                    "release_year": None,
                    "genres": [],
                    "cover_url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/library_600x900.jpg",
                    "is_platinum": False,
                }
            )

        # Fetch live achievements & global rarity for played games in user's library (cap at 45 per sync to stay fast)
        ach_targets = [
            rec for rec in records
            if rec["playtime_seconds"] > 0 and (rec["steam_appid"] in matched_appids_hint or not matched_appids_hint)
        ]
        ach_targets.sort(key=lambda x: (x.get("last_played") or "", x["playtime_seconds"]), reverse=True)
        ach_targets = ach_targets[:45]

        def _fetch_one_ach(rec: dict[str, Any]) -> None:
            aid = rec["steam_appid"]
            try:
                ra = client.get(
                    "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/",
                    params={"key": key, "steamid": sid, "appid": aid},
                    timeout=6.0,
                )
                if ra.status_code != 200:
                    return
                achs = ((ra.json() or {}).get("playerstats") or {}).get("achievements") or []
                if not achs:
                    return
                unlocked_names = {a.get("apiname") for a in achs if int(a.get("achieved") or 0) == 1}
                rec["achievements_total"] = len(achs)
                rec["achievements_unlocked"] = len(unlocked_names)
                if unlocked_names:
                    rg = client.get(
                        "https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
                        params={"gameid": aid},
                        timeout=6.0,
                    )
                    if rg.status_code == 200:
                        g_achs = ((rg.json() or {}).get("achievementpercentages") or {}).get("achievements") or []
                        rare = sum(
                            1
                            for ga in g_achs
                            if ga.get("name") in unlocked_names and float(ga.get("percent") or 100.0) <= 10.0
                        )
                        rec["rare_achievements"] = rare
            except Exception:
                pass

        if ach_targets:
            if progress_cb:
                progress_cb(f"Steam API 已拉取 {len(records)} 款游戏，正在同步 {len(ach_targets)} 款最新成就与稀有度...")
            with ThreadPoolExecutor(max_workers=6) as pool:
                futs = [pool.submit(_fetch_one_ach, rec) for rec in ach_targets]
                for f in as_completed(futs):
                    try:
                        f.result()
                    except Exception:
                        pass

    return records, {
        "ok": True,
        "source": "Steam Web API",
        "records": len(records),
        "message": f"云端同步 {len(records)} 款 Steam 游戏时长与 {len(ach_targets)} 款实时成就",
    }


_MODERN_SUB_RANK: dict[str, int] = {
    "PS5": 50,
    "PS4": 40,
    "PSV": 30,
    "PS3": 20,
    "XSX": 50,
    "Xbox One": 40,
    "PC XGP": 35,
    "Xbox 360": 20,
    "NS2": 50,
    "Switch": 40,
}


def _infer_psn_sub_platform(category: str = "", trophy_platform: str = "", title_id: str = "") -> str:
    """Resolve exact PlayStation hardware generation (PS5/PS4/PSV/PS3) from official PSN API fields."""
    cat = (category or "").strip().lower()
    tid = (title_id or "").strip().upper()
    tp = (trophy_platform or "").strip().upper()
    if "ps5" in cat or "PPSA" in tid:
        return "PS5"
    if "ps4" in cat or "CUSA" in tid:
        return "PS4"
    # Official trophyTitlePlatform is comma-separated e.g. "PS5", "PS4", "PS3,PS4", "PSVITA"
    if tp:
        toks = {t.strip() for t in re.split(r"[,;/\s]+", tp) if t.strip()}
        if "PS5" in toks:
            return "PS5"
        if "PS4" in toks:
            return "PS4"
        if "PSVITA" in toks or "PSV" in toks or "VITA" in toks:
            return "PSV"
        if "PS3" in toks:
            return "PS3"
    return ""


def _infer_xbox_sub_platform(devices: list[str] | None = None, external_id: str = "", title: str = "") -> str:
    """Resolve exact Xbox hardware generation (XSX / Xbox One / Xbox 360 / PC XGP) from TitleHub devices[]."""
    dl = {str(d or "").strip().lower() for d in (devices or []) if d}
    if any(k in dl for k in ("xboxseries", "xboxseriesx", "xboxseriess", "scarlett")):
        return "XSX"
    if "xboxone" in dl:
        return "Xbox One"
    if "xbox360" in dl:
        return "Xbox 360"
    if dl and dl <= {"win32", "pc", "windows", "windowscore", "mobile", "android", "ios"}:
        return "PC XGP"
    tl = (title or "").lower()
    if "for windows" in tl or tl.endswith("- windows") or "(pc)" in tl:
        return "PC XGP"
    el = (external_id or "").lower()
    if el.startswith("xbox:microsoft."):
        return "PC XGP"
    if el.startswith("xboxone_"):
        return "Xbox One"
    return ""


def _pick_better_sub_platform(cur_sub: str, new_sub: str, platform: str = "") -> str:
    """Upgrade empty or lower-generation sub_platform for modern consoles without touching retro emulators."""
    cur = (cur_sub or "").strip()
    new = (new_sub or "").strip()
    if not new:
        return cur
    if platform in ("模拟器", "掌机实机"):
        return cur or new
    if not cur:
        return new
    if _MODERN_SUB_RANK.get(new, 0) > _MODERN_SUB_RANK.get(cur, 0):
        return new
    return cur


def _collect_psn(npsso: str, progress_cb: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    token = (npsso or "").strip()
    if not token:
        return [], {"ok": False, "source": "PlayStation", "message": "未配置 PSN npsso Cookie"}

    try:
        with _build_client(timeout=15.0) as client:
            if progress_cb:
                progress_cb("正在通过 PSN npsso 换取访问令牌...")
            # Step 1: OAuth authorize redirect -> grab access code
            psn_redir = "com.scee.psxandroid.scecompcall://redirect"
            auth_resp = client.get(
                "https://ca.account.sony.com/api/authz/v3/oauth/authorize",
                params={
                    "access_type": "offline",
                    "client_id": "09515159-7237-4370-9b40-3806e67c0891",
                    "redirect_uri": psn_redir,
                    "response_type": "code",
                    "scope": "psn:mobile.v2.core psn:clientapp",
                },
                headers={"Cookie": f"npsso={token}"},
                follow_redirects=False,
                timeout=8.0,
            )
            loc = auth_resp.headers.get("location") or ""
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
            code = (qs.get("code") or [""])[0]
            if not code:
                err_desc = (qs.get("error_description") or [""])[0]
                if not err_desc and auth_resp.status_code >= 400:
                    try:
                        err_desc = str((auth_resp.json() or {}).get("error_description") or "")
                    except Exception:
                        pass
                return [], {
                    "ok": False,
                    "source": "PlayStation",
                    "auth_expired": True,
                    "message": f"PSN npsso 凭证已过期或无效：{err_desc or '请在浏览器重新登录 PlayStation 后复制新的 npsso'}",
                }

            # Step 2: Exchange code for access_token
            basic = "MDk1MTUxNTktNzIzNy00MzcwLTliNDAtMzgwNmU2N2MwODkxOnVjUGprYTV0bnRCMktxc1A="
            tok_resp = client.post(
                "https://ca.account.sony.com/api/authz/v3/oauth/token",
                headers={
                    "Authorization": f"Basic {basic}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "code": code,
                    "redirect_uri": psn_redir,
                    "grant_type": "authorization_code",
                    "token_format": "jwt",
                },
                timeout=8.0,
            )
            if tok_resp.status_code != 200:
                return [], {
                    "ok": False,
                    "source": "PlayStation",
                    "auth_expired": tok_resp.status_code in (400, 401, 403),
                    "message": f"PSN npsso 令牌换取失败 (HTTP {tok_resp.status_code})，凭证可能已过期，请重新复制 npsso",
                }
            access_token = (tok_resp.json() or {}).get("access_token") or ""
            if not access_token:
                return [], {"ok": False, "source": "PlayStation", "auth_expired": True, "message": "未获得 PSN access_token，请重新获取 npsso"}

            auth_h = {"Authorization": f"Bearer {access_token}", "Accept-Language": "zh-Hans,zh-Hant;q=0.9,en-US;q=0.8"}

            # Step 3: Fetch PS4/PS5 game list with exact playDuration (up to 3,000 titles)!
            if progress_cb:
                progress_cb("正在拉取 PS4 / PS5 真实游玩时长...")
            titles_by_key: dict[tuple[str, str], dict[str, Any]] = {}
            ck_to_gl_keys: dict[str, list[tuple[str, str]]] = {}
            offset = 0
            for _ in range(15):
                gl_resp = client.get(
                    "https://m.np.playstation.com/api/gamelist/v2/users/me/titles",
                    params={"limit": 200, "offset": offset, "categories": "ps4_game,ps5_native_game"},
                    headers=auth_h,
                )
                if gl_resp.status_code in (401, 403) and offset == 0:
                    return [], {
                        "ok": False,
                        "source": "PlayStation",
                        "auth_expired": True,
                        "message": f"PSN 登录凭证已失效 (HTTP {gl_resp.status_code})，请重新登录 PlayStation 获取新的 npsso",
                    }
                if gl_resp.status_code != 200:
                    if offset == 0:
                        return [], {
                            "ok": False,
                            "source": "PlayStation",
                            "message": f"PSN 游戏列表拉取失败 (HTTP {gl_resp.status_code})，请稍后重试或检查网络代理",
                        }
                    break
                data = gl_resp.json() or {}
                items = data.get("titles") or []
                for it in items:
                    nm = str(it.get("name") or "").strip()
                    tid = str(it.get("titleId") or "").strip()
                    cat = str(it.get("category") or "").strip()
                    if not nm:
                        continue
                    sec = _parse_iso8601_duration(str(it.get("playDuration") or ""))
                    sub_p = _infer_psn_sub_platform(category=cat, title_id=tid)
                    rec = {
                        "name": nm,
                        "platform": "PlayStation",
                        "sub_platform": sub_p,
                        "steam_appid": "",
                        "external_id": f"psn_{tid}" if tid else "",
                        "playtime_seconds": sec,
                        "playtime_source": "PlayStation",
                        "source_rank": 10,
                        "last_played": _iso_utc_to_local(it.get("lastPlayedDateTime")) if sec > 0 else "",
                        "first_played": _iso_utc_to_local(it.get("firstPlayedDateTime")) if sec > 0 else "",
                        "achievements_unlocked": 0,
                        "achievements_total": 0,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": str(it.get("imageUrl") or "").strip(),
                        "is_platinum": False,
                    }
                    ck = _canon_key(nm)
                    tkey = (ck, sub_p)
                    if tkey in titles_by_key:
                        prev_rec = titles_by_key[tkey]
                        prev_rec["playtime_seconds"] += sec
                        if tid and "PPSA" in tid.upper():
                            prev_rec["external_id"] = f"psn_{tid}"
                        if rec["last_played"] > prev_rec["last_played"]:
                            prev_rec["last_played"] = rec["last_played"]
                        if rec["first_played"] and (not prev_rec.get("first_played") or rec["first_played"] < prev_rec["first_played"]):
                            prev_rec["first_played"] = rec["first_played"]
                    else:
                        titles_by_key[tkey] = rec
                        ck_to_gl_keys.setdefault(ck, []).append(tkey)
                nxt = data.get("nextOffset")
                if not nxt or len(items) < 200:
                    break
                offset = int(nxt)

            # Step 4: Fetch trophies (earned/total + Platinum detection!)
            # Build loose-key + existing DB alias bridge so PSN Trophy titles (different language / "奖杯" / "Trophies")
            # merge cleanly into Step 3's GameList records instead of emitting duplicate `psn_NPWR...` entries!
            loose_to_gl_keys: dict[str, list[tuple[str, str]]] = {}
            for gl_k, gl_rec in titles_by_key.items():
                lk = _strip_trophy_edition_key(gl_rec.get("name") or "")
                if lk and len(lk) >= 3:
                    loose_to_gl_keys.setdefault(lk, []).append(gl_k)

            alias_to_gl_keys: dict[str, list[tuple[str, str]]] = {}
            try:
                for db_g in db.list_games(slim=True):
                    if _platform_family(db_g.get("platform") or "") != "psn" and not any(
                        _platform_family(e.get("platform") or "") == "psn" for e in (db_g.get("editions") or [])
                    ):
                        continue
                    g_keys: set[str] = set()
                    for raw_t in (db_g.get("name") or "", db_g.get("en_name") or "", *(db_g.get("aliases") or [])):
                        k1 = _canon_key(str(raw_t or ""))
                        k2 = _strip_trophy_edition_key(str(raw_t or ""))
                        if k1 and len(k1) >= 2:
                            g_keys.add(k1)
                        if k2 and len(k2) >= 3:
                            g_keys.add(k2)
                    matched_list: list[tuple[str, str]] = []
                    for k in g_keys:
                        if k in ck_to_gl_keys:
                            matched_list.extend(ck_to_gl_keys[k])
                        elif k in loose_to_gl_keys:
                            matched_list.extend(loose_to_gl_keys[k])
                    if matched_list:
                        dedup_ml = list(dict.fromkeys(matched_list))
                        for k in g_keys:
                            alias_to_gl_keys.setdefault(k, dedup_ml)
            except Exception:
                pass

            def _pick_psn_trophy_target(ck_val: str, lk_val: str, tr_plat_raw: str, tr_sub_val: str) -> tuple[str, str] | None:
                tp_toks = {t.strip().upper() for t in re.split(r"[,;/\s]+", tr_plat_raw or "") if t.strip()}
                if "PSVITA" in tp_toks or "VITA" in tp_toks:
                    tp_toks.add("PSV")
                cands: list[tuple[str, str]] = []
                if ck_val in ck_to_gl_keys:
                    cands.extend(ck_to_gl_keys[ck_val])
                if lk_val and lk_val in loose_to_gl_keys:
                    cands.extend(loose_to_gl_keys[lk_val])
                if ck_val in alias_to_gl_keys:
                    cands.extend(alias_to_gl_keys[ck_val])
                if lk_val and lk_val in alias_to_gl_keys:
                    cands.extend(alias_to_gl_keys[lk_val])
                cands = list(dict.fromkeys(cands))
                if not cands:
                    return None
                if tr_sub_val:
                    for c in cands:
                        if c[1] == tr_sub_val:
                            return c
                if tp_toks:
                    for c in cands:
                        if c[1] and c[1].upper() in tp_toks:
                            return c
                for c in cands:
                    if not c[1]:
                        return c
                # Don't merge PS3/PSV trophies into a PS5/PS4 gamelist record when generations disagree
                if tr_sub_val and all(c[1] and c[1] != tr_sub_val for c in cands):
                    return None
                return cands[0]

            if progress_cb:
                progress_cb("正在拉取 PlayStation 奖杯与白金进度...")
            t_off = 0
            for _ in range(15):
                tr_resp = client.get(
                    "https://m.np.playstation.com/api/trophy/v1/users/me/trophyTitles",
                    params={"limit": 200, "offset": t_off},
                    headers=auth_h,
                )
                if tr_resp.status_code != 200:
                    break
                tdata = tr_resp.json() or {}
                t_items = tdata.get("trophyTitles") or []
                for it in t_items:
                    nm = str(it.get("trophyTitleName") or "").strip()
                    if not nm:
                        continue
                    def_t = it.get("definedTrophies") or {}
                    earn_t = it.get("earnedTrophies") or {}
                    tot = sum(int(def_t.get(k) or 0) for k in ("bronze", "silver", "gold", "platinum"))
                    earned = sum(int(earn_t.get(k) or 0) for k in ("bronze", "silver", "gold", "platinum"))
                    has_plat = int(earn_t.get("platinum") or 0) > 0
                    # Gold + Platinum trophies serve as high-rarity highlight trophies
                    rare_t = int(earn_t.get("gold") or 0) + int(earn_t.get("platinum") or 0)
                    tr_plat = str(it.get("trophyTitlePlatform") or "").strip()
                    tr_sub = _infer_psn_sub_platform(trophy_platform=tr_plat)
                    ck = _canon_key(nm)
                    lk = _strip_trophy_edition_key(nm)
                    target_key = _pick_psn_trophy_target(ck, lk, tr_plat, tr_sub)
                    if target_key and target_key in titles_by_key:
                        rec = titles_by_key[target_key]
                        rec["achievements_unlocked"] = max(rec["achievements_unlocked"], earned)
                        rec["achievements_total"] = max(rec["achievements_total"], tot)
                        rec["rare_achievements"] = max(rec["rare_achievements"], rare_t)
                        rec["is_platinum"] = rec["is_platinum"] or has_plat
                        if tr_sub and not rec.get("sub_platform"):
                            rec["sub_platform"] = tr_sub
                    else:
                        new_key = (ck, tr_sub)
                        titles_by_key[new_key] = {
                            "name": nm,
                            "platform": "PlayStation",
                            "sub_platform": tr_sub,
                            "steam_appid": "",
                            "external_id": f"psn_{it.get('npCommunicationId') or ''}",
                            "playtime_seconds": 0,
                            "playtime_source": "PlayStation",
                            "source_rank": 10,
                            "last_played": _iso_utc_to_local(it.get("lastUpdatedDateTime")),
                            "achievements_unlocked": earned,
                            "achievements_total": tot,
                            "rare_achievements": rare_t,
                            "release_year": None,
                            "genres": [],
                            "cover_url": str(it.get("trophyTitleIconUrl") or "").strip(),
                            "is_platinum": has_plat,
                        }
                        ck_to_gl_keys.setdefault(ck, []).append(new_key)
                        if lk and len(lk) >= 3:
                            loose_to_gl_keys.setdefault(lk, []).append(new_key)
                nxt = tdata.get("nextOffset")
                if not nxt or len(t_items) < 200:
                    break
                t_off = int(nxt)

            recs = list(titles_by_key.values())
            return recs, {
                "ok": True,
                "source": "PlayStation",
                "records": len(recs),
                "message": f"已拉取 {len(recs)} 款 PS4/PS5 游戏时长与奖杯记录",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "PlayStation", "message": f"PSN 同步异常：{exc}"}


def _collect_xbox(api_key: str, progress_cb: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    key = (api_key or "").strip()
    if not key:
        return [], {"ok": False, "source": "Xbox / XGP", "message": "未配置 OpenXBL API Key"}

    try:
        with _build_client(timeout=15.0) as client:
            if progress_cb:
                progress_cb("正在通过 OpenXBL 拉取 Xbox / PC Game Pass 游戏成就与时长...")
            r = client.get(
                "https://xbl.io/api/v2/achievements",
                headers={"X-Authorization": key, "Accept": "application/json", "Accept-Language": "zh-CN,en-US;q=0.9"},
            )
            if r.status_code != 200:
                return [], {
                    "ok": False,
                    "source": "Xbox / XGP",
                    "auth_expired": r.status_code in (401, 403),
                    "message": (
                        f"OpenXBL API Key 无效或已过期 (HTTP {r.status_code})，请重新核对或改用微软官方授权"
                        if r.status_code in (401, 403)
                        else f"OpenXBL 返回 HTTP {r.status_code}（请检查 API Key）"
                    ),
                }
            titles = (r.json() or {}).get("titles") or []
            records: list[dict[str, Any]] = []
            for it in titles:
                nm = str(it.get("name") or "").strip()
                tid = str(it.get("titleId") or "").strip()
                if not nm:
                    continue
                ach = it.get("achievement") or {}
                th = it.get("titleHistory") or {}
                unlocked = int(ach.get("currentAchievements") or 0)
                tot = int(ach.get("totalAchievements") or 0)
                cur_gs = int(ach.get("currentGamerscore") or 0)
                tot_gs = int(ach.get("totalGamerscore") or 0)
                devs = [str(d).strip() for d in (it.get("devices") or []) if d]
                pfn = str(it.get("pfn") or "").strip()
                # Skip non-Microsoft-Store Win32 PC games passively observed by Windows Game Bar
                if (not pfn) and devs and all(d.lower() == "win32" for d in devs) and tot == 0 and tot_gs == 0:
                    continue
                if tot == 0 and tot_gs > 0 and cur_gs >= tot_gs:
                    tot = max(unlocked, 1)
                xb_sub = _infer_xbox_sub_platform(devs, external_id=f"xbox_{tid}" if tid else "", title=nm)
                records.append(
                    {
                        "name": nm,
                        "platform": "Xbox / XGP",
                        "sub_platform": xb_sub,
                        "steam_appid": "",
                        "external_id": f"xbox_{tid}" if tid else "",
                        "playtime_seconds": 0,
                        "playtime_source": "Xbox Live",
                        "source_rank": 10,
                        "last_played": _iso_utc_to_local(th.get("lastTimePlayed")),
                        "achievements_unlocked": unlocked,
                        "achievements_total": tot,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": str(it.get("displayImage") or "").strip(),
                        "is_platinum": (tot >= 5 and unlocked >= tot),
                    }
                )

            # Try fetching MinutesPlayed stat batch via OpenXBL player title stats (best effort)
            if records:
                try:
                    tids = [rec["external_id"].replace("xbox_", "") for rec in records[:60] if rec["external_id"]]
                    st_r = client.post(
                        "https://xbl.io/api/v2/achievements/stats/batch",
                        headers={"X-Authorization": key, "Content-Type": "application/json"},
                        json={"titleIds": tids},
                        timeout=8.0,
                    )
                    if st_r.status_code == 200:
                        st_map = {}
                        for st_item in ((st_r.json() or {}).get("statlistscollection") or []):
                            for s in st_item.get("stats") or []:
                                if str(s.get("name") or "").lower() == "minutesplayed" and str(s.get("value") or "").isdigit():
                                    st_map[str(s.get("titleid") or "")] = int(s["value"])
                        for rec in records:
                            tid = rec["external_id"].replace("xbox_", "")
                            if tid in st_map and st_map[tid] > 0:
                                rec["playtime_seconds"] = st_map[tid] * 60
                except Exception:
                    pass

            return records, {
                "ok": True,
                "source": "Xbox / XGP",
                "records": len(records),
                "message": f"已同步 {len(records)} 款 Xbox / XGP 游戏成就与记录",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "Xbox / XGP", "message": f"Xbox 同步异常：{exc}"}


def _collect_exophase(username: str, progress_cb: Callable[[str], None] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = (username or "").strip().rstrip("/")
    if not raw:
        return [], {"ok": False, "source": "Exophase", "message": "未配置 Exophase 用户名"}
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    url = f"https://www.exophase.com/user/{urllib.parse.quote(raw)}/"
    try:
        with _build_client(timeout=15.0) as client:
            if progress_cb:
                progress_cb(f"正在抓取 Exophase 公开主页 ({raw})...")
            r = client.get(url)
            if r.status_code != 200:
                return [], {"ok": False, "source": "Exophase", "message": f"无法访问 Exophase 主页 (HTTP {r.status_code})"}
            html = r.text
            records: list[dict[str, Any]] = []
            # Parse Exophase game rows cleanly (works on Exophase public profile game list blocks)
            blocks = re.findall(r'<li[^>]*class="[^"]*game[^"]*"[^>]*>([\s\S]*?)</li>', html, re.IGNORECASE)
            plat_map = {
                "psn": "PlayStation",
                "ps5": "PlayStation",
                "ps4": "PlayStation",
                "xbox": "Xbox / XGP",
                "steam": "Steam",
                "gog": "GOG",
                "epic": "Epic Games",
                "nintendo": "Switch / NS2",
                "switch": "Switch / NS2",
                "ubisoft": "Ubisoft",
                "ea": "EA App",
            }
            for blk in blocks:
                tm = re.search(r'<h3[^>]*>[\s\S]*?<a[^>]*>([^<]+)</a>', blk, re.IGNORECASE)
                if not tm:
                    continue
                name = re.sub(r"\s+", " ", tm.group(1)).strip()
                if not name:
                    continue
                plat = "Windows"
                pm = re.search(r'class="[^"]*\b(psn|ps5|ps4|xbox|steam|gog|epic|nintendo|switch|ubisoft|ea)\b', blk, re.IGNORECASE)
                if pm:
                    plat = plat_map.get(pm.group(1).lower(), "Windows")
                sec = 0
                hm = re.search(r'(\d+(?:\.\d+)?)\s*h(?:ours?)?(?:\s*(\d+)\s*m)?', blk, re.IGNORECASE)
                if hm:
                    sec = int(round(float(hm.group(1)) * 3600 + int(hm.group(2) or 0) * 60))
                else:
                    mm = re.search(r'(\d+)\s*m(?:ins?)?\b', blk, re.IGNORECASE)
                    if mm:
                        sec = int(mm.group(1)) * 60
                ach_u, ach_t = 0, 0
                am = re.search(r'(\d+)\s*/\s*(\d+)', blk)
                if am:
                    ach_u, ach_t = int(am.group(1)), int(am.group(2))
                records.append(
                    {
                        "name": name,
                        "platform": plat,
                        "steam_appid": "",
                        "external_id": "",
                        "playtime_seconds": sec,
                        "playtime_source": "Exophase",
                        "source_rank": 7,
                        "last_played": "",
                        "achievements_unlocked": ach_u,
                        "achievements_total": ach_t,
                        "rare_achievements": 0,
                        "release_year": None,
                        "genres": [],
                        "cover_url": "",
                        "is_platinum": (ach_t >= 5 and ach_u >= ach_t),
                    }
                )
            if not records:
                return [], {"ok": False, "source": "Exophase", "message": "未能从该 Exophase 主页解析到公开游戏列表（可能设置了隐私或触发反爬）"}
            return records, {
                "ok": True,
                "source": "Exophase",
                "records": len(records),
                "message": f"从 Exophase 公开主页解析 {len(records)} 款跨平台游戏",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "Exophase", "message": f"Exophase 同步异常：{exc}"}


def _enrich_steam_store_metadata(
    games: list[dict[str, Any]],
    progress_cb: Callable[[str], None] | None = None,
    max_lookups: int = 35,
) -> int:
    """Fill missing release_year & genres for Steam games via free Steam Store appdetails (disk cached)."""
    cache: dict[str, dict[str, Any]] = {}
    if STEAM_META_CACHE_FILE.exists():
        try:
            cache = json.loads(STEAM_META_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    need_games = [
        g for g in games
        if g.get("steam_appid") and str(g["steam_appid"]).isdigit()
        and (not g.get("release_year") or not (g.get("genres") or []))
    ]
    if not need_games:
        return 0

    updated_cnt = 0
    to_fetch: list[dict[str, Any]] = []
    for g in need_games:
        aid = str(g["steam_appid"])
        if aid in cache:
            cm = cache[aid]
            patch: dict[str, Any] = {}
            if not g.get("release_year") and cm.get("release_year"):
                patch["release_year"] = cm["release_year"]
            if not (g.get("genres") or []) and cm.get("genres"):
                patch["genres"] = cm["genres"]
            if patch:
                db.update_game(g["id"], patch)
                updated_cnt += 1
        else:
            to_fetch.append(g)

    if not to_fetch:
        return updated_cnt

    batch = to_fetch[:max_lookups]
    eff_workers = max(1, min(6, len(batch)))
    if progress_cb:
        progress_cb(f"正在通过 Steam 商店补全 {len(batch)} 款游戏的发行年份与类型标签（{eff_workers}路并发）...")

    cache_dirty = False
    fail_streak = [0]
    streak_lock = threading.Lock()

    def _fetch_one_meta(g: dict[str, Any]) -> tuple[dict[str, Any], str, int | None, list[str], bool]:
        with streak_lock:
            if fail_streak[0] >= 4:
                return g, str(g["steam_appid"]), None, [], False
        aid = str(g["steam_appid"])
        try:
            with _build_client(timeout=5.5) as client:
                r = client.get(
                    "https://store.steampowered.com/api/appdetails",
                    params={"appids": aid, "l": "schinese"},
                    timeout=5.5,
                )
            with streak_lock:
                fail_streak[0] = 0
            if r.status_code != 200:
                return g, aid, None, [], False
            entry = (r.json() or {}).get(aid) or {}
            if not entry.get("success") or not isinstance(entry.get("data"), dict):
                return g, aid, None, [], True
            d = entry["data"]
            rel_date = str((d.get("release_date") or {}).get("date") or "")
            ym = re.search(r"(19\d{2}|20\d{2})", rel_date)
            ry = int(ym.group(1)) if ym else None
            raw_g = [str(x.get("description") or "") for x in (d.get("genres") or []) if isinstance(x, dict)]
            mapped_g = _map_genres(raw_g)
            return g, aid, ry, mapped_g, True
        except Exception:
            with streak_lock:
                fail_streak[0] += 1
            return g, aid, None, [], False

    with ThreadPoolExecutor(max_workers=eff_workers, thread_name_prefix="gc-steam-meta") as mpool:
        for g, aid, ry, mapped_g, ok_cached in mpool.map(_fetch_one_meta, batch):
            if not ok_cached:
                continue
            cache[aid] = {"release_year": ry, "genres": mapped_g}
            cache_dirty = True
            patch = {}
            if not g.get("release_year") and ry:
                patch["release_year"] = ry
            if not (g.get("genres") or []) and mapped_g:
                patch["genres"] = mapped_g
            if patch:
                db.update_game(g["id"], patch)
                updated_cnt += 1

    if cache_dirty:
        try:
            _atomic_write_json(STEAM_META_CACHE_FILE, cache, indent=2)
        except Exception:
            pass
    return updated_cnt


# --- Main Orchestrator ---

def run_platform_sync(
    sources: list[str] | None = None,
    existing_only: bool = True,
    min_import_hours: float = 1.0,
    enrich_steam_meta: bool = True,
    sync_achievements_detail: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    warn_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run multi-platform playtime, achievement & metadata calibration cleanly without polluting heatmaps."""
    def _rep(pct: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    settings = db.get_all_settings()
    if not sources:
        sources = []
        if steam_import.find_steam_path():
            sources.append("steam_local")
        if GOG_GALAXY_DB_PATH.exists():
            sources.append("gog_local")
        if settings.get("sync_steam_api_key"):
            sources.append("steam_api")
        if settings.get("sync_psn_npsso"):
            sources.append("psn")
        if settings.get("sync_xbox_refresh_token") or settings.get("sync_xbox_api_key"):
            sources.append("xbox")
        if settings.get("sync_epic_refresh_token"):
            sources.append("epic")
        if settings.get("sync_exophase_username"):
            sources.append("exophase")
        if settings.get("sync_nintendo_session_token"):
            sources.append("nintendo")
        if not sources:
            sources = ["steam_local"]

    src_labels = [_SOURCE_DISPLAY_LABELS.get(s, s) for s in sources]
    _rep(5, f"正在并发校验凭证并连接 {len(sources)} 个平台（{' / '.join(src_labels) or '本地库'}）...")

    existing_games = db.list_games()
    idx_map = _build_existing_game_index(existing_games)
    by_appid = idx_map["by_appid"]
    by_canon_all = idx_map["by_canon_all"]

    all_records: list[dict[str, Any]] = []
    source_reports: list[dict[str, Any]] = []
    n_src = max(1, len(sources))
    matched_appids_hint = set(by_appid.keys())

    def _run_sync_source(src_key: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        if cancel_check and cancel_check():
            return src_key, [], {"ok": False, "source": _SOURCE_DISPLAY_LABELS.get(src_key, src_key), "message": "已取消"}
        try:
            if src_key == "steam_local":
                recs, rep = _collect_steam_local()
            elif src_key == "gog_local":
                recs, rep = _collect_gog_local()
            elif src_key == "steam_api":
                recs, rep = _collect_steam_api(
                    str(settings.get("sync_steam_api_key") or ""),
                    str(settings.get("sync_steam_id") or ""),
                    matched_appids_hint=matched_appids_hint,
                )
            elif src_key == "psn":
                recs, rep = _collect_psn(str(settings.get("sync_psn_npsso") or ""))
            elif src_key == "xbox":
                if str(settings.get("sync_xbox_refresh_token") or "").strip():
                    recs, rep = _collect_xbox_direct(str(settings.get("sync_xbox_refresh_token") or ""))
                else:
                    recs, rep = _collect_xbox(str(settings.get("sync_xbox_api_key") or ""))
            elif src_key == "epic":
                recs, rep = _collect_epic_direct(
                    str(settings.get("sync_epic_refresh_token") or ""),
                    str(settings.get("sync_epic_account_id") or ""),
                )
            elif src_key == "exophase":
                recs, rep = _collect_exophase(str(settings.get("sync_exophase_username") or ""))
            elif src_key == "nintendo":
                recs, rep = _collect_nintendo_switch(
                    str(settings.get("sync_nintendo_session_token") or ""),
                    locale=str(settings.get("sync_nintendo_locale") or "zh-HK"),
                )
            else:
                return src_key, [], {"ok": False, "source": src_key, "message": "未知同步源"}
            return src_key, recs, rep
        except Exception as exc:
            lbl = _SOURCE_DISPLAY_LABELS.get(src_key, src_key)
            return src_key, [], {"ok": False, "source": lbl, "message": f"读取异常：{exc}"}

    if sources:
        workers = max(1, min(6, len(sources)))
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gc-sync")
        futs = {pool.submit(_run_sync_source, sk): sk for sk in sources}
        pending_set = set(sources)
        done_names: list[str] = []
        done_cnt = 0
        try:
            for fut in as_completed(futs, timeout=45):
                if cancel_check and cancel_check():
                    for f in futs:
                        f.cancel()
                    from app.task_manager import TaskCancelledError
                    raise TaskCancelledError("平台同步已撤销")
                sk, recs, rep = fut.result()
                all_records.extend(recs)
                source_reports.append(rep)
                # Surface expired credentials & errors IMMEDIATELY as each platform finishes!
                _emit_source_report_now(sk, rep, warn_cb=warn_cb)
                done_cnt += 1
                pending_set.discard(sk)
                lbl = _SOURCE_DISPLAY_LABELS.get(sk, sk)
                if rep.get("ok"):
                    done_names.append(f"{lbl}({len(recs)})")
                elif rep.get("auth_expired"):
                    done_names.append(f"{lbl}(凭证过期!)")
                else:
                    done_names.append(f"{lbl}(异常)")
                pct = int(8 + (done_cnt / n_src) * 52)
                wait_txt = (
                    f" · 等待 {' / '.join(_SOURCE_DISPLAY_LABELS.get(x, x) for x in sources if x in pending_set)}"
                    if pending_set
                    else ""
                )
                _rep(pct, f"已完成 {done_cnt}/{len(sources)}：{'、'.join(done_names[-4:])}{wait_txt}")
        except TimeoutError:
            for sk in list(pending_set):
                lbl = _SOURCE_DISPLAY_LABELS.get(sk, sk)
                t_rep = {
                    "ok": False,
                    "source": lbl,
                    "message": "连接超时已跳过（若凭证异常或需代理，请检查授权设置与网络）",
                }
                source_reports.append(t_rep)
                _emit_source_report_now(sk, t_rep, warn_cb=warn_cb)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    _rep(62, f"已收集 {len(all_records)} 条平台记录，正在合并匹配并校准游戏库...")

    # Cross-fill unnamed Steam AppIDs (uninstalled localconfig.vdf entries) using GOG Galaxy / Steam API / Exophase names
    steam_names_lookup: dict[str, str] = {}
    for r in all_records:
        aid_l = str(r.get("steam_appid") or "").strip()
        nm_l = str(r.get("name") or "").strip()
        if aid_l and nm_l and not nm_l.startswith("Steam App "):
            steam_names_lookup.setdefault(aid_l, nm_l)

    # Merge multi-source records per (game + platform_family + sub_platform for multi-gen consoles)
    # while folding untagged sub_platform records (e.g. GOG Galaxy / Exophase) into matching console records.
    merged_map: dict[str, dict[str, Any]] = {}
    for raw_rec in all_records:
        rec = dict(raw_rec)
        aid = str(rec.get("steam_appid") or "").strip()
        if aid and not rec.get("name") and aid in steam_names_lookup:
            rec["name"] = steam_names_lookup[aid]
        ck = _canon_key(rec.get("name") or "")
        ext = str(rec.get("external_id") or "").strip().lower()
        pfam = _platform_family(rec.get("platform") or "")
        sub_k = str(rec.get("sub_platform") or "").strip().lower() if pfam in ("nintendo", "psn", "xbox") else ""
        if aid:
            key = f"steam:{aid}"
        elif ck:
            if sub_k:
                key = f"name:{ck}:{pfam}:{sub_k}"
                blank_key = f"name:{ck}:{pfam}:"
                if blank_key in merged_map and key not in merged_map:
                    merged_map[key] = merged_map.pop(blank_key)
            else:
                # Fold empty-sub record into an existing specific console generation record if present
                prefix = f"name:{ck}:{pfam}:"
                existing_sub_keys = [k for k in merged_map if k.startswith(prefix) and k != prefix]
                if existing_sub_keys:
                    existing_sub_keys.sort(
                        key=lambda k: _MODERN_SUB_RANK.get(str(merged_map[k].get("sub_platform") or ""), 0),
                        reverse=True,
                    )
                    key = existing_sub_keys[0]
                else:
                    key = prefix
        else:
            key = f"ext:{ext}"
        if not key or key.endswith(":"):
            if not (ck and not aid):
                continue

        prev = merged_map.get(key)
        if prev is None:
            copy_rec = dict(rec)
            if copy_rec.get("daily_plays"):
                copy_rec["daily_plays"] = list(copy_rec["daily_plays"])
            merged_map[key] = copy_rec
            continue

        # Playtime: higher source_rank wins when non-zero; same rank takes max
        r_pt = int(rec.get("playtime_seconds") or 0)
        p_pt = int(prev.get("playtime_seconds") or 0)
        if r_pt > 0:
            if p_pt == 0 or rec["source_rank"] > prev["source_rank"] or (rec["source_rank"] == prev["source_rank"] and r_pt > p_pt):
                prev["playtime_seconds"] = r_pt
                prev["playtime_source"] = rec["playtime_source"]
                prev["source_rank"] = rec["source_rank"]

        if not prev["name"] and rec["name"]:
            prev["name"] = rec["name"]
        if not prev["steam_appid"] and aid:
            prev["steam_appid"] = aid
        if not prev["external_id"] and rec["external_id"]:
            prev["external_id"] = rec["external_id"]
        if rec.get("sub_platform"):
            prev["sub_platform"] = _pick_better_sub_platform(
                str(prev.get("sub_platform") or ""),
                str(rec.get("sub_platform") or ""),
                str(prev.get("platform") or ""),
            )
        if rec.get("last_played") and int(rec.get("playtime_seconds") or 0) > 0 and rec["last_played"] > prev["last_played"]:
            prev["last_played"] = rec["last_played"]
        if rec.get("first_played") and int(rec.get("playtime_seconds") or 0) > 0:
            if not prev.get("first_played") or rec["first_played"] < prev["first_played"]:
                prev["first_played"] = rec["first_played"]
        if rec.get("daily_plays"):
            prev.setdefault("daily_plays", []).extend(rec["daily_plays"])
        prev["achievements_unlocked"] = max(prev["achievements_unlocked"], rec["achievements_unlocked"])
        prev["achievements_total"] = max(prev["achievements_total"], rec["achievements_total"])
        prev["rare_achievements"] = max(prev["rare_achievements"], rec["rare_achievements"])
        prev["is_platinum"] = bool(prev["is_platinum"] or rec["is_platinum"])
        if not prev["release_year"] and rec["release_year"]:
            prev["release_year"] = rec["release_year"]
        if not prev["genres"] and rec["genres"]:
            prev["genres"] = rec["genres"]
        if not prev["cover_url"] and rec["cover_url"]:
            prev["cover_url"] = rec["cover_url"]

    now_ts = db.now_iso()
    games_calibrated = 0
    playtime_updated = 0
    achievements_updated = 0
    metadata_updated = 0
    games_imported = 0
    min_sec_import = max(0, int(round(float(min_import_hours) * 3600)))

    for rec in merged_map.values():
        aid = str(rec.get("steam_appid") or "").strip()
        ext_raw = str(rec.get("external_id") or "").strip()
        ext = ext_raw.lower()
        ck = _canon_key(rec.get("name") or "")
        pfam = _platform_family(rec.get("platform") or "")

        # First check if a merged multi-platform game already owns an explicit edition on this exact platform
        ed_hit = _match_existing_edition(idx_map, rec)
        if ed_hit:
            ed_game, ed_row = ed_hit
            new_pt = int(rec.get("playtime_seconds") or 0)
            old_ed_pt = int(ed_row.get("playtime_seconds") or 0)
            ed_patch: dict[str, Any] = {}
            if new_pt > 0 and (new_pt > old_ed_pt or (rec["source_rank"] >= 9 and new_pt != old_ed_pt)):
                ed_patch["playtime_seconds"] = new_pt
                ed_patch["source_label"] = rec.get("playtime_source") or ed_row.get("source_label") or ""
                playtime_updated += 1
            if new_pt > 0 and rec.get("last_played") and rec["last_played"] > str(ed_row.get("last_played") or ""):
                ed_patch["last_played"] = rec["last_played"]
            if new_pt > 0 and rec.get("first_played") and (not ed_row.get("first_played") or rec["first_played"] < str(ed_row.get("first_played") or "")):
                ed_patch["first_played"] = rec["first_played"]
            if new_pt > 0 and ed_row.get("status") == "wishlist":
                ed_patch["status"] = "playing"
            if rec.get("is_platinum") and ed_row.get("status") != "perfect":
                ed_patch["status"] = "perfect"
            rec_ed_sub = str(rec.get("sub_platform") or "").strip()
            if rec_ed_sub:
                cur_ed_sub = str(ed_row.get("sub_platform") or "").strip()
                better_ed_sub = _pick_better_sub_platform(cur_ed_sub, rec_ed_sub, str(ed_row.get("platform") or ""))
                if better_ed_sub and better_ed_sub != cur_ed_sub:
                    ed_patch["sub_platform"] = better_ed_sub
                    cur_lbl = str(ed_row.get("edition_label") or "").strip()
                    if cur_lbl in ("", "PlayStation 版", "Switch / NS2 版", "Xbox / XGP 版", "Xbox 主机 版"):
                        ed_patch["edition_label"] = f"{better_ed_sub} 版"
            if ed_patch:
                db.update_game_edition(int(ed_row["id"]), ed_patch)
                games_calibrated += 1
            if new_pt > 0:
                db.record_playtime_snapshot_delta(int(ed_game["id"]), str(rec.get("platform") or ""), new_pt, str(rec.get("last_played") or ""))
            for dp_date, dp_sec in (rec.get("daily_plays") or []):
                db.upsert_platform_daily_play(int(ed_game["id"]), str(rec.get("platform") or ""), dp_date, dp_sec, source="nintendo_daily")
            # Do not also overwrite another platform's standalone row unless it's the exact same game row
            if _platform_family(ed_game.get("platform") or "") != pfam:
                continue

        target = _match_existing_game(idx_map, rec)

        if target:
            patch: dict[str, Any] = {}
            new_pt = int(rec.get("playtime_seconds") or 0)
            old_pt = int(target.get("platform_playtime_seconds") or 0)
            # Respect user's manual override if they pinned playtime_source == '手动校准' or multi-platform sum
            if new_pt > 0 and target.get("playtime_source") not in ("手动校准", "多平台合计"):
                if new_pt != old_pt and (new_pt > old_pt or rec["source_rank"] >= 9):
                    patch["platform_playtime_seconds"] = new_pt
                    patch["playtime_source"] = rec["playtime_source"]
                    patch["playtime_synced_at"] = now_ts
                    playtime_updated += 1
                if target.get("status") == "wishlist":
                    patch["status"] = "playing"
            if new_pt > 0 and rec.get("last_played") and rec["last_played"] > str(target.get("platform_last_played") or ""):
                patch["platform_last_played"] = rec["last_played"]
            if new_pt > 0 and rec.get("first_played") and (not target.get("platform_first_played") or rec["first_played"] < str(target.get("platform_first_played") or "")):
                patch["platform_first_played"] = rec["first_played"]
            if new_pt > 0:
                db.record_playtime_snapshot_delta(int(target["id"]), str(rec.get("platform") or target.get("platform") or ""), new_pt, str(rec.get("last_played") or ""))
            for dp_date, dp_sec in (rec.get("daily_plays") or []):
                db.upsert_platform_daily_play(int(target["id"]), str(rec.get("platform") or target.get("platform") or ""), dp_date, dp_sec, source="nintendo_daily")

            ach_u = max(int(target.get("achievements_unlocked") or 0), int(rec.get("achievements_unlocked") or 0))
            ach_t = max(int(target.get("achievements_total") or 0), int(rec.get("achievements_total") or 0))
            ach_r = max(int(target.get("rare_achievements") or 0), int(rec.get("rare_achievements") or 0))
            if (
                ach_u > int(target.get("achievements_unlocked") or 0)
                or ach_t > int(target.get("achievements_total") or 0)
                or ach_r > int(target.get("rare_achievements") or 0)
            ):
                patch["achievements_unlocked"] = ach_u
                patch["achievements_total"] = ach_t
                patch["rare_achievements"] = ach_r
                achievements_updated += 1

            # Auto-promote to 'perfect' if Platinum or 100% achievements (>= 3 achievements)
            if (rec.get("is_platinum") or (ach_t >= 3 and ach_u >= ach_t)) and target.get("status") != "perfect":
                patch["status"] = "perfect"

            meta_changed = False
            if not target.get("release_year") and rec.get("release_year"):
                patch["release_year"] = rec["release_year"]
                meta_changed = True
            if not (target.get("genres") or []) and rec.get("genres"):
                patch["genres"] = rec["genres"]
                meta_changed = True
            if aid and not target.get("steam_appid"):
                patch["steam_appid"] = aid
                meta_changed = True
            rec_sub = str(rec.get("sub_platform") or "").strip()
            if rec_sub:
                cur_sub = str(target.get("sub_platform") or "").strip()
                better_sub = _pick_better_sub_platform(cur_sub, rec_sub, str(target.get("platform") or ""))
                if better_sub and better_sub != cur_sub:
                    patch["sub_platform"] = better_sub
                    meta_changed = True
            if ext_raw and (not target.get("external_id") or ("PPSA" in ext_raw.upper() and "PPSA" not in str(target.get("external_id") or "").upper())):
                patch["external_id"] = ext_raw
                meta_changed = True
            if rec.get("dlcs"):
                merged_d = list(target.get("dlcs") or [])
                added_d = False
                for dn in rec["dlcs"]:
                    s = str(dn or "").strip()
                    if s and not any(x.lower() == s.lower() for x in merged_d):
                        merged_d.append(s)
                        added_d = True
                if added_d:
                    patch["dlcs"] = merged_d
                    meta_changed = True
            if meta_changed:
                metadata_updated += 1

            if patch:
                updated = db.update_game(target["id"], patch)
                if updated:
                    games_calibrated += 1
                    _index_new_or_updated_game(idx_map, updated)
        elif not existing_only:
            nm = (rec.get("name") or "").strip()
            pt_sec = int(rec.get("playtime_seconds") or 0)
            if not nm or nm.startswith("Steam App ") or pt_sec < min_sec_import:
                continue
            if is_non_game_or_launcher(name=nm, steam_appid=aid):
                continue
            if settings.get("hide_demo_games", True) and is_demo_or_trial_game(nm):
                continue
            # Never import standalone DLC/Goodies/OST/Upgrade rows; attach to base game if present
            dlc_sp = config.split_dlc_title(nm)
            if dlc_sp:
                base_ck = _canon_key(dlc_sp[0])
                base_hits = by_canon_all.get(base_ck) or []
                if base_hits:
                    bg = base_hits[0]
                    cur_dlcs = list(bg.get("dlcs") or [])
                    if not any(x.lower() == dlc_sp[1].lower() for x in cur_dlcs):
                        cur_dlcs.append(dlc_sp[1])
                        db.update_game(bg["id"], {"dlcs": cur_dlcs})
                        bg["dlcs"] = cur_dlcs
                continue
            status = "perfect" if (rec.get("is_platinum") or (rec["achievements_total"] >= 3 and rec["achievements_unlocked"] >= rec["achievements_total"])) else "playing"
            created = db.create_game(
                {
                    "name": nm,
                    "platform": rec["platform"] or "Windows",
                    "sub_platform": str(rec.get("sub_platform") or ""),
                    "genres": rec["genres"],
                    "release_year": rec["release_year"],
                    "status": status,
                    "auto_capture": False,
                    "steam_appid": aid,
                    "external_id": rec["external_id"],
                    "achievements_unlocked": rec["achievements_unlocked"],
                    "achievements_total": rec["achievements_total"],
                    "rare_achievements": rec["rare_achievements"],
                    "notes": f"由平台同步导入（{rec['playtime_source']}）",
                }
            )
            created = db.update_game(
                created["id"],
                {
                    "platform_playtime_seconds": pt_sec,
                    "playtime_source": rec["playtime_source"],
                    "playtime_synced_at": now_ts,
                    "platform_last_played": rec["last_played"],
                    **({"dlcs": rec["dlcs"]} if rec.get("dlcs") else {}),
                },
            ) or created
            games_imported += 1
            _index_new_or_updated_game(idx_map, created)

    try:
        db.cleanup_and_merge_dlc_games()
    except Exception:
        pass

    steam_meta_enriched = 0
    if enrich_steam_meta:
        _rep(70, "正在补充缺失的 Steam 发行年份与游戏类型...")
        steam_meta_enriched = _enrich_steam_store_metadata(
            db.list_games(),
            progress_cb=lambda m: _rep(73, m),
            max_lookups=35,
        )
        metadata_updated += steam_meta_enriched

    auth_alerts = record_platform_auth_results(source_reports)

    # Phase 3: Default automatic incremental detailed achievements/trophies sync scoped to selected platforms!
    ach_detail_games = 0
    ach_detail_items = 0
    if sync_achievements_detail and not (cancel_check and cancel_check()):
        auth_failed_providers = {
            str(r.get("auth_provider") or _provider_key_from_source(str(r.get("source") or "")))
            for r in source_reports
            if r.get("auth_expired")
        }
        auth_failed_providers.discard("")
        ach_plats: set[str] = set()
        if ("steam_api" in sources or "steam_local" in sources) and "steam_api" not in auth_failed_providers:
            ach_plats.add("steam")
        if "psn" in sources and "psn" not in auth_failed_providers:
            ach_plats.add("psn")
        if "xbox" in sources and "xbox" not in auth_failed_providers:
            ach_plats.add("xbox")
        if "gog_local" in sources:
            ach_plats.add("gog")
        if ach_plats:
            _rep(76, "正在增量同步各平台成就 / 奖杯明细...")
            try:
                from app import achievements_service
                ach_res = achievements_service.batch_sync_all_achievements(
                    only_missing=True,
                    scope="played",
                    workers=8,
                    platforms_filter=ach_plats,
                    progress_cb=lambda p, m: _rep(min(99, 76 + int(p * 0.23)), f"成就/奖杯明细：{m}"),
                    cancel_check=cancel_check,
                    warn_cb=warn_cb,
                )
                ach_detail_games = int(ach_res.get("synced_games") or 0)
                ach_detail_items = int(ach_res.get("synced_items") or 0)
            except Exception as exc:
                from app.task_manager import TaskCancelledError
                if isinstance(exc, TaskCancelledError):
                    raise
                if warn_cb:
                    warn_cb(f"成就/奖杯明细同步异常：{exc}")

    if games_calibrated or games_imported or ach_detail_items:
        try:
            from app import rinne_persona
            rinne_persona.invalidate_library_context()
        except Exception:
            pass

    ach_det_txt = f" · 成就明细 {ach_detail_games} 款/{ach_detail_items} 项" if ach_detail_items > 0 else ""
    _rep(100, f"同步校准完成：校准 {games_calibrated} 款（时长 {playtime_updated} · 成就 {achievements_updated}{ach_det_txt} · 年份/类型 {metadata_updated}）")
    imp_txt = f" · 新导入 {games_imported} 款" if games_imported else ""
    failed_reps = [r for r in source_reports if not r.get("ok")]
    warn_txt = ""
    if failed_reps:
        warn_txt = " ⚠️ " + "；".join(f"{r.get('source', '平台')}: {r.get('message', '失败')}" for r in failed_reps[:2])
    return {
        "ok": True,
        "games_calibrated": games_calibrated,
        "playtime_updated": playtime_updated,
        "achievements_updated": achievements_updated,
        "ach_detail_games": ach_detail_games,
        "ach_detail_items": ach_detail_items,
        "metadata_updated": metadata_updated,
        "games_imported": games_imported,
        "source_reports": source_reports,
        "auth_alerts": auth_alerts,
        "summary_text": f"平台校准完成：{games_calibrated} 款游戏已更新（时长 {playtime_updated} / 成就 {achievements_updated}{ach_det_txt} / 元数据 {metadata_updated}{imp_txt}）{warn_txt}",
    }


def _get_installed_steam_appids() -> set[str]:
    out: set[str] = set()
    sp = steam_import.find_steam_path()
    if not sp:
        return out
    for lib in steam_import.get_steam_library_folders(sp):
        sapps = lib / "steamapps"
        if not sapps.exists():
            continue
        for acf in sapps.glob("appmanifest_*.acf"):
            m = re.match(r"appmanifest_(\d+)\.acf$", acf.name, re.I)
            if m:
                out.add(m.group(1))
    return out


def _rehydrate_catalog_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Refresh in_library / matched_game_id / installed_locally on cached catalog items against live DB (<20ms)."""
    existing_games = db.list_games()
    installed_steam_ids = _get_installed_steam_appids()
    idx_map = _build_existing_game_index(existing_games)

    not_local_count = 0
    not_in_lib_count = 0
    items = payload.get("items") or []
    for it in items:
        aid = str(it.get("steam_appid") or "").strip()
        ed_hit = _match_existing_edition(idx_map, it)
        matched = ed_hit[0] if ed_hit else _match_existing_game(idx_map, it)
        is_local = False
        if aid and aid in installed_steam_ids:
            is_local = True
        elif matched and (matched.get("process_names") or matched.get("editions")):
            is_local = True
        in_lib = matched is not None
        it["in_library"] = in_lib
        it["matched_game_id"] = matched["id"] if matched else None
        it["installed_locally"] = is_local
        if not is_local:
            not_local_count += 1
        if not in_lib:
            not_in_lib_count += 1

    payload["total"] = len(items)
    payload["not_local_count"] = not_local_count
    payload["not_in_library_count"] = not_in_lib_count
    return payload


def load_cached_platform_catalog() -> dict[str, Any] | None:
    if not CATALOG_CACHE_FILE.exists():
        return None
    try:
        raw = json.loads(CATALOG_CACHE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            return None
        hydrated = _rehydrate_catalog_payload(raw)
        hydrated["cached"] = True
        return hydrated
    except Exception:
        return None


def preview_platform_catalog(
    sources: list[str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    warn_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Collect & return ALL games across connected platforms concurrently with live progress & disk caching.

    Cross-fills unnamed Steam localconfig AppIDs using GOG Galaxy 2.0's local DB so uninstalled
    Steam / PlayStation / Epic / GOG / Xbox / Ubisoft / EA / Switch games display with full titles & stats.
    """
    t0 = time.perf_counter()
    settings = db.get_all_settings()
    if not sources:
        sources = []
        if _find_steam_localconfigs():
            sources.append("steam_local")
        if GOG_GALAXY_DB_PATH.exists():
            sources.append("gog_local")
        if settings.get("sync_steam_api_key"):
            sources.append("steam_api")
        if settings.get("sync_psn_npsso"):
            sources.append("psn")
        if settings.get("sync_xbox_refresh_token") or settings.get("sync_xbox_api_key"):
            sources.append("xbox")
        if settings.get("sync_epic_refresh_token"):
            sources.append("epic")
        if settings.get("sync_exophase_username"):
            sources.append("exophase")
        if settings.get("sync_nintendo_session_token"):
            sources.append("nintendo")

    def _prog(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    src_labels = [_SOURCE_DISPLAY_LABELS.get(s, s) for s in sources]
    _prog(5, f"正在并发拉取 {len(sources)} 个平台云端库（{' / '.join(src_labels) or '本地库'}）...")

    def _run_one(src_key: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
        if cancel_check and cancel_check():
            return src_key, [], {"ok": False, "source": src_key, "message": "已取消"}
        try:
            if src_key == "steam_local":
                recs, rep = _collect_steam_local()
            elif src_key == "gog_local":
                recs, rep = _collect_gog_local()
            elif src_key == "steam_api":
                recs, rep = _collect_steam_api(
                    str(settings.get("sync_steam_api_key") or ""),
                    str(settings.get("sync_steam_id") or ""),
                    matched_appids_hint=set(),
                )
            elif src_key == "psn":
                recs, rep = _collect_psn(str(settings.get("sync_psn_npsso") or ""))
            elif src_key == "xbox":
                if str(settings.get("sync_xbox_refresh_token") or "").strip():
                    recs, rep = _collect_xbox_direct(str(settings.get("sync_xbox_refresh_token") or ""))
                else:
                    recs, rep = _collect_xbox(str(settings.get("sync_xbox_api_key") or ""))
            elif src_key == "epic":
                recs, rep = _collect_epic_direct(
                    str(settings.get("sync_epic_refresh_token") or ""),
                    str(settings.get("sync_epic_account_id") or ""),
                )
            elif src_key == "exophase":
                recs, rep = _collect_exophase(str(settings.get("sync_exophase_username") or ""))
            elif src_key == "nintendo":
                recs, rep = _collect_nintendo_switch(
                    str(settings.get("sync_nintendo_session_token") or ""),
                    locale=str(settings.get("sync_nintendo_locale") or "zh-HK"),
                )
            else:
                return src_key, [], {"ok": False, "source": src_key, "message": "未知平台"}
            return src_key, recs, rep
        except Exception as exc:
            return src_key, [], {"ok": False, "source": src_key, "message": f"读取异常：{exc}"}

    all_records: list[dict[str, Any]] = []
    source_reports: list[dict[str, Any]] = []
    done_names: list[str] = []
    pending_set = set(sources)

    if sources:
        workers = max(1, min(6, len(sources)))
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gc-catalog")
        futs = {pool.submit(_run_one, sk): sk for sk in sources}
        done_cnt = 0
        try:
            for fut in as_completed(futs, timeout=45):
                if cancel_check and cancel_check():
                    for f in futs:
                        f.cancel()
                    raise RuntimeError("已取消平台云端库拉取")
                sk, recs, rep = fut.result()
                all_records.extend(recs)
                source_reports.append(rep)
                _emit_source_report_now(sk, rep, warn_cb=warn_cb)
                done_cnt += 1
                pending_set.discard(sk)
                lbl = _SOURCE_DISPLAY_LABELS.get(sk, sk)
                if rep.get("ok"):
                    done_names.append(f"{lbl}({len(recs)})")
                elif rep.get("auth_expired"):
                    done_names.append(f"{lbl}(凭证过期!)")
                else:
                    done_names.append(f"{lbl}(异常)")
                pct = 8 + int((done_cnt / max(1, len(sources))) * 80)
                wait_txt = (
                    f" · 等待 {' / '.join(_SOURCE_DISPLAY_LABELS.get(x, x) for x in sources if x in pending_set)}"
                    if pending_set
                    else ""
                )
                _prog(pct, f"已完成 {done_cnt}/{len(sources)}：{'、'.join(done_names[-4:])}{wait_txt}")
        except TimeoutError:
            for sk in list(pending_set):
                lbl = _SOURCE_DISPLAY_LABELS.get(sk, sk)
                t_rep = {"ok": False, "source": lbl, "message": "连接超时（已跳过，若凭证异常请检查授权设置）"}
                source_reports.append(t_rep)
                _emit_source_report_now(sk, t_rep, warn_cb=warn_cb)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    _prog(91, f"正在去重汇总 {len(all_records)} 条平台记录并比对本机入库状态...")

    # Cross-fill unnamed Steam AppIDs from GOG Galaxy / Steam API records
    steam_names_lookup: dict[str, str] = {}
    for r in all_records:
        aid = str(r.get("steam_appid") or "").strip()
        nm = str(r.get("name") or "").strip()
        if aid and nm and not nm.startswith("Steam App "):
            steam_names_lookup.setdefault(aid, nm)

    merged_map: dict[str, dict[str, Any]] = {}
    for raw_rec in all_records:
        rec = dict(raw_rec)
        aid = str(rec.get("steam_appid") or "").strip()
        if aid and not rec.get("name") and aid in steam_names_lookup:
            rec["name"] = steam_names_lookup[aid]
        nm = str(rec.get("name") or "").strip()
        if not nm or nm.startswith("Steam App "):
            continue
        if is_non_game_or_launcher(name=nm, steam_appid=aid):
            continue
        ck = _canon_key(nm)
        ext = str(rec.get("external_id") or "").strip().lower()
        pfam = _platform_family(rec.get("platform") or "")
        sub_k = str(rec.get("sub_platform") or "").strip().lower() if pfam in ("nintendo", "psn", "xbox") else ""
        if aid:
            key = f"steam:{aid}"
        elif ck:
            if sub_k:
                key = f"name:{ck}:{pfam}:{sub_k}"
                blank_key = f"name:{ck}:{pfam}:"
                if blank_key in merged_map and key not in merged_map:
                    merged_map[key] = merged_map.pop(blank_key)
            else:
                prefix = f"name:{ck}:{pfam}:"
                existing_sub_keys = [k for k in merged_map if k.startswith(prefix) and k != prefix]
                if existing_sub_keys:
                    existing_sub_keys.sort(
                        key=lambda k: _MODERN_SUB_RANK.get(str(merged_map[k].get("sub_platform") or ""), 0),
                        reverse=True,
                    )
                    key = existing_sub_keys[0]
                else:
                    key = prefix
        else:
            key = f"ext:{ext}"
        if not key or (key.endswith(":") and not (ck and not aid)):
            continue

        prev = merged_map.get(key)
        if prev is None:
            merged_map[key] = rec
            continue

        r_pt = int(rec.get("playtime_seconds") or 0)
        p_pt = int(prev.get("playtime_seconds") or 0)
        if r_pt > 0 and (p_pt == 0 or rec["source_rank"] > prev["source_rank"] or (rec["source_rank"] == prev["source_rank"] and r_pt > p_pt)):
            prev["playtime_seconds"] = r_pt
            prev["playtime_source"] = rec["playtime_source"]
            prev["source_rank"] = rec["source_rank"]
        if not prev["steam_appid"] and aid:
            prev["steam_appid"] = aid
        if not prev["external_id"] and rec["external_id"]:
            prev["external_id"] = rec["external_id"]
        if rec.get("sub_platform"):
            prev["sub_platform"] = _pick_better_sub_platform(
                str(prev.get("sub_platform") or ""),
                str(rec.get("sub_platform") or ""),
                str(prev.get("platform") or ""),
            )
        if (rec.get("last_played") or "") > (prev.get("last_played") or ""):
            prev["last_played"] = rec["last_played"]
        prev["achievements_unlocked"] = max(int(prev.get("achievements_unlocked") or 0), int(rec.get("achievements_unlocked") or 0))
        prev["achievements_total"] = max(int(prev.get("achievements_total") or 0), int(rec.get("achievements_total") or 0))
        prev["rare_achievements"] = max(int(prev.get("rare_achievements") or 0), int(rec.get("rare_achievements") or 0))
        prev["is_platinum"] = bool(prev.get("is_platinum") or rec.get("is_platinum"))
        if not prev.get("release_year") and rec.get("release_year"):
            prev["release_year"] = rec["release_year"]
        if not prev.get("genres") and rec.get("genres"):
            prev["genres"] = rec["genres"]
        if not prev.get("cover_url") and rec.get("cover_url"):
            prev["cover_url"] = rec["cover_url"]

    items: list[dict[str, Any]] = []
    plat_counts: dict[str, int] = {}
    for key, rec in merged_map.items():
        aid = str(rec.get("steam_appid") or "").strip()
        plat = rec.get("platform") or "Windows"
        plat_counts[plat] = plat_counts.get(plat, 0) + 1
        items.append(
            {
                "key": key,
                "name": rec["name"],
                "platform": plat,
                "sub_platform": str(rec.get("sub_platform") or ""),
                "steam_appid": aid,
                "external_id": rec.get("external_id") or "",
                "playtime_seconds": int(rec.get("playtime_seconds") or 0),
                "playtime_source": rec.get("playtime_source") or "",
                "last_played": rec.get("last_played") or "",
                "achievements_unlocked": int(rec.get("achievements_unlocked") or 0),
                "achievements_total": int(rec.get("achievements_total") or 0),
                "rare_achievements": int(rec.get("rare_achievements") or 0),
                "is_platinum": bool(rec.get("is_platinum")),
                "release_year": rec.get("release_year"),
                "genres": rec.get("genres") or [],
                "cover_url": rec.get("cover_url") or "",
                "is_demo": is_demo_or_trial_game(rec["name"]),
                "in_library": False,
                "matched_game_id": None,
                "installed_locally": False,
            }
        )

    plat_order = ["Steam", "PlayStation", "Switch / NS2", "Xbox / XGP", "Epic Games", "GOG", "Ubisoft", "EA App", "Windows"]
    ordered_plats = [{"platform": p, "count": plat_counts[p]} for p in plat_order if p in plat_counts]
    for p, cnt in sorted(plat_counts.items()):
        if p not in plat_order:
            ordered_plats.append({"platform": p, "count": cnt})

    auth_alerts = record_platform_auth_results(source_reports)
    elapsed = round(time.perf_counter() - t0, 1)
    payload: dict[str, Any] = {
        "ok": True,
        "cached": False,
        "fetched_at": db.now_iso(),
        "elapsed_seconds": elapsed,
        "total": len(items),
        "not_local_count": 0,
        "not_in_library_count": 0,
        "platforms": ordered_plats,
        "source_reports": source_reports,
        "auth_alerts": auth_alerts,
        "items": items,
    }
    payload = _rehydrate_catalog_payload(payload)
    payload["items"].sort(
        key=lambda x: (
            -(x["playtime_seconds"]),
            0 if not x["in_library"] else 1,
            x["name"].lower(),
        )
    )
    try:
        _atomic_write_json(CATALOG_CACHE_FILE, payload)
    except Exception:
        pass
    _prog(100, f"已聚合 {len(payload['items'])} 款全平台云端游戏（并发耗时 {elapsed}s）")
    return payload


def import_platform_catalog_items(
    items: list[dict[str, Any]],
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Import or calibrate user-selected games from the cloud/non-local platform catalog into the library."""
    if progress_cb:
        progress_cb(2, "正在读取现有游戏库索引...")
    existing_games = db.list_games()
    idx_map = _build_existing_game_index(existing_games)

    now_ts = db.now_iso()
    created_count = 0
    updated_count = 0
    imported_ids: list[int] = []
    total = len(items)

    for idx, rec in enumerate(items, 1):
        nm = str(rec.get("name") or "").strip()
        if progress_cb and (idx == 1 or idx % 5 == 0 or idx == total):
            pct = int(5 + (idx / max(1, total)) * 93)
            progress_cb(pct, f"[{idx}/{total}] 正在入库《{nm[:26]}》...")
        if not nm:
            continue
        aid = str(rec.get("steam_appid") or "").strip()
        if is_non_game_or_launcher(name=nm, steam_appid=aid):
            continue
        plat = str(rec.get("platform") or "Windows").strip()
        ext = str(rec.get("external_id") or "").strip()
        pfam = _platform_family(plat)

        pt_sec = max(0, int(rec.get("playtime_seconds") or 0))
        ach_u = max(0, int(rec.get("achievements_unlocked") or 0))
        ach_t = max(0, int(rec.get("achievements_total") or 0))
        ach_r = max(0, int(rec.get("rare_achievements") or 0))
        is_plat = bool(rec.get("is_platinum"))
        lp = str(rec.get("last_played") or "")
        src_lbl = str(rec.get("playtime_source") or f"{plat} 云端库")
        rel_yr = rec.get("release_year")
        genres = rec.get("genres") if isinstance(rec.get("genres"), list) else []

        # 1. Check if this platform version ALREADY exists as an edition inside a merged multi-platform game!
        ed_hit = _match_existing_edition(idx_map, rec)
        if ed_hit:
            ed_game, ed_row = ed_hit
            ed_patch: dict[str, Any] = {}
            if pt_sec > int(ed_row.get("playtime_seconds") or 0):
                ed_patch["playtime_seconds"] = pt_sec
                ed_patch["source_label"] = src_lbl
            if lp and lp > str(ed_row.get("last_played") or ""):
                ed_patch["last_played"] = lp
            rec_sub = str(rec.get("sub_platform") or "").strip()
            if rec_sub:
                cur_ed_sub = str(ed_row.get("sub_platform") or "").strip()
                better_ed_sub = _pick_better_sub_platform(cur_ed_sub, rec_sub, str(ed_row.get("platform") or ""))
                if better_ed_sub and better_ed_sub != cur_ed_sub:
                    ed_patch["sub_platform"] = better_ed_sub
            if is_plat and ed_row.get("status") != "perfect":
                ed_patch["status"] = "perfect"
            if ed_patch:
                db.update_game_edition(int(ed_row["id"]), ed_patch)
                updated_count += 1
            if nm and nm.lower() != str(ed_game.get("name") or "").lower():
                try:
                    db.add_game_aliases(int(ed_game["id"]), [nm])
                except Exception:
                    pass
            imported_ids.append(int(ed_game["id"]))
            if _platform_family(ed_game.get("platform") or "") != pfam:
                continue

        target = _match_existing_game(idx_map, rec)
        if target:
            patch: dict[str, Any] = {}
            if pt_sec > int(target.get("platform_playtime_seconds") or 0) and target.get("playtime_source") not in ("手动校准", "多平台合计"):
                patch["platform_playtime_seconds"] = pt_sec
                patch["playtime_source"] = src_lbl
                patch["playtime_synced_at"] = now_ts
            if lp and lp > str(target.get("platform_last_played") or ""):
                patch["platform_last_played"] = lp
            if ach_u > int(target.get("achievements_unlocked") or 0) or ach_t > int(target.get("achievements_total") or 0):
                patch["achievements_unlocked"] = max(ach_u, int(target.get("achievements_unlocked") or 0))
                patch["achievements_total"] = max(ach_t, int(target.get("achievements_total") or 0))
                patch["rare_achievements"] = max(ach_r, int(target.get("rare_achievements") or 0))
            if (is_plat or (ach_t >= 3 and ach_u >= ach_t)) and target.get("status") != "perfect":
                patch["status"] = "perfect"
            if rel_yr and not target.get("release_year"):
                patch["release_year"] = int(rel_yr)
            if genres and not (target.get("genres") or []):
                patch["genres"] = genres
            if aid and not target.get("steam_appid") and _platform_family(target.get("platform") or "") in ("steam", "pc", "windows"):
                patch["steam_appid"] = aid
            rec_sub = str(rec.get("sub_platform") or "").strip()
            if rec_sub and _platform_family(target.get("platform") or "") == pfam:
                cur_sub = str(target.get("sub_platform") or "").strip()
                better_sub = _pick_better_sub_platform(cur_sub, rec_sub, str(target.get("platform") or ""))
                if better_sub and better_sub != cur_sub:
                    patch["sub_platform"] = better_sub
            if ext and _platform_family(target.get("platform") or "") == pfam and (
                not target.get("external_id")
                or (any(k in ext.upper() for k in ("PPSA", "CUSA")) and "NPWR" in str(target.get("external_id") or "").upper())
            ):
                patch["external_id"] = ext
            if nm and nm.lower() != str(target.get("name") or "").lower():
                try:
                    db.add_game_aliases(int(target["id"]), [nm])
                except Exception:
                    pass
            if patch:
                updated_g = db.update_game(target["id"], patch) or target
                _index_new_or_updated_game(idx_map, updated_g)
                updated_count += 1
            imported_ids.append(int(target["id"]))
        else:
            status = (
                "perfect"
                if (is_plat or (ach_t >= 3 and ach_u >= ach_t))
                else ("playing" if pt_sec > 0 else "wishlist")
            )
            created = db.create_game(
                {
                    "name": nm,
                    "platform": plat,
                    "sub_platform": str(rec.get("sub_platform") or ""),
                    "genres": genres,
                    "release_year": int(rel_yr) if rel_yr else None,
                    "status": status,
                    "auto_capture": False,
                    "steam_appid": aid,
                    "external_id": ext,
                    "achievements_unlocked": ach_u,
                    "achievements_total": ach_t,
                    "rare_achievements": ach_r,
                    "notes": f"云端 / 非本机平台同步（{src_lbl}）",
                }
            )
            created = db.update_game(
                created["id"],
                {
                    "platform_playtime_seconds": pt_sec,
                    "playtime_source": src_lbl,
                    "playtime_synced_at": now_ts,
                    "platform_last_played": lp,
                },
            ) or created
            created_count += 1
            imported_ids.append(int(created["id"]))
            _index_new_or_updated_game(idx_map, created)

    summary = f"云端平台库入库完成：新增 {created_count} 款 · 更新 {updated_count} 款"
    if progress_cb:
        progress_cb(100, summary)
    return {
        "ok": True,
        "created": created_count,
        "updated": updated_count,
        "game_ids": imported_ids,
        "summary_text": summary,
    }


# --- Nintendo Account Pure-Local OAuth 2.0 + PKCE (`com.nintendo.znej`) ---

_NINTENDO_CLIENT_ID = "5c38e31cd085304b"
_NINTENDO_REDIRECT_URI = "npf5c38e31cd085304b://auth"
_NINTENDO_SCOPE = "openid user user.mii user.email user.links[].id"
_NINTENDO_UA = "com.nintendo.znej/2.7.0 (iOS/18.0)"
_NINTENDO_PKCE_LOCK = threading.Lock()
_NINTENDO_PKCE_STORE: dict[str, tuple[str, float]] = {}  # state -> (code_verifier, created_ts)


def start_nintendo_oauth() -> dict[str, Any]:
    """Generate a fresh Nintendo official OAuth 2.0 + PKCE authorization link (runs 100% locally)."""
    now_t = time.time()
    state = base64.urlsafe_b64encode(secrets.token_bytes(36)).decode("ascii").rstrip("=")
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")

    with _NINTENDO_PKCE_LOCK:
        # Prune expired PKCE states (> 30 min)
        for k in [k for k, (_, ts) in _NINTENDO_PKCE_STORE.items() if k != "__latest__" and now_t - ts > 1800]:
            _NINTENDO_PKCE_STORE.pop(k, None)
        _NINTENDO_PKCE_STORE[state] = (verifier, now_t)
        _NINTENDO_PKCE_STORE["__latest__"] = (verifier, now_t)

    params = {
        "state": state,
        "redirect_uri": _NINTENDO_REDIRECT_URI,
        "client_id": _NINTENDO_CLIENT_ID,
        "scope": _NINTENDO_SCOPE,
        "response_type": "session_token_code",
        "session_token_code_challenge": challenge,
        "session_token_code_challenge_method": "S256",
        "theme": "login_form",
    }
    auth_url = "https://accounts.nintendo.com/connect/1.0.0/authorize?" + urllib.parse.urlencode(params)
    return {"ok": True, "auth_url": auth_url, "state": state}


def _nintendo_exchange_tokens(client: httpx.Client, session_token: str) -> tuple[str, str]:
    """Exchange a persistent Nintendo `session_token` for short-lived `(id_token, access_token)`."""
    r = client.post(
        "https://accounts.nintendo.com/connect/1.0.0/api/token",
        json={
            "client_id": _NINTENDO_CLIENT_ID,
            "session_token": session_token.strip(),
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer-session-token",
        },
        headers={"User-Agent": _NINTENDO_UA, "Accept": "application/json"},
        timeout=8.0,
    )
    if r.status_code != 200:
        detail = ""
        try:
            j = r.json() or {}
            detail = j.get("error_description") or j.get("error") or ""
        except Exception:
            detail = r.text[:160]
        raise RuntimeError(f"任天堂授权已过期或失效 (HTTP {r.status_code})：{detail or '请重新点击「打开任天堂官方授权页」授权'}")
    data = r.json() or {}
    id_tok = str(data.get("id_token") or "").strip()
    acc_tok = str(data.get("access_token") or "").strip()
    if not id_tok and not acc_tok:
        raise RuntimeError("任天堂未返回有效访问令牌，请重新授权")
    return id_tok, acc_tok


def complete_nintendo_oauth(
    callback_input: str,
    state_hint: str = "",
    locale: str = "zh-HK",
) -> dict[str, Any]:
    """Exchange the user-pasted `npf5c38e31cd085304b://auth#session_token_code=...` redirect link for a 2-year local `session_token`."""
    raw = (callback_input or "").strip()
    if not raw:
        raise ValueError("请粘贴从任天堂「选择此人」按钮右键复制的完整链接（npf5c38e31cd085304b://auth#...）")

    code = ""
    st = (state_hint or "").strip()
    direct_session_token = ""

    if "session_token_code=" in raw:
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.fragment or parsed.query)
        code = (qs.get("session_token_code") or [""])[0].strip()
        if qs.get("state"):
            st = (qs.get("state") or [st])[0].strip()
        if not code:
            m = re.search(r"session_token_code=([^&#\s]+)", raw)
            if m:
                code = urllib.parse.unquote(m.group(1)).strip()
    elif raw.startswith("npf"):
        raise ValueError("链接中未找到 session_token_code，请确认复制的是「选择此人」按钮的链接地址")
    elif raw.count(".") == 2 and len(raw) > 120:
        # User pasted a pre-existing session_token directly
        direct_session_token = raw
    else:
        # Bare session_token_code
        code = raw

    with _build_client(timeout=14.0) as client:
        if direct_session_token:
            session_token = direct_session_token
        else:
            with _NINTENDO_PKCE_LOCK:
                verifier = ""
                if st and st in _NINTENDO_PKCE_STORE:
                    verifier = _NINTENDO_PKCE_STORE[st][0]
                elif "__latest__" in _NINTENDO_PKCE_STORE:
                    verifier = _NINTENDO_PKCE_STORE["__latest__"][0]
            if not verifier:
                raise RuntimeError("本机授权会话已过期（可能重启过服务），请重新点击「① 打开任天堂官方授权页」并复制新链接")

            r = client.post(
                "https://accounts.nintendo.com/connect/1.0.0/api/session_token",
                data={
                    "client_id": _NINTENDO_CLIENT_ID,
                    "session_token_code": code,
                    "session_token_code_verifier": verifier,
                },
                headers={"User-Agent": _NINTENDO_UA, "Accept": "application/json"},
                timeout=14.0,
            )
            if r.status_code != 200:
                err_msg = ""
                try:
                    j = r.json() or {}
                    err_msg = j.get("error_description") or j.get("error") or ""
                except Exception:
                    err_msg = r.text[:180]
                raise RuntimeError(
                    f"换取任天堂 session_token 失败 (HTTP {r.status_code})：{err_msg or '一次性授权码已过期或被使用，请重新打开授权页复制最新链接'}"
                )
            session_token = str((r.json() or {}).get("session_token") or "").strip()
            if not session_token:
                raise RuntimeError("任天堂未返回 session_token，请重试授权")
            if st:
                with _NINTENDO_PKCE_LOCK:
                    _NINTENDO_PKCE_STORE.pop(st, None)

        # Immediately validate token & fetch Nintendo nickname (best-effort)
        id_tok, acc_tok = _nintendo_exchange_tokens(client, session_token)
        nickname = ""
        if acc_tok:
            try:
                ru = client.get(
                    "https://api.accounts.nintendo.com/2.0.0/users/me",
                    headers={"Authorization": f"Bearer {acc_tok}", "User-Agent": _NINTENDO_UA, "Accept": "application/json"},
                    timeout=8.0,
                )
                if ru.status_code == 200:
                    uj = ru.json() or {}
                    nickname = str(uj.get("nickname") or uj.get("screenName") or "").strip()
            except Exception:
                pass

    loc = (locale or "zh-HK").strip() or "zh-HK"
    db.update_settings(
        {
            "sync_nintendo_session_token": session_token,
            "sync_nintendo_nickname": nickname,
            "sync_nintendo_locale": loc,
        }
    )
    who = f"（{nickname}）" if nickname else ""
    return {
        "ok": True,
        "nickname": nickname,
        "locale": loc,
        "message": f"任天堂账号{who}本地授权成功！凭证仅存本机 SQLite（最长 2 年有效），现在可直接校准或浏览 Switch / NS2 全库",
    }


def _collect_nintendo_switch(
    session_token: str,
    locale: str = "zh-HK",
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch exact minute-level Nintendo Switch / NS2 (and linked 3DS / Wii U) play histories using local OAuth token."""
    tok = (session_token or "").strip()
    if not tok:
        return [], {"ok": False, "source": "Nintendo 账号", "message": "未授权任天堂账号"}

    loc = (locale or "zh-HK").strip() or "zh-HK"
    try:
        with _build_client(timeout=14.0) as client:
            if progress_cb:
                progress_cb("正在换取任天堂临时访问令牌...")
            id_tok, acc_tok = _nintendo_exchange_tokens(client, tok)

            if progress_cb:
                progress_cb("正在拉取任天堂 Switch / NS2 官方游玩记录...")

            def _fetch_endpoint(url: str, bearer: str) -> httpx.Response:
                return client.get(
                    url,
                    headers={
                        "Authorization": f"Bearer {bearer}",
                        "User-Agent": _NINTENDO_UA,
                        "gentry-locale": loc,
                        "Accept": "application/json",
                    },
                    timeout=14.0,
                )

            base_ep = "https://app-api.znej.nintendo.com/api/v2.0/users/me/play_histories"
            bearer = id_tok or acc_tok
            resp = _fetch_endpoint(base_ep, bearer)
            if resp.status_code == 401 and acc_tok and bearer != acc_tok:
                bearer = acc_tok
                resp = _fetch_endpoint(base_ep, bearer)

            if resp.status_code != 200:
                err_txt = ""
                try:
                    ej = resp.json() or {}
                    err_txt = ej.get("detail") or ej.get("title") or ej.get("error_description") or ""
                except Exception:
                    err_txt = resp.text[:160]
                is_auth_err = resp.status_code in (401, 403)
                return [], {
                    "ok": False,
                    "source": "Nintendo 账号",
                    "auth_expired": is_auth_err,
                    "message": (
                        f"任天堂授权已过期或失效 (HTTP {resp.status_code})：{err_txt or '请重新点击「打开任天堂官方授权页」授权'}"
                        if is_auth_err
                        else f"拉取游玩记录失败 (HTTP {resp.status_code})：{err_txt or '请检查代理或重新授权'}"
                    ),
                }

            payload = resp.json() or {}
            raw_entries: list[dict[str, Any]] = []
            daily_by_tid: dict[str, list[tuple[str, int]]] = {}

            def _harvest_recent(arr: Any) -> None:
                if not isinstance(arr, list):
                    return
                for day_obj in arr:
                    if not isinstance(day_obj, dict):
                        continue
                    p_date = str(day_obj.get("playedDate") or "")[:10]
                    if len(p_date) < 10:
                        continue
                    for d_item in (day_obj.get("dailyPlayHistories") or []):
                        if not isinstance(d_item, dict):
                            continue
                        dtid = str(d_item.get("titleId") or d_item.get("title_id") or "").strip()
                        try:
                            dsec = max(0, int(round(float(d_item.get("totalPlayedMinutes") or 0) * 60)))
                        except Exception:
                            dsec = 0
                        if dtid and dsec > 0:
                            daily_by_tid.setdefault(dtid, []).append((p_date, dsec))

            if isinstance(payload, list):
                raw_entries.extend([x for x in payload if isinstance(x, dict)])
            elif isinstance(payload, dict):
                _harvest_recent(payload.get("recentPlayHistories"))
                for list_key in ("playHistories", "archivedPlayHistories", "legacyPlayHistories", "items"):
                    arr = payload.get(list_key)
                    if isinstance(arr, list):
                        raw_entries.extend([x for x in arr if isinstance(x, dict)])
                # Handle optional pagination cursor if Nintendo returns multiple pages
                next_tok = payload.get("nextPageToken") or payload.get("next_page_token")
                page_guard = 0
                while next_tok and page_guard < 10:
                    page_guard += 1
                    r_next = _fetch_endpoint(f"{base_ep}?pageToken={urllib.parse.quote(str(next_tok))}", bearer)
                    if r_next.status_code != 200:
                        break
                    pj = r_next.json() or {}
                    _harvest_recent(pj.get("recentPlayHistories"))
                    for list_key in ("playHistories", "archivedPlayHistories", "legacyPlayHistories", "items"):
                        arr = pj.get(list_key)
                        if isinstance(arr, list):
                            raw_entries.extend([x for x in arr if isinstance(x, dict)])
                    next_tok = pj.get("nextPageToken") or pj.get("next_page_token")

            dedup_map: dict[str, dict[str, Any]] = {}
            for row in raw_entries:
                title = str(row.get("titleName") or row.get("name") or row.get("title") or "").strip()
                if not title:
                    continue
                tid = str(row.get("titleId") or row.get("title_id") or "").strip()
                dev = str(row.get("deviceType") or row.get("platform") or "HAC").strip().upper()
                if dev in ("CTR", "3DS", "NINTENDO_3DS"):
                    plat = "掌机实机"
                    sub_plat = "3DS"
                elif dev in ("WUP", "WIIU", "WII_U"):
                    plat = "掌机实机"
                    sub_plat = "Wii U"
                elif dev == "BEE" or (tid and tid.lower().startswith("0400")):
                    plat = "Switch / NS2"
                    sub_plat = "NS2"
                else:
                    plat = "Switch / NS2"
                    sub_plat = "Switch"

                mins_raw = row.get("totalPlayedMinutes")
                if mins_raw is None:
                    mins_raw = row.get("playedMinutes") if row.get("playedMinutes") is not None else row.get("total_played_minutes")
                try:
                    pt_sec = max(0, int(round(float(mins_raw or 0) * 60)))
                except Exception:
                    pt_sec = 0

                lp = _iso_utc_to_local(row.get("lastPlayedAt") or row.get("lastUpdatedAt") or row.get("last_played_at") or "") if pt_sec > 0 else ""
                fp = _iso_utc_to_local(row.get("firstPlayedAt") or row.get("first_played_at") or "") if pt_sec > 0 else ""
                cov = str(row.get("imageUrl") or row.get("iconUrl") or row.get("image_url") or "").strip()
                ext_id = f"nintendo_{dev.lower()}_{tid}" if tid else ""
                dkey = ext_id or f"{plat}:{sub_plat}:{_canon_key(title)}"
                prev = dedup_map.get(dkey)
                if prev:
                    if pt_sec > prev["playtime_seconds"]:
                        prev["playtime_seconds"] = pt_sec
                    if lp > prev["last_played"]:
                        prev["last_played"] = lp
                    if fp and (not prev.get("first_played") or fp < prev["first_played"]):
                        prev["first_played"] = fp
                    if not prev["cover_url"] and cov:
                        prev["cover_url"] = cov
                    continue

                dedup_map[dkey] = {
                    "name": title,
                    "platform": plat,
                    "sub_platform": sub_plat,
                    "steam_appid": "",
                    "external_id": ext_id,
                    "playtime_seconds": pt_sec,
                    "playtime_source": "Nintendo 账号",
                    "source_rank": 10,
                    "last_played": lp,
                    "first_played": fp,
                    "daily_plays": list(daily_by_tid.get(tid, [])) if tid else [],
                    "achievements_unlocked": 0,
                    "achievements_total": 0,
                    "rare_achievements": 0,
                    "release_year": None,
                    "genres": [],
                    "cover_url": cov,
                    "is_platinum": False,
                }

            records = list(dedup_map.values())
            sw_n = sum(1 for r in records if r["platform"] == "Switch / NS2")
            old_n = len(records) - sw_n
            extra_txt = f"（含 {old_n} 款历史 3DS/Wii U）" if old_n else ""
            return records, {
                "ok": True,
                "source": "Nintendo 账号",
                "records": len(records),
                "message": f"从任天堂账号同步 {len(records)} 款游玩记录（Switch/NS2 {sw_n} 款{extra_txt}）",
            }
    except Exception as exc:
        emsg = str(exc)
        return [], {
            "ok": False,
            "source": "Nintendo 账号",
            "auth_expired": bool(_AUTH_EXPIRY_RE.search(emsg)),
            "message": f"任天堂同步异常：{emsg}",
        }


# --- Xbox Live Pure-Local Official OAuth (Direct Microsoft TitleHub + UserStats MinutesPlayed) ---

_XBOX_CLIENT_ID = "000000004C12AE6F"
_XBOX_REDIRECT_URI = "https://login.live.com/oauth20_desktop.srf"
_XBOX_SCOPE = "Xboxlive.signin Xboxlive.offline_access"


def start_xbox_oauth() -> dict[str, Any]:
    """Generate official Microsoft Live OAuth link for Xbox Live / PC Game Pass (zero third-party middleman)."""
    params = {
        "client_id": _XBOX_CLIENT_ID,
        "response_type": "code",
        "approval_prompt": "auto",
        "scope": _XBOX_SCOPE,
        "redirect_uri": _XBOX_REDIRECT_URI,
    }
    url = "https://login.live.com/oauth20_authorize.srf?" + urllib.parse.urlencode(params)
    return {"ok": True, "auth_url": url}


def _xbox_xsts_auth(client: httpx.Client, ms_access_token: str) -> tuple[str, str, str, str]:
    """Exchange Microsoft access_token -> XBL User Token -> XSTS Token, returning `(uhs, xsts_token, xuid, gamertag)`."""
    r1 = client.post(
        "https://user.auth.xboxlive.com/user/authenticate",
        json={
            "RelyingParty": "http://auth.xboxlive.com",
            "TokenType": "JWT",
            "Properties": {
                "AuthMethod": "RPS",
                "SiteName": "user.auth.xboxlive.com",
                "RpsTicket": f"d={ms_access_token}",
            },
        },
        headers={"x-xbl-contract-version": "1", "Accept": "application/json"},
        timeout=14.0,
    )
    if r1.status_code != 200:
        raise RuntimeError(f"Xbox Live 认证失败 (HTTP {r1.status_code})")
    xbl_tok = str((r1.json() or {}).get("Token") or "").strip()
    if not xbl_tok:
        raise RuntimeError("未获取到 Xbox Live User Token")

    r2 = client.post(
        "https://xsts.auth.xboxlive.com/xsts/authorize",
        json={
            "RelyingParty": "http://xboxlive.com",
            "TokenType": "JWT",
            "Properties": {"UserTokens": [xbl_tok], "SandboxId": "RETAIL"},
        },
        headers={"x-xbl-contract-version": "1", "Accept": "application/json"},
        timeout=14.0,
    )
    if r2.status_code != 200:
        raise RuntimeError(f"Xbox XSTS 授权失败 (HTTP {r2.status_code})")
    d2 = r2.json() or {}
    xsts_tok = str(d2.get("Token") or "").strip()
    xui_list = ((d2.get("DisplayClaims") or {}).get("xui") or [])
    xui = xui_list[0] if xui_list and isinstance(xui_list[0], dict) else {}
    uhs = str(xui.get("uhs") or "").strip()
    xuid = str(xui.get("xid") or "").strip()
    gtg = str(xui.get("gtg") or "").strip()
    if not xsts_tok or not uhs or not xuid:
        raise RuntimeError("未从 XSTS 返回中解析到有效 XUID / 令牌")
    return uhs, xsts_tok, xuid, gtg


def complete_xbox_oauth(code_input: str) -> dict[str, Any]:
    """Exchange pasted Microsoft redirect URL (`https://login.live.com/oauth20_desktop.srf?code=...`) for local refresh_token."""
    raw = (code_input or "").strip()
    if not raw:
        raise ValueError("请粘贴登录完成后浏览器地址栏的完整链接（包含 ?code=...）")
    code = raw
    if "code=" in raw:
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.query or parsed.fragment)
        code = (qs.get("code") or [""])[0].strip()
        if not code:
            m = re.search(r"code=([^&#\s]+)", raw)
            if m:
                code = urllib.parse.unquote(m.group(1)).strip()
    if not code:
        raise ValueError("链接中未找到 code 参数，请确认复制了登录成功后的完整地址栏链接")

    with _build_client(timeout=15.0) as client:
        r = client.post(
            "https://login.live.com/oauth20_token.srf",
            data={
                "grant_type": "authorization_code",
                "client_id": _XBOX_CLIENT_ID,
                "code": code,
                "redirect_uri": _XBOX_REDIRECT_URI,
                "scope": _XBOX_SCOPE,
            },
            headers={"Accept": "application/json"},
            timeout=14.0,
        )
        if r.status_code != 200:
            err_msg = ""
            try:
                j = r.json() or {}
                err_msg = j.get("error_description") or j.get("error") or ""
            except Exception:
                err_msg = r.text[:160]
            raise RuntimeError(f"换取微软 Xbox 令牌失败 (HTTP {r.status_code})：{err_msg or '一次性 code 已失效，请重新打开授权页'}")
        td = r.json() or {}
        ms_acc = str(td.get("access_token") or "").strip()
        ms_ref = str(td.get("refresh_token") or "").strip()
        if not ms_acc or not ms_ref:
            raise RuntimeError("微软未返回有效 refresh_token，请重试授权")

        _, _, _, gtg = _xbox_xsts_auth(client, ms_acc)

    db.update_settings({"sync_xbox_refresh_token": ms_ref, "sync_xbox_gamertag": gtg})
    who = f"（{gtg}）" if gtg else ""
    return {
        "ok": True,
        "gamertag": gtg,
        "message": f"Xbox Live 账号{who}本地授权成功！凭证仅存本机 SQLite，现可直连拉取精确游戏时长与成就",
    }


def _collect_xbox_direct(
    refresh_token: str,
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch ALL Xbox / PC Game Pass titles + exact official Microsoft `MinutesPlayed` via TitleHub + UserStats batch."""
    ref = (refresh_token or "").strip()
    if not ref:
        return [], {"ok": False, "source": "Xbox Live", "message": "未授权微软 Xbox 账号"}
    try:
        with _build_client(timeout=16.0) as client:
            if progress_cb:
                progress_cb("正在刷新微软 Xbox Live 访问令牌...")
            tr = client.post(
                "https://login.live.com/oauth20_token.srf",
                data={
                    "grant_type": "refresh_token",
                    "client_id": _XBOX_CLIENT_ID,
                    "refresh_token": ref,
                    "redirect_uri": _XBOX_REDIRECT_URI,
                    "scope": _XBOX_SCOPE,
                },
                headers={"Accept": "application/json"},
                timeout=8.0,
            )
            if tr.status_code != 200:
                return [], {
                    "ok": False,
                    "source": "Xbox Live",
                    "auth_expired": tr.status_code in (400, 401, 403),
                    "message": "Xbox 授权已过期，请重新点击「打开微软 Xbox 授权页」授权",
                }
            td = tr.json() or {}
            ms_acc = str(td.get("access_token") or "").strip()
            new_ref = str(td.get("refresh_token") or "").strip()
            if new_ref and new_ref != ref:
                db.update_settings({"sync_xbox_refresh_token": new_ref})

            uhs, xsts_tok, xuid, gtg = _xbox_xsts_auth(client, ms_acc)
            if gtg:
                db.update_settings({"sync_xbox_gamertag": gtg})

            xbl_headers = {
                "Authorization": f"XBL3.0 x={uhs};{xsts_tok}",
                "x-xbl-contract-version": "2",
                "Accept": "application/json",
                "Accept-Language": "zh-CN,en-US;q=0.9",
            }
            if progress_cb:
                progress_cb("正在从微软 TitleHub 拉取全部 Xbox / PC Game Pass 游戏...")
            r_th = client.get(
                f"https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/achievement,image,scid",
                headers=xbl_headers,
                timeout=16.0,
            )
            if r_th.status_code != 200:
                is_auth_err = r_th.status_code in (401, 403)
                return [], {
                    "ok": False,
                    "source": "Xbox Live",
                    "auth_expired": is_auth_err,
                    "message": (
                        f"Xbox Live 授权已失效 (HTTP {r_th.status_code})，请重新授权微软账号"
                        if is_auth_err
                        else f"TitleHub 返回 HTTP {r_th.status_code}"
                    ),
                }
            titles = (r_th.json() or {}).get("titles") or []

            records_by_tid: dict[str, dict[str, Any]] = {}
            for it in titles:
                if not isinstance(it, dict):
                    continue
                ttype = str(it.get("type") or "").strip().lower()
                if ttype and ttype not in ("game", ""):
                    continue
                nm = str(it.get("name") or "").strip()
                tid = str(it.get("titleId") or "").strip()
                if not nm or not tid:
                    continue
                ach = it.get("achievement") or {}
                th = it.get("titleHistory") or {}
                unlocked = int(ach.get("currentAchievements") or 0)
                tot = int(ach.get("totalAchievements") or 0)
                cur_gs = int(ach.get("currentGamerscore") or 0)
                tot_gs = int(ach.get("totalGamerscore") or 0)
                devs = [str(d).strip() for d in (it.get("devices") or []) if d]
                pfn = str(it.get("pfn") or "").strip()
                # Microsoft TitleHub logs non-Store Win32 Steam/PC games seen by Xbox Game Bar
                # with devices=["Win32"], pfn=None, and 0 achievements — exclude them from Xbox / XGP!
                if (not pfn) and (not devs or all(d.lower() == "win32" for d in devs)) and tot == 0 and tot_gs == 0:
                    continue
                if tot == 0 and tot_gs > 0 and cur_gs >= tot_gs:
                    tot = max(unlocked, 1)
                xb_sub = _infer_xbox_sub_platform(devs, external_id=f"xbox_{tid}", title=nm)
                records_by_tid[tid] = {
                    "name": nm,
                    "platform": "Xbox / XGP",
                    "sub_platform": xb_sub,
                    "steam_appid": "",
                    "external_id": f"xbox_{tid}",
                    "playtime_seconds": 0,
                    "playtime_source": "Xbox Live",
                    "source_rank": 10,
                    "last_played": _iso_utc_to_local(th.get("lastTimePlayed")),
                    "achievements_unlocked": unlocked,
                    "achievements_total": tot,
                    "rare_achievements": 0,
                    "release_year": None,
                    "genres": [],
                    "cover_url": str(it.get("displayImage") or "").strip(),
                    "is_platinum": (tot >= 5 and unlocked >= tot) or (tot_gs >= 1000 and cur_gs >= tot_gs),
                }

            # Fetch exact official `MinutesPlayed` via Microsoft UserStats Batch API (chunks of 80 titles)!
            all_tids = list(records_by_tid.keys())
            pt_hits = 0
            if all_tids:
                if progress_cb:
                    progress_cb(f"正在批量拉取 {len(all_tids)} 款 Xbox 游戏的精确游玩时长 (MinutesPlayed)...")
                for off in range(0, len(all_tids), 80):
                    chunk = all_tids[off : off + 80]
                    try:
                        r_st = client.post(
                            "https://userstats.xboxlive.com/batch",
                            headers={**xbl_headers, "Content-Type": "application/json"},
                            json={
                                "arrangebyfield": "xuid",
                                "xuids": [xuid],
                                "stats": [{"name": "MinutesPlayed", "titleid": tid} for tid in chunk],
                            },
                            timeout=14.0,
                        )
                        if r_st.status_code != 200:
                            continue
                        for grp in ((r_st.json() or {}).get("statlistscollection") or []):
                            for st in (grp.get("stats") or []):
                                if str(st.get("name") or "").lower() != "minutesplayed":
                                    continue
                                tid_s = str(st.get("titleid") or "").strip()
                                val_s = str(st.get("value") or "").strip()
                                if tid_s in records_by_tid and val_s.isdigit() and int(val_s) > 0:
                                    records_by_tid[tid_s]["playtime_seconds"] = int(val_s) * 60
                                    pt_hits += 1
                    except Exception:
                        continue

            recs = list(records_by_tid.values())
            return recs, {
                "ok": True,
                "source": "Xbox Live",
                "records": len(recs),
                "message": f"从微软 Xbox Live 直连拉取 {len(recs)} 款游戏（{pt_hits} 款含精确官方时长）",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "Xbox Live", "message": f"Xbox Live 同步异常：{exc}"}


# --- Epic Games Pure-Local Official OAuth (Direct Library Service + Exact Cloud Playtime) ---

_EPIC_CLIENT_ID = "34a02cf8f4414e29b15921876da36f9a"
_EPIC_BASIC_AUTH = "MzRhMDJjZjhmNDQxNGUyOWIxNTkyMTg3NmRhMzZmOWE6ZGFhZmJjY2M3Mzc3NDUwMzlkZmZlNTNkOTRmYzc2Y2Y="


def start_epic_oauth() -> dict[str, Any]:
    """Generate official Epic Games login URL returning an `authorizationCode` JSON snippet (runs 100% locally)."""
    redirect_inner = f"https://www.epicgames.com/id/api/redirect?clientId={_EPIC_CLIENT_ID}&responseType=code"
    url = "https://www.epicgames.com/id/login?redirectUrl=" + urllib.parse.quote(redirect_inner, safe="")
    return {"ok": True, "auth_url": url}


def complete_epic_oauth(code_input: str) -> dict[str, Any]:
    """Exchange Epic `authorizationCode` (or pasted JSON page) for local long-lived refresh_token."""
    raw = (code_input or "").strip()
    if not raw:
        raise ValueError("请粘贴 Epic 授权页面显示的 authorizationCode（或直接粘贴整段 JSON）")
    code = raw
    if raw.startswith("{"):
        try:
            j = json.loads(raw)
            code = str(j.get("authorizationCode") or j.get("code") or "").strip()
        except Exception:
            m = re.search(r'"authorizationCode"\s*:\s*"([^"]+)"', raw)
            if m:
                code = m.group(1).strip()
    elif "authorizationCode" in raw:
        m = re.search(r'authorizationCode["\s:=]+([A-Za-z0-9_-]{16,})', raw)
        if m:
            code = m.group(1).strip()
    code = code.strip().strip('"').strip("'")
    if not code or len(code) < 12:
        raise ValueError("未能识别出有效的 Epic authorizationCode，请确认已登录并完整复制")

    with _build_client(timeout=14.0) as client:
        r = client.post(
            "https://account-public-service-prod03.ol.epicgames.com/account/api/oauth/token",
            headers={
                "Authorization": f"Basic {_EPIC_BASIC_AUTH}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            data={"grant_type": "authorization_code", "code": code, "token_type": "eg1"},
            timeout=14.0,
        )
        if r.status_code != 200:
            err_msg = ""
            try:
                j = r.json() or {}
                err_msg = j.get("errorMessage") or j.get("errorCode") or ""
            except Exception:
                err_msg = r.text[:160]
            raise RuntimeError(f"换取 Epic 凭证失败 (HTTP {r.status_code})：{err_msg or '授权码已失效，请重新打开 Epic 授权页'}")
        td = r.json() or {}
        ref_tok = str(td.get("refresh_token") or "").strip()
        acc_id = str(td.get("account_id") or "").strip()
        disp = str(td.get("displayName") or "").strip()
        if not ref_tok or not acc_id:
            raise RuntimeError("Epic 未返回有效 refresh_token / account_id")

    db.update_settings(
        {
            "sync_epic_refresh_token": ref_tok,
            "sync_epic_account_id": acc_id,
            "sync_epic_display_name": disp,
        }
    )
    who = f"（{disp}）" if disp else ""
    return {
        "ok": True,
        "display_name": disp,
        "message": f"Epic Games 账号{who}本地授权成功！凭证仅存本机 SQLite，现可直连拉取全库与云端精确游玩时长",
    }


def _collect_epic_direct(
    refresh_token: str,
    account_id: str,
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch ALL Epic Games library items + exact cloud playtime seconds via Epic Library Service."""
    ref = (refresh_token or "").strip()
    if not ref:
        return [], {"ok": False, "source": "Epic Games", "message": "未授权 Epic Games 账号"}
    try:
        with _build_client(timeout=16.0) as client:
            if progress_cb:
                progress_cb("正在刷新 Epic Games 访问令牌...")
            tr = client.post(
                "https://account-public-service-prod03.ol.epicgames.com/account/api/oauth/token",
                headers={
                    "Authorization": f"Basic {_EPIC_BASIC_AUTH}",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                },
                data={"grant_type": "refresh_token", "refresh_token": ref, "token_type": "eg1"},
                timeout=8.0,
            )
            if tr.status_code != 200:
                return [], {
                    "ok": False,
                    "source": "Epic Games",
                    "auth_expired": tr.status_code in (400, 401, 403),
                    "message": "Epic 授权已过期，请重新点击「打开 Epic 官方授权页」授权",
                }
            td = tr.json() or {}
            acc_tok = str(td.get("access_token") or "").strip()
            new_ref = str(td.get("refresh_token") or "").strip()
            aid = str(td.get("account_id") or account_id or "").strip()
            disp = str(td.get("displayName") or "").strip()
            patch_s: dict[str, Any] = {}
            if new_ref and new_ref != ref:
                patch_s["sync_epic_refresh_token"] = new_ref
            if aid and aid != account_id:
                patch_s["sync_epic_account_id"] = aid
            if disp:
                patch_s["sync_epic_display_name"] = disp
            if patch_s:
                db.update_settings(patch_s)

            hdrs = {"Authorization": f"Bearer {acc_tok}", "Accept": "application/json"}

            # 1. Fetch exact cloud playtime seconds for ALL Epic artifacts!
            playtime_by_art: dict[str, int] = {}
            if progress_cb:
                progress_cb("正在拉取 Epic Games 云端精确游玩时长...")
            if aid:
                rp = client.get(
                    f"https://library-service.live.use1a.on.epicgames.com/library/api/public/playtime/account/{aid}/all",
                    headers=hdrs,
                    timeout=14.0,
                )
                if rp.status_code == 200:
                    arr = rp.json()
                    if isinstance(arr, list):
                        for row in arr:
                            if isinstance(row, dict):
                                art = str(row.get("artifactId") or "").strip()
                                tot_s = int(row.get("totalTime") or 0)
                                if art and tot_s > 0:
                                    playtime_by_art[art] = max(playtime_by_art.get(art, 0), tot_s)

            # 2. Fetch ALL owned Epic library items (paginated)
            if progress_cb:
                progress_cb("正在拉取 Epic Games 完整云端游戏库...")
            lib_items: list[dict[str, Any]] = []
            cursor = ""
            for _ in range(20):
                params: dict[str, Any] = {"includeMetadata": "true"}
                if cursor:
                    params["cursor"] = cursor
                rl = client.get(
                    "https://library-service.live.use1a.on.epicgames.com/library/api/public/items",
                    params=params,
                    headers=hdrs,
                    timeout=14.0,
                )
                if rl.status_code != 200:
                    if not cursor:
                        return [], {
                            "ok": False,
                            "source": "Epic Games",
                            "auth_expired": rl.status_code in (401, 403),
                            "message": f"Epic 游戏库拉取失败 (HTTP {rl.status_code}){'，请重新登录 Epic 授权' if rl.status_code in (401, 403) else ''}",
                        }
                    break
                ld = rl.json() or {}
                recs_page = ld.get("records") or []
                for it in recs_page:
                    if not isinstance(it, dict):
                        continue
                    ns = str(it.get("namespace") or "").strip()
                    if not ns or ns.lower() == "ue":  # Skip Unreal Engine marketplace assets!
                        continue
                    lib_items.append(it)
                cursor = str((ld.get("responseMetadata") or {}).get("nextCursor") or "").strip()
                if not cursor or not recs_page:
                    break

            # 3. Resolve clean titles & covers via Epic Catalog Bulk API with disk cache + 12x parallel fetch!
            by_ns: dict[str, list[dict[str, Any]]] = {}
            for it in lib_items:
                ns = str(it.get("namespace") or "").strip()
                cid = str(it.get("catalogItemId") or "").strip()
                if ns and cid:
                    by_ns.setdefault(ns, []).append(it)

            disk_cache: dict[str, dict[str, Any]] = {}
            if EPIC_META_CACHE_FILE.exists():
                try:
                    loaded = json.loads(EPIC_META_CACHE_FILE.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        disk_cache = loaded
                except Exception:
                    pass

            cat_meta: dict[tuple[str, str], dict[str, Any]] = {}
            missing_jobs: list[tuple[str, list[str]]] = []
            for ns, ns_items in by_ns.items():
                cids = list(dict.fromkeys(str(x.get("catalogItemId") or "") for x in ns_items if x.get("catalogItemId")))
                need_cids: list[str] = []
                for c in cids:
                    ck_d = f"{ns}:{c}"
                    if ck_d in disk_cache:
                        cat_meta[(ns, c)] = disk_cache[ck_d]
                    else:
                        need_cids.append(c)
                for off in range(0, len(need_cids), 40):
                    missing_jobs.append((ns, need_cids[off : off + 40]))

            if missing_jobs:
                if progress_cb:
                    progress_cb(f"正在并发补全 {len(missing_jobs)} 组 Epic 游戏名称与封面...")

                cache_dirty = False
                with _build_client(timeout=10.0) as c_sub:
                    def _fetch_epic_ns(ns_arg: str, chunk_arg: list[str]) -> list[tuple[str, str, dict[str, Any]]]:
                        out_rows: list[tuple[str, str, dict[str, Any]]] = []
                        try:
                            rc = c_sub.get(
                                f"https://catalog-public-service-prod06.ol.epicgames.com/catalog/api/shared/namespace/{urllib.parse.quote(ns_arg)}/bulk/items",
                                params=[("id", c) for c in chunk_arg] + [("includeDLCDetails", "false"), ("country", "US"), ("locale", "zh-CN")],
                                headers=hdrs,
                                timeout=8.0,
                            )
                            if rc.status_code == 200:
                                rj = rc.json()
                                if isinstance(rj, dict):
                                    for cid_k, meta_v in rj.items():
                                        if isinstance(meta_v, dict):
                                            # Store compact essential fields in cache
                                            slim = {
                                                "title": meta_v.get("title") or "",
                                                "mainGameItem": bool(meta_v.get("mainGameItem")),
                                                "categories": meta_v.get("categories") or [],
                                                "keyImages": (meta_v.get("keyImages") or [])[:6],
                                                "releaseInfo": (meta_v.get("releaseInfo") or [])[:1],
                                                "releaseDate": meta_v.get("releaseDate") or "",
                                                "creationDate": meta_v.get("creationDate") or "",
                                            }
                                            out_rows.append((ns_arg, cid_k, slim))
                        except Exception:
                            pass
                        return out_rows

                    with ThreadPoolExecutor(max_workers=12, thread_name_prefix="gc-epic-meta") as epool:
                        efuts = [epool.submit(_fetch_epic_ns, ns_j, ch_j) for ns_j, ch_j in missing_jobs]
                        for ef in as_completed(efuts):
                            for ns_r, cid_r, slim_r in ef.result():
                                cat_meta[(ns_r, cid_r)] = slim_r
                                disk_cache[f"{ns_r}:{cid_r}"] = slim_r
                                cache_dirty = True
                if cache_dirty:
                    try:
                        _atomic_write_json(EPIC_META_CACHE_FILE, disk_cache)
                    except Exception:
                        pass

            records: list[dict[str, Any]] = []
            seen_keys: set[str] = set()
            pt_hits = 0
            for it in lib_items:
                ns = str(it.get("namespace") or "").strip()
                cid = str(it.get("catalogItemId") or "").strip()
                app_name = str(it.get("appName") or "").strip()
                meta = cat_meta.get((ns, cid)) or {}
                # Skip pure DLC / add-ons / soundtracks when catalog identifies them
                if meta.get("mainGameItem"):
                    continue
                cats = {str(c.get("path") or "").lower() for c in (meta.get("categories") or []) if isinstance(c, dict)}
                if cats and ("addons" in cats or "dlc" in cats or "engines" in cats) and "games" not in cats:
                    continue
                nm = str(meta.get("title") or it.get("sandboxName") or app_name or "").strip()
                if not nm or nm.lower() in ("live", "default") or is_non_game_or_launcher(name=nm):
                    continue
                pt_sec = playtime_by_art.get(app_name, 0) or playtime_by_art.get(cid, 0)
                if pt_sec > 0:
                    pt_hits += 1
                cov = ""
                for ki in (meta.get("keyImages") or []):
                    if isinstance(ki, dict) and ki.get("url"):
                        if ki.get("type") in ("DieselGameBoxTall", "DieselGameBox", "OfferImageWide", "Thumbnail"):
                            cov = str(ki["url"]).strip()
                            if ki.get("type") == "DieselGameBoxTall":
                                break
                rel_yr = None
                rel_info0 = (meta.get("releaseInfo") or [{}])[0] if isinstance(meta.get("releaseInfo"), list) and meta.get("releaseInfo") else {}
                rd = str(meta.get("releaseDate") or (rel_info0.get("dateAdded") if isinstance(rel_info0, dict) else "") or meta.get("creationDate") or "")
                ym = re.search(r"(19\d{2}|20\d{2})", rd)
                if ym:
                    rel_yr = int(ym.group(1))
                dk = f"epic_{app_name or cid}".lower()
                if dk in seen_keys:
                    continue
                seen_keys.add(dk)
                records.append(
                    {
                        "name": nm,
                        "platform": "Epic Games",
                        "steam_appid": "",
                        "external_id": f"epic_{app_name or cid}",
                        "playtime_seconds": pt_sec,
                        "playtime_source": "Epic Games",
                        "source_rank": 10,
                        "last_played": "",
                        "achievements_unlocked": 0,
                        "achievements_total": 0,
                        "rare_achievements": 0,
                        "release_year": rel_yr,
                        "genres": [],
                        "cover_url": cov,
                        "is_platinum": False,
                    }
                )

            return records, {
                "ok": True,
                "source": "Epic Games",
                "records": len(records),
                "message": f"从 Epic Games 直连拉取 {len(records)} 款游戏（{pt_hits} 款含精确云端时长）",
            }
    except Exception as exc:
        return [], {"ok": False, "source": "Epic Games", "message": f"Epic Games 同步异常：{exc}"}


# --- Nintendo Switch / NS2 Playtime Import (AI Screenshot OCR + NX-Activity-Log JSON / CSV) ---

def _match_switch_records_against_db(raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    existing = db.list_games()
    by_canon: dict[str, dict[str, Any]] = {}
    for g in existing:
        ck = _canon_key(g["name"])
        if ck:
            # Prefer existing Switch / NS2 row if multiple platforms share a name
            if ck not in by_canon or (g.get("platform") or "") == "Switch / NS2":
                by_canon[ck] = g

    dedup: dict[str, dict[str, Any]] = {}
    for it in raw_items:
        nm = str(it.get("name") or "").strip()
        if not nm or len(nm) < 2:
            continue
        try:
            hrs = max(0.0, round(float(it.get("hours") or 0.0), 1))
        except Exception:
            hrs = 0.0
        ck = _canon_key(nm) or nm.lower()
        prev = dedup.get(ck)
        if prev:
            if hrs > prev["hours"]:
                prev["hours"] = hrs
            if not prev.get("note") and it.get("note"):
                prev["note"] = str(it["note"])
            continue
        matched = by_canon.get(ck)
        dedup[ck] = {
            "name": nm,
            "hours": hrs,
            "note": str(it.get("note") or "").strip(),
            "in_library": matched is not None,
            "matched_game_id": matched["id"] if matched else None,
            "matched_game_name": matched["name"] if matched else "",
            "existing_hours": round((matched.get("total_seconds") or 0) / 3600.0, 1) if matched else 0.0,
        }

    out = list(dedup.values())
    out.sort(key=lambda x: (-x["hours"], x["name"]))
    return out


def parse_switch_playtime_screenshots(image_items: list[tuple[str, bytes]]) -> dict[str, Any]:
    """Use the configured multimodal Vision AI to extract game titles & playtime hours from Switch / NS2 screenshots."""
    if not image_items:
        raise ValueError("请先上传至少 1 张 Switch / NS2 游玩记录截图")
    from app import ai_service

    settings = db.get_all_settings()
    cfg = ai_service._resolve_provider(settings, tier="vision")
    if cfg.get("requires_key", True) and not cfg.get("api_key"):
        raise RuntimeError("请先在「设置与 AI」中配置 AI API Key，即可自动识别 Switch 游玩记录截图")

    prompt_parts: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "你是任天堂 Switch / Switch 2 游戏记录识别助手。\n"
                "下面上传了玩家手机或主机拍摄/截取的 Switch「用户主页 → 游玩记录」、「Nintendo Switch App」、「任天堂家长控制 App」或「任天堂年度回顾」画面。\n"
                "请逐条准确识别截图中出现的每一款游戏名称与游玩时长：\n"
                "- 将「游玩 145 小时以上」「Played for 60 hours or more」「120時間以上」统一换算为数字小时（如 145、60、120）；\n"
                "- 若显示「初次游玩于 X 天前」「游玩了一会儿」「A little while」等无具体小时数，hours 填 0.5 并在 note 保留原文；\n"
                "- 忽略系统按钮、用户名、日期标题，仅输出真实游戏条目，相同游戏在多张截图中重复出现时自动合并保留最大时长。\n"
                "返回严格 JSON：\n"
                '{"items": [{"name": "塞尔达传说：王国之泪", "hours": 145.0, "note": "游玩 145 小时以上"}]}'
            ),
        }
    ]
    used_imgs = 0
    for fname, raw_bytes in image_items[:10]:
        try:
            from PIL import Image

            with Image.open(io.BytesIO(raw_bytes)) as im:
                im = im.convert("RGB")
                im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=88)
                prompt_parts.append({"type": "text", "text": f"截图：{fname}"})
                prompt_parts.append({"type": "image", "bytes": buf.getvalue(), "mime": "image/jpeg"})
                used_imgs += 1
        except Exception:
            continue
    if used_imgs == 0:
        raise ValueError("未能读取上传的图片，请确认格式为 PNG / JPG / WebP")

    res = ai_service._call_llm(cfg, prompt_parts, expect_json=True, temperature=0.1)
    parsed = ai_service._extract_json(res.get("text") or "") or {}
    raw_list = parsed.get("items") if isinstance(parsed, dict) else None
    if not isinstance(raw_list, list):
        raise RuntimeError("未能从截图中识别出 Switch 游戏时长列表，请确认截图包含游戏名称与游玩时间")

    items = _match_switch_records_against_db(raw_list)
    return {
        "ok": True,
        "images_analyzed": used_imgs,
        "count": len(items),
        "items": items,
    }


def parse_switch_playtime_file(filename: str, content: bytes) -> dict[str, Any]:
    """Parse NX-Activity-Log JSON, generic JSON, or CSV/TSV exports containing Switch game names & playtime."""
    text = ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = content.decode(enc)
            break
        except Exception:
            continue
    if not text.strip():
        raise ValueError("文件内容为空")

    raw_items: list[dict[str, Any]] = []
    fn_l = (filename or "").lower()
    if fn_l.endswith(".json") or text.lstrip().startswith(("{", "[")):
        data = json.loads(text)
        # Support NX-Activity-Log structure (`{"exportString": ..., "users": [{"titles": [...]}]}` or list of titles)
        rows: list[Any] = []
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            if isinstance(data.get("users"), list):
                for u in data["users"]:
                    if isinstance(u, dict) and isinstance(u.get("titles"), list):
                        rows.extend(u["titles"])
            for k in ("titles", "games", "items", "records", "data"):
                if isinstance(data.get(k), list):
                    rows.extend(data[k])
        for row in rows:
            if not isinstance(row, dict):
                continue
            nm = str(row.get("name") or row.get("title") or row.get("game") or row.get("游戏名") or "").strip()
            if not nm:
                continue
            hrs = 0.0
            if row.get("hours") is not None or row.get("playtime_hours") is not None or row.get("时长") is not None:
                val = row.get("hours") if row.get("hours") is not None else (row.get("playtime_hours") if row.get("playtime_hours") is not None else row.get("时长"))
                try:
                    hrs = float(re.sub(r"[^\d.]", "", str(val)) or 0)
                except Exception:
                    hrs = 0.0
            elif row.get("playtime_minutes") is not None or row.get("minutes") is not None:
                val = row.get("playtime_minutes") if row.get("playtime_minutes") is not None else row.get("minutes")
                try:
                    hrs = float(val or 0) / 60.0
                except Exception:
                    hrs = 0.0
            elif row.get("playtime_seconds") is not None or row.get("playtime") is not None or row.get("summary") is not None:
                # NX-Activity-Log stores `summary.playtime` in seconds
                try:
                    if isinstance(row.get("summary"), dict) and row["summary"].get("playtime") is not None:
                        hrs = float(row["summary"]["playtime"] or 0) / 3600.0
                    elif row.get("playtime_seconds") is not None:
                        hrs = float(row.get("playtime_seconds") or 0) / 3600.0
                    else:
                        raw_p = float(row.get("playtime") or 0)
                        hrs = raw_p / 3600.0 if raw_p > 500 else raw_p / 60.0
                except Exception:
                    hrs = 0.0
            raw_items.append({"name": nm, "hours": hrs, "note": f"来自文件 {Path(filename).name}"})
    else:
        # CSV / TSV
        delim = "\t" if "\t" in text.splitlines()[0] else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        for row in reader:
            if not isinstance(row, dict):
                continue
            nm = ""
            hrs = 0.0
            for k, v in row.items():
                kl = (k or "").strip().lower()
                vs = (v or "").strip()
                if not vs:
                    continue
                if kl in ("name", "title", "game", "游戏", "游戏名", "名称") and not nm:
                    nm = vs
                elif any(x in kl for x in ("hour", "小时", "时长", "time", "minute", "分钟")):
                    num_m = re.search(r"\d+(?:\.\d+)?", vs)
                    if num_m:
                        try:
                            val = float(num_m.group(0))
                            hrs = val / 60.0 if ("minute" in kl or "分钟" in kl) else val
                        except ValueError:
                            pass
            if nm:
                raw_items.append({"name": nm, "hours": hrs, "note": f"来自表格 {Path(filename).name}"})

    if not raw_items:
        raise ValueError("未在文件中识别出有效游戏记录（支持 NX-Activity-Log JSON 或含「游戏名/时长」列的 CSV）")
    items = _match_switch_records_against_db(raw_items)
    return {"ok": True, "count": len(items), "items": items}


def apply_switch_playtime_records(
    items: list[dict[str, Any]],
    import_missing: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Apply parsed Switch / NS2 playtime records: calibrate existing games & optionally import non-local Switch games."""
    now_ts = db.now_iso()
    existing = db.list_games(slim=True)
    by_id = {int(g["id"]): g for g in existing}
    by_canon_ns: dict[str, dict[str, Any]] = {}
    by_canon_ns_ed: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for g in existing:
        ck = _canon_key(g["name"])
        if not ck:
            continue
        if _platform_family(g.get("platform") or "") == "nintendo":
            by_canon_ns.setdefault(ck, g)
        else:
            ns_ed = next((e for e in (g.get("editions") or []) if _platform_family(e.get("platform") or "") == "nintendo"), None)
            if ns_ed is not None:
                by_canon_ns_ed.setdefault(ck, (g, ns_ed))

    updated = 0
    created = 0
    total = len(items)
    for idx, it in enumerate(items, 1):
        nm = str(it.get("name") or "").strip()
        if progress_cb and (idx == 1 or idx % 3 == 0 or idx == total):
            progress_cb(int(5 + (idx / max(1, total)) * 93), f"[{idx}/{total}] 正在导入 Switch 记录：《{nm[:24]}》")
        if not nm:
            continue
        try:
            pt_sec = max(0, int(round(float(it.get("hours") or 0.0) * 3600)))
        except Exception:
            pt_sec = 0
        ck = _canon_key(nm)
        mid = it.get("matched_game_id")
        target = by_id.get(int(mid)) if mid else by_canon_ns.get(ck)
        ed_pair = None
        if target and _platform_family(target.get("platform") or "") != "nintendo":
            ns_ed = next((e for e in (target.get("editions") or []) if _platform_family(e.get("platform") or "") == "nintendo"), None)
            if ns_ed is not None:
                ed_pair = (target, ns_ed)
                target = None
            elif not mid:
                target = None
        if not target and not ed_pair and ck in by_canon_ns_ed:
            ed_pair = by_canon_ns_ed[ck]

        if ed_pair:
            _, ed_row = ed_pair
            if pt_sec > 0:
                ed_patch: dict[str, Any] = {
                    "playtime_seconds": pt_sec,
                    "source_label": "Switch / NS 记录",
                }
                if ed_row.get("status") == "wishlist":
                    ed_patch["status"] = "playing"
                db.update_game_edition(int(ed_row["id"]), ed_patch)
                updated += 1
        elif target:
            patch: dict[str, Any] = {}
            if pt_sec > 0 and target.get("playtime_source") not in ("手动校准", "多平台合计"):
                patch["platform_playtime_seconds"] = pt_sec
                patch["playtime_source"] = "Switch / NS 记录"
                patch["playtime_synced_at"] = now_ts
                if target.get("status") == "wishlist":
                    patch["status"] = "playing"
            if patch:
                db.update_game(target["id"], patch)
                updated += 1
        elif import_missing:
            g_obj, is_new = db.find_or_create_game(
                {
                    "name": nm,
                    "platform": "Switch / NS2",
                    "status": "playing" if pt_sec > 0 else "wishlist",
                    "auto_capture": False,
                    "notes": f"由 Switch / NS2 游玩记录导入{('（' + str(it.get('note')) + '）') if it.get('note') else ''}",
                }
            )
            if pt_sec > 0 and g_obj.get("playtime_source") not in ("手动校准", "多平台合计"):
                db.update_game(
                    g_obj["id"],
                    {
                        "platform_playtime_seconds": pt_sec,
                        "playtime_source": "Switch / NS 记录",
                        "playtime_synced_at": now_ts,
                    },
                )
            if is_new:
                created += 1
            else:
                updated += 1

    return {
        "ok": True,
        "updated": updated,
        "created": created,
        "summary_text": f"Switch / NS2 导入完成：校准 {updated} 款 · 新入库 {created} 款",
    }
