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


def ai_arrange_vocaloid_score(title: str, artist: str = "", producer_style: str = "mitchie_m") -> dict[str, Any]:
    """Use the user's configured LLM to transcribe/arrange a full multi-section pure Hatsune Miku score JSON."""
    from app import ai_service

    song_title = (title or "").strip()
    if not song_title:
        raise ValueError("请输入歌曲名")

    settings = db.get_all_settings()
    cfg = ai_service._resolve_provider(settings, tier="writer")
    p_hint = _PRODUCER_PROMPT_HINTS.get(producer_style, _PRODUCER_PROMPT_HINTS["mitchie_m"])
    who = f"《{song_title}》" + (f"（原唱/出处：{artist}）" if artist else "")

    prompt = (
        f"你是一位精通乐理、扒谱与 VOCALOID 初音未来编曲的传奇 P 主。请为歌曲 {who} 扒谱并重编一首完整的「纯初音未来演唱版」数字乐谱（无原唱，纯初音歌声 + 重编伴奏）。\n"
        f"调教与编曲风格：{p_hint}。\n\n"
        "请尽量还原原曲的调性、BPM、经典和弦走向与标志性主歌/副歌旋律轮廓；如果你对原曲细节不完全确定，也请保持同情绪、同调性、高水准的完整二创旋律，切勿敷衍或重复单调音阶。\n"
        "严格输出以下 JSON 结构（不要输出任何解释或 Markdown 围栏以外的多余文字）：\n"
        "{\n"
        '  "title": "曲名（可附简短副标）",\n'
        '  "bpm": 132,\n'
        '  "key": "D Major",\n'
        '  "drum_style": "pop | rock | cyber | soft | boss 之一",\n'
        '  "sections": [\n'
        "    {\n"
        '      "name": "主歌 A / 导歌 B / 副歌 Chorus / 间奏 / 尾声副歌",\n'
        '      "bars": 4,\n'
        '      "chords": [[62,66,69], [57,61,64], [59,62,66], [54,57,61]],\n'
        '      "bass": [50, 45, 47, 42],\n'
        '      "melody": [\n'
        '        {"step": 0, "midi": 74, "len": 2, "v": "a", "txt": "ハ"},\n'
        '        {"step": 2, "midi": 76, "len": 2, "v": "i", "txt": "イ"}\n'
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        "硬性乐理与格式约束：\n"
        "1. `sections` 必须包含 5~7 个完整段落（如：前奏/主歌A → 主歌A2 → 导歌Pre-Chorus → 副歌Chorus → 间奏/桥段Bridge → 高潮副歌Final Chorus），总计 24~36 小节（约 1~2 分钟完整演奏长度）！\n"
        "2. 每个段落 `bars` 为 4 或 8；`chords` 长度等于 `bars`（每个和弦为 3 个 MIDI 音高整数，区间 48~72）；`bass` 长度等于 `bars`（每个为 MIDI 根音 36~55）。\n"
        "3. `melody` 中每小节有 8 个八分音符槽位（`step` 从 `0` 到 `bars*8 - 1`），`midi` 必须在初音舒适高音区 `60~86`（C4~D6），`len` 为持续的八分音符拍数（1~6），`v` 只能是 `a/i/u/e/o` 之一，`txt` 为 1 个对应的假名或汉字（贴合原曲发音或日系韵律）。\n"
        "4. 主歌与副歌的旋律必须有明显的高低音区与节奏层次对比，副歌情绪饱满动听！"
    )

    res = ai_service._call_llm(cfg, [{"type": "text", "text": prompt}], expect_json=True, temperature=0.55)
    parsed = ai_service._extract_json(res["text"])
    if not isinstance(parsed, dict) or not isinstance(parsed.get("sections"), list) or not parsed["sections"]:
        raise RuntimeError("AI 未返回有效的乐谱结构，请重试")

    bpm = max(76, min(192, int(round(float(parsed.get("bpm") or 132)))))
    drum_style = str(parsed.get("drum_style") or "rock").strip().lower()
    if drum_style not in ("pop", "rock", "cyber", "soft", "boss"):
        drum_style = "rock"

    step_sec = 60.0 / bpm / 2.0
    vocal_notes: list[dict[str, Any]] = []
    chord_bars: list[dict[str, Any]] = []
    cur_bar = 0

    for sec in parsed["sections"][:10]:
        if not isinstance(sec, dict):
            continue
        chords = sec.get("chords") or []
        bass = sec.get("bass") or []
        bars = max(2, min(16, int(sec.get("bars") or len(chords) or 4)))
        sec_name = str(sec.get("name") or f"段落 {cur_bar // 4 + 1}").strip()

        for b in range(bars):
            raw_ch = chords[b % len(chords)] if chords else [60, 64, 67]
            clean_ch = [max(45, min(76, int(n))) for n in (raw_ch if isinstance(raw_ch, list) else [60, 64, 67])[:4]]
            if not clean_ch:
                clean_ch = [60, 64, 67]
            raw_bs = bass[b % len(bass)] if bass else (clean_ch[0] - 12)
            clean_bs = max(33, min(57, int(raw_bs)))
            chord_bars.append(
                {
                    "time": (cur_bar + b) * 8 * step_sec,
                    "dur": 8 * step_sec,
                    "chord": clean_ch,
                    "bass": clean_bs,
                    "section": sec_name,
                }
            )

        for ev in (sec.get("melody") or []):
            if not isinstance(ev, dict):
                continue
            try:
                st = float(ev.get("step") or 0)
                midi = int(ev.get("midi") or 0)
                ln = max(0.5, min(8.0, float(ev.get("len") or 1)))
            except Exception:
                continue
            if st < 0 or st >= bars * 8 or midi <= 0:
                continue
            while midi < 60:
                midi += 12
            while midi > 86:
                midi -= 12
            v = str(ev.get("v") or "a").strip().lower()[:1]
            if v not in ("a", "i", "u", "e", "o"):
                v = "a"
            txt = str(ev.get("txt") or "ラ").strip()[:2] or "ラ"
            vocal_notes.append(
                {
                    "time": round((cur_bar * 8 + st) * step_sec, 4),
                    "dur": round(ln * step_sec * 0.94, 4),
                    "midi": midi,
                    "v": v,
                    "txt": txt,
                    "section": sec_name,
                }
            )
        cur_bar += bars

    if len(vocal_notes) < 8:
        raise RuntimeError("AI 生成的旋律音符过少，请重试")

    vocal_notes.sort(key=lambda x: x["time"])
    total_dur = round(max(cur_bar * 8 * step_sec, vocal_notes[-1]["time"] + vocal_notes[-1]["dur"] + 1.5), 2)

    return {
        "ok": True,
        "title": str(parsed.get("title") or song_title).strip(),
        "artist": artist,
        "bpm": bpm,
        "key": str(parsed.get("key") or "").strip(),
        "drum_style": drum_style,
        "duration": total_dur,
        "bar_count": cur_bar,
        "vocal_notes": vocal_notes,
        "chord_bars": chord_bars,
        "model": cfg.get("model", ""),
    }
