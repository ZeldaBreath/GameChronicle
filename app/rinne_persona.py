"""Rinne Persona Engine: 1,000+ Unique Bilingual Lines & Silent Grounded AI Mode.

Provides:
- 1,050+ curated, deduplicated Mandarin (`zh`) + natural anime Japanese (`ja`) lines
  spanning 16 themes (GameChronicle dynamic library templates, interactive Live2D touch
  zones, gaming classics, retro hardware, anime/manga, cinema, music/OST, literature,
  seasons/snowy-window, food/drinks, world travel, playful banter, midnight trivia, comfort).
- Real-time GameChronicle library context (`{game}`, `{hours}`, `{count}`, `{platform}`).
- Optional low-frequency grounded AI ephemeral line generator (`fetch_ephemeral_ai_lines`)
  using Google Search grounding for live news, game guides, new movies, and anime —
  guaranteed 100% silent & non-blocking on any error.
"""
from __future__ import annotations

import datetime
import random
from typing import Any

from app import ai_service, db
from app.rinne_corpus_a import LINES_PART_A
from app.rinne_corpus_b import LINES_PART_B
from app.rinne_corpus_c import LINES_PART_C

_VALID_MOODS = {
    "smirk", "tease", "smile", "warm", "wink", "laugh",
    "shy", "curious", "surprised", "sleepy", "pout", "cool", "serious",
}

_CACHED_LINES: list[dict[str, Any]] | None = None


def get_all_lines() -> list[dict[str, Any]]:
    """Return deduplicated 1,000+ bilingual lines for Rinne."""
    global _CACHED_LINES
    if _CACHED_LINES is not None:
        return _CACHED_LINES

    seen_zh: set[str] = set()
    items: list[dict[str, Any]] = []
    for zh, ja, mood, cat in (*LINES_PART_A, *LINES_PART_B, *LINES_PART_C):
        z = (zh or "").strip()
        j = (ja or "").strip()
        if not z or z in seen_zh:
            continue
        seen_zh.add(z)
        m = mood if mood in _VALID_MOODS else "smile"
        items.append({
            "id": len(items) + 1,
            "zh": z,
            "ja": j or z,
            "mood": m,
            "cat": cat or "general",
        })
    _CACHED_LINES = items
    return items


def get_library_context() -> dict[str, Any]:
    """Gather lightweight dynamic context from GameChronicle SQLite for template substitution."""
    try:
        games = db.list_games()
    except Exception:
        games = []

    count = len(games)
    total_sec = 0.0
    plat_hours: dict[str, float] = {}
    scored: list[tuple[str, float, str, str]] = []

    for g in games:
        sec = float(g.get("total_seconds") or 0.0)
        total_sec += sec
        plat = str(g.get("platform") or g.get("sub_platform") or "PC").strip() or "PC"
        plat_hours[plat] = plat_hours.get(plat, 0.0) + sec / 3600.0
        name = str(g.get("name") or "").strip()
        last_p = str(g.get("last_played") or "")
        if name:
            scored.append((last_p, sec, name, plat))

    # Prioritize recently played games, then highest playtime
    recent = sorted(scored, key=lambda x: (x[0] != "", x[0], x[1]), reverse=True)[:14]
    recent_games = [{"name": n, "platform": p, "hours": round(s / 3600.0, 1)} for _, s, n, p in recent]
    top_platforms = [p for p, _ in sorted(plat_hours.items(), key=lambda kv: kv[1], reverse=True)[:6]]

    return {
        "count": count,
        "hours": int(round(total_sec / 3600.0)),
        "recent_games": recent_games,
        "platforms": top_platforms or ["Steam", "Switch", "PlayStation"],
    }


