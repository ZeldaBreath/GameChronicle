"""Music search, full-length free MIDI score discovery, AI full-song Vocaloid arranger,
and safe audio/MIDI proxy for Secret Arcade Rhythm Game.

Zero copyrighted full-length audio piracy:
1. Audio preview search: Apple iTunes Search API (multi-region) + Deezer Public API (30s previews).
2. Full-length free MIDI score search: VGMusic (Game OST full MIDIs) + FreeMidi (Pop/Rock/Anime MIDIs).
3. AI Full-Song Vocaloid Arranger: uses the user's configured LLM to compose/transcribe a full
   multi-section pure-MIDI musical score (Intro -> Verse -> Pre-Chorus -> Chorus -> Bridge -> Final Chorus)
   with singable vowel syllables, chords, and bassline for 100% pure Hatsune Miku synthesis.
"""
from __future__ import annotations

import html as _html_lib
import json
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from app import config, db

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

_ALLOWED_AUDIO_HOST_SUFFIXES = (
    ".itunes.apple.com",
    ".mzstatic.com",
    ".dzcdn.net",
    ".deezer.com",
)

_ALLOWED_MIDI_HOSTS = (
    "www.vgmusic.com",
    "vgmusic.com",
    "freemidi.org",
    "www.freemidi.org",
)

_VGMUSIC_CACHE_PATH = config.DATA_DIR / "vgmusic_midi_index.json"
_VGMUSIC_PAGES = (
    ("SNES", "https://www.vgmusic.com/music/console/nintendo/snes/"),
    ("N64", "https://www.vgmusic.com/music/console/nintendo/n64/"),
    ("GBA", "https://www.vgmusic.com/music/console/nintendo/gba/"),
    ("PS1", "https://www.vgmusic.com/music/console/sony/ps1/"),
    ("PS2", "https://www.vgmusic.com/music/console/sony/ps2/"),
    ("NES", "https://www.vgmusic.com/music/console/nintendo/nes/"),
    ("PC", "https://www.vgmusic.com/music/computer/ibm/windows/"),
)


def _client(timeout: float = 10.0) -> httpx.Client:
    proxy = str(db.get_all_settings().get("ai_proxy") or "").strip() or None
    kw: dict[str, Any] = {
        "timeout": timeout,
        "follow_redirects": True,
        "headers": {"User-Agent": _UA},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


def _norm_key(title: str, artist: str) -> str:
    s = f"{title} {artist}".lower()
    s = re.sub(r"[\s\-—–_()（）\[\]【】'\".,!?:：·/]+", "", s)
    return s


# ==============================================================================
# 1. Audio Preview Search (Apple iTunes + Deezer)
# ==============================================================================
def _search_itunes_region(query: str, country: str, limit: int = 8) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with _client(timeout=8.5) as cli:
            r = cli.get(
                "https://itunes.apple.com/search",
                params={
                    "term": query,
                    "media": "music",
                    "entity": "song",
                    "limit": limit,
                    "country": country,
                },
            )
            if r.status_code != 200:
                return out
            for it in (r.json() or {}).get("results") or []:
                pu = str(it.get("previewUrl") or "").strip()
                title = str(it.get("trackName") or "").strip()
                artist = str(it.get("artistName") or "").strip()
                if not pu or not title:
                    continue
                art = str(it.get("artworkUrl100") or it.get("artworkUrl60") or "").strip()
                if art:
                    art = art.replace("100x100bb", "300x300bb").replace("60x60bb", "300x300bb")
                out.append(
                    {
                        "id": f"itunes_{it.get('trackId') or abs(hash(pu))}",
                        "title": title,
                        "artist": artist,
                        "album": str(it.get("collectionName") or "").strip(),
                        "cover": art,
                        "preview_url": pu,
                        "duration_sec": 30,
                        "full_duration_sec": int((it.get("trackTimeMillis") or 0) / 1000),
                        "source": f"Apple Music ({country})",
                    }
                )
    except Exception:
        pass
    return out


def _search_deezer(query: str, limit: int = 6) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with _client(timeout=8.5) as cli:
            r = cli.get("https://api.deezer.com/search", params={"q": query, "limit": limit})
            if r.status_code != 200:
                return out
            for it in (r.json() or {}).get("data") or []:
                pu = str(it.get("preview") or "").strip()
                title = str(it.get("title") or "").strip()
                artist = str((it.get("artist") or {}).get("name") or "").strip()
                if not pu or not title:
                    continue
                alb = it.get("album") or {}
                art = str(alb.get("cover_medium") or alb.get("cover") or "").strip()
                out.append(
                    {
                        "id": f"deezer_{it.get('id') or abs(hash(pu))}",
                        "title": title,
                        "artist": artist,
                        "album": str(alb.get("title") or "").strip(),
                        "cover": art,
                        "preview_url": pu,
                        "duration_sec": 30,
                        "full_duration_sec": int(it.get("duration") or 0),
                        "source": "Deezer",
                    }
                )
    except Exception:
        pass
    return out


def search_songs(query: str, limit: int = 12) -> list[dict[str, Any]]:
    """Concurrently search C-Pop, J-Pop, Anime OP, Western Pop & Game OST tracks with playable audio previews."""
    q = (query or "").strip()
    if not q:
        return []
    has_kana = bool(re.search(r"[\u3040-\u30ff]", q))
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", q))

    if has_kana:
        regions = ["JP", "TW", "US"]
    elif has_cjk:
        regions = ["TW", "JP", "HK", "US"]
    else:
        regions = ["US", "JP", "TW"]

    jobs: list[tuple[str, str]] = [("itunes", cc) for cc in regions[:3]] + [("deezer", "")]
    raw_lists: list[list[dict[str, Any]]] = []
    with ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix="gc-music") as ex:
        futs = [
            ex.submit(_search_itunes_region, q, cc, 8) if kind == "itunes" else ex.submit(_search_deezer, q, 6)
            for kind, cc in jobs
        ]
        for f in futs:
            try:
                raw_lists.append(f.result() or [])
            except Exception:
                raw_lists.append([])

    deduped: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    seen_urls: set[str] = set()
    for lst in raw_lists:
        for item in lst:
            u = item["preview_url"]
            k = _norm_key(item["title"], item["artist"])
            if u in seen_urls or (k and k in seen_keys):
                continue
            seen_urls.add(u)
            if k:
                seen_keys.add(k)
            deduped.append(item)
            if len(deduped) >= limit:
                return deduped
    return deduped


