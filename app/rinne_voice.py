"""Anime-grade bilingual (Mandarin & Japanese) voice acting engine for Rinne.

Core design principles:
1. STRICT TIMBRE CONSISTENCY: Every voice preset locks ONE single speaker per engine
   across all moods (never switching speakers between lines!).
2. PRIMARY ENGINE — Gemini 2.5 Flash Expressive Seiyuu TTS (`gemini-2.5-flash-preview-tts`):
   Uses real natural-language anime voice-acting direction so Mandarin & Japanese sound
   genuinely like expressive anime seiyuu (soft breathing, gentle warmth, natural endings,
   zero robotic broadcast/newsreader cadence!).
3. 6 CURATED AUDITIONABLE VOICE PRESETS (default: 🌸 温柔人妻 · 慵懒宠溺) so the user
   can live-audition every voice right inside Rinne's settings drawer and choose their favorite!
4. ZERO-KEY FALLBACK — Fixed-speaker gentle-tuned `edge-tts` (`XiaoxiaoNeural` / `NanamiNeural`)
   when Gemini API key is unavailable, plus optional local VOICEVOX (`127.0.0.1:50021`).
5. Local disk cache in gitignored `data/tts_cache/` (WAV/MP3, auto-trimmed at 600 clips).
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

from app import ai_service, db
from app.config import DATA_DIR

TTS_CACHE_DIR = DATA_DIR / "tts_cache"
TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_VOICE_PRESET = "rinne_gentle_wife"

# 6 Curated Consistent Anime Voice Presets (strictly 1 fixed speaker per preset!)
VOICE_PRESETS: list[dict[str, Any]] = [
    {
        "id": "rinne_gentle_wife",
        "label": "🌸 温柔人妻 · 慵懒宠溺",
        "tag": "推荐",
        "desc": "柔和微暖、略带慵懒笑意与温柔包容感的成熟动漫大姐姐声线",
        "engine": "gemini",
        "gemini_voice": "Vindemiatrix",
        "style_zh": "请用温柔成熟、柔和微暖、带着淡淡慵懒笑意与人妻般宠溺包容气息的二次元动漫女声轻声自然地说出下面的台词；语速舒缓有呼吸感，尾音轻柔带笑，绝不要播音腔或新闻腔。",
        "style_ja": "優しく包容力のある、少し大人っぽくてお姉さん・お嫁さん風のアニメ女性声優の声で、吐息まじりに柔らかく囁くように自然なイントネーションで次のセリフを演じてください。アナウンサー口調は禁止。",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-10%", "-3Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-10%", "-2Hz"),
    },
    {
        "id": "rinne_warm_oneesan",
        "label": "🍷 治愈御姐 · 醇厚低柔",
        "tag": "成熟",
        "desc": "声线更醇厚低沉、从容优雅的治愈系成熟御姐风",
        "engine": "gemini",
        "gemini_voice": "Sulafat",
        "style_zh": "请用声线醇厚低柔、从容优雅、极具安抚感的日系动漫成熟御姐声线温柔演绎下面这句台词，像冬夜窗边的贴心伴侣轻声细语，绝不要播音腔。",
        "style_ja": "落ち着いて艶のある、優しくて包み込むような成熟したアニメのお姉さん声で、ゆったりと温かい口調で次のセリフを演じてください。",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-13%", "-5Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-13%", "-4Hz"),
    },
    {
        "id": "rinne_cool_muse",
        "label": "❄️ 清冷知性 · 淡淡笑意",
        "tag": "清冷",
        "desc": "丝滑清冷、优雅知性却藏着一抹狡黠温柔的声线",
        "engine": "gemini",
        "gemini_voice": "Despina",
        "style_zh": "请用清冷丝滑、优雅知性又带着一丝淡淡笑意与温柔反差感的二次元动漫女声轻声念出下面这句台词，节奏克制自然，绝不要播音腔。",
        "style_ja": "涼やかで知的、クールな中にふっと優しい微笑みが滲むアニメのヒロイン声優の声で、落ち着いたテンポで次のセリフを演じてください。",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-8%", "-2Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-8%", "-1Hz"),
    },
    {
        "id": "rinne_sweet_whisper",
        "label": "🌙 软语轻喃 · 贴耳娇柔",
        "tag": "软糯",
        "desc": "细腻轻软、略带害羞与撒娇气息的贴耳治愈声线",
        "engine": "gemini",
        "gemini_voice": "Leda",
        "style_zh": "请用细腻柔软、轻声贴耳、略带一点害羞与温柔撒娇气息的日系动漫治愈女声说出下面的台词，语气温柔绵软有呼吸感，绝不要播音腔。",
        "style_ja": "繊細で甘く、少し照れたような柔らかいアニメ女性声優のウィスパーボイスで、耳元で優しく語りかけるように次のセリフを演じてください。",
        "edge_zh": ("zh-TW-HsiaoChenNeural", "-10%", "+1Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-11%", "+2Hz"),
    },
    {
        "id": "rinne_lively_tease",
        "label": "✨ 灵动俏皮 · 傲娇元气",
        "tag": "俏皮",
        "desc": "清亮灵动、适合调皮吐槽与轻快互动的动漫少女声线",
        "engine": "gemini",
        "gemini_voice": "Aoede",
        "style_zh": "请用清亮灵动、略带调皮吐槽与温柔傲娇感的二次元动漫少女声线自然演绎下面这句台词，尾音灵动俏皮，绝不要播音腔。",
        "style_ja": "透明感がありつつ少し小悪魔的で可愛らしいアニメ少女声優の声で、軽やかにからかうようなニュアンスで次のセリフを演じてください。",
        "edge_zh": ("zh-CN-XiaoyiNeural", "-4%", "+3Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-3%", "+6Hz"),
    },
    {
        "id": "edge_fast_gentle",
        "label": "⚡ 极速轻量 · 免 Key 温柔声",
        "tag": "极速",
        "desc": "无需 AI Key、低延迟极速响应的单一固定温柔女声",
        "engine": "edge",
        "gemini_voice": "",
        "style_zh": "",
        "style_ja": "",
        "edge_zh": ("zh-CN-XiaoxiaoNeural", "-11%", "-3Hz"),
        "edge_ja": ("ja-JP-NanamiNeural", "-11%", "-2Hz"),
    },
]

_PRESET_MAP: dict[str, dict[str, Any]] = {p["id"]: p for p in VOICE_PRESETS}

# Subtle acting cues ONLY (NEVER changing speaker identity!)
_MOOD_ACTING_ZH: dict[str, str] = {
    "smirk":     "带一点点心照不宣的轻笑与温柔打趣",
    "tease":     "带着宠溺又调皮的轻快笑意",
    "smile":     "温柔含笑、松弛暖心",
    "warm":      "格外轻柔温暖、满含安抚与体贴",
    "wink":      "带一点灵动俏皮的眨眼笑意",
    "laugh":     "发自内心的轻柔欢笑感",
    "shy":       "微微害羞、语速略轻略顿、耳尖发热般柔声",
    "curious":   "带着清澈好奇与轻柔上扬的尾音",
    "surprised": "轻微惊喜的柔和感叹",
    "sleepy":    "慵懒微困、慢半拍的轻声低语",
    "pout":      "带着一点点可爱的轻嗔与娇俏鼓脸感",
    "cool":      "淡定从容、温柔中透着一丝清冷",
    "serious":   "平静认真却依然柔和",
}

_MOOD_ACTING_JA: dict[str, str] = {
    "smirk":     "少し含み笑いを浮かべて優しくからかうように",
    "tease":     "甘く可愛くからかうように",
    "smile":     "穏やかに微笑みながら優しく",
    "warm":      "包み込むように温かく穏やかに",
    "wink":      "いたずらっぽくウインクする感じで軽やかに",
    "laugh":     "くすっと楽しそうに笑いを含ませて",
    "shy":       "少し照れて恥ずかしそうに、小さな声で",
    "curious":   "興味津々で可愛らしく語尾を少し上げて",
    "surprised": "ふわっと驚いた感じで柔らかく",
    "sleepy":    "少し眠そうにゆったりと甘く囁くように",
    "pout":      "ちょっと拗ねて可愛くむくれながら",
    "cool":      "落ち着いて涼やかに、でも優しく",
    "serious":   "真剣でありながら柔らかな声で",
}

_CLEAN_SPOKEN_RE = re.compile(r"[✦✨❄♪♡☆★🕹🎮🎬🎵📷⏹▶🖐🤖…~～💢✿☾]+")


def _clean_for_speech(text: str, lang: str) -> str:
    s = (text or "").strip()
    s = _CLEAN_SPOKEN_RE.sub(" ", s)
    s = s.replace("——", "，").replace("--", "，")
    s = re.sub(r"\s+", " ", s).strip()
    if lang == "ja":
        s = s.replace("，", "、")
    return s[:260]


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
            [p for p in TTS_CACHE_DIR.iterdir() if p.suffix in (".mp3", ".wav")],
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
    return {
        "ok": True,
        "current": cur,
        "has_gemini_tts": has_gemini,
        "audition_zh": "窗外的雪落得真安静……手冷了吧？过来让我给你暖暖。",
        "audition_ja": "外の雪、すごく静かだね……手、冷たくない？こっちにおいで、温めてあげる。",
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


async def _try_local_voicevox(text: str, speaker_id: int = 23) -> bytes | None:
    base = "http://127.0.0.1:50021"
    try:
        async with httpx.AsyncClient(timeout=4.5) as cli:
            q = await cli.post(f"{base}/audio_query", params={"text": text, "speaker": speaker_id})
            if q.status_code != 200:
                return None
            qjson = q.json()
            qjson["speedScale"] = 0.93
            qjson["pitchScale"] = -0.01
            qjson["intonationScale"] = 1.10
            syn = await cli.post(f"{base}/synthesis", params={"speaker": speaker_id}, json=qjson)
            if syn.status_code == 200 and len(syn.content) > 1000:
                return syn.content
    except Exception:
        return None
    return None


async def _synthesize_gemini_tts(
    spoken: str,
    lang: str,
    mood: str,
    preset: dict[str, Any],
    settings: dict[str, Any],
) -> tuple[bytes, str] | None:
    cfg = ai_service._resolve_provider(settings, tier="vision")
    if cfg.get("protocol") != "gemini" or not cfg.get("api_key"):
        return None

    voice_name = str(preset.get("gemini_voice") or "Vindemiatrix")
    base_dir = preset["style_ja"] if lang == "ja" else preset["style_zh"]
    mood_cue = (_MOOD_ACTING_JA if lang == "ja" else _MOOD_ACTING_ZH).get(mood, "")
    if lang == "ja":
        prompt_text = f"{base_dir}（演技ニュアンス：{mood_cue}）\nセリフ：{spoken}"
    else:
        prompt_text = f"{base_dir}（情绪语气：{mood_cue}）\n台词：{spoken}"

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
    }
    try:
        async with httpx.AsyncClient(timeout=18.0, proxy=cfg.get("proxy"), follow_redirects=True) as cli:
            r = await cli.post(endpoint, params={"key": cfg["api_key"]}, json=payload)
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


async def synthesize_rinne_speech(
    text: str,
    lang: str = "zh",
    mood: str = "smirk",
    preset_override: str = "",
) -> tuple[bytes, str]:
    """Synthesize consistent anime-acted speech bytes + MIME type."""
    lang_k = "ja" if str(lang or "").strip().lower().startswith("ja") else "zh"
    mood_k = str(mood or "smirk").strip().lower()
    if mood_k not in _MOOD_ACTING_ZH:
        mood_k = "smirk"

    spoken = _clean_for_speech(text, lang_k)
    if not spoken:
        raise ValueError("空台词无法合成语音")

    settings = db.get_all_settings()
    preset_id = (preset_override or str(settings.get("rinne_voice_preset") or DEFAULT_VOICE_PRESET)).strip()
    preset = _PRESET_MAP.get(preset_id) or _PRESET_MAP[DEFAULT_VOICE_PRESET]

    # Optional local VOICEVOX for Japanese if explicitly enabled
    if lang_k == "ja" and bool(settings.get("rinne_use_voicevox", False)):
        spk = int(settings.get("rinne_voicevox_speaker", 23) or 23)
        wav = await _try_local_voicevox(spoken, speaker_id=spk)
        if wav:
            return wav, "audio/wav"

    # Check disk cache (keyed strictly by preset + lang + mood + spoken text)
    cache_key = hashlib.sha1(f"v4|{preset['id']}|{lang_k}|{mood_k}|{spoken}".encode("utf-8")).hexdigest()
    wav_cache = TTS_CACHE_DIR / f"{cache_key}.wav"
    mp3_cache = TTS_CACHE_DIR / f"{cache_key}.mp3"
    if wav_cache.exists() and wav_cache.stat().st_size > 1024:
        try:
            wav_cache.touch()
        except Exception:
            pass
        return wav_cache.read_bytes(), "audio/wav"
    if mp3_cache.exists() and mp3_cache.stat().st_size > 512:
        try:
            mp3_cache.touch()
        except Exception:
            pass
        return mp3_cache.read_bytes(), "audio/mpeg"

    # 1. Primary expressive anime voice acting via Gemini 2.5 Flash TTS
    if preset.get("engine") == "gemini":
        gem = await _synthesize_gemini_tts(spoken, lang_k, mood_k, preset, settings)
        if gem:
            data, mime = gem
            target_p = wav_cache if "wav" in mime else mp3_cache
            try:
                target_p.write_bytes(data)
                _trim_cache_if_needed()
            except Exception:
                pass
            return data, mime

    # 2. Consistent single-speaker fallback via edge-tts (NEVER swaps speakers across moods!)
    import edge_tts

    voice, rate, pitch = preset["edge_ja"] if lang_k == "ja" else preset["edge_zh"]
    proxy = str(settings.get("ai_proxy") or "").strip() or None
    kw: dict[str, Any] = {"voice": voice, "rate": rate, "pitch": pitch}
    if proxy:
        kw["proxy"] = proxy

    comm = edge_tts.Communicate(spoken, **kw)
    buf = bytearray()
    async for chunk in comm.stream():
        if chunk.get("type") == "audio":
            buf.extend(chunk["data"])

    if len(buf) < 400:
        raise RuntimeError("语音合成返回为空")

    data = bytes(buf)
    try:
        mp3_cache.write_bytes(data)
        _trim_cache_if_needed()
    except Exception:
        pass
    return data, "audio/mpeg"