def fetch_ephemeral_ai_lines(count: int = 6) -> list[dict[str, Any]]:
    """Silently generate 5-6 grounded ephemeral bilingual lines blending current real-world news,
    game guides/releases, new movies/anime, and the user's recent games.

    STRICT CONTRACT: Never raises, never blocks UI; returns `[]` silently on any error or missing key.
    """
    try:
        settings = db.get_all_settings()
        if not bool(settings.get("rinne_ai_mode", False)):
            return []

        cfg = ai_service._resolve_provider(settings, tier="vision")
        if cfg.get("requires_key", True) and not cfg.get("api_key"):
            return []

        # Fast & non-blocking: cap timeout & use LOW thinking effort
        fast_cfg = dict(cfg)
        fast_cfg["timeout"] = min(float(cfg.get("timeout") or 30.0), 22.0)
        if fast_cfg.get("protocol") == "gemini":
            fast_cfg["thinking_level"] = "LOW"

        ctx = get_library_context()
        sample_games = [g["name"] for g in ctx.get("recent_games", [])[:6]]
        today_str = datetime.datetime.now().strftime("%Y年%m月%d日 %H:%M")

        topic_pool = [
            "近期热门游戏新作/大作更新/玩家实用攻略技巧",
            "近期热映或口碑极佳的新电影/剧集",
            "本季热门新番动画或剧场版动画",
            "近期有趣、温暖或新奇的现实世界科技/天文/文化新闻",
            "结合玩家最近游玩的游戏给出的贴心小吐槽或冷门实用心得",
        ]
        chosen_topics = random.sample(topic_pool, k=min(4, len(topic_pool)))

        prompt = (
            "你是雪窗旁的银灰短发侧辫少女「凛音」(Rinne)。性格：清冷温柔、略带机灵与一点点调皮毒舌、"
            "像懂游戏爱电影爱音乐的二次元挚友。\n"
            f"现在现实时间：{today_str}。\n"
            f"玩家游戏库概况：共 {ctx.get('count', 0)} 款游戏、累计约 {ctx.get('hours', 0)} 小时；"
            f"最近常玩：{', '.join(sample_games) if sample_games else '各类经典单机与主机游戏'}。\n\n"
            f"请结合联网检索到的最新信息，围绕以下方向创作 {max(4, min(8, count))} 条简短、自然、充满沉浸感的即时台词：\n"
            + "\n".join(f"- {t}" for t in chosen_topics)
            + "\n\n【严格要求】\n"
            "1. 每条中文 `zh` 控制在 18~46 个字以内，口语自然像动画角色随口聊天，绝不要播报腔或百科腔。\n"
            "2. 每条同时给出自然地道的日语动画配音版 `ja`（不要机翻味，符合清冷温柔带点俏皮的少女口吻）。\n"
            "3. 严禁提及「AI」「大模型」「搜索结果」「原创」「正版」「软件」等打破第四面墙的字眼。\n"
            "4. `mood` 必须从以下值中选一个：smirk, tease, smile, warm, wink, laugh, shy, curious, surprised, sleepy, pout, cool。\n"
            "5. 只输出严格 JSON 对象，格式如下：\n"
            '{"lines": [{"zh": "...", "ja": "...", "mood": "curious", "cat": "live_ai"}]}'
        )

        use_search = (fast_cfg.get("protocol") == "gemini")
        res = ai_service._call_llm(
            fast_cfg,
            [{"type": "text", "text": prompt}],
            expect_json=not use_search,  # Gemini grounding dislikes responseMimeType=application/json on some versions
            temperature=0.85,
            use_google_search=use_search,
        )
        raw_text = str(res.get("text") or "").strip()
        data = ai_service._extract_json(raw_text)
        if not isinstance(data, dict):
            return []

        raw_lines = data.get("lines")
        if not isinstance(raw_lines, list):
            return []

        out: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_lines[:8]):
            if not isinstance(item, dict):
                continue
            zh = str(item.get("zh") or "").strip()
            ja = str(item.get("ja") or "").strip()
            mood = str(item.get("mood") or "curious").strip().lower()
            if not zh or len(zh) < 6 or len(zh) > 90:
                continue
            if mood not in _VALID_MOODS:
                mood = "curious"
            out.append({
                "id": f"ai_{idx}_{random.randint(1000, 9999)}",
                "zh": zh,
                "ja": ja or zh,
                "mood": mood,
                "cat": "live_ai",
                "ephemeral": True,
            })
        return out
    except Exception:
        # 100% silent by user requirement: never surface errors or block current dialogue
        return []
