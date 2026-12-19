"""Strict-Consistency Bilingual (Mandarin & Japanese) Voice Engine for Rinne.

Core design — "宁缺勿滥" (Quality-First, Zero Voice Drift):
1. PRIMARY MODE (`rinne_cool_muse_clone`, DEFAULT):
   - Locks BOTH Mandarin & Japanese to ONE exact anime voice (the 8.1s cool-intellectual
     Japanese reference clip `web/mascots/rinne_cool_muse_ref.wav`) cloned via local
     hardware-adaptive `Qwen3-TTS` (`1.7B-Base` on >= 8 GB NVIDIA GPU, `0.6B-Base` on 4-7.9 GB).
   - ZERO real-time blocking during casual dialogue:
       * Instantly serves pre-baked audio from the 1,000-line fixed static voice pack
         OR the idle-baked personalized dynamic library/AI pool (0 ms latency, 0 GPU wake-up!).
       * On machines without >= 4 GB NVIDIA GPU (`static_only`), ONLY the 1,000 static lines
         speak; unbaked dynamic/AI lines stay gracefully silent (NEVER falling back to
         robotic or mismatched speakers!).
       * Even on GPU machines, unbaked casual lines stay silent rather than switching to a
         different voice, while quietly queuing themselves for idle background rendering.
2. OPTIONAL CLOUD PRESETS:
   - Retained only if the user explicitly selects a cloud preset; prompt drift removed so
     each cloud preset stays as steady as possible.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
import wave
from pathlib import Path
from typing import Any

import httpx

from app import ai_service, db, rinne_voice_baker
from app.config import DATA_DIR, WEB_DIR

TTS_CACHE_DIR = DATA_DIR / "tts_cache"
TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_VOICE_PRESET = "rinne_cool_muse_clone"

AUDITION_ZH_TEXT = "窗外的雪落得真安静……手冷了吧？过来让我给你暖暖。"
AUDITION_JA_TEXT = "外の雪、すごく静かだね……手、冷たくない？こっちにおいで、温めてあげる。"

# Audition bundled clips (0ms playback on every PC once generated!)
AUDITION_ZH_BUNDLED = WEB_DIR / "mascots" / "rinne_cool_muse_audition_zh.ogg"
AUDITION_ZH_BUNDLED_WAV = WEB_DIR / "mascots" / "rinne_cool_muse_audition_zh.wav"

VOICE_PRESETS: list[dict[str, Any]] = [
    {
        "id": "rinne_cool_muse_clone",
        "label": "❄️ 清冷知性 · 中日同声锁频",
        "tag": "本音",
        "desc": "以清冷知性原声为母版，中/日双语锁死同一声色（内置千句语音 + 闲时为你的游戏库生成专属语音）",
        "engine": "local_clone",
        "gemini_voice": "",
        "style_zh": "",
        "style_ja": "",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-8%", "-2Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-8%", "-1Hz"),
    },
    {
        "id": "rinne_cool_muse",
        "label": "☁️ 清冷知性 · 云端在线",
        "tag": "云端",
        "desc": "在线调用 Gemini 语音（无本地音声库时的云端可选声线）",
        "engine": "gemini",
        "gemini_voice": "Despina",
        "style_zh": "请用固定、平稳、清冷丝滑、优雅知性又带着一丝淡淡温柔笑意的二次元动漫女声念出下面的台词，不要改变声色，绝不要播音腔。",
        "style_ja": "一定の落ち着いた声色で、涼やかで知的、クールな中にふっと優しい微笑みが滲むアニメのヒロイン声優の声で次のセリフを演じてください。",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-8%", "-2Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-8%", "-1Hz"),
    },
    {
        "id": "rinne_gentle_wife",
        "label": "🌸 温柔御姐 · 云端在线",
        "tag": "云端",
        "desc": "柔和微暖、略带慵懒笑意的成熟动漫女声（云端在线）",
        "engine": "gemini",
        "gemini_voice": "Vindemiatrix",
        "style_zh": "请用固定平稳的温柔成熟、柔和微暖、带着淡淡慵懒笑意的二次元动漫女声轻声念出下面的台词，不要改变声色，绝不要播音腔。",
        "style_ja": "一定の声色で、優しく包容力のある大人っぽいアニメ女性声優の声で柔らかく次のセリフを演じてください。",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-10%", "-3Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-10%", "-2Hz"),
    },
    {
        "id": "edge_fast_gentle",
        "label": "⚡ 极速轻量 · 免 Key 固定声",
        "tag": "极速",
        "desc": "无需显卡与 AI Key、低延迟单一固定声线",
        "engine": "edge",
        "gemini_voice": "",
        "style_zh": "",
        "style_ja": "",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-10%", "-2Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-10%", "-1Hz"),
    },
]

_PRESET_MAP: dict[str, dict[str, Any]] = {p["id"]: p for p in VOICE_PRESETS}
_CLEAN_SPOKEN_RE = re.compile(r"[✦✨❄♪♡☆★🕹🎮🎬🎵📷⏹▶🖐🤖…~～💢✿☾]+")


def _clean_for_speech(text: str, lang: str) -> str:
    s = (text or "").strip()
    s = _CLEAN_SPOKEN_RE.sub(" ", s)
    s = s.replace("——", "，").replace("--", "，")
    s = re.sub(r"\s+", " ", s).strip()
    if lang == "ja":
        s = s.replace("，", "、")
    return s[:650]


def _pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _trim_cache_if_needed(max_files: int = 600) -> None:
    try:
        files = sorted(
            [p for p in TTS_CACHE_DIR.iterdir() if p.suffix in (".mp3", ".wav", ".ogg")],
            key=lambda p: p.stat().st_mtime,
        )
        if len(files) > max_files:
            for old in files[: len(files) - max_files]:
                try:
                    old.unlink()
                except Exception:
                    pass
    except Exception:
        pass


def list_voice_presets() -> dict[str, Any]:
    s = db.get_all_settings()
    cfg = ai_service._resolve_provider(s, tier="vision")
    has_gemini = cfg.get("protocol") == "gemini" and bool(cfg.get("api_key"))
    cur = str(s.get("rinne_voice_preset") or DEFAULT_VOICE_PRESET).strip()
    if cur not in _PRESET_MAP:
        cur = DEFAULT_VOICE_PRESET
    vp_status = rinne_voice_baker.baker.status(settings=s)
    return {
        "ok": True,
        "current": cur,
        "has_gemini_tts": has_gemini,
        "audition_zh": AUDITION_ZH_TEXT,
        "audition_ja": AUDITION_JA_TEXT,
        "voice_pack": vp_status,
        "presets": [
            {
                "id": p["id"],
                "label": p["label"],
                "tag": p["tag"],
                "desc": p["desc"],
                "engine": p["engine"],
            }
            for p in VOICE_PRESETS
        ],
    }


async def _synthesize_gemini_tts(
    spoken: str,
    lang: str,
    preset: dict[str, Any],
    settings: dict[str, Any],
) -> tuple[bytes, str] | None:
    cfg = ai_service._resolve_provider(settings, tier="vision")
    if cfg.get("protocol") != "gemini" or not cfg.get("api_key"):
        return None

    voice_name = str(preset.get("gemini_voice") or "Despina")
    # Strict constant prompt (no per-line mood variation!) to minimize timbre drift
    base_dir = preset["style_ja"] if lang == "ja" else preset["style_zh"]
    prompt_text = f"{base_dir}\nセリフ：{spoken}" if lang == "ja" else f"{base_dir}\n台词：{spoken}"

    base_url = cfg["base_url"].rstrip("/")
    if base_url.endswith("/v1beta") or base_url.endswith("/v1"):
        endpoint = f"{base_url}/models/gemini-2.5-flash-preview-tts:generateContent"
    else:
        endpoint = f"{base_url}/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"

    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name}
                }
            },
        },
        "safetySettings": list(ai_service._GEMINI_SAFETY_OFF),
    }
    try:
        req_headers = {"x-goog-api-key": cfg["api_key"]}
        async with httpx.AsyncClient(timeout=18.0, proxy=cfg.get("proxy"), follow_redirects=True) as cli:
            r = await cli.post(endpoint, headers=req_headers, json=payload)
            if r.status_code == 400 and any(k in r.text.lower() for k in ("safety", "harm_category", "civic_integrity", "threshold")):
                payload["safetySettings"] = list(ai_service._GEMINI_SAFETY_BLOCK_NONE)
                r = await cli.post(endpoint, headers=req_headers, json=payload)
            if r.status_code != 200:
                return None
            j = r.json()
            cands = j.get("candidates") or []
            if not cands:
                return None
            parts = ((cands[0].get("content") or {}).get("parts")) or []
            for p in parts:
                inl = p.get("inlineData") or {}
                b64 = inl.get("data")
                if not b64:
                    continue
                raw = base64.b64decode(b64)
                mime = str(inl.get("mimeType") or "").lower()
                if len(raw) < 1000:
                    continue
                if "pcm" in mime or "l16" in mime:
                    m_rate = re.search(r"rate=(\d+)", mime)
                    sr = int(m_rate.group(1)) if m_rate else 24000
                    return _pcm16_to_wav_bytes(raw, sr), "audio/wav"
                return raw, mime or "audio/mpeg"
    except Exception:
        return None
    return None


def _read_audition_clip(lang_k: str) -> tuple[bytes, str] | None:
    if lang_k == "ja":
        ref = rinne_voice_baker.get_reference_audio_path()
        try:
            if ref.is_file():
                return ref.read_bytes(), "audio/wav"
        except OSError:
            return None
        return None
    for p, mime in ((AUDITION_ZH_BUNDLED, "audio/ogg"), (AUDITION_ZH_BUNDLED_WAV, "audio/wav")):
        try:
            if p.is_file() and p.stat().st_size > 1000:
                return p.read_bytes(), mime
        except OSError:
            continue
    return None


def _read_cloud_tts_cache(wav_cache: Path, mp3_cache: Path) -> tuple[bytes, str] | None:
    try:
        if wav_cache.exists() and wav_cache.stat().st_size > 1024:
            return wav_cache.read_bytes(), "audio/wav"
    except OSError:
        pass
    try:
        if mp3_cache.exists() and mp3_cache.stat().st_size > 512:
            return mp3_cache.read_bytes(), "audio/mpeg"
    except OSError:
        pass
    return None


def _write_cloud_tts_cache(target_p: Path, data: bytes) -> None:
    try:
        rinne_voice_baker._write_bytes_atomic(target_p, data)
        _trim_cache_if_needed()
    except Exception:
        pass


async def synthesize_rinne_speech(
    text: str,
    lang: str = "zh",
    mood: str = "smirk",
    preset_override: str = "",
    line_id: int | str | None = None,
    audition: bool = False,
    realtime_chat: bool = False,
) -> tuple[bytes, str] | None:
    """Resolve or synthesize Rinne's speech. Returns `None` cleanly under strict '宁缺勿滥' silence rule."""
    import asyncio

    lang_k = "ja" if str(lang or "").strip().lower().startswith("ja") else "zh"
    raw_text = (text or "").strip()
    if not raw_text:
        return None

    settings = await asyncio.to_thread(db.get_all_settings)
    preset_id = (preset_override or str(settings.get("rinne_voice_preset") or DEFAULT_VOICE_PRESET)).strip()
    preset = _PRESET_MAP.get(preset_id) or _PRESET_MAP[DEFAULT_VOICE_PRESET]

    # === 1. STRICT LOCKED-TIMBRE LOCAL VOICE-PACK ENGINE (`rinne_cool_muse_clone`) ===
    if preset.get("engine") == "local_clone":
        # 1a. Audition clips: JA plays the exact golden master WAV; ZH plays its cloned counterpart!
        if audition:
            aud_hit = await asyncio.to_thread(_read_audition_clip, lang_k)
            if aud_hit is not None:
                return aud_hit

        # 1b. Instant 0ms lookup in 1,000-line fixed static pack OR idle-baked dynamic/AI pool!
        hit = await asyncio.to_thread(rinne_voice_baker.find_baked_audio, raw_text, lang_k, line_id=line_id)
        if hit is not None:
            return hit

        # 1c. For explicit audition ONLY (when ZH audition isn't bundled yet and local >= 0.6B GPU is ready):
        if audition:
            hw_aud = await asyncio.to_thread(rinne_voice_baker.detect_hardware_tier)
            if hw_aud.get("ready") and hw_aud.get("model_downloaded"):
                wav = await asyncio.to_thread(rinne_voice_baker.synthesize_via_local_clone, raw_text, lang_k)
                if wav:
                    comp, ext = await asyncio.to_thread(rinne_voice_baker._wav_bytes_to_ogg_opus, wav)
                    target = AUDITION_ZH_BUNDLED if ext == ".ogg" else AUDITION_ZH_BUNDLED_WAV
                    try:
                        await asyncio.to_thread(rinne_voice_baker._write_bytes_atomic, target, comp)
                    except Exception:
                        pass
                    return comp, ("audio/ogg" if ext == ".ogg" else "audio/wav")

        # 1c-realtime. Real-Time Voice Mode (`rinne_voice_mode == "realtime"` AND voice enabled):
        #     Strictly yields (stays silent, ZERO GPU wake!) when muted, in `async_only` power-saver mode,
        #     while a PC game is running, or when no local model is downloaded.
        voice_enabled_now = bool(settings.get("rinne_voice_enabled", True))
        if not audition and voice_enabled_now and rinne_voice_baker.get_voice_mode(settings) == "realtime":
            live_hit = await asyncio.to_thread(
                rinne_voice_baker.synthesize_realtime_via_local_clone,
                raw_text,
                lang_k,
                mood,
                line_id,
                timeout=65.0 if realtime_chat else 24.0,
                persist_to_pool=not realtime_chat,
            )
            if live_hit is not None:
                return live_hit
            if realtime_chat:
                # Personal 1-on-1 chat should never be queued into the ambient library pool.
                return None

        # 1d. STRICT "宁缺勿滥" RULE:
        #     - NEVER fall back to mismatched Gemini/Edge voices!
        #     - When muted, in `async_only` mode, or while gaming: stay silent without waking GPU.
        #     - Only enqueue unbaked library/AI lines if voice sound is ON and local model is ready.
        if not realtime_chat and voice_enabled_now:
            hw_q = await asyncio.to_thread(rinne_voice_baker.detect_hardware_tier)
            if hw_q.get("ready") and hw_q.get("model_downloaded"):
                lid_str = str(line_id or "").strip()
                is_ai_line = lid_str.startswith("ai_")
                tpl_id: int | None = None
                if not is_ai_line and lid_str.isdigit():
                    tpl_id = int(lid_str)
                queued_item: dict[str, Any] = {
                    "id": f"{'ai_q' if is_ai_line else 'q'}_{rinne_voice_baker.text_audio_hash(raw_text, lang_k)}",
                    "zh": raw_text if lang_k == "zh" else "",
                    "ja": raw_text if lang_k == "ja" else "",
                    "mood": mood,
                    "cat": "live_ai" if is_ai_line else "dynamic",
                    "source_type": "ai" if is_ai_line else "dynamic_tpl",
                    "ephemeral": is_ai_line,
                }
                if tpl_id is not None:
                    queued_item["template_id"] = tpl_id
                await asyncio.to_thread(rinne_voice_baker.baker.enqueue_ai_lines, [queued_item])
        return None

    # === 2. OPTIONAL CLOUD PRESETS (only when user explicitly chooses a cloud preset) ===
    spoken = _clean_for_speech(raw_text, lang_k)
    if not spoken:
        return None

    cache_key = hashlib.sha1(f"v5|{preset['id']}|{lang_k}|{spoken}".encode("utf-8")).hexdigest()
    wav_cache = TTS_CACHE_DIR / f"{cache_key}.wav"
    mp3_cache = TTS_CACHE_DIR / f"{cache_key}.mp3"
    cached_cloud = await asyncio.to_thread(_read_cloud_tts_cache, wav_cache, mp3_cache)
    if cached_cloud is not None:
        return cached_cloud

    if preset.get("engine") == "gemini":
        gem = await _synthesize_gemini_tts(spoken, lang_k, preset, settings)
        if gem:
            data, mime = gem
            target_p = wav_cache if "wav" in mime else mp3_cache
            await asyncio.to_thread(_write_cloud_tts_cache, target_p, data)
            return data, mime
        return None

    import edge_tts

    voice, rate, pitch = preset["edge_ja"] if lang_k == "ja" else preset["edge_zh"]
    raw_proxy = str(settings.get("ai_proxy") or "").strip()
    proxy = (raw_proxy if "://" in raw_proxy else f"http://{raw_proxy}") if raw_proxy else None
    kw: dict[str, Any] = {"voice": voice, "rate": rate, "pitch": pitch}
    if proxy:
        kw["proxy"] = proxy

    async def _collect_edge_audio() -> bytes:
        comm = edge_tts.Communicate(spoken, **kw)
        out = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                out.extend(chunk["data"])
        return bytes(out)

    try:
        data = await asyncio.wait_for(_collect_edge_audio(), timeout=18.0)
    except Exception:
        return None
    if len(data) < 400:
        return None
    await asyncio.to_thread(_write_cloud_tts_cache, mp3_cache, data)
    return data, "audio/mpeg"
