"""Online Game Cover Search & Downloader (Steam Store + Bangumi Games + GOG Catalog).

Zero API key required. Supports:
1. Direct Steam CDN portrait (600x900) / header lookup when `steam_appid` is known.
2. Multi-source fuzzy search across Steam Store (CN+EN), Bangumi Game DB (ideal for
   Switch / NS2 / PlayStation / JRPG / Chinese titles), and GOG Catalog.
3. Local WebP caching in `data/covers/` so covers load instantaneously offline and never
   break if remote CDN links change.
"""
from __future__ import annotations

import io
import re
import secrets
import urllib.parse
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable

import httpx
from PIL import Image

from app import db
from app.config import COVERS_DIR

_UA = "GameChronicle/1.0 (https://github.com/ZeldaBreath/GameChronicle)"


def _norm(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"[™®©:：·\-—–_.,!?()\[\]【】（）/'\"`]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean_search_name(name: str) -> str:
    s = (name or "").strip()
    # Strip trailing platform/edition noise that hurts search accuracy
    s = re.sub(r"\s*[-–—]\s*(?:Windows|Steam|GOG|Epic|PS5|PS4|Switch|NS2?|Xbox|UE)\b.*$", "", s, flags=re.IGNORECASE)
    # Split dual-title Xbox/GameBar names like "RESIDENT EVIL REVELATIONS _ BIOHAZARD REVELATIONS"
    if " _ " in s:
        s = s.split(" _ ", 1)[0].strip()
    if " / " in s and len(s) > 22:
        s = s.split(" / ", 1)[0].strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _match_score(query: str, candidate: str) -> float:
    nq = _norm(query)
    nc = _norm(candidate)
    if not nq or not nc:
        return 0.0
    if nq == nc:
        return 1.0
    if nq in nc or nc in nq:
        shorter = min(len(nq), len(nc))
        longer = max(len(nq), len(nc))
        return 0.72 + 0.25 * (shorter / float(max(1, longer)))
    return SequenceMatcher(None, nq, nc).ratio()


def _build_client(timeout: float = 10.0) -> httpx.Client:
    proxy = str(db.get_all_settings().get("ai_proxy") or "").strip() or None
    kw: dict[str, Any] = {
        "timeout": timeout,
        "follow_redirects": True,
        "headers": {"User-Agent": _UA},
    }
    if proxy:
        kw["proxy"] = proxy
    return httpx.Client(**kw)


def _steam_cdn_candidates_for_appid(appid: str, tiny_image: str = "") -> list[str]:
    urls: list[str] = [
        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900_2x.jpg",
        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/library_600x900.jpg",
        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_600x900.jpg",
        f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg",
        f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg",
    ]
    if tiny_image:
        # Newer hashed Steam CDN URLs (e.g. .../apps/3717330/<hash>/capsule_231x87.jpg)
        base = tiny_image.split("?", 1)[0]
        if "capsule_231x87" in base:
            urls.insert(3, base.replace("capsule_231x87", "header"))
            urls.insert(0, base.replace("capsule_231x87", "library_600x900"))
        urls.append(base)
    return list(dict.fromkeys(urls))


def _pick_first_live_url(client: httpx.Client, urls: list[str]) -> str:
    for u in urls:
        try:
            r = client.head(u, timeout=4.5)
            if r.status_code == 200 and "image" in (r.headers.get("content-type") or "").lower():
                return u
        except Exception:
            continue
    return ""


def _search_steam(client: httpx.Client, query: str, steam_appid: str = "") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if steam_appid and steam_appid.isdigit():
        live = _pick_first_live_url(client, _steam_cdn_candidates_for_appid(steam_appid))
        if live:
            out.append(
                {
                    "title": query or f"Steam App {steam_appid}",
                    "source": "Steam",
                    "url": live,
                    "steam_appid": steam_appid,
                    "score": 1.0,
                }
            )
            return out

    if not query:
        return out
    try:
        r = client.get(
            "https://store.steampowered.com/api/storesearch/",
            params={"term": query, "l": "schinese", "cc": "US"},
            timeout=6.5,
        )
        if r.status_code != 200:
            return out
        items = (r.json() or {}).get("items") or []
        for it in items[:4]:
            aid = str(it.get("id") or "")
            title = str(it.get("name") or "")
            tiny = str(it.get("tiny_image") or "")
            if not aid:
                continue
            cands = _steam_cdn_candidates_for_appid(aid, tiny)
            live = _pick_first_live_url(client, cands[:4]) or (tiny.split("?", 1)[0] if tiny else "")
            if not live:
                continue
            sc = _match_score(query, title)
            # Steam search handles CN<->EN aliases well (e.g. "Yakuza Kiwami" -> "人中之龙 极"); give top hit a floor
            if it is items[0] and sc < 0.55:
                sc = 0.72
            out.append(
                {
                    "title": title,
                    "source": "Steam",
                    "url": live,
                    "steam_appid": aid,
                    "score": round(sc, 3),
                }
            )
    except Exception:
        pass
    return out


def _search_bangumi(client: httpx.Client, query: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not query:
        return out
    try:
        url = f"https://api.bgm.tv/search/subject/{urllib.parse.quote(query)}?type=4&responseGroup=small&max_results=5"
        r = client.get(url, timeout=7.0)
        if r.status_code != 200:
            return out
        items = (r.json() or {}).get("list") or []
        for idx, it in enumerate(items[:5]):
            imgs = it.get("images") or {}
            img_url = str(imgs.get("large") or imgs.get("common") or "").strip()
            if not img_url:
                continue
            if img_url.startswith("http://"):
                img_url = "https://" + img_url[len("http://") :]
            cn = str(it.get("name_cn") or "").strip()
            orig = str(it.get("name") or "").strip()
            title = cn or orig
            sc = max(_match_score(query, cn), _match_score(query, orig))
            if idx == 0 and sc < 0.55:
                sc = 0.65
            out.append(
                {
                    "title": title,
                    "source": "Bangumi",
                    "url": img_url,
                    "steam_appid": "",
                    "score": round(sc, 3),
                }
            )
    except Exception:
        pass
    return out


def _search_gog(client: httpx.Client, query: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not query or not re.search(r"[A-Za-z0-9]", query):
        # GOG catalog search is English-only and returns unrelated titles for pure-CJK queries
        return out
    try:
        r = client.get(
            "https://catalog.gog.com/v1/catalog",
            params={"query": f"like:{query}", "limit": 4},
            timeout=6.5,
        )
        if r.status_code != 200:
            return out
        for it in ((r.json() or {}).get("products") or [])[:4]:
            title = str(it.get("title") or "").strip()
            img_url = str(it.get("coverVertical") or it.get("coverHorizontal") or "").strip()
            if not img_url:
                continue
            sc = _match_score(query, title)
            if sc < 0.22:
                continue
            out.append(
                {
                    "title": title,
                    "source": "GOG",
                    "url": img_url,
                    "steam_appid": "",
                    "score": round(sc, 3),
                }
            )
    except Exception:
        pass
    return out


def search_online_covers(
    query: str,
    steam_appid: str = "",
    platform: str = "",
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Search Steam + Bangumi + GOG for official game covers and return ranked candidates."""
    cleaned = _clean_search_name(query)
    if not cleaned and not steam_appid:
        return []

    is_console_or_cn = (
        platform in ("Switch / NS2", "PlayStation", "掌机实机", "模拟器")
        or bool(re.search(r"[\u4e00-\u9fff]", cleaned))
    )

    results: list[dict[str, Any]] = []
    with _build_client(timeout=8.5) as client:
        if steam_appid:
            results.extend(_search_steam(client, cleaned, steam_appid=steam_appid))
        if is_console_or_cn:
            results.extend(_search_bangumi(client, cleaned))
            if not steam_appid:
                results.extend(_search_steam(client, cleaned))
            results.extend(_search_gog(client, cleaned))
        else:
            if not steam_appid:
                results.extend(_search_steam(client, cleaned))
            results.extend(_search_gog(client, cleaned))
            results.extend(_search_bangumi(client, cleaned))

    seen_urls: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in results:
        u = item.get("url") or ""
        if not u or u in seen_urls:
            continue
        seen_urls.add(u)
        deduped.append(item)

    deduped.sort(key=lambda x: x.get("score", 0.0), reverse=True)
    return deduped[: max(1, int(limit))]


def download_and_save_cover(
    game_id: int,
    image_url: str,
    as_manual: bool = False,
    steam_appid: str = "",
) -> dict[str, Any]:
    """Download an online cover URL, store as crisp WebP under data/covers/, and update game record."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("未找到该游戏")
    url = str(image_url or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("无效的封面图片链接")

    with _build_client(timeout=14.0) as client:
        resp = client.get(url)
        if resp.status_code != 200 or not resp.content:
            raise RuntimeError(f"下载封面失败 (HTTP {resp.status_code})")
        raw = resp.content

    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(raw)) as im:
        im = im.convert("RGB")
        if im.width < 80 or im.height < 60:
            raise RuntimeError("下载的图片尺寸过小，不是有效游戏封面")
        im.thumbnail((900, 1200), Image.Resampling.LANCZOS)
        prefix = "manual" if as_manual else "online"
        fname = f"{prefix}_{game_id}_{secrets.token_hex(3)}.webp"
        im.save(COVERS_DIR / fname, format="WEBP", quality=90)

    patch: dict[str, Any] = {}
    if as_manual:
        patch["cover_path"] = fname
        patch["cover_source"] = "manual"
    else:
        patch["online_cover_path"] = fname
    if steam_appid and not g.get("steam_appid"):
        patch["steam_appid"] = str(steam_appid)

    updated = db.update_game(game_id, patch)
    return {"ok": True, "filename": fname, "game": updated}


def set_cover_from_screenshot(game_id: int, shot_id: int) -> dict[str, Any]:
    """Promote one of the game's screenshots as its explicit manual cover."""
    g = db.get_game(game_id)
    if not g:
        raise ValueError("未找到该游戏")
    sh = db.get_screenshot(shot_id)
    if not sh:
        raise ValueError("未找到该截图")
    src_path = db.resolve_screenshot_path(sh)
    if not src_path.exists():
        raise ValueError("原图文件不存在")

    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as im:
        im = im.convert("RGB")
        im.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
        fname = f"shotcov_{game_id}_{secrets.token_hex(3)}.webp"
        im.save(COVERS_DIR / fname, format="WEBP", quality=90)

    updated = db.update_game(game_id, {"cover_path": fname, "cover_source": "manual"})
    return {"ok": True, "filename": fname, "game": updated}


def batch_fetch_missing_covers(
    overwrite_online: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Batch-fetch official online covers for all games that lack local/online covers."""
    games = db.list_games()
    targets: list[dict[str, Any]] = []
    for g in games:
        has_local = bool(g.get("cover_path")) and g.get("cover_source") in ("local", "manual", "")
        has_online = bool(g.get("online_cover_path"))
        if has_local:
            continue
        if has_online and not overwrite_online:
            continue
        # Skip generic placeholder folder names
        nm = (g.get("name") or "").strip()
        if not nm or nm.startswith("Steam App ") or nm in ("历史截图集", "录像游玩记录"):
            continue
        targets.append(g)

    total = len(targets)
    if total == 0:
        if progress_cb:
            progress_cb(100, "所有游戏均已有现成封面或网络封面，无需补充")
        return {
            "ok": True,
            "total": 0,
            "fetched": 0,
            "skipped": 0,
            "summary_text": "所有游戏均已有封面，无需补全",
        }

    fetched = 0
    failed = 0
    for idx, g in enumerate(targets, 1):
        pct = int((idx - 1) * 100 / max(1, total))
        if progress_cb:
            progress_cb(pct, f"[{idx}/{total}] 正在搜寻封面：《{g['name'][:24]}》")
        try:
            cands = search_online_covers(
                query=g["name"],
                steam_appid=str(g.get("steam_appid") or ""),
                platform=str(g.get("platform") or ""),
                limit=4,
            )
            best = next((c for c in cands if c.get("score", 0) >= 0.45), None)
            if not best:
                failed += 1
                continue
            download_and_save_cover(
                game_id=g["id"],
                image_url=best["url"],
                as_manual=False,
                steam_appid=best.get("steam_appid") or "",
            )
            fetched += 1
        except Exception:
            failed += 1

    if progress_cb:
        progress_cb(100, f"联网补全完成：成功 {fetched} 款，未匹配 {failed} 款")
    return {
        "ok": True,
        "total": total,
        "fetched": fetched,
        "failed": failed,
        "summary_text": f"封面补全完成：成功获取 {fetched}/{total} 款游戏官方封面",
    }