def fetch_audio_preview_bytes(url: str) -> tuple[bytes, str]:
    """Safely download audio preview bytes from whitelisted Apple/Deezer CDN hosts."""
    raw_url = (url or "").strip()
    parsed = urllib.parse.urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not any(host.endswith(suf) for suf in _ALLOWED_AUDIO_HOST_SUFFIXES):
        raise ValueError("不支持的音频源域名")
    with _client(timeout=20.0) as cli:
        r = cli.get(raw_url)
        r.raise_for_status()
        ct = (r.headers.get("content-type") or "audio/mp4").split(";", 1)[0].strip()
        if ct == "audio/x-m4p":
            ct = "audio/mp4"
        if len(r.content) < 4096 or len(r.content) > 15 * 1024 * 1024:
            raise RuntimeError("音频文件大小异常")
        return r.content, ct


# ==============================================================================
# 2. Free Full-Length MIDI Score Search (VGMusic Game OSTs + FreeMidi Pop/Rock)
# ==============================================================================
_VGMUSIC_MEM: list[dict[str, str]] | None = None


def _parse_vgmusic_page(platform_tag: str, base_url: str, html_text: str) -> list[dict[str, str]]:
    """Parse VGMusic table HTML into (game, track, platform, midi_url) entries."""
    entries: list[dict[str, str]] = []
    cur_game = platform_tag
    # VGMusic groups rows under <tr class="gameheader"><td class="header" ...>Game Name</td></tr>
    token_re = re.compile(
        r'<td[^>]*class=["\']?header["\']?[^>]*>(.*?)</td>|<a\s+href=["\']([^"\']+\.mid)["\'][^>]*>([^<]{1,140})</a>',
        re.I | re.S,
    )
    for m in token_re.finditer(html_text):
        if m.group(1) is not None:
            g = _html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(1))).replace("\xa0", " ").strip()
            g = re.sub(r"\s+", " ", g)
            if g and len(g) < 120:
                cur_game = g
        elif m.group(2) and m.group(3):
            href = m.group(2).strip()
            track = _html_lib.unescape(re.sub(r"\s+", " ", m.group(3))).replace("\xa0", " ").strip()
            if not track or href.startswith("http"):
                continue
            entries.append(
                {
                    "title": track,
                    "artist": f"{cur_game} ({platform_tag})",
                    "url": urllib.parse.urljoin(base_url, href),
                    "source": f"VGMusic · {platform_tag}",
                }
            )
    return entries


