"""Dual-tier Multimodal AI Service (Google Gemini Native & OpenAI-Compatible).

Supports:
1. Per-session adventure log summarization (with 2x2 contact sheet packing so even
   100+ frames from a 20s-interval session cost pennies!).
2. Full-game review essays ("小作文") across 4 styles combining all sessions + highlights.
3. Steam-Replay-Strip-style period quote & narrative commentary.
"""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from app import capture, db
from app.config import SCREENSHOTS_DIR, STATUS_LABELS

REVIEW_STYLES = {
    "deep": {
        "label": "深度长评",
        "instruction": (
            "写一篇 900~1800 字的深度游戏评测（类似豆瓣高赞长评/知乎/游研社专栏风格）。"
            "要求：有吸引人的标题、清晰的 Markdown 小标题分层（如核心体验、高光时刻、系统/节奏拆解、遗憾与不足、适合人群与总结），"
            "结合玩家真实的游玩历程细节与时间跨度，言之有物，避免空泛套话和官腔。"
        ),
    },
    "short": {
        "label": "群聊安利短评",
        "instruction": (
            "写一篇 250~450 字的短评（适合直接发 QQ/微信群聊、朋友圈或小红书）。"
            "要求：节奏明快、真诚接地气、开头一句定调，分点列出最上头的爽点和可能的劝退点，结尾给出一句话购买/入坑建议。"
        ),
    },
    "sharp": {
        "label": "毒舌锐评",
        "instruction": (
            "写一篇 500~950 字的老玩家毒舌锐评。"
            "要求：观点鲜明、辛辣幽默、拒绝端水；夸就夸到点子上，骂就结合实际游玩痛点狠狠吐槽，"
            "语言有网感但不过度玩烂梗，读起来痛快过瘾。"
        ),
    },
    "memoir": {
        "label": "温情回忆录",
        "instruction": (
            "写一篇 700~1400 字的第一人称私人游戏回忆录（类似翻看自己的旅行相册与冒险日记）。"
            "要求：按游玩时间线串起从初见、沉迷、卡关/破防到难忘高光瞬间的真实体验，温柔细腻、有画面感与情绪余韵。"
        ),
    },
}


def _evenly_sample(items: list[Any], limit: int) -> list[Any]:
    if limit <= 0 or len(items) <= limit:
        return items
    if limit == 1:
        return [items[0]]
    step = (len(items) - 1) / float(limit - 1)
    idxs = sorted({int(round(i * step)) for i in range(limit)})
    return [items[i] for i in idxs]


