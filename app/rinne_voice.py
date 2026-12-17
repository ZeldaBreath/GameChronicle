"""Anime-grade bilingual (Mandarin & Japanese) neural voice synthesizer for Rinne.

Default engine: Microsoft Edge Neural TTS (`edge-tts`, zero API key, zero GPU) with
mood-adaptive pitch/rate prosody tuned specifically to Rinne's cool, lightly teasing
winter-window anime persona:
- Mandarin (zh): `zh-CN-XiaoyiNeural` (playful/teasing/shy/curious/pout) &
  `zh-CN-XiaoxiaoNeural` (warm/sleepy/calm/cinematic)
- Japanese (ja): `ja-JP-NanamiNeural` with subtle anime-seiyuu prosody sculpting
- Optional local VOICEVOX (127.0.0.1:50021) support if running & enabled in settings.

All synthesized clips are cached locally in gitignored `data/tts_cache/` as compact MP3s.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import httpx

from app import db
from app.config import DATA_DIR

TTS_CACHE_DIR = DATA_DIR / "tts_cache"
TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Mood -> (zh_voice, zh_rate, zh_pitch, ja_voice, ja_rate, ja_pitch)
_MOOD_PROSODY: dict[str, tuple[str, str, str, str, str, str]] = {
    "smirk":     ("zh-CN-XiaoyiNeural",   "-4%",  "+5Hz",  "ja-JP-NanamiNeural", "-5%",  "+9Hz"),
    "tease":     ("zh-CN-XiaoyiNeural",   "-3%",  "+6Hz",  "ja-JP-NanamiNeural", "-4%",  "+10Hz"),
    "smile":     ("zh-CN-XiaoxiaoNeural", "-4%",  "+5Hz",  "ja-JP-NanamiNeural", "-5%",  "+7Hz"),
    "warm":      ("zh-CN-XiaoxiaoNeural", "-6%",  "+4Hz",  "ja-JP-NanamiNeural", "-6%",  "+6Hz"),
    "wink":      ("zh-CN-XiaoyiNeural",   "+2%",  "+10Hz", "ja-JP-NanamiNeural", "+2%",  "+13Hz"),
    "laugh":     ("zh-CN-XiaoyiNeural",   "+3%",  "+11Hz", "ja-JP-NanamiNeural", "+3%",  "+14Hz"),
    "shy":       ("zh-CN-XiaoyiNeural",   "-8%",  "+11Hz", "ja-JP-NanamiNeural", "-9%",  "+12Hz"),
    "curious":   ("zh-CN-XiaoyiNeural",   "+4%",  "+11Hz", "ja-JP-NanamiNeural", "+4%",  "+15Hz"),
    "surprised": ("zh-CN-XiaoyiNeural",   "+6%",  "+13Hz", "ja-JP-NanamiNeural", "+6%",  "+16Hz"),
    "sleepy":    ("zh-CN-XiaoxiaoNeural", "-13%", "-1Hz",  "ja-JP-NanamiNeural", "-14%", "+2Hz"),
    "pout":      ("zh-CN-XiaoyiNeural",   "+4%",  "+10Hz", "ja-JP-NanamiNeural", "+4%",  "+14Hz"),
    "cool":      ("zh-CN-XiaoxiaoNeural", "-6%",  "+1Hz",  "ja-JP-NanamiNeural", "-7%",  "+4Hz"),
    "serious":   ("zh-CN-XiaoxiaoNeural", "-7%",  "+0Hz",  "ja-JP-NanamiNeural", "-8%",  "+3Hz"),
}

_CLEAN_SPOKEN_RE = re.compile(r"[✦✨❄♪♡☆★🕹🎮🎬🎵📷⏹▶🖐🤖…~～]+")


def _clean_for_speech(text: str, lang: str) -> str:
    s = (text or "").strip()
    # Replace decorative symbols that neural TTS sometimes reads weirdly
    s = _CLEAN_SPOKEN_RE.sub(" ", s)
    s = s.replace("——", "，").replace("--", "，")
    s = re.sub(r"\s+", " ", s).strip()
    if lang == "ja":
        s = s.replace("，", "、")
    return s[:260]


def _trim_cache_if_needed(max_files: int = 800) -> None:
    try:
        files = sorted(TTS_CACHE_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
        if len(files) > max_files:
            for old in files[: len(files) - max_files]:
                try:
                    old.unlink()
                except Exception:
                    pass
    except Exception:
        pass


async def _try_local_voicevox(text: str, speaker_id: int = 8) -> bytes | None:
    """Optional local VOICEVOX integration (e.g. Kasukabe Tsumugi / WhiteCUL cool voice) if user runs VOICEVOX."""
    base = "http://127.0.0.1:50021"
    try:
        async with httpx.AsyncClient(timeout=4.5) as cli:
            q = await cli.post(f"{base}/audio_query", params={"text": text, "speaker": speaker_id})
            if q.status_code != 200:
                return None
            qjson = q.json()
            qjson["speedScale"] = 0.96
            qjson["pitchScale"] = 0.01
            qjson["intonationScale"] = 1.12
            syn = await cli.post(f"{base}/synthesis", params={"speaker": speaker_id}, json=qjson)
            if syn.status_code == 200 and len(syn.content) > 1000:
                return syn.content
    except Exception:
        return None
    return None


async def synthesize_rinne_speech(
    text: str,
    lang: str = "zh",
    mood: str = "smirk",
) -> tuple[bytes, str]:
    """Synthesize expressive anime speech bytes + content-type (`audio/mpeg` or `audio/wav`)."""
    lang_k = "ja" if str(lang or "").strip().lower().startswith("ja") else "zh"
    mood_k = str(mood or "smirk").strip().lower()
    if mood_k not in _MOOD_PROSODY:
        mood_k = "smirk"

    spoken = _clean_for_speech(text, lang_k)
    if not spoken:
        raise ValueError("空台词无法合成语音")

    zh_v, zh_r, zh_p, ja_v, ja_r, ja_p = _MOOD_PROSODY[mood_k]
    voice = ja_v if lang_k == "ja" else zh_v
    rate = ja_r if lang_k == "ja" else zh_r
    pitch = ja_p if lang_k == "ja" else zh_p

    # Optional user local VOICEVOX for Japanese if explicitly enabled
    settings = db.get_all_settings()
    if lang_k == "ja" and bool(settings.get("rinne_use_voicevox", False)):
        spk = int(settings.get("rinne_voicevox_speaker", 23) or 23)
        wav = await _try_local_voicevox(spoken, speaker_id=spk)
        if wav:
            return wav, "audio/wav"

    cache_key = hashlib.sha1(f"v2|{lang_k}|{voice}|{rate}|{pitch}|{spoken}".encode("utf-8")).hexdigest()
    cache_path = TTS_CACHE_DIR / f"{cache_key}.mp3"
    if cache_path.exists() and cache_path.stat().st_size > 512:
        try:
            cache_path.touch()
        except Exception:
            pass
        return cache_path.read_bytes(), "audio/mpeg"

    import edge_tts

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
        cache_path.write_bytes(data)
        _trim_cache_if_needed()
    except Exception:
        pass
    return data, "audio/mpeg"