def _load_vgmusic_index() -> list[dict[str, str]]:
    """Load & locally cache full-length Game OST MIDI catalog from VGMusic (7-day TTL)."""
    global _VGMUSIC_MEM
    if _VGMUSIC_MEM is not None:
        return _VGMUSIC_MEM
    if _VGMUSIC_CACHE_PATH.exists():
        try:
            cached = json.loads(_VGMUSIC_CACHE_PATH.read_text(encoding="utf-8"))
            if cached.get("v") == 2 and time.time() - float(cached.get("ts") or 0) < 7 * 86400 and cached.get("items"):
                _VGMUSIC_MEM = cached["items"]
                return _VGMUSIC_MEM
        except Exception:
            pass

    def _fetch_one(pair: tuple[str, str]) -> list[dict[str, str]]:
        tag, url = pair
        try:
            with _client(timeout=12.0) as cli:
                r = cli.get(url)
                if r.status_code == 200 and len(r.text) > 5000:
                    return _parse_vgmusic_page(tag, url, r.text)
        except Exception:
            pass
        return []

    all_items: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="gc-vgm") as ex:
        for res in ex.map(_fetch_one, _VGMUSIC_PAGES):
            all_items.extend(res)

    if all_items:
        _VGMUSIC_MEM = all_items
        try:
            _VGMUSIC_CACHE_PATH.write_text(
                json.dumps({"v": 2, "ts": time.time(), "items": all_items}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
    return all_items


def _extract_freemidi_downloads(html_text: str, seen: set[str], limit: int) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for m in re.finditer(r'href=["\']?(/?download3-(\d+)-([^"\'\s>]+))', html_text, re.I):
        gid = m.group(2)
        if gid in seen:
            continue
        seen.add(gid)
        slug = urllib.parse.unquote(m.group(3)).replace("-", " ").strip()
        slug = re.sub(r"\s+", " ", slug).title()
        page_url = "https://freemidi.org/" + m.group(1).lstrip("/")
        items.append(
            {
                "title": slug or f"Track #{gid}",
                "artist": "FreeMidi 完整曲谱",
                "url": f"https://freemidi.org/getter-{gid}?ref={urllib.parse.quote(page_url, safe='')}",
                "source": "FreeMidi · 完整 MIDI",
            }
        )
        if len(items) >= limit:
            break
    return items


def _search_freemidi(query: str, limit: int = 8) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    try:
        with _client(timeout=9.0) as cli:
            r = cli.get("https://freemidi.org/search", params={"q": query})
            if r.status_code != 200:
                return out
            out.extend(_extract_freemidi_downloads(r.text, seen, limit))
            # If user searched an artist name (e.g. "Coldplay", "Queen"), follow the matched artist page
            if len(out) < limit:
                artist_links = re.findall(r'href=["\']?(/?artist-\d+-[^"\'\s>]+)', r.text, re.I)
                visited: set[str] = set()
                for al in artist_links:
                    apath = "/" + al.lstrip("/")
                    if apath in visited:
                        continue
                    visited.add(apath)
                    try:
                        ra = cli.get("https://freemidi.org" + apath)
                        if ra.status_code == 200:
                            out.extend(_extract_freemidi_downloads(ra.text, seen, limit - len(out)))
                    except Exception:
                        pass
                    if len(out) >= limit or len(visited) >= 2:
                        break
    except Exception:
        pass
    return out


# Helpful Chinese/Japanese game & anime aliases -> English VGMusic search keywords
_MIDI_QUERY_ALIASES: dict[str, list[str]] = {
    "塞尔达": ["zelda", "ocarina", "hyrule"],
    "最终幻想": ["final fantasy"],
    "女神异闻录": ["persona"],
    "恶魔城": ["castlevania"],
    "宝可梦": ["pokemon"],
    "口袋妖怪": ["pokemon"],
    "马里奥": ["mario"],
    "星之卡比": ["kirby"],
    "超时空之轮": ["chrono trigger"],
    "火焰纹章": ["fire emblem"],
    "勇者斗恶龙": ["dragon quest"],
    "王国之心": ["kingdom hearts"],
    "东方": ["touhou", "bad apple"],
    "洛克人": ["mega man", "megaman"],
    "索尼克": ["sonic"],
    "合金装备": ["metal gear"],
    "逆转裁判": ["phoenix wright", "ace attorney"],
    "传说之下": ["undertale"],
    "空洞骑士": ["hollow knight"],
    "寂静岭": ["silent hill"],
    "生化危机": ["resident evil"],
    "鬼泣": ["devil may cry"],
    "怪物猎人": ["monster hunter"],
    "初音": ["miku", "vocaloid", "senbonzakura"],
    "千本樱": ["senbonzakura"],
    "千本桜": ["senbonzakura"],
}


def search_midi_scores(query: str, limit: int = 16) -> list[dict[str, Any]]:
    """Search free full-length multi-track MIDI scores across VGMusic (Game OSTs) & FreeMidi (Pop/Rock)."""
    q = (query or "").strip()
    if not q:
        return []
    ql = q.lower()
    terms = [ql]
    for zh, alts in _MIDI_QUERY_ALIASES.items():
        if zh in ql:
            terms.extend(alts)

    vgm_items = _load_vgmusic_index()
    scored: list[tuple[int, dict[str, str]]] = []
    for it in vgm_items:
        hay = f"{it['title']} {it['artist']}".lower()
        score = 0
        for t in terms:
            tokens = [tok for tok in re.split(r"\s+", t) if tok]
            if not tokens:
                continue
            if all(tok in hay for tok in tokens):
                score = max(score, 100 if t in it["title"].lower() else 80)
            elif any(len(tok) >= 3 and tok in hay for tok in tokens):
                score = max(score, 40)
        if score > 0:
            scored.append((score, it))
    scored.sort(key=lambda x: (-x[0], len(x[1]["title"])))

    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for _, it in scored[: max(8, limit - 4)]:
        if it["url"] not in seen_urls:
            seen_urls.add(it["url"])
            results.append(it)

    # Also query FreeMidi in English/romaji for pop/rock/anime MIDIs
    fm_q = terms[1] if (len(terms) > 1 and not ql.isascii()) else q
    for it in _search_freemidi(fm_q, limit=6):
        if it["url"] not in seen_urls:
            seen_urls.add(it["url"])
            results.append(it)

    return results[:limit]


def fetch_midi_bytes(url: str) -> bytes:
    """Safely download full-length MIDI file bytes from whitelisted VGMusic / FreeMidi hosts."""
    raw_url = (url or "").strip()
    parsed = urllib.parse.urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in _ALLOWED_MIDI_HOSTS:
        raise ValueError("不支持的 MIDI 曲谱域名")
    headers = {"User-Agent": _UA}
    # FreeMidi requires Referer pointing to its song page
    qs = urllib.parse.parse_qs(parsed.query)
    if "freemidi.org" in host and qs.get("ref"):
        ref_url = qs["ref"][0]
        raw_url = urllib.parse.urlunparse(parsed._replace(query=""))
        headers["Referer"] = ref_url

    with _client(timeout=18.0) as cli:
        if "freemidi.org" in host and headers.get("Referer"):
            # Prime session cookie cleanly on the song page first
            try:
                cli.get(headers["Referer"])
            except Exception:
                pass
        r = cli.get(raw_url, headers=headers)
        r.raise_for_status()
        data = r.content
        if len(data) < 32 or data[:4] != b"MThd":
            raise RuntimeError("返回的文件不是有效的标准 MIDI 曲谱")
        if len(data) > 4 * 1024 * 1024:
            raise RuntimeError("MIDI 文件过大")
        return data


# ==============================================================================
# 3. AI Full-Song Vocaloid Arranger (Pure Miku Multi-Section Score — Zero Copyright Audio!)
# ==============================================================================
_PRODUCER_PROMPT_HINTS = {
    "mitchie_m": "Mitchie M 拟真流行神调教风（流畅动听的日系流行旋律、明亮饱满大调和弦、跳跃活泼的节奏切分）",
    "ryo": "ryo (supercell) 疾走摇滚风（宏大情绪副歌、高音张力爆发、经典王道进行 IV-V-iii-vi 摇滚钢琴编配）",
    "deco27": "DECO*27 流行电音爆裂风（洗脑紧凑的切分副歌、高能量 4/4 电音节拍、爽脆利落的节奏断奏）",
    "wowaka": "wowaka 疾走钢琴摇滚风（高速密集音符推进、小调情感宣泄、紧凑急促的钢琴分解与双踩节奏）",
    "kz": "kz (livetune) 透明 Future-Pop 电音风（梦幻空灵的延音旋律、通透的电子分解和弦与星光律动）",
    "40mp": "40mP 温暖治愈抒情风（温柔流畅的叙事主歌与动人副歌、木吉他与电钢感的细腻和弦走向）",
}


_NOTE_PC = {
    "c": 0, "c#": 1, "db": 1, "d": 2, "d#": 3, "eb": 3, "e": 4, "fb": 4, "e#": 5,
    "f": 5, "f#": 6, "gb": 6, "g": 7, "g#": 8, "ab": 8, "a": 9, "a#": 10, "bb": 10, "b": 11, "cb": 11,
}


def _note_name_to_midi(val: Any) -> int:
    """Convert scientific pitch name ('F#4', 'Bb4', 'G5') or raw integer MIDI to MIDI number."""
    if isinstance(val, (int, float)):
        return int(round(val))
    s = str(val or "").strip()
    if not s:
        return 0
    if re.fullmatch(r"\d+", s):
        return int(s)
    m = re.match(r"^([A-Ga-g])([#b♯♭]?)(-?\d)$", s)
    if not m:
        return 0
    ltr = m.group(1).lower()
    acc = m.group(2).replace("♯", "#").replace("♭", "b")
    octv = int(m.group(3))
    pc = _NOTE_PC.get(ltr + acc)
    if pc is None:
        return 0
    return (octv + 1) * 12 + pc


def _chord_symbol_to_voicing(sym: Any) -> tuple[list[int], int]:
    """Convert real chord symbol ('Em7', 'Cadd9', 'D/F#', 'F#m', 'G') or MIDI array to (chord_notes, bass_midi)."""
    if isinstance(sym, list) and sym:
        clean = [max(45, min(76, _note_name_to_midi(x) or 60)) for x in sym[:4]]
        bass = clean[0] - 12
        while bass > 55:
            bass -= 12
        while bass < 36:
            bass += 12
        return clean, bass
    s = str(sym or "").strip()
    m = re.match(r"^([A-Ga-g])([#b♯♭]?)([^/\s]*)(?:/([A-Ga-g][#b♯♭]?))?", s)
    if not m:
        return [60, 64, 67], 48
    root_s = m.group(1).lower() + m.group(2).replace("♯", "#").replace("♭", "b")
    qual = (m.group(3) or "").lower()
    slash = (m.group(4) or "").lower().replace("♯", "#").replace("♭", "b")
    pc = _NOTE_PC.get(root_s, 0)
    is_minor = qual.startswith("m") and not qual.startswith("maj")
    is_dim = "dim" in qual or "°" in qual
    is_aug = "aug" in qual or "+" in qual
    is_sus4 = "sus4" in qual or qual == "sus"
    is_sus2 = "sus2" in qual
    if is_dim:
        ivs = [0, 3, 6]
    elif is_aug:
        ivs = [0, 4, 8]
    elif is_sus4:
        ivs = [0, 5, 7]
    elif is_sus2:
        ivs = [0, 2, 7]
    elif is_minor:
        ivs = [0, 3, 7]
    else:
        ivs = [0, 4, 7]
    if "maj7" in qual:
        ivs.append(11)
    elif "7" in qual:
        ivs.append(10)
    elif "add9" in qual or "9" in qual:
        ivs.append(14)
    chord = [60 + ((pc + iv) % 12) for iv in ivs[:4]]
    bass_pc = _NOTE_PC.get(slash, pc) if slash else pc
    bass = 48 + bass_pc
    if bass > 54:
        bass -= 12
    return chord, bass


_DIPHTHONG_MAP: tuple[tuple[str, tuple[str, str]], ...] = (
    ("iao", ("i", "o")), ("uai", ("u", "i")), ("iang", ("i", "a")), ("uang", ("u", "a")),
    ("iong", ("i", "o")), ("ian", ("i", "e")), ("uan", ("u", "a")), ("ang", ("a", "a")),
    ("eng", ("e", "e")), ("ing", ("i", "i")), ("ong", ("o", "o")),
    ("ai", ("a", "i")), ("ei", ("e", "i")), ("ao", ("a", "o")), ("ou", ("o", "u")),
    ("ia", ("i", "a")), ("ie", ("i", "e")), ("iu", ("i", "u")), ("ua", ("u", "a")),
    ("uo", ("u", "o")), ("ui", ("u", "i")), ("ue", ("u", "e")), ("ve", ("u", "e")),
    ("an", ("a", "a")), ("en", ("e", "e")), ("in", ("i", "i")), ("un", ("u", "e")),
)


def _pinyin_to_phoneme(py: str, fallback_v: str = "a") -> tuple[str, str, int, int]:
    """Map Mandarin pinyin / JP romaji / EN syllable to (v1, v2_glide, consonant_hz, consonant_ms)."""
    s = re.sub(r"[^a-z]", "", str(py or "").lower())
    if not s:
        v = fallback_v if fallback_v in ("a", "i", "u", "e", "o") else "a"
        return v, "", 2800, 18
    # Detect initial consonant acoustic category
    cons_hz, cons_ms = 0, 0
    if s.startswith(("sh", "ch", "zh", "x", "q", "s", "c")):
        cons_hz, cons_ms = 5300, 34
    elif s.startswith(("f", "h")):
        cons_hz, cons_ms = 3700, 30
    elif s.startswith(("t", "k", "p", "ts")):
        cons_hz, cons_ms = 3200, 22
    elif s.startswith(("d", "g", "b", "z", "j")):
        cons_hz, cons_ms = 2400, 16
    elif s.startswith(("m", "n", "l", "r", "w", "y")):
        cons_hz, cons_ms = 1750, 16
    # Detect diphthong or core vowel
    for suf, (v1, v2) in _DIPHTHONG_MAP:
        if suf in s:
            return v1, ("" if v2 == v1 else v2), cons_hz, cons_ms
    for ch in s:
        if ch in ("a", "i", "u", "e", "o"):
            return ch, "", cons_hz, cons_ms
        if ch == "v":
            return "u", "i", cons_hz, cons_ms
    v = fallback_v if fallback_v in ("a", "i", "u", "e", "o") else "a"
    return v, "", cons_hz, cons_ms


_INSTRUMENTAL_HINT_RE = re.compile(
    r"(?:纯音乐|钢琴曲|钢琴版|八音盒|交响|管弦|协奏曲|奏鸣曲|卡农|canon in d|river flows in you|"
    r"kiss the rain|summer\s*久石让|天空之城.*纯|菊次郎|克罗地亚狂想曲|梦中的婚礼|致爱丽丝|"
    r"music\s*box|orgel|piano\s*(?:ver|version|solo|cover)|instrumental|ost\b|bgm\b|overture|prelude|theme\b)",
    re.I,
)


def ai_arrange_vocaloid_score(
    title: str,
    artist: str = "",
    producer_style: str = "mitchie_m",
    voice_id: str = "miku_classic",
    force_mode: str = "auto",
    replace_track_id: int | None = None,
    progress_cb: Any = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Use flagship grounded LLM to accurately transcribe the REAL song's key, BPM, chords, melody,
    lyrics & vocal/instrumental mode, then persist into arcade_tracks DB.
    """
    from app import ai_service

    def _rep(pct: int, msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    song_title = (title or "").strip()
    if not song_title:
        raise ValueError("请输入歌曲名")

    _rep(10, f"正在准备《{song_title}》的原曲乐理与调性检索...")
    settings = db.get_all_settings()
    cfg = ai_service._resolve_provider(settings, tier="writer")
    if cfg.get("requires_key", True) and not cfg.get("api_key"):
        raise RuntimeError("尚未配置 AI API Key，请先在「设置与 AI」中配置后再使用 AI 扒谱重编。")

    p_hint = _PRODUCER_PROMPT_HINTS.get(producer_style, _PRODUCER_PROMPT_HINTS["mitchie_m"])
    who = f"《{song_title}》" + (f"（原唱/作者：{artist}）" if artist else "")
    mode_hint = (
        "用户强制指定：按纯音乐（无歌姬人声，纯乐器主奏）编排。"
        if force_mode == "instrumental"
        else (
            "用户强制指定：按人声演唱版（初音演唱原版歌词）编排。"
            if force_mode == "vocal"
            else "请先准确判断原曲本身是「人声歌曲」还是「纯音乐/BGM/钢琴曲」：纯音乐务必设 `is_instrumental: true`（不要让人声演唱）；人声歌曲设 `is_instrumental: false`（由初音按原版歌词与唱法演唱）。"
        )
    )

    prompt = (
        f"你是绝对音感级别的扒谱大师与专业编曲人。你的首要任务是**最大程度忠实还原原曲 {who} 的真实旋律、真实调性、真实原速 BPM、真实经典和弦进行以及原版歌词唱法**，绝不允许脱离原曲随意乱编！\n"
        f"编曲伴奏与调教参考：{p_hint}（仅在伴奏织体与微调教上融入风格，**主旋律音高与节奏必须严格忠实于原曲！**）。\n"
        f"{mode_hint}\n\n"
        "请先联网核实或精确回忆这首歌的真实乐谱（原调、BPM、主歌/导歌/副歌的简谱/音名与和弦进行，例如周杰伦《晴天》是 G 大调约 74 BPM、经典和弦 Em7-Cadd9-G-D、前奏吉他 3-2-4-3-1-5 / 副歌「刮风这天我试过握着你手」的真实音高与 16 分音符律动），再输出严格紧凑 JSON：\n"
        "{\n"
        '  "title": "曲名",\n'
        '  "artist": "原唱或作曲家",\n'
        '  "is_instrumental": false,\n'
        '  "lead_instrument": "piano | guitar | violin | musicbox | synth（纯音乐或前奏/间奏主奏乐器）",\n'
        '  "bpm": 74,\n'
        '  "key": "G Major",\n'
        '  "drum_style": "pop | rock | cyber | soft | boss",\n'
        '  "sections": [\n'
        "    {\n"
        '      "name": "前奏 / 主歌A / 导歌 / 副歌 / 尾声",\n'
        '      "bars": 4,\n'
        '      "chords": ["Em7", "Cadd9", "G", "D"],\n'
        '      "melody": [\n'
        '        [0, "G4", 0.5, "故", "gu", "legato"],\n'
        '        [0.5, "G4", 0.5, "事", "shi", "legato"],\n'
        '        [1.0, "D4", 0.5, "的", "de", "legato"],\n'
        '        [1.5, "E4", 0.5, "小", "xiao", "scoop"],\n'
        '        [2.0, "F#4", 0.5, "黄", "huang", "legato"],\n'
        '        [2.5, "G4", 1.5, "花", "hua", "vibrato"]\n'
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        "硬性精准扒谱要求（`melody` 每项为紧凑 6 元数组 `[step, pitch, len, txt, py, art]`）：\n"
        "1. **`pitch` 必须用标准科学音名**（如 `C4`、`F#4`、`Bb4`、`G5`，中央 C 为 C4），**绝不要估算乱写！**人声歌曲音高落在女声舒适区 `C4~E6`；所有音符严格落在原曲调式音阶内。\n"
        "2. **`chords` 必须用标准和弦名**（如 `Em7`、`Cadd9`、`G`、`D/F#`、`Am`、`F`），长度等于该段落 `bars`（4 或 8 小节）。\n"
        "3. **节奏精准到十六分音符**：每小节 4 拍 = **8 个八分音符槽位**（`step` 范围 `0` 到 `bars*8 - 0.5`，允许 `.5` 表示十六分音符；`len` 为八分音符个数，如 `0.5`=十六分、`1`=八分、`1.5`=附点八分、`2`=四分、`4`=二分）。抒情慢歌如实写原速 BPM（如 68~82 BPM），勿强行加速。\n"
        "4. **原版歌词与唱法**：人声曲 `txt` 填原版对应单字（中/日/英），`py` 填拼音或罗马音，`art` 填原版唱法（`legato` 连唱 / `staccato` 断奏 / `scoop` 起音滑音 / `vibrato` 尾音颤音 / `breath` 气声）；纯音乐或前奏/间奏纯器乐段落填 `txt: \"♪\"`、`py: \"\"`、`art: \"inst\"` 交给主奏乐器演奏！\n"
        "5. **结构完整**：包含 4~6 个最具辨识度的核心段落（标志性前奏 → 主歌 A → 导歌 → 经典副歌 → 尾声副歌，总计 16~24 小节，约 50~90 秒），第一秒前奏和副歌就能立刻听出这就是原曲！"
    )

    if cancel_event and cancel_event.is_set():
        from app.task_manager import TaskCancelledError
        raise TaskCancelledError("AI 扒谱任务已撤销")

    _rep(28, f"AI 正在联网核对并逐小节还原《{song_title}》主旋律、和弦与原版唱词...")
    fast_cfg = dict(cfg)
    # 16~24 小节完整乐谱 + 联网检索 + 思考通常需 40~120s，给足超时（至少 240s）避免临界点白跑两轮
    fast_cfg["timeout"] = max(240.0, float(fast_cfg.get("timeout") or 180.0))
    if fast_cfg.get("provider") == "gemini":
        fast_cfg["thinking_level"] = "LOW"
    use_search = fast_cfg.get("provider") == "gemini"

    def _is_non_retryable_err(exc: Exception) -> bool:
        msg = str(exc or "").lower()
        return any(
            k in msg
            for k in (
                "触发限流",
                "(429)",
                "resource_exhausted",
                "rate limit",
                "too many requests",
                "鉴权失败",
                "(401)",
                "(403)",
                "api key",
            )
        )

    def _call_with_live_progress(
        enable_search: bool,
        phase_prefix: str,
        start_pct: int,
        end_pct: int,
    ) -> dict[str, Any]:
        started_ts = time.monotonic()
        stop_hb = threading.Event()
        st: dict[str, Any] = {"streaming": False, "chars": 0, "notes": 0}

        def _on_stream(info: dict[str, Any]) -> None:
            chars = int(info.get("chars") or 0)
            if chars <= 0:
                return
            st["streaming"] = True
            st["chars"] = chars
            txt_so_far = str(info.get("text") or "")
            # Each melody item is a compact 6-tuple `[step, "G4", len, ...]`
            est_notes = len(re.findall(r'\[\s*\d+(?:\.\d+)?\s*,\s*"[A-Ga-g]', txt_so_far))
            st["notes"] = est_notes
            # Typical 16~24 bar JSON score is ~5500~9500 chars
            ratio = min(1.0, chars / 7800.0)
            pct = min(end_pct, max(start_pct + 6, int(start_pct + 6 + ratio * (end_pct - start_pct - 6))))
            elapsed = int(time.monotonic() - started_ts)
            if est_notes > 0:
                _rep(pct, f"AI 正在逐小节写入《{song_title}》乐谱（已生成约 {est_notes} 个音符 · {elapsed}s）...")
            else:
                _rep(pct, f"AI 正在写入《{song_title}》调性与和弦结构（已输出 {chars} 字符 · {elapsed}s）...")

        def _heartbeat_loop() -> None:
            while not stop_hb.wait(3.0):
                if cancel_event and cancel_event.is_set():
                    return
                if st["streaming"]:
                    continue
                elapsed = int(time.monotonic() - started_ts)
                # Slowly creep within [start_pct, start_pct + 10] while model is searching / thinking
                soft_pct = min(start_pct + 10, start_pct + elapsed // 8)
                _rep(soft_pct, f"{phase_prefix}（已用时 {elapsed}s，长乐谱通常需 40~120s）...")

        hb_thread = threading.Thread(target=_heartbeat_loop, name="gc-ai-arrange-hb", daemon=True)
        hb_thread.start()
        try:
            return ai_service._call_llm(
                fast_cfg,
                [{"type": "text", "text": prompt}],
                expect_json=True,
                temperature=0.22,
                use_google_search=enable_search,
                stream_cb=_on_stream,
                cancel_event=cancel_event,
            )
        finally:
            stop_hb.set()
            hb_thread.join(timeout=0.5)

    try:
        res = _call_with_live_progress(
            enable_search=use_search,
            phase_prefix=(
                f"AI 正在联网检索并思考《{song_title}》原曲乐谱"
                if use_search
                else f"AI 正在推理并编写《{song_title}》原曲乐谱"
            ),
            start_pct=30,
            end_pct=76,
        )
    except Exception as exc:
        if not use_search or _is_non_retryable_err(exc):
            raise
        if cancel_event and cancel_event.is_set():
            from app.task_manager import TaskCancelledError
            raise TaskCancelledError("AI 扒谱任务已撤销")
        _rep(48, f"联网检索未能完成（{str(exc)[:60]}），切换乐理直出模式还原《{song_title}》...")
        res = _call_with_live_progress(
            enable_search=False,
            phase_prefix=f"AI 正在直出编写《{song_title}》原曲乐谱",
            start_pct=50,
            end_pct=76,
        )

    if cancel_event and cancel_event.is_set():
        from app.task_manager import TaskCancelledError
        raise TaskCancelledError("AI 扒谱任务已撤销")

    _rep(78, "正在校验调性音高、转换和弦织体与音素发音...")
    parsed = ai_service._extract_json(res["text"])
    if not isinstance(parsed, dict) or not isinstance(parsed.get("sections"), list) or not parsed["sections"]:
        raise RuntimeError("AI 未返回有效的乐谱结构，请重试")

    bpm = max(58, min(204, int(round(float(parsed.get("bpm") or 100)))))
    drum_style = str(parsed.get("drum_style") or "pop").strip().lower()
    if drum_style not in ("pop", "rock", "cyber", "soft", "boss"):
        drum_style = "soft" if bpm <= 88 else "pop"

    is_inst = bool(parsed.get("is_instrumental"))
    if force_mode == "instrumental":
        is_inst = True
    elif force_mode == "vocal":
        is_inst = False
    elif not is_inst and _INSTRUMENTAL_HINT_RE.search(f"{song_title} {artist}"):
        is_inst = True

    lead_inst = str(parsed.get("lead_instrument") or "piano").strip().lower()
    if lead_inst not in ("piano", "guitar", "violin", "musicbox", "synth"):
        lead_inst = "piano"

    step_sec = 60.0 / bpm / 2.0
    vocal_notes: list[dict[str, Any]] = []
    chord_bars: list[dict[str, Any]] = []
    cur_bar = 0

    for sec in parsed["sections"][:10]:
        if not isinstance(sec, dict):
            continue
        chords = sec.get("chords") or []
        bass_list = sec.get("bass") or []
        bars = max(2, min(16, int(sec.get("bars") or len(chords) or 4)))
        sec_name = str(sec.get("name") or f"段落 {cur_bar // 4 + 1}").strip()
        sec_is_inst_only = is_inst or bool(re.search(r"前奏|间奏|尾奏|intro|interlude|outro|solo", sec_name, re.I))

        for b in range(bars):
            raw_ch = chords[b % len(chords)] if chords else "C"
            clean_ch, auto_bass = _chord_symbol_to_voicing(raw_ch)
            if isinstance(bass_list, list) and bass_list:
                b_m = _note_name_to_midi(bass_list[b % len(bass_list)])
                clean_bs = max(33, min(57, b_m)) if b_m else auto_bass
            else:
                clean_bs = auto_bass
            chord_bars.append(
                {
                    "time": round((cur_bar + b) * 8 * step_sec, 4),
                    "dur": round(8 * step_sec, 4),
                    "chord": clean_ch,
                    "bass": clean_bs,
                    "chord_name": str(raw_ch) if isinstance(raw_ch, str) else "",
                    "section": sec_name,
                }
            )

        for ev in (sec.get("melody") or []):
            if isinstance(ev, (list, tuple)) and len(ev) >= 2:
                ev_dict = {
                    "step": ev[0],
                    "n": ev[1],
                    "len": ev[2] if len(ev) > 2 else 1,
                    "txt": ev[3] if len(ev) > 3 else "",
                    "py": ev[4] if len(ev) > 4 else "",
                    "art": ev[5] if len(ev) > 5 else "",
                }
            elif isinstance(ev, dict):
                ev_dict = ev
            else:
                continue
            try:
                st = float(ev_dict.get("step") or 0)
                raw_pitch = ev_dict.get("n") if ev_dict.get("n") is not None else ev_dict.get("midi")
                midi = _note_name_to_midi(raw_pitch)
                ln = max(0.25, min(12.0, float(ev_dict.get("len") or 1)))
            except Exception:
                continue
            if st < 0 or st >= bars * 8 or midi <= 0:
                continue
            if not is_inst:
                while midi < 57:
                    midi += 12
                while midi > 86:
                    midi -= 12
            else:
                while midi < 48:
                    midi += 12
                while midi > 92:
                    midi -= 12
            txt = str(ev_dict.get("txt") or ("♪" if sec_is_inst_only else "啦")).strip()[:4] or "♪"
            py = str(ev_dict.get("py") or "").strip()
            art = str(ev_dict.get("art") or ("inst" if sec_is_inst_only else "legato")).strip().lower()
            if is_inst or txt in ("♪", "♫", "-") or art == "inst":
                art = "inst"
            v1, v2, cons_hz, cons_ms = _pinyin_to_phoneme(py, str(ev_dict.get("v") or "a"))
            vocal_notes.append(
                {
                    "time": round((cur_bar * 8 + st) * step_sec, 4),
                    "dur": round(ln * step_sec * 0.94, 4),
                    "midi": midi,
                    "v": v1,
                    "v2": v2,
                    "consHz": cons_hz,
                    "consMs": cons_ms,
                    "art": art,
                    "txt": txt,
                    "py": py,
                    "section": sec_name,
                }
            )
        cur_bar += bars

    if len(vocal_notes) < 8:
        raise RuntimeError("AI 生成的旋律音符过少，请重试")

    vocal_notes.sort(key=lambda x: x["time"])
    total_dur = round(max(cur_bar * 8 * step_sec, vocal_notes[-1]["time"] + vocal_notes[-1]["dur"] + 1.5), 2)
    final_title = str(parsed.get("title") or song_title).strip()
    final_artist = str(parsed.get("artist") or artist or "").strip()
    final_key = str(parsed.get("key") or "").strip()

    score_payload = {
        "title": final_title,
        "artist": final_artist,
        "is_instrumental": is_inst,
        "lead_instrument": lead_inst,
        "bpm": bpm,
        "key": final_key,
        "drum_style": drum_style,
        "duration": total_dur,
        "bar_count": cur_bar,
        "vocal_notes": vocal_notes,
        "chord_bars": chord_bars,
        "source_kind": "ai_arrange",
        "model": cfg.get("model", ""),
    }

    _rep(92, f"正在保存《{final_title}》到我的生成曲库...")
    track_data = {
        "title": final_title,
        "artist": final_artist or "AI 精准扒谱",
        "kind": "ai_arrange",
        "is_instrumental": is_inst,
        "lead_instrument": lead_inst,
        "bpm": bpm,
        "musical_key": final_key,
        "duration": total_dur,
        "producer_style": producer_style,
        "voice_id": voice_id,
        "notes_count": len(vocal_notes),
        "score": score_payload,
    }
    saved = None
    if replace_track_id:
        existing = db.get_arcade_track(int(replace_track_id))
        if existing:
            saved = db.update_arcade_track(int(replace_track_id), track_data)
    if not saved:
        saved = db.save_arcade_track(track_data)

    mode_lbl = f"纯器乐({lead_inst})" if is_inst else "纯初音原词演唱"
    verb = "重新扒曲完成" if (replace_track_id and saved) else "扒谱完成"
    summary = f"《{final_title}》{verb}（{final_key or '?'} · {bpm} BPM · {cur_bar} 小节 · {mode_lbl}），已更新到我的生成曲库！"
    _rep(100, summary)
    return {
        "ok": True,
        "track_id": saved["id"],
        "track": saved,
        **score_payload,
        "summary_text": summary,
    }