def _extract_json(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = text.strip()
    # Strip markdown code fences if present
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Fallback: find first { ... } block
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


def _resolve_provider(settings: dict[str, Any], tier: str = "vision") -> dict[str, Any]:
    base_provider = (settings.get("ai_provider_type") or "gemini").strip().lower()
    base_key = (settings.get("ai_api_key") or "").strip()
    base_url = (settings.get("ai_base_url") or "").strip()
    proxy = (settings.get("ai_proxy") or "").strip()
    timeout = float(settings.get("ai_timeout_seconds") or 180)

    if tier == "writer":
        provider = (settings.get("ai_writer_provider_type") or base_provider).strip().lower()
        api_key = (settings.get("ai_writer_api_key") or base_key).strip()
        url = (settings.get("ai_writer_base_url") or base_url).strip()
        model = (settings.get("ai_writer_model") or settings.get("ai_vision_model") or "gemini-4-neon").strip()
        thinking = str(settings.get("ai_writer_thinking_level") or "").strip().upper()
    else:
        provider = base_provider
        api_key = base_key
        url = base_url
        model = (settings.get("ai_vision_model") or "gemini-4-hydrogen").strip()
        thinking = str(settings.get("ai_vision_thinking_level") or "").strip().upper()

    if not url:
        url = (
            "https://generativelanguage.googleapis.com"
            if provider == "gemini"
            else "https://api.openai.com/v1"
        )
    return {
        "provider": provider,
        "api_key": api_key,
        "base_url": url.rstrip("/"),
        "model": model,
        "thinking_level": thinking,
        "proxy": proxy or None,
        "timeout": timeout,
    }


def _call_llm(
    cfg: dict[str, Any],
    prompt_parts: list[dict[str, Any]],
    expect_json: bool = False,
    temperature: float = 0.65,
) -> dict[str, Any]:
    """Unified multimodal caller for Gemini Native REST & OpenAI-Compatible APIs.

    Each element of `prompt_parts` is either:
      {"type": "text", "text": "..."}
      {"type": "image", "bytes": b"...", "mime": "image/jpeg"}
    """
    if not cfg["api_key"]:
        raise RuntimeError("尚未配置 AI API Key，请先在「设置」页面填写 API Key。")

    provider = cfg["provider"]
    model = cfg["model"]
    timeout = cfg["timeout"]
    proxy = cfg["proxy"]

    with httpx.Client(timeout=timeout, proxy=proxy, follow_redirects=True) as client:
        if provider == "gemini":
            model_path = model if model.startswith("models/") else f"models/{model}"
            base = cfg["base_url"]
            if base.endswith("/v1beta") or base.endswith("/v1"):
                endpoint = f"{base}/{model_path}:generateContent"
            else:
                endpoint = f"{base}/v1beta/{model_path}:generateContent"

            parts: list[dict[str, Any]] = []
            for p in prompt_parts:
                if p["type"] == "text":
                    parts.append({"text": p["text"]})
                elif p["type"] == "image":
                    parts.append(
                        {
                            "inlineData": {
                                "mimeType": p.get("mime", "image/jpeg"),
                                "data": base64.b64encode(p["bytes"]).decode("ascii"),
                            }
                        }
                    )

            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": temperature},
                "safetySettings": [
                    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
                    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
                    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
                    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
                ],
            }
            if expect_json:
                payload["generationConfig"]["responseMimeType"] = "application/json"

            t_lvl = (cfg.get("thinking_level") or "").strip().upper()
            if t_lvl in ("MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"):
                if "2.5" in model.lower():
                    bmap = {"MINIMAL": 0, "LOW": 1024, "MEDIUM": 4096, "HIGH": 12288, "XHIGH": 24576}
                    payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": bmap[t_lvl]}
                else:
                    payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": t_lvl}

            resp = client.post(
                endpoint,
                params={"key": cfg["api_key"]},
                headers={"Content-Type": "application/json"},
                json=payload,
            )
            # Auto-fallback if a specific model/relay rejects an unsupported thinkingLevel (e.g. XHIGH/MINIMAL)
            if resp.status_code == 400 and "thinking" in resp.text.lower() and "thinkingConfig" in payload["generationConfig"]:
                payload["generationConfig"].pop("thinkingConfig", None)
                resp = client.post(
                    endpoint,
                    params={"key": cfg["api_key"]},
                    headers={"Content-Type": "application/json"},
                    json=payload,
                )
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini API 错误 ({resp.status_code}): {resp.text[:400]}")
            data = resp.json()
            cands = data.get("candidates") or []
            if not cands:
                fb = data.get("promptFeedback") or {}
                raise RuntimeError(f"Gemini 未返回候选结果（可能触发风控 {fb.get('blockReason', '')}）: {json.dumps(data, ensure_ascii=False)[:300]}")
            text_chunks = [
                part.get("text", "")
                for part in (cands[0].get("content", {}).get("parts") or [])
                if "text" in part and not part.get("thought")
            ]
            out_text = "\n".join(text_chunks).strip()
            if not out_text:
                fr = cands[0].get("finishReason", "UNKNOWN")
                raise RuntimeError(f"Gemini 返回内容为空（finishReason={fr}）")
            usage = data.get("usageMetadata") or {}
            return {
                "text": out_text,
                "tokens_in": int(usage.get("promptTokenCount") or 0),
                "tokens_out": int(usage.get("candidatesTokenCount") or 0),
                "model": model,
            }

        else:
            # OpenAI-compatible Chat Completions API
            base = cfg["base_url"]
            if base.endswith("/chat/completions"):
                endpoint = base
            elif base.endswith("/v1"):
                endpoint = f"{base}/chat/completions"
            else:
                endpoint = f"{base}/v1/chat/completions"

            content: list[dict[str, Any]] = []
            for p in prompt_parts:
                if p["type"] == "text":
                    content.append({"type": "text", "text": p["text"]})
                elif p["type"] == "image":
                    b64 = base64.b64encode(p["bytes"]).decode("ascii")
                    mime = p.get("mime", "image/jpeg")
                    content.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "auto"},
                        }
                    )

            payload = {
                "model": model,
                "messages": [{"role": "user", "content": content}],
                "temperature": temperature,
            }
            if expect_json:
                payload["response_format"] = {"type": "json_object"}
            t_lvl = (cfg.get("thinking_level") or "").strip().upper()
            if t_lvl in ("MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"):
                rmap = {"MINIMAL": "low", "LOW": "low", "MEDIUM": "medium", "HIGH": "high", "XHIGH": "high"}
                payload["reasoning_effort"] = rmap[t_lvl]

            resp = client.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {cfg['api_key']}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            # Some OpenAI-compatible relays reject response_format or reasoning_effort — auto-retry cleanly
            if resp.status_code == 400 and (
                ("response_format" in resp.text.lower() and "response_format" in payload)
                or ("reasoning" in resp.text.lower() and "reasoning_effort" in payload)
            ):
                if "response_format" in resp.text.lower():
                    payload.pop("response_format", None)
                if "reasoning" in resp.text.lower():
                    payload.pop("reasoning_effort", None)
                resp = client.post(
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {cfg['api_key']}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
            if resp.status_code >= 400:
                raise RuntimeError(f"OpenAI 兼容接口错误 ({resp.status_code}): {resp.text[:400]}")
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError(f"模型返回空结果: {json.dumps(data, ensure_ascii=False)[:300]}")
            msg = choices[0].get("message", {}).get("content", "")
            if isinstance(msg, list):
                msg = "\n".join(x.get("text", "") for x in msg if isinstance(x, dict))
            usage = data.get("usage") or {}
            return {
                "text": str(msg).strip(),
                "tokens_in": int(usage.get("prompt_tokens") or 0),
                "tokens_out": int(usage.get("completion_tokens") or 0),
                "model": model,
            }


def test_ai_connection(settings_override: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = db.get_all_settings()
    if settings_override:
        settings.update({k: v for k, v in settings_override.items() if v is not None})
    cfg = _resolve_provider(settings, tier="vision")
    t0 = time.perf_counter()
    try:
        res = _call_llm(
            cfg,
            [{"type": "text", "text": "请仅回复两个字：联通"}],
            expect_json=False,
            temperature=0.1,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": True,
            "provider": cfg["provider"],
            "model": cfg["model"],
            "latency_ms": ms,
            "reply": res["text"][:80],
        }
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": False,
            "provider": cfg["provider"],
            "model": cfg["model"],
            "latency_ms": ms,
            "error": str(exc),
        }


def summarize_session(session_id: int) -> dict[str, Any]:
    """Run multimodal AI summarization on a recorded gameplay session."""
    sess = db.get_session(session_id)
    if not sess:
        raise ValueError(f"Session {session_id} not found")
    game = db.get_game(sess["game_id"])
    if not game:
        raise ValueError("Game not found")

    settings = db.get_all_settings()
    cfg = _resolve_provider(settings, tier="vision")

    db.update_session(session_id, {"ai_status": "running", "ai_error": ""})

    try:
        shots = sess.get("screenshots") or []
        highlights = [s for s in shots if s.get("is_highlight")]
        process_shots = [s for s in shots if not s.get("is_highlight")]

        pack_2x2 = bool(settings.get("ai_pack_2x2_grid", True))
        max_grids = max(1, int(settings.get("ai_max_grid_images", 40)))
        max_raw = max(1, int(settings.get("ai_max_raw_images", 40)))

        prompt_parts: list[dict[str, Any]] = []
        valid_ids: set[int] = set()
        frames_sent = 0
        images_sent = 0

        dur_min = max(1, int(round((sess.get("duration_seconds") or 0) / 60.0)))
        header = (
            f"你是玩家的专属游戏历程记录官。下面是一次《{game['name']}》（平台：{game['platform']}）的游玩截图记录。\n"
            f"- 开始时间：{sess['started_at']}\n"
            f"- 游玩时长：约 {dur_min} 分钟\n"
            f"- 截屏总数：{len(shots)} 张（其中玩家手动标记高光 {len(highlights)} 张）\n"
        )
        if sess.get("user_note"):
            header += f"- 玩家本次随手备注：{sess['user_note']}\n"
        if game.get("notes"):
            header += f"- 玩家对该游戏的总体备忘：{game['notes']}\n"

        header += (
            "\n请仔细观看按时间先后排列的所有画面（2×2 拼图每格左上角标注了 `#截图ID 时间`），"
            "还原这次游玩的真实推进历程，并用自然、生动的中文玩家口吻输出严格 JSON：\n"
            "{\n"
            '  "title": "16字以内的本次游玩标题（有画面感）",\n'
            '  "summary": "200~450字的本次游玩冒险日志，串联经历了哪些场景、剧情、战斗、建造、探索、数值变化或翻车/通关时刻",\n'
            '  "events": [\n'
            '    {"time": "HH:MM", "text": "30字以内的关键节点描述"}\n'
            "  ],\n"
            '  "best_shot_ids": [最值得收藏的 2~5 张截图 ID 数字]\n'
            "}\n"
            "注意：不要编造截图中没有出现的内容；如果截图很少或没有截图，请基于已有信息和玩家备注简洁总结。"
        )
        prompt_parts.append({"type": "text", "text": header})

        # 1. Always attach manual highlights at crisp single-frame quality (up to 16)
        chosen_hl = _evenly_sample(highlights, 16)
        if chosen_hl:
            prompt_parts.append({"type": "text", "text": f"【玩家手动抓拍的高光瞬间（共 {len(chosen_hl)} 张）】"})
            for sh in chosen_hl:
                p = db.resolve_screenshot_path(sh)
                jpg = capture.image_to_jpeg_bytes(p, max_width=1280, quality=86)
                if jpg:
                    t_short = (sh.get("captured_at") or "")[11:19]
                    cap = f" 备注:{sh['caption']}" if sh.get("caption") else ""
                    prompt_parts.append({"type": "text", "text": f"高光截图 #{sh['id']} ({t_short}){cap}"})
                    prompt_parts.append({"type": "image", "bytes": jpg, "mime": "image/jpeg"})
                    valid_ids.add(sh["id"])
                    frames_sent += 1
                    images_sent += 1

        # 2. Attach process frames (2x2 grid packing sends up to 40*4 = 160 frames cheaply!)
        if process_shots:
            if pack_2x2:
                sampled = _evenly_sample(process_shots, max_grids * 4)
                items = [
                    {
                        "id": sh["id"],
                        "path": db.resolve_screenshot_path(sh),
                        "label": f"#{sh['id']} {(sh.get('captured_at') or '')[11:19]}",
                    }
                    for sh in sampled
                ]
                sheets = capture.build_contact_sheets(items, cell_size=(640, 360), jpeg_quality=80)
                if sheets:
                    prompt_parts.append(
                        {
                            "type": "text",
                            "text": f"【按时间顺序排列的过程截图 2×2 拼图（共 {len(sheets)} 组 / {len(sampled)} 帧）】",
                        }
                    )
                    for idx, (jpg_bytes, used) in enumerate(sheets, 1):
                        ids_str = ", ".join(f"#{u['id']}" for u in used)
                        prompt_parts.append({"type": "text", "text": f"第 {idx} 组拼图（包含 {ids_str}）："})
                        prompt_parts.append({"type": "image", "bytes": jpg_bytes, "mime": "image/jpeg"})
                        for u in used:
                            valid_ids.add(u["id"])
                        frames_sent += len(used)
                        images_sent += 1
            else:
                remaining = max(1, max_raw - images_sent)
                sampled = _evenly_sample(process_shots, remaining)
                prompt_parts.append({"type": "text", "text": f"【按时间顺序排列的过程截图（共 {len(sampled)} 张）】"})
                for sh in sampled:
                    p = db.resolve_screenshot_path(sh)
                    jpg = capture.image_to_jpeg_bytes(p, max_width=1024, quality=80)
                    if jpg:
                        t_short = (sh.get("captured_at") or "")[11:19]
                        prompt_parts.append({"type": "text", "text": f"截图 #{sh['id']} ({t_short})"})
                        prompt_parts.append({"type": "image", "bytes": jpg, "mime": "image/jpeg"})
                        valid_ids.add(sh["id"])
                        frames_sent += 1
                        images_sent += 1

        res = _call_llm(cfg, prompt_parts, expect_json=True, temperature=0.6)
        parsed = _extract_json(res["text"]) or {}

        ai_title = str(parsed.get("title") or "").strip()[:80]
        ai_summary = str(parsed.get("summary") or "").strip() or res["text"].strip()
        raw_events = parsed.get("events") or []
        ai_events = []
        if isinstance(raw_events, list):
            for ev in raw_events[:12]:
                if isinstance(ev, dict):
                    ai_events.append(
                        {
                            "time": str(ev.get("time") or "").strip(),
                            "text": str(ev.get("text") or ev.get("description") or "").strip(),
                        }
                    )
                elif isinstance(ev, str) and ev.strip():
                    ai_events.append({"time": "", "text": ev.strip()})

        best_ids: list[int] = []
        for raw_id in parsed.get("best_shot_ids") or []:
            try:
                sid_int = int(str(raw_id).lstrip("#"))
                if sid_int in valid_ids and sid_int not in best_ids:
                    best_ids.append(sid_int)
            except Exception:
                continue

        # Update AI-picked flags on screenshots
        for sh in shots:
            should_pick = sh["id"] in best_ids[:6]
            if bool(sh.get("is_ai_picked")) != should_pick:
                db.update_screenshot(sh["id"], {"is_ai_picked": should_pick})

        updated = db.update_session(
            session_id,
            {
                "ai_title": ai_title or f"《{game['name']}》游玩记录",
                "ai_summary": ai_summary,
                "ai_events": ai_events,
                "ai_status": "done",
                "ai_error": "",
                "ai_model": res["model"],
                "ai_tokens_in": res["tokens_in"],
                "ai_tokens_out": res["tokens_out"],
            },
        )
        return {
            "ok": True,
            "session": updated,
            "frames_sent": frames_sent,
            "images_sent": images_sent,
            "tokens_in": res["tokens_in"],
            "tokens_out": res["tokens_out"],
        }
    except Exception as exc:
        db.update_session(session_id, {"ai_status": "error", "ai_error": str(exc)[:500]})
        raise


def generate_game_review(
    game_id: int,
    style: str = "deep",
    custom_prompt: str = "",
    include_images: bool = True,
) -> dict[str, Any]:
    """Generate a full game review essay ("小作文") from all historical sessions & highlights."""
    game = db.get_game(game_id)
    if not game:
        raise ValueError("Game not found")

    settings = db.get_all_settings()
    cfg = _resolve_provider(settings, tier="writer")
    style_key = style if style in REVIEW_STYLES else "deep"
    style_meta = REVIEW_STYLES[style_key]

    sessions = list(reversed(db.list_sessions(game_id=game_id, limit=200)))  # chronological
    all_shots = db.list_screenshots(game_id=game_id)
    total_hours = round((game.get("total_seconds") or 0) / 3600.0, 1)

    lines = [
        f"请为玩家撰写《{game['name']}》的专属游戏评测小作文。",
        "",
        "【游戏基础档案】",
        f"- 名称：{game['name']}",
        f"- 平台：{game.get('platform') or 'Windows'}",
        f"- 标签：{', '.join(game.get('genres') or []) or '未分类'}",
        f"- 发行年份：{game.get('release_year') or '未知'}",
        f"- 当前状态：{STATUS_LABELS.get(game.get('status', 'playing'), game.get('status', ''))}",
        f"- 累计游玩：{total_hours} 小时 / 共 {game.get('session_count', 0)} 次游玩会话",
    ]
    if game.get("rating") is not None:
        lines.append(f"- 玩家主观打分：{game['rating']} / 10")
    if game.get("achievements_total"):
        lines.append(
            f"- 成就进度：{game.get('achievements_unlocked', 0)} / {game.get('achievements_total', 0)}"
        )
    if game.get("notes"):
        lines.append(f"- 玩家整体感受/备忘：{game['notes']}")

    lines.append("")
    lines.append("【历次游玩历程时间线】")
    if sessions:
        for idx, s in enumerate(sessions, 1):
            mins = max(1, int(round((s.get("duration_seconds") or 0) / 60.0)))
            title = s.get("ai_title") or f"第 {idx} 次游玩"
            lines.append(f"{idx}. [{s['started_at'][:16]}] ({mins}分钟) {title}")
            if s.get("ai_summary"):
                lines.append(f"   AI日志：{s['ai_summary']}")
            if s.get("user_note"):
                lines.append(f"   玩家笔记：{s['user_note']}")
    else:
        lines.append("（暂无详细分段日志，请结合游戏档案、截图与玩家备忘完成评测。）")

    lines.append("")
    lines.append(f"【写作风格要求：{style_meta['label']}】")
    lines.append(style_meta["instruction"])
    if custom_prompt.strip():
        lines.append(f"【玩家补充要求】：{custom_prompt.strip()}")

    lines.append(
        "\n请返回严格 JSON：\n"
        "{\n"
        '  "title": "评测文章主标题（简洁有感染力）",\n'
        '  "rating_suggested": 8.5,\n'
        '  "content": "完整的 Markdown 格式评测正文"\n'
        "}"
    )

    prompt_parts: list[dict[str, Any]] = [{"type": "text", "text": "\n".join(lines)}]

    # Attach visual evidence: up to 12 full-res highlights, OR if many screenshots exist, pack up to 48 frames in 2x2 grids!
    chosen_shot_ids: list[int] = []
    if include_images and all_shots:
        chrono = sorted(all_shots, key=lambda x: x.get("captured_at") or "")
        pack_2x2 = bool(settings.get("ai_pack_2x2_grid", True))
        if pack_2x2 and len(chrono) > 12:
            sampled = _evenly_sample(chrono, 48)
            items = [
                {
                    "id": sh["id"],
                    "path": db.resolve_screenshot_path(sh),
                    "label": f"{(sh.get('captured_at') or '')[5:16]}",
                }
                for sh in sampled
            ]
            sheets = capture.build_contact_sheets(items, cell_size=(640, 360), jpeg_quality=82)
            if sheets:
                prompt_parts.append(
                    {"type": "text", "text": f"【附：贯穿游玩全历程的 {len(sampled)} 张代表性截图（2×2 拼图共 {len(sheets)} 组）】"}
                )
                for jpg_bytes, used in sheets:
                    prompt_parts.append({"type": "image", "bytes": jpg_bytes, "mime": "image/jpeg"})
                    chosen_shot_ids.extend(u["id"] for u in used)
        else:
            ranked = sorted(
                chrono,
                key=lambda x: (
                    -(1 if x.get("is_highlight") else 0),
                    -(1 if x.get("is_ai_picked") else 0),
                    x.get("captured_at") or "",
                ),
            )
            pool = ranked[:24]
            pool.sort(key=lambda x: x.get("captured_at") or "")
            picked = _evenly_sample(pool, 12)
            if picked:
                prompt_parts.append({"type": "text", "text": f"【附：贯穿旅程的 {len(picked)} 张代表性截图供写作参考】"})
                for sh in picked:
                    jpg = capture.image_to_jpeg_bytes(db.resolve_screenshot_path(sh), max_width=1024, quality=82)
                    if jpg:
                        cap = f"（{sh['caption']}）" if sh.get("caption") else ""
                        prompt_parts.append({"type": "text", "text": f"截图 {sh['captured_at'][:16]}{cap}"})
                        prompt_parts.append({"type": "image", "bytes": jpg, "mime": "image/jpeg"})
                        chosen_shot_ids.append(sh["id"])

    res = _call_llm(cfg, prompt_parts, expect_json=True, temperature=0.8)
    parsed = _extract_json(res["text"])

    if parsed and parsed.get("content"):
        title = str(parsed.get("title") or f"《{game['name']}》游戏评测").strip()
        content = str(parsed.get("content") or "").strip()
        try:
            rating_sug = float(parsed["rating_suggested"]) if parsed.get("rating_suggested") is not None else None
        except Exception:
            rating_sug = None
    else:
        title = f"《{game['name']}》{style_meta['label']}"
        content = res["text"].strip()
        rating_sug = game.get("rating")

    review = db.create_review(
        game_id=game_id,
        style=style_key,
        title=title,
        content=content,
        rating_suggested=rating_sug,
        highlight_ids=chosen_shot_ids,
        model_used=res["model"],
    )
    return {
        "ok": True,
        "review": review,
        "tokens_in": res["tokens_in"],
        "tokens_out": res["tokens_out"],
    }


def generate_review_from_folder(
    folder_path: str,
    game_name: str = "",
    game_id: int | None = None,
    style: str = "deep",
    custom_prompt: str = "",
    include_videos: bool = True,
) -> dict[str, Any]:
    """Generate a game review essay directly from any local screenshot/video folder — no pre-import required!"""
    from app import folder_import, video_import

    root = Path(str(folder_path).strip().strip('"'))
    if not root.exists() or not root.is_dir():
        raise ValueError(f"目录不存在或无法访问：{root}")

    settings = db.get_all_settings()
    cfg = _resolve_provider(settings, tier="writer")
    style_key = style if style in REVIEW_STYLES else "deep"
    style_meta = REVIEW_STYLES[style_key]

    images, videos = folder_import._iter_media(root, recursive=True, include_videos=include_videos)
    if not images and not videos:
        raise ValueError(f"该目录及子目录下未发现任何图片或视频文件：{root}")

    # Resolve or lightly register target game for storing the review in 文集
    target_game = db.get_game(game_id) if game_id else None
    resolved_name = (game_name or "").strip() or (target_game["name"] if target_game else root.name)
    if not target_game:
        existing = next((g for g in db.list_games() if g["name"].strip().lower() == resolved_name.lower()), None)
        if existing:
            target_game = existing
        else:
            target_game = db.create_game(
                {
                    "name": resolved_name,
                    "platform": "Windows",
                    "status": "playing",
                    "auto_capture": False,
                    "notes": f"直接从截图目录「{root}」生成评测",
                }
            )

    # Gather chronological image items (up to 64 frames packed into 16 2x2 sheets)
    dated_imgs = [(folder_import._extract_timestamp(p)[0], p) for p in images]
    dated_imgs.sort(key=lambda x: x[0])

    # Optionally sample keyframes from videos in this folder into temp files if images are few
    temp_dir_obj = None
    vid_frames_info: list[tuple[Any, Path]] = []
    if include_videos and videos:
        import tempfile

        temp_dir_obj = tempfile.TemporaryDirectory(prefix="gc_rev_vid_")
        td = Path(temp_dir_obj.name)
        sampled_vids = _evenly_sample(sorted(videos), 12)
        per_vid_cap = max(2, 24 // max(1, len(sampled_vids)))
        for vi, vp in enumerate(sampled_vids):
            try:
                vmeta = video_import.probe_video(vp)
                dur = float(vmeta["duration_seconds"] or 0.0)
                step = max(2, int(dur / per_vid_cap)) if dur > 0 else 5
                vframes = video_import.extract_video_frames(vp, dur, interval_seconds=step, max_width=960, max_frames=per_vid_cap)
                for fi, (off, im) in enumerate(vframes):
                    out_f = td / f"v{vi}_{fi}.jpg"
                    im.save(out_f, format="JPEG", quality=82)
                    from datetime import timedelta

                    vid_frames_info.append((vmeta["started_at"] + timedelta(seconds=off), out_f))
            except Exception:
                continue

    try:
        all_dated = sorted(dated_imgs + vid_frames_info, key=lambda x: x[0])
        if not all_dated:
            raise ValueError("未能从目录中读取到任何有效画面")

        span_start = all_dated[0][0].strftime("%Y-%m-%d")
        span_end = all_dated[-1][0].strftime("%Y-%m-%d")
        sampled = _evenly_sample(all_dated, 64)

        lines = [
            f"请根据玩家本地历史目录中的真实游戏画面，为《{resolved_name}》撰写一篇专属游戏评测小作文。",
            "",
            "【目录素材概览】",
            f"- 游戏名称：{resolved_name}",
            f"- 素材来源目录：{root}",
            f"- 画面跨度：{span_start} 至 {span_end}（目录内共发现 {len(images)} 张截图、{len(videos)} 段录像，本次按时间顺序抽取 {len(sampled)} 帧代表画面供你全面观察）",
            "",
            f"【写作风格要求：{style_meta['label']}】",
            style_meta["instruction"],
        ]
        if custom_prompt.strip():
            lines.append(f"【玩家补充感受与要求】：{custom_prompt.strip()}")
        lines.append(
            "\n请仔细观看下面按时间先后排列的画面，结合你对这款游戏及截图中展现的具体场景、角色、系统、高光时刻的理解，返回严格 JSON：\n"
            "{\n"
            '  "title": "评测文章主标题（简洁有感染力）",\n'
            '  "rating_suggested": 8.5,\n'
            '  "content": "完整的 Markdown 格式评测正文"\n'
            "}"
        )

        prompt_parts: list[dict[str, Any]] = [{"type": "text", "text": "\n".join(lines)}]
        sheet_items = [
            {"id": idx + 1, "path": fp, "label": dt.strftime("%Y-%m-%d %H:%M")}
            for idx, (dt, fp) in enumerate(sampled)
        ]
        sheets = capture.build_contact_sheets(sheet_items, cell_size=(640, 360), jpeg_quality=82)
        if sheets:
            prompt_parts.append({"type": "text", "text": f"【按时间先后排列的游戏历程画面（2×2 拼图共 {len(sheets)} 组 / {len(sampled)} 帧）】"})
            for jpg_bytes, _used in sheets:
                prompt_parts.append({"type": "image", "bytes": jpg_bytes, "mime": "image/jpeg"})

        res = _call_llm(cfg, prompt_parts, expect_json=True, temperature=0.8)
    finally:
        if temp_dir_obj is not None:
            temp_dir_obj.cleanup()

    parsed = _extract_json(res["text"])
    if parsed and parsed.get("content"):
        title = str(parsed.get("title") or f"《{resolved_name}》游戏评测").strip()
        content = str(parsed.get("content") or "").strip()
        try:
            rating_sug = float(parsed["rating_suggested"]) if parsed.get("rating_suggested") is not None else None
        except Exception:
            rating_sug = None
    else:
        title = f"《{resolved_name}》{style_meta['label']}"
        content = res["text"].strip()
        rating_sug = None

    review = db.create_review(
        game_id=target_game["id"],
        style=style_key,
        title=title,
        content=content,
        rating_suggested=rating_sug,
        highlight_ids=[],
        model_used=res["model"],
    )
    return {
        "ok": True,
        "review": review,
        "frames_sent": len(sampled),
        "tokens_in": res["tokens_in"],
        "tokens_out": res["tokens_out"],
    }


def generate_recap_commentary(recap_stats: dict[str, Any]) -> dict[str, Any]:
    """Generate a Steam-Replay-Strip-style punchy banner quote + narrative period summary."""
    settings = db.get_all_settings()
    cfg = _resolve_provider(settings, tier="writer")

    top_games = recap_stats.get("top_games") or []
    top_lines = [
        f"  {idx}. 《{g['name']}》: {g['hours']} 小时 ({g['share_pct']}%, {g['sessions']}次会话, {STATUS_LABELS.get(g['status'], g['status'])})"
        for idx, g in enumerate(top_games[:6], 1)
    ]
    radar_lines = [f"{r['genre']}({r['score']})" for r in (recap_stats.get("genre_radar") or [])]
    era = recap_stats.get("release_eras") or {}
    peak = recap_stats.get("peak_bucket") or {}

    prompt = (
        f"请根据玩家在【{recap_stats.get('label', '本阶段')}】（{recap_stats.get('start_date')} 至 {recap_stats.get('end_date')}）"
        f"的游戏历程数据，生成类似 Steam 年度回顾海报的「个性金句」与「阶段总结」。\n\n"
        f"【核心数据】\n"
        f"- 总时长：约 {recap_stats.get('total_hours', 0)} 小时 / {recap_stats.get('total_sessions', 0)} 次游戏会话\n"
        f"- 玩过的游戏：{recap_stats.get('games_played', 0)} 款（其中 {recap_stats.get('first_time_games', 0)} 款首次游玩，"
        f"{recap_stats.get('completed_count', 0)} 款已通关，{recap_stats.get('perfect_count', 0)} 款全成就）\n"
        f"- 截图与高光：{recap_stats.get('screenshots_count', 0)} 张截图 / {recap_stats.get('highlights_count', 0)} 个高光瞬间 / "
        f"{recap_stats.get('reviews_count', 0)} 篇评测\n"
        f"- 最活跃时段：{peak.get('label', '-')}（占 {peak.get('share_pct', 0)}%）\n"
        f"- 偏好类型：{', '.join(radar_lines) or '综合玩家'}\n"
        f"- 发行年代分布：新品 {era.get('new_pct', 0)}% / 近年作品 {era.get('recent_pct', 0)}% / 经典之作 {era.get('classic_pct', 0)}%\n"
        f"- 最爱游戏 TOP：\n" + ("\n".join(top_lines) or "  暂无数据") + "\n\n"
        "请返回严格 JSON：\n"
        "{\n"
        '  "ai_quote": "1~2句超级有梗、精准戳中玩家口味的海报顶部金句（总计22~44个汉字，类似：别人看片尾就走，我还得把成就点亮，这个季度一口气肝通了3部大作。）",\n'
        '  "ai_summary": "250~450字的阶段游戏历程回顾短文，分2~3段，回顾玩家这一阶段的游戏重心、风格演化与难忘记忆。"\n'
        "}"
    )

    prompt_parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]

    # Also attach up to 12 representative screenshots (packed into up to 3 2x2 sheets)
    # so AI can directly see moments from both built-in & custom historical screenshot folders!
    hl_shots = recap_stats.get("highlight_shots") or []
    if hl_shots:
        sheet_items = []
        for sh in hl_shots[:12]:
            p = db.resolve_screenshot_path(sh)
            if p.exists():
                sheet_items.append(
                    {
                        "id": sh["id"],
                        "path": p,
                        "label": f"{(sh.get('game_name') or '')[:10]} {(sh.get('captured_at') or '')[:10]}",
                    }
                )
        sheets = capture.build_contact_sheets(sheet_items, cell_size=(640, 360), jpeg_quality=78)
        if sheets:
            prompt_parts.append(
                {
                    "type": "text",
                    "text": f"【附：本阶段所选截图目录的代表性游戏画面（共 {len(sheet_items)} 帧），请结合画面氛围一起提炼金句与回顾】",
                }
            )
            for jpg_bytes, _used in sheets[:3]:
                prompt_parts.append({"type": "image", "bytes": jpg_bytes, "mime": "image/jpeg"})

    res = _call_llm(cfg, prompt_parts, expect_json=True, temperature=0.85)
    parsed = _extract_json(res["text"]) or {}
    quote = str(parsed.get("ai_quote") or "").strip()
    summary = str(parsed.get("ai_summary") or "").strip() or res["text"].strip()
    if not quote:
        quote = _fallback_quote(recap_stats)
    return {
        "ai_quote": quote,
        "ai_summary": summary,
        "model": res["model"],
        "tokens_in": res["tokens_in"],
        "tokens_out": res["tokens_out"],
    }


def _fallback_quote(recap_stats: dict[str, Any]) -> str:
    games = recap_stats.get("games_played", 0)
    hours = recap_stats.get("total_hours", 0)
    perfect = recap_stats.get("perfect_count", 0)
    top = (recap_stats.get("top_games") or [None])[0]
    if perfect >= 2:
        return f"别人看片尾就走，我还得把成就点亮，本阶段已有 {perfect} 款游戏达成全成就。"
    if top and top.get("share_pct", 0) >= 35:
        return f"纵使游戏库深似海，{top['share_pct']}% 的时光还是毫不犹豫献给了《{top['name']}》。"
    if games > 0:
        return f"在 {games} 个截然不同的世界里穿梭了 {hours} 小时，每一帧截图都是冒险的证明。"
    return "记录每一段游戏旅程，让每一次通关都有迹可循。"
