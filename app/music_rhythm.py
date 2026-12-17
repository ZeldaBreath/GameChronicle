"""Music search & safe audio preview proxy for Secret Arcade Rhythm Game.

Zero API key required:
- Searches Apple iTunes Search API (TW/HK/JP/US multi-region) + Deezer Public Search API concurrently.
- Proxies preview audio strictly from whitelisted official Apple/Deezer CDN hosts so the browser's
  Web Audio API (`AudioContext.decodeAudioData`) can analyze beats & generate rhythm charts with zero CORS errors.
"""
from __future__ import annotations

import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx

from app import db

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

_ALLOWED_AUDIO_HOST_SUFFIXES = (
    ".itunes.apple.com",
    ".mzstatic.com",
    ".dzcdn.net",
    ".deezer.com",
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
