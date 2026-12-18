"""Hardware-Adaptive Local Qwen3-TTS Voice Worker + Idle Async Baker for Rinne.

Strict "宁缺勿滥" (Quality-First) Architecture:
1. Hardware Auto-Detection (NVIDIA CUDA VRAM):
   - Tier 1 (VRAM >= 8.0 GB, e.g. RTX 3060 12G / 4070 / 5080): `Qwen/Qwen3-TTS-12Hz-1.7B-Base` (BF16)
   - Tier 2 (VRAM 4.0 - 7.9 GB, e.g. RTX 2060 / 3050 / 4060): `Qwen/Qwen3-TTS-12Hz-0.6B-Base` (BF16)
   - Tier 3 (No CUDA GPU or VRAM < 4.0 GB): Local synthesis DISABLED (plays ONLY pre-baked 1,000-line
     static voice pack; dynamic & AI lines stay gracefully silent rather than playing mismatched/robotic audio).
2. Gaming-Safe Idle Scheduler:
   - Never synthesizes while GameTracker detects an active game (auto-pauses & unloads VRAM immediately!).
   - Auto-unloads VRAM after 6 minutes of inactivity (0 MB VRAM held when idle).
   - Background Idle Baker slowly pre-renders:
       a) The fixed 1,000-line bilingual static voice pack (`data/rinne_voice_pack/{lang}/line_{id:04d}.ogg` or `.wav`),
          with checkpoint/resume & real-time progress reporting.
       b) A personalized pool of dynamic library lines (filled with user's actual games/hours/backlog gems)
          and cached ephemeral AI lines whenever Windows has been idle (`GetLastInputInfo` >= 90s) and no game is running!
3. Opus/OGG Compression (optional when ffmpeg/imageio-ffmpeg is present, seamless `.wav` fallback):
   - Shrinks 2,000 clips (1,000 ZH + 1,000 JA) from ~650 MB WAV down to ~45 MB transparent-quality `.ogg`!
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

import httpx

from app import db, rinne_persona
from app.config import BASE_DIR, DATA_DIR, WEB_DIR, is_demo_or_trial_game

LOCAL_TTS_DIR = DATA_DIR / "local_tts"
LOCAL_TTS_VENV_PY = LOCAL_TTS_DIR / "venv" / "Scripts" / "python.exe"
LOCAL_TTS_HF_CACHE = LOCAL_TTS_DIR / "hf_cache"
LOCAL_TTS_MODELS_DIR = LOCAL_TTS_DIR / "models"
VOICE_PACK_DIR = DATA_DIR / "rinne_voice_pack"
VOICE_PACK_DIR.mkdir(parents=True, exist_ok=True)
DYNAMIC_POOL_PATH = VOICE_PACK_DIR / "dynamic_baked_pool.json"

REF_AUDIO_PATH = WEB_DIR / "mascots" / "rinne_cool_muse_ref.wav"
REF_AUDIO_ZH_PATH = WEB_DIR / "mascots" / "rinne_cool_muse_ref_zh.wav"
REF_AUDIO_FALLBACK = DATA_DIR / "voice_refs" / "rinne_cool_muse_ja_ref.wav"
REF_TEXT_JA = "外の雪、すごく静かだね。手、冷たくない？こっちにおいで。温めてあげる。"
REF_TEXT_ZH = "窗外的雪，落得好安静呢……手是不是冷了？别总撑着呀，过来一点，让我替你暖暖吧。"

WORKER_HOST = "127.0.0.1"
WORKER_PORT = 18766
WORKER_URL = f"http://{WORKER_HOST}:{WORKER_PORT}"

# Ordered flagship-first: 1.7B flagship (>= 8 GB NVIDIA GPU) + 0.6B lightweight (>= 4 GB NVIDIA GPU)
LOCAL_MODEL_TIERS: dict[str, dict[str, Any]] = {
    "1.7B": {
        "id": "1.7B",
        "model_id": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        "label": "1.7B 旗舰",
        "short_label": "1.7B",
        "desc": "音色与气口最还原，推荐 ≥ 8 GB N 卡",
        "min_vram_mb": 7600,
        "download_gb": 4.2,
        "vram_hint": "4.5–5.5 GB",
    },
    "0.6B": {
        "id": "0.6B",
        "model_id": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "label": "0.6B 轻量",
        "short_label": "0.6B",
        "desc": "显存轻一半、下载快一倍，适合 ≥ 4 GB N 卡",
        "min_vram_mb": 3800,
        "download_gb": 1.8,
        "vram_hint": "2.0–2.6 GB",
    },
}
_VALID_TIER_PREFS = ("auto", "1.7B", "0.6B")

_HW_LOCK = threading.Lock()
_RAW_GPU_CACHE: tuple[str, int] | None = None
_HW_CACHE: dict[str, Any] | None = None
_ENV_LOCK = threading.Lock()
_ENV_VERIFIED: bool = False
_ENV_INSTALL_LOCK = threading.Lock()
_WORKER_LOCK = threading.RLock()
_WORKER_PROC: subprocess.Popen[bytes] | None = None
_WORKER_MODEL_ID: str = ""
_WORKER_HTTP_LOCK = threading.Lock()
_WORKER_HTTP_CLIENT: httpx.Client | None = None
_WORKER_HEALTH_LOCK = threading.Lock()
_WORKER_HEALTH_CACHE: dict[str, Any] | None = None
_WORKER_HEALTH_TS: float = 0.0
_WORKER_HEALTH_TTL: float = 3.0
_PACK_STATS_LOCK = threading.Lock()
_PACK_STATS_CACHE: dict[str, Any] | None = None
_PACK_STATS_TS: float = 0.0
_PACK_STATS_TTL: float = 5.0
_DB_SNAP_LOCK = threading.Lock()
_DB_SNAP_CACHE: dict[str, Any] | None = None
_DB_SNAP_TS: float = 0.0
_DB_SNAP_TTL: float = 15.0
_FFMPEG_EXE_CACHE: str | None = None
_ENSURED_DIRS: set[Path] = set()

# === Expiration & Staleness Policies for Dynamic Library / AI Voice Pool ===
# Static 1,000-line voice pack and the 5 built-in UI clips NEVER expire.
AI_NEWS_TTL_SEC = 24 * 3600         # 24h: real-time news / date / today / seasonal AI lines
AI_DEFAULT_TTL_SEC = 48 * 3600      # 48h: general AI game recommendations & tips
DYN_RECENT_TTL_SEC = 7 * 86400      # 7d: "recently playing {game}" dynamic templates
DYN_UNFINISHED_TTL_SEC = 10 * 86400 # 10d: mid-progress unfinished game templates
DYN_DEFAULT_TTL_SEC = 14 * 86400    # 14d: backlog & general library stats templates
DYN_FAV_TTL_SEC = 21 * 86400        # 21d: all-time favorites & retro classics
LEGACY_DYN_TTL_SEC = 7 * 86400      # 7d: legacy dynamic entries lacking explicit metadata

_REALTIME_AI_RE = re.compile(
    r"(今天|今晚|昨晚|昨天|明天|最近|刚刚|刚出|新番|新片|上映|发售|新闻|热议|这周|本周|周末|本月|月底|下周|天气"
    r"|今日|今夜|昨日|明日|新作|発売|公開|ニュース|今週|今月|最新|話題)"
)
_QUOTED_GAME_RE = re.compile(r"《([^《》]{1,80})》|『([^『』]{1,80})』")
_BACKLOG_HINT_RE = re.compile(
    r"(还没开玩|还没玩|一直放着|晾在那|留了这么久|先试半小时|先开|还没动|まだ遊んでない|置きっぱなし|始めてみない)"
)
_UNFINISHED_HINT_RE = re.compile(
    r"(还没通关|停在|离通关|剩下的部分|接着打|继续打|クリアも近|続きやって|止まってる|途中)"
)

# Permanent built-in UI / greeting / audition clips stored in dynamic/{lang}/{hash}.ogg:
# NEVER expired, NEVER deleted by garbage collection, and excluded from personalized library counts!
_EXTRA_UI_CLIPS: tuple[tuple[str, str, str], ...] = (
    ("ui_audition", "窗外的雪落得真安静……手冷了吧？过来让我给你暖暖。", "外の雪、すごく静かだね……手、冷たくない？こっちにおいで、温めてあげる。"),
    ("ui_awaken", "哼哼……你居然真的穿越风雪，推开了这扇藏在角落的雪窗呀。初次见面，我是凛音。", "ふふ……本当に雪を越えて、この秘密の窓を開けてくれたんだね。はじめまして、凛音だよ。"),
    ("ui_lang_ja", "好呀，接下来就用日语陪你聊吧。", "うん、ここからは日本語でお話ししようね。"),
    ("ui_lang_zh", "切回普通话了，这样听起来还习惯吗？", "中国語に戻したよ、こっちのほうが馴染むかな？"),
    ("ui_back", "欢迎回到雪窗边。", "雪窓へおかえりなさい。"),
)


def _get_worker_http_client() -> httpx.Client:
    """Return a shared local-loopback httpx.Client with trust_env=False (skips Windows registry proxy lookup)."""
    global _WORKER_HTTP_CLIENT
    with _WORKER_HTTP_LOCK:
        if _WORKER_HTTP_CLIENT is None or _WORKER_HTTP_CLIENT.is_closed:
            _WORKER_HTTP_CLIENT = httpx.Client(
                trust_env=False,
                limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
            )
        return _WORKER_HTTP_CLIENT


def invalidate_voice_pack_stats() -> None:
    global _PACK_STATS_CACHE, _PACK_STATS_TS
    with _PACK_STATS_LOCK:
        _PACK_STATS_CACHE = None
        _PACK_STATS_TS = 0.0


def _invalidate_worker_health_cache() -> None:
    global _WORKER_HEALTH_CACHE, _WORKER_HEALTH_TS
    with _WORKER_HEALTH_LOCK:
        _WORKER_HEALTH_CACHE = None
        _WORKER_HEALTH_TS = 0.0


def get_reference_audio_path() -> Path:
    if REF_AUDIO_PATH.is_file() and REF_AUDIO_PATH.stat().st_size > 10000:
        return REF_AUDIO_PATH
    return REF_AUDIO_FALLBACK


def get_reference_anchor(lang: str) -> tuple[Path, str, bool]:
    """Return `(ref_audio_path, ref_text, x_vector_only)` matched to target language.

    - Japanese (`ja`): uses the golden Japanese cool-muse master in full ICL mode (`x_vector_only=False`).
    - Chinese (`zh`): uses the twin Chinese ICL anchor cloned directly from the Japanese master's x-vector
      (so both languages are 100% the exact same speaker with flawless native Mandarin/Japanese pronunciation!);
      falls back to pure cross-lingual `x_vector_only=True` if the twin ZH anchor isn't present yet.
    """
    lang_k = "ja" if str(lang or "").lower().startswith("ja") else "zh"
    if lang_k == "zh":
        if REF_AUDIO_ZH_PATH.is_file() and REF_AUDIO_ZH_PATH.stat().st_size > 10000:
            return REF_AUDIO_ZH_PATH, REF_TEXT_ZH, False
        return get_reference_audio_path(), "", True
    return get_reference_audio_path(), REF_TEXT_JA, False


def _normalize_proxy_url(raw: Any) -> str | None:
    p = str(raw or "").strip()
    if not p:
        return None
    if "://" not in p:
        p = f"http://{p}"
    return p


def _normalize_tier_name(raw: Any) -> str:
    s = str(raw or "").strip()
    low = s.lower()
    if low == "auto":
        return "auto"
    if low == "1.7b":
        return "1.7B"
    if low == "0.6b":
        return "0.6B"
    return s


def _is_model_downloaded(model_id: str) -> bool:
    short_name = str(model_id or "").strip().split("/")[-1]
    if not short_name:
        return False
    model_dir = LOCAL_TTS_MODELS_DIR / short_name
    return bool(
        (model_dir / "model.safetensors").is_file()
        and (model_dir / "speech_tokenizer" / "model.safetensors").is_file()
    )


def _is_local_tts_env_files_present() -> bool:
    """Fast (<0.1 ms) structural check that the isolated venv and core inference packages exist on disk."""
    if not LOCAL_TTS_VENV_PY.is_file():
        return False
    sp = LOCAL_TTS_DIR / "venv" / "Lib" / "site-packages"
    if not sp.is_dir():
        return False
    return bool(
        (sp / "torch").is_dir()
        and (sp / "qwen_tts").is_dir()
        and ((sp / "soundfile.py").is_file() or (sp / "soundfile").is_dir())
        and (sp / "fastapi").is_dir()
        and (sp / "uvicorn").is_dir()
    )


def _verify_local_tts_env_imports(timeout: float = 25.0) -> bool:
    """Run an actual import check inside LOCAL_TTS_VENV_PY for all core inference packages."""
    if not LOCAL_TTS_VENV_PY.is_file():
        return False
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["SOX_SILENCE"] = "1"
    try:
        proc = subprocess.run(
            [
                str(LOCAL_TTS_VENV_PY),
                "-c",
                "import torch, qwen_tts, soundfile, fastapi, uvicorn; print('GC_TTS_ENV_OK')",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (proc.stdout or b"").decode("utf-8", errors="replace")
        return proc.returncode == 0 and "GC_TTS_ENV_OK" in out
    except Exception:
        return False


def _probe_raw_gpu() -> tuple[str, int]:
    """Probe physical NVIDIA GPU name and total VRAM (MB) via nvidia-smi."""
    gpu_name = ""
    vram_mb = 0
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=3.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode("utf-8", errors="replace").strip()
        if out:
            first_line = out.splitlines()[0]
            parts = [p.strip() for p in first_line.split(",")]
            if len(parts) >= 2:
                gpu_name = parts[0]
                vram_mb = int(float(parts[1]))
    except Exception:
        pass
    return gpu_name, vram_mb


def _detect_cuda_wheel_tag() -> tuple[str, str]:
    """Detect NVIDIA driver CUDA version via nvidia-smi and select matching PyTorch CUDA wheel tag."""
    cuda_ver = ""
    major, minor = 0, 0
    try:
        out = subprocess.check_output(
            ["nvidia-smi"],
            stderr=subprocess.STDOUT,
            timeout=4.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode("utf-8", errors="replace")
        m = re.search(r"CUDA(?:\s+UMD)?\s+Version:\s*(\d+)\.(\d+)", out, re.IGNORECASE)
        if m:
            major, minor = int(m.group(1)), int(m.group(2))
            cuda_ver = f"{major}.{minor}"
    except Exception:
        pass
    if (major, minor) >= (12, 8):
        return "cu128", cuda_ver
    if (major, minor) >= (12, 4):
        return "cu124", cuda_ver
    return "cu121", cuda_ver


def invalidate_hardware_cache(reset_gpu: bool = False) -> None:
    """Invalidate computed hardware/model info cache (keeping raw GPU probe unless reset_gpu=True)."""
    global _HW_CACHE, _RAW_GPU_CACHE
    with _HW_LOCK:
        _HW_CACHE = None
        if reset_gpu:
            _RAW_GPU_CACHE = None


def _clone_hw_info(info: dict[str, Any]) -> dict[str, Any]:
    out = dict(info)
    models = info.get("available_models")
    if isinstance(models, list):
        out["available_models"] = [dict(m) for m in models]
    return out


def detect_hardware_tier(force: bool = False) -> dict[str, Any]:
    """Probe NVIDIA GPU & VRAM via nvidia-smi and resolve user's 2-tier (1.7B / 0.6B) selection."""
    global _HW_CACHE, _RAW_GPU_CACHE
    try:
        raw_pref = db.get_all_settings().get("rinne_local_model_tier", "auto")
    except Exception:
        raw_pref = "auto"
    pref = _normalize_tier_name(raw_pref)
    if pref not in _VALID_TIER_PREFS:
        pref = "auto"

    with _HW_LOCK:
        if (
            _HW_CACHE is not None
            and not force
            and _HW_CACHE.get("selected_tier_pref") == pref
        ):
            return _clone_hw_info(_HW_CACHE)
        cached_raw = _RAW_GPU_CACHE if not force else None

    if cached_raw is not None:
        gpu_name, vram_mb = cached_raw
    else:
        gpu_name, vram_mb = _probe_raw_gpu()
        with _HW_LOCK:
            _RAW_GPU_CACHE = (gpu_name, vram_mb)

    vram_gb = round(vram_mb / 1024.0, 1) if vram_mb > 0 else 0.0
    if vram_mb >= LOCAL_MODEL_TIERS["1.7B"]["min_vram_mb"]:
        max_tier = "1.7B"
    elif vram_mb >= LOCAL_MODEL_TIERS["0.6B"]["min_vram_mb"]:
        max_tier = "0.6B"
    else:
        max_tier = "static_only"

    if pref == "0.6B" and vram_mb >= LOCAL_MODEL_TIERS["0.6B"]["min_vram_mb"]:
        selected_tier = "0.6B"
    elif pref == "1.7B" and vram_mb >= LOCAL_MODEL_TIERS["1.7B"]["min_vram_mb"]:
        selected_tier = "1.7B"
    else:
        selected_tier = max_tier

    can_clone = selected_tier in LOCAL_MODEL_TIERS
    model_id = LOCAL_MODEL_TIERS[selected_tier]["model_id"] if can_clone else ""
    if selected_tier == "1.7B":
        tier_label = f"高阶显卡 · Qwen3-TTS 1.7B ({gpu_name}, {vram_gb} GB)"
    elif selected_tier == "0.6B":
        if max_tier == "1.7B":
            tier_label = f"轻量模式 · Qwen3-TTS 0.6B ({gpu_name}, {vram_gb} GB)"
        else:
            tier_label = f"标准独显 · Qwen3-TTS 0.6B ({gpu_name}, {vram_gb} GB)"
    else:
        tier_label = "仅静态音声库模式（宁缺勿滥：需 ≥ 4 GB N 卡才启用动态克隆）"

    available_models: list[dict[str, Any]] = []
    for tid, meta in LOCAL_MODEL_TIERS.items():
        min_vram = int(meta["min_vram_mb"])
        allowed = vram_mb >= min_vram
        req_gb = math.ceil(min_vram / 1024.0)
        if allowed:
            disabled_reason = ""
        elif vram_mb > 0:
            disabled_reason = f"需 ≥ {req_gb} GB N 卡显存（当前 {vram_gb} GB）"
        else:
            disabled_reason = "需 ≥ 4 GB NVIDIA 独立显卡"
        available_models.append({
            "id": meta["id"],
            "model_id": meta["model_id"],
            "label": meta["label"],
            "short_label": meta["short_label"],
            "desc": meta["desc"],
            "min_vram_mb": min_vram,
            "download_gb": meta["download_gb"],
            "vram_hint": meta["vram_hint"],
            "allowed": allowed,
            "downloaded": _is_model_downloaded(meta["model_id"]),
            "selected": tid == selected_tier,
            "disabled_reason": disabled_reason,
        })

    with _ENV_LOCK:
        env_verified_flag = _ENV_VERIFIED and LOCAL_TTS_VENV_PY.is_file()
    env_installed = bool(env_verified_flag or _is_local_tts_env_files_present())
    model_downloaded = _is_model_downloaded(model_id) if model_id else False

    info: dict[str, Any] = {
        "gpu_name": gpu_name,
        "vram_mb": vram_mb,
        "vram_gb": vram_gb,
        "tier": selected_tier,
        "max_tier": max_tier,
        "selected_tier_pref": pref,
        "model_id": model_id,
        "can_local_clone": can_clone,
        "env_installed": env_installed,
        "model_downloaded": model_downloaded,
        "ready": bool(can_clone and env_installed),
        "tier_label": tier_label,
        "available_models": available_models,
    }
    with _HW_LOCK:
        _HW_CACHE = _clone_hw_info(info)
    return _clone_hw_info(info)


def resolve_model_tier_for_hardware(
    tier: str = "",
    hw: dict[str, Any] | None = None,
    model_id: str = "",
) -> tuple[str, str]:
    """Validate requested tier/model_id against current GPU VRAM and return (resolved_tier, resolved_model_id)."""
    cur_hw = hw if hw is not None else detect_hardware_tier(force=False)
    vram_mb = int(cur_hw.get("vram_mb") or 0)
    if vram_mb < LOCAL_MODEL_TIERS["0.6B"]["min_vram_mb"]:
        raise ValueError("当前设备未检测到 ≥ 4 GB NVIDIA 显卡")

    req_tier = _normalize_tier_name(tier)
    if req_tier:
        if req_tier not in _VALID_TIER_PREFS:
            raise ValueError(f"不支持的模型档位：{tier}（可选：auto / 1.7B / 0.6B）")
        if req_tier == "1.7B":
            if vram_mb < LOCAL_MODEL_TIERS["1.7B"]["min_vram_mb"]:
                raise ValueError("当前显卡显存不足 8 GB，仅支持 0.6B 轻量模型")
            return "1.7B", LOCAL_MODEL_TIERS["1.7B"]["model_id"]
        if req_tier == "0.6B":
            return "0.6B", LOCAL_MODEL_TIERS["0.6B"]["model_id"]
        # "auto"
        eff_tier = str(cur_hw.get("max_tier") or "0.6B")
        if eff_tier not in LOCAL_MODEL_TIERS:
            raise ValueError("当前设备未检测到 ≥ 4 GB NVIDIA 显卡")
        return eff_tier, LOCAL_MODEL_TIERS[eff_tier]["model_id"]

    mid = str(model_id or "").strip()
    if mid:
        for tid, meta in LOCAL_MODEL_TIERS.items():
            if mid == meta["model_id"]:
                if vram_mb < int(meta["min_vram_mb"]):
                    raise ValueError("当前显卡显存不足 8 GB，仅支持 0.6B 轻量模型")
                return tid, mid
        return str(cur_hw.get("tier") or ""), mid

    eff_tier = str(cur_hw.get("tier") or "")
    eff_mid = str(cur_hw.get("model_id") or "")
    if eff_tier not in LOCAL_MODEL_TIERS or not eff_mid:
        raise ValueError("当前设备未检测到 ≥ 4 GB NVIDIA 显卡")
    return eff_tier, eff_mid


def select_local_model_tier(tier: str) -> dict[str, Any]:
    """Persist user's local voice model tier ('auto' | '1.7B' | '0.6B'), validate VRAM, and restart worker if needed."""
    norm = _normalize_tier_name(tier)
    if norm not in _VALID_TIER_PREFS:
        raise ValueError(f"不支持的模型档位：{tier}（可选：auto / 1.7B / 0.6B）")

    hw = detect_hardware_tier(force=False)
    vram_mb = int(hw.get("vram_mb") or 0)
    if vram_mb < LOCAL_MODEL_TIERS["0.6B"]["min_vram_mb"]:
        raise ValueError("当前设备未检测到 ≥ 4 GB NVIDIA 显卡")
    if norm == "1.7B" and vram_mb < LOCAL_MODEL_TIERS["1.7B"]["min_vram_mb"]:
        raise ValueError("当前显卡显存不足 8 GB，仅支持 0.6B 轻量模型")

    db.update_settings({"rinne_local_model_tier": norm})
    invalidate_hardware_cache(reset_gpu=False)
    new_hw = detect_hardware_tier(force=False)
    new_model_id = str(new_hw.get("model_id") or "").strip()

    wh = _worker_health(0.5)
    need_shutdown = False
    if wh is not None:
        running_model_id = str(wh.get("model_id") or "").strip()
        if running_model_id and new_model_id and running_model_id != new_model_id:
            need_shutdown = True
    with _WORKER_LOCK:
        if (
            not need_shutdown
            and _WORKER_PROC is not None
            and _WORKER_PROC.poll() is None
            and _WORKER_MODEL_ID
            and new_model_id
            and _WORKER_MODEL_ID != new_model_id
        ):
            need_shutdown = True
    if need_shutdown:
        shutdown_worker()

    return baker.status()


def _run_cancelable_subprocess(
    cmd: list[str],
    env: dict[str, str] | None = None,
    cancel_event: threading.Event | None = None,
    progress_cb: Any = None,
    start_pct: int = 20,
    end_pct: int = 65,
    status_prefix: str = "",
    timeout_sec: float = 1800.0,
) -> tuple[int, str]:
    """Run a child command silently (CREATE_NO_WINDOW) with cooperative cancellation & live heartbeat."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        creationflags=flags,
    )
    out_lines: list[str] = []
    last_hint = ""
    line_lock = threading.Lock()

    def _reader() -> None:
        nonlocal last_hint
        if proc.stdout is None:
            return
        try:
            for raw in iter(proc.stdout.readline, b""):
                txt = raw.decode("utf-8", errors="replace").strip()
                if not txt:
                    continue
                with line_lock:
                    out_lines.append(txt)
                    if len(out_lines) > 200:
                        del out_lines[:100]
                    if any(
                        tok in txt
                        for tok in ("Collecting ", "Downloading ", "Installing ", "Successfully ", "Requirement already")
                    ):
                        last_hint = txt[:72]
        except Exception:
            pass

    t_reader = threading.Thread(target=_reader, name="LocalTtsPipReader", daemon=True)
    t_reader.start()
    t0 = time.monotonic()
    last_cb_ts = 0.0
    span = max(1, end_pct - start_pct)
    try:
        while proc.poll() is None:
            if cancel_event and cancel_event.is_set():
                try:
                    proc.terminate()
                    proc.wait(timeout=4.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                raise RuntimeError("已取消安装本地语音推理环境")
            elapsed = time.monotonic() - t0
            if elapsed > timeout_sec:
                try:
                    proc.kill()
                except Exception:
                    pass
                raise RuntimeError(f"执行超时（>{int(timeout_sec)}s）：{status_prefix}")
            now_m = time.monotonic()
            if progress_cb and (now_m - last_cb_ts) >= 1.5:
                last_cb_ts = now_m
                frac = min(0.95, 1.0 - (1.0 / (1.0 + elapsed / 35.0)))
                pct = min(end_pct - 1, start_pct + int(span * frac))
                with line_lock:
                    hint = last_hint
                msg = f"{status_prefix}（{hint}）" if hint else status_prefix
                progress_cb(pct, msg)
            time.sleep(0.4)
    finally:
        t_reader.join(timeout=2.0)
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except Exception:
                pass
    with line_lock:
        tail = "\n".join(out_lines[-25:])
    return int(proc.returncode or 0), tail


def ensure_local_tts_env(
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Ensure isolated local Qwen3-TTS GPU venv (`data/local_tts/venv`) is installed and verified.

    Already-installed machines return in <5 ms once positively probed.
    """
    global _ENV_VERIFIED
    with _ENV_LOCK:
        if _ENV_VERIFIED and LOCAL_TTS_VENV_PY.is_file():
            return {
                "ok": True,
                "already_installed": True,
                "python": str(LOCAL_TTS_VENV_PY),
            }

    if LOCAL_TTS_VENV_PY.is_file() and _verify_local_tts_env_imports():
        with _ENV_LOCK:
            _ENV_VERIFIED = True
        invalidate_hardware_cache(reset_gpu=False)
        return {
            "ok": True,
            "already_installed": True,
            "python": str(LOCAL_TTS_VENV_PY),
        }

    with _ENV_INSTALL_LOCK:
        with _ENV_LOCK:
            if _ENV_VERIFIED and LOCAL_TTS_VENV_PY.is_file():
                return {
                    "ok": True,
                    "already_installed": True,
                    "python": str(LOCAL_TTS_VENV_PY),
                }
        if LOCAL_TTS_VENV_PY.is_file() and _verify_local_tts_env_imports():
            with _ENV_LOCK:
                _ENV_VERIFIED = True
            invalidate_hardware_cache(reset_gpu=False)
            return {
                "ok": True,
                "already_installed": True,
                "python": str(LOCAL_TTS_VENV_PY),
            }

        # Step 1: Require >= 4 GB NVIDIA GPU
        hw = detect_hardware_tier(force=False)
        if int(hw.get("vram_mb") or 0) < LOCAL_MODEL_TIERS["0.6B"]["min_vram_mb"]:
            raise RuntimeError("当前设备未检测到 ≥ 4 GB NVIDIA 显卡，无法部署本地语音推理环境")

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("已取消安装本地语音推理环境")

        # Step 2: Create isolated venv at data/local_tts/venv
        venv_dir = LOCAL_TTS_DIR / "venv"
        LOCAL_TTS_DIR.mkdir(parents=True, exist_ok=True)
        tmp_dir = LOCAL_TTS_DIR / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)

        base_py = Path(sys.executable)
        if base_py.name.lower() == "pythonw.exe":
            cand_py = base_py.with_name("python.exe")
            if cand_py.is_file():
                base_py = cand_py

        pip_env = os.environ.copy()
        pip_env["PYTHONUTF8"] = "1"
        pip_env["PYTHONIOENCODING"] = "utf-8"
        pip_env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        pip_env["PIP_NO_INPUT"] = "1"
        pip_env["TMP"] = str(tmp_dir)
        pip_env["TEMP"] = str(tmp_dir)
        proxy = _normalize_proxy_url(db.get_all_settings().get("ai_proxy"))
        pip_env_proxy = dict(pip_env)
        if proxy:
            pip_env_proxy["HTTP_PROXY"] = proxy
            pip_env_proxy["HTTPS_PROXY"] = proxy
            pip_env_proxy["http_proxy"] = proxy
            pip_env_proxy["https_proxy"] = proxy
        pip_env_direct = dict(pip_env)
        for _pk in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            pip_env_direct.pop(_pk, None)
        pip_env_direct["NO_PROXY"] = "*"
        pip_env_direct["no_proxy"] = "*"

        def _has_any_proxy() -> bool:
            if proxy:
                return True
            try:
                import urllib.request
                return bool(urllib.request.getproxies())
            except Exception:
                return False

        if not LOCAL_TTS_VENV_PY.is_file():
            if progress_cb:
                progress_cb(8, "正在创建独立本地语音推理环境...")
            rc, tail = _run_cancelable_subprocess(
                [str(base_py), "-m", "venv", str(venv_dir)],
                env=pip_env_direct,
                cancel_event=cancel_event,
                progress_cb=progress_cb,
                start_pct=8,
                end_pct=16,
                status_prefix="正在创建独立本地语音推理环境...",
                timeout_sec=180.0,
            )
            if rc != 0 or not LOCAL_TTS_VENV_PY.is_file():
                raise RuntimeError(f"创建独立 Python 虚拟环境失败：{tail[-280:]}")

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("已取消安装本地语音推理环境")

        # Step 3: Probe NVIDIA CUDA driver version via nvidia-smi
        cu_tag, cuda_ver = _detect_cuda_wheel_tag()
        cu_desc = f"{cu_tag} (驱动 CUDA {cuda_ver})" if cuda_ver else cu_tag

        # Step 4: Install PyTorch CUDA (torch, torchaudio) — auto-tries both proxy & direct routes!
        torch_ready = False
        try:
            chk = subprocess.run(
                [str(LOCAL_TTS_VENV_PY), "-c", "import torch, torchaudio; assert torch.version.cuda"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            torch_ready = chk.returncode == 0
        except Exception:
            torch_ready = False

        if not torch_ready:
            torch_cmd = [
                str(LOCAL_TTS_VENV_PY),
                "-m",
                "pip",
                "install",
                "--no-cache-dir",
                "--prefer-binary",
                "torch",
                "torchaudio",
                "--index-url",
                f"https://download.pytorch.org/whl/{cu_tag}",
            ]
            # Try proxy route first if proxy exists (PyTorch CDN is overseas), then fall back to strict direct (NO_PROXY=*)
            torch_attempts = (
                [("代理", pip_env_proxy), ("直连", pip_env_direct)]
                if _has_any_proxy()
                else [("直连", pip_env_direct)]
            )
            rc, tail = -1, ""
            for idx_a, (route_lbl, env_a) in enumerate(torch_attempts):
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("已取消安装本地语音推理环境")
                if progress_cb:
                    prefix_msg = (
                        f"正在安装 PyTorch CUDA {cu_desc}（{route_lbl}）..."
                        if idx_a == 0
                        else f"上一通道失败，自动切换{route_lbl}重试安装 PyTorch CUDA {cu_desc}..."
                    )
                    progress_cb(20 + idx_a * 4, prefix_msg)
                rc, tail = _run_cancelable_subprocess(
                    torch_cmd,
                    env=env_a,
                    cancel_event=cancel_event,
                    progress_cb=progress_cb,
                    start_pct=20 + idx_a * 4,
                    end_pct=65,
                    status_prefix=f"正在安装 PyTorch CUDA ({cu_tag} · {route_lbl})",
                    timeout_sec=1800.0,
                )
                if rc == 0:
                    break
            if rc != 0:
                raise RuntimeError(f"安装 PyTorch CUDA ({cu_tag}) 失败（已尝试代理与直连）：{tail[-320:]}")
        elif progress_cb:
            progress_cb(65, f"已检测到 PyTorch CUDA ({cu_tag})，继续校验语音依赖...")

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("已取消安装本地语音推理环境")

        # Step 5: Install qwen-tts, soundfile, fastapi, uvicorn, httpx — tries TUNA direct -> PyPI proxy/direct -> TUNA proxy
        deps = ["qwen-tts", "soundfile", "fastapi", "uvicorn", "httpx"]
        deps_cmd = [
            str(LOCAL_TTS_VENV_PY),
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "--prefer-binary",
            *deps,
        ]
        tuna_cmd = [
            str(LOCAL_TTS_VENV_PY),
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "--prefer-binary",
            "-i",
            "https://pypi.tuna.tsinghua.edu.cn/simple",
            "--trusted-host",
            "pypi.tuna.tsinghua.edu.cn",
            *deps,
        ]
        dep_attempts: list[tuple[str, list[str], dict[str, str]]] = [
            ("清华镜像·直连", tuna_cmd, pip_env_direct),
        ]
        if _has_any_proxy():
            dep_attempts.append(("PyPI 官方·代理", deps_cmd, pip_env_proxy))
            dep_attempts.append(("清华镜像·代理", tuna_cmd, pip_env_proxy))
        dep_attempts.append(("PyPI 官方·直连", deps_cmd, pip_env_direct))

        rc, tail = -1, ""
        for idx_d, (lbl_d, cmd_d, env_d) in enumerate(dep_attempts):
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("已取消安装本地语音推理环境")
            if progress_cb:
                msg_d = (
                    f"正在安装 Qwen3-TTS 依赖（{lbl_d}）..."
                    if idx_d == 0
                    else f"上一源失败，自动切换 {lbl_d} 重试安装依赖..."
                )
                progress_cb(min(84, 70 + idx_d * 4), msg_d)
            rc, tail = _run_cancelable_subprocess(
                cmd_d,
                env=env_d,
                cancel_event=cancel_event,
                progress_cb=progress_cb,
                start_pct=min(84, 70 + idx_d * 4),
                end_pct=92,
                status_prefix=f"正在安装 Qwen3-TTS 依赖（{lbl_d}）",
                timeout_sec=1200.0,
            )
            if rc == 0:
                break
        if rc != 0:
            raise RuntimeError(f"安装 Qwen3-TTS 语音推理依赖失败（已尝试直连/代理及镜像）：{tail[-320:]}")

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("已取消安装本地语音推理环境")

        # Step 6: Quick import verification + refresh hardware state
        if progress_cb:
            progress_cb(93, "正在校验独立语音推理环境依赖...")
        if not _verify_local_tts_env_imports(timeout=30.0):
            raise RuntimeError("独立语音环境校验失败：无法导入 torch / qwen_tts / soundfile")

        with _ENV_LOCK:
            _ENV_VERIFIED = True
        detect_hardware_tier(force=True)
        if progress_cb:
            progress_cb(96, "独立语音推理环境就绪")
        return {
            "ok": True,
            "already_installed": False,
            "cuda_tag": cu_tag,
            "cuda_driver": cuda_ver,
            "python": str(LOCAL_TTS_VENV_PY),
        }


def download_local_model(
    model_id: str = "",
    tier: str = "",
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Auto-bootstrap isolated GPU env if missing, then download Qwen3-TTS weights from ModelScope (6-way concurrent)."""
    import concurrent.futures

    invalidate_hardware_cache(reset_gpu=False)
    hw = detect_hardware_tier(force=False)
    if not hw["can_local_clone"]:
        raise RuntimeError("当前硬件未达到 0.6B-Base 最低显存要求（≥ 4 GB NVIDIA 显卡）")

    resolved_tier, repo = resolve_model_tier_for_hardware(tier=tier, hw=hw, model_id=model_id)
    if not repo:
        raise RuntimeError("当前硬件未达到 0.6B-Base 最低显存要求（≥ 4 GB NVIDIA 显卡）")

    # Auto-install isolated GPU venv first when missing (0-45% env, 45-100% model; else 0-100% model)
    if not hw["env_installed"]:
        def _env_cb(p: int, msg: str) -> None:
            if progress_cb:
                mapped = min(44, max(0, int(round(p * 0.45))))
                progress_cb(mapped, f"[1/2 环境] {msg}")

        ensure_local_tts_env(progress_cb=_env_cb, cancel_event=cancel_event)
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("已取消下载")
        dl_start_pct, dl_end_pct = 45, 100
        dl_prefix = "[2/2 模型] "
    else:
        dl_start_pct, dl_end_pct = 0, 100
        dl_prefix = ""

    def _emit_dl(raw_pct: int, msg: str) -> None:
        if not progress_cb:
            return
        clamped = max(0, min(100, int(raw_pct)))
        mapped = dl_start_pct + int(round((clamped / 100.0) * (dl_end_pct - dl_start_pct)))
        if clamped < 100:
            mapped = min(99, mapped)
        progress_cb(mapped, f"{dl_prefix}{msg}")

    short_name = repo.split("/")[-1]
    dst = LOCAL_TTS_MODELS_DIR / short_name
    dst.mkdir(parents=True, exist_ok=True)

    # Build deduplicated dual-route candidates: strict direct (trust_env=False) + configured ai_proxy + system proxy!
    proxy = _normalize_proxy_url(db.get_all_settings().get("ai_proxy"))
    sys_has_proxy = False
    try:
        import urllib.request
        sys_has_proxy = bool(urllib.request.getproxies())
    except Exception:
        sys_has_proxy = False

    def _make_route_configs(prefer_direct: bool) -> list[tuple[str, dict[str, Any]]]:
        direct_cfg = (
            "直连",
            {
                "trust_env": False,
                "follow_redirects": True,
                "limits": httpx.Limits(max_connections=12, max_keepalive_connections=8),
            },
        )
        proxy_cfgs: list[tuple[str, dict[str, Any]]] = []
        if proxy:
            proxy_cfgs.append(
                (
                    "应用代理",
                    {
                        "trust_env": False,
                        "proxy": proxy,
                        "follow_redirects": True,
                        "limits": httpx.Limits(max_connections=12, max_keepalive_connections=8),
                    },
                )
            )
        if sys_has_proxy:
            proxy_cfgs.append(
                (
                    "系统代理",
                    {
                        "trust_env": True,
                        "follow_redirects": True,
                        "limits": httpx.Limits(max_connections=12, max_keepalive_connections=8),
                    },
                )
            )
        return ([direct_cfg] + proxy_cfgs) if prefer_direct else (proxy_cfgs + [direct_cfg])

    def _list_modelscope_files(client: httpx.Client) -> list[tuple[str, int, str]]:
        r = client.get(
            f"https://www.modelscope.cn/api/v1/models/{repo}/repo/files",
            params={"Recursive": "True"},
            timeout=httpx.Timeout(18.0, connect=9.0),
        )
        r.raise_for_status()
        raw_files = [f for f in (r.json().get("Data", {}).get("Files") or []) if f.get("Type") == "blob"]
        return [
            (
                str(f["Path"]),
                int(f.get("Size") or 0),
                f"https://www.modelscope.cn/models/{repo}/resolve/master/{f['Path']}",
            )
            for f in raw_files
        ]

    def _list_hf_files(base_host: str, client: httpx.Client) -> list[tuple[str, int, str]]:
        r = client.get(
            f"{base_host}/api/models/{repo}/tree/main",
            params={"recursive": "true"},
            timeout=httpx.Timeout(18.0, connect=9.0),
        )
        r.raise_for_status()
        items = r.json()
        if not isinstance(items, list):
            return []
        out_f: list[tuple[str, int, str]] = []
        for it in items:
            if not isinstance(it, dict) or it.get("type") != "file":
                continue
            p = str(it.get("path") or "").strip()
            if not p:
                continue
            sz = int((it.get("lfs") or {}).get("size") or it.get("size") or 0)
            out_f.append((p, sz, f"{base_host}/{repo}/resolve/main/{p}"))
        return out_f

    # Multi-mirror x dual-route probe order:
    # 1. ModelScope (direct -> proxy)  2. HF-Mirror (direct -> proxy)  3. HuggingFace (proxy -> direct)
    mirror_specs = [
        ("ModelScope", True, _list_modelscope_files),
        ("HF-Mirror", True, lambda c: _list_hf_files("https://hf-mirror.com", c)),
        ("HuggingFace", False, lambda c: _list_hf_files("https://huggingface.co", c)),
    ]

    files: list[tuple[str, int, str]] = []
    chosen_mirror = ""
    chosen_routes: list[tuple[str, dict[str, Any]]] = []
    last_probe_err: Exception | None = None

    for mirror_name, pref_direct, list_fn in mirror_specs:
        routes = _make_route_configs(prefer_direct=pref_direct)
        for r_idx, (r_lbl, r_kw) in enumerate(routes):
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("已取消下载")
            _emit_dl(1, f"正在连接 {mirror_name}（{r_lbl}）获取 {short_name} 文件清单...")
            try:
                with httpx.Client(**r_kw) as probe_cli:
                    got_files = list_fn(probe_cli)
                if got_files:
                    files = got_files
                    chosen_mirror = mirror_name
                    # Put winning route first, keep alternate route(s) for automatic chunk failover!
                    chosen_routes = [routes[r_idx]] + [x for j, x in enumerate(routes) if j != r_idx]
                    break
            except Exception as exc:
                last_probe_err = exc
                continue
        if files:
            break

    if not files:
        raise RuntimeError(f"连接模型下载源失败（已尝试 ModelScope / HF-Mirror / HuggingFace 的直连与代理模式）：{last_probe_err}")

    total_bytes = max(1, sum(sz for _, sz, _ in files))
    done_bytes = 0
    t_start = time.perf_counter()
    active_route_lbl = chosen_routes[0][0]
    route_clients = [(lbl, httpx.Client(**kw)) for lbl, kw in chosen_routes]
    stream_timeout = httpx.Timeout(60.0, connect=12.0, read=60.0)

    try:
        for rel_path, size, url in files:
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("已取消下载")
            target = dst / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file() and size > 0 and target.stat().st_size == size:
                done_bytes += size
                continue

            tmp = target.with_suffix(target.suffix + ".part")
            if size >= 64 * 1024 * 1024:
                n_parts = 6
                chunk = (size + n_parts - 1) // n_parts
                part_files = [dst / f".tmp_{rel_path.replace('/', '_')}.p{i}" for i in range(n_parts)]
                part_done = [0] * n_parts

                def _dl_part(i: int) -> None:
                    nonlocal active_route_lbl
                    s = i * chunk
                    e = min(size - 1, (i + 1) * chunk - 1)
                    if s > e:
                        return
                    pf = part_files[i]
                    last_exc: Exception | None = None
                    for attempt in range(max(3, len(route_clients) * 2)):
                        if cancel_event and cancel_event.is_set():
                            return
                        cur = pf.stat().st_size if pf.is_file() else 0
                        part_done[i] = cur
                        if s + cur > e:
                            return
                        r_lbl, cli = route_clients[attempt % len(route_clients)]
                        headers = {"Range": f"bytes={s + cur}-{e}"}
                        try:
                            with cli.stream("GET", url, headers=headers, timeout=stream_timeout) as resp:
                                resp.raise_for_status()
                                active_route_lbl = r_lbl
                                # Guard against servers ignoring Range and returning 200 full body
                                if resp.status_code == 200 and cur > 0:
                                    mode = "wb"
                                    part_done[i] = 0
                                else:
                                    mode = "ab"
                                with open(pf, mode) as fp:
                                    for b in resp.iter_bytes(262144):
                                        if cancel_event and cancel_event.is_set():
                                            return
                                        fp.write(b)
                                        part_done[i] += len(b)
                            if (pf.stat().st_size if pf.is_file() else 0) >= (e - s + 1):
                                return
                        except Exception as exc:
                            last_exc = exc
                            time.sleep(min(2.0, 0.4 * (attempt + 1)))
                            continue
                    if last_exc:
                        raise last_exc

                with concurrent.futures.ThreadPoolExecutor(max_workers=n_parts) as ex:
                    futs = [ex.submit(_dl_part, i) for i in range(n_parts)]
                    while any(not fut.done() for fut in futs):
                        time.sleep(0.8)
                        if cancel_event and cancel_event.is_set():
                            continue
                        cur_tot = done_bytes + sum(part_done)
                        elapsed = max(0.1, time.perf_counter() - t_start)
                        bps = cur_tot / elapsed
                        spd_mb = bps / 1048576.0
                        pct = min(99, int(cur_tot / total_bytes * 100))
                        eta = max(0, int((total_bytes - cur_tot) / max(1.0, bps)))
                        _emit_dl(
                            pct,
                            f"{chosen_mirror}（{active_route_lbl}）6路并发下载 {short_name} · {cur_tot/1048576:.0f}/{total_bytes/1048576:.0f} MB · {spd_mb:.1f} MB/s · 预计剩余 {eta}s",
                        )
                    for fut in futs:
                        fut.result()

                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("已取消下载")
                with open(tmp, "wb") as out:
                    for pf in part_files:
                        if pf.is_file():
                            with open(pf, "rb") as src:
                                while True:
                                    buf = src.read(4 * 1024 * 1024)
                                    if not buf:
                                        break
                                    out.write(buf)
                            pf.unlink(missing_ok=True)
                tmp.replace(target)
                done_bytes += size
            else:
                last_s_exc: Exception | None = None
                ok_small = False
                for attempt in range(max(2, len(route_clients) * 2)):
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("已取消下载")
                    r_lbl, cli = route_clients[attempt % len(route_clients)]
                    try:
                        with cli.stream("GET", url, timeout=httpx.Timeout(30.0, connect=10.0)) as resp:
                            resp.raise_for_status()
                            active_route_lbl = r_lbl
                            with open(tmp, "wb") as fp:
                                for b in resp.iter_bytes(65536):
                                    if cancel_event and cancel_event.is_set():
                                        raise RuntimeError("已取消下载")
                                    fp.write(b)
                        tmp.replace(target)
                        done_bytes += size
                        ok_small = True
                        break
                    except Exception as exc:
                        tmp.unlink(missing_ok=True)
                        last_s_exc = exc
                        if cancel_event and cancel_event.is_set():
                            raise
                        time.sleep(0.35)
                if not ok_small and last_s_exc:
                    raise last_s_exc
    finally:
        for _, cli in route_clients:
            try:
                cli.close()
            except Exception:
                pass

    invalidate_hardware_cache(reset_gpu=False)
    detect_hardware_tier(force=False)
    _emit_dl(100, f"{short_name} 下载完成（{total_bytes/1048576:.0f} MB）")
    return {
        "ok": True,
        "tier": resolved_tier,
        "model_id": repo,
        "path": str(dst),
        "total_mb": round(total_bytes / 1048576.0, 1),
    }


def _get_windows_idle_seconds() -> float:
    """Return seconds since last keyboard/mouse input on Windows."""
    if os.name != "nt":
        return 0.0
    try:
        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            tick = ctypes.windll.kernel32.GetTickCount()
            elapsed_ms = (tick - lii.dwTime) & 0xFFFFFFFF
            return elapsed_ms / 1000.0
    except Exception:
        pass
    return 0.0


def _find_ffmpeg_exe() -> str:
    """Locate system ffmpeg or bundled imageio-ffmpeg binary (cached after first lookup)."""
    global _FFMPEG_EXE_CACHE
    if _FFMPEG_EXE_CACHE is not None:
        return _FFMPEG_EXE_CACHE
    p = shutil.which("ffmpeg")
    if p:
        _FFMPEG_EXE_CACHE = p
        return p
    # Check current interpreter directly first (works under pythonw.exe & preserves CJK paths cleanly)
    try:
        import imageio_ffmpeg

        ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        if ff_exe and Path(ff_exe).is_file():
            _FFMPEG_EXE_CACHE = ff_exe
            return ff_exe
    except Exception:
        pass
    py_env = os.environ.copy()
    py_env["PYTHONUTF8"] = "1"
    py_env["PYTHONIOENCODING"] = "utf-8"
    for py_exe in (Path(sys.executable), LOCAL_TTS_VENV_PY):
        if py_exe.name.lower() == "pythonw.exe":
            cand = py_exe.with_name("python.exe")
            if cand.is_file():
                py_exe = cand
        if not py_exe.is_file():
            continue
        try:
            out = subprocess.check_output(
                [str(py_exe), "-c", "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"],
                stderr=subprocess.DEVNULL,
                env=py_env,
                timeout=3.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).decode("utf-8", errors="replace").strip()
            if out and Path(out).is_file():
                _FFMPEG_EXE_CACHE = out
                return out
        except Exception:
            pass
    _FFMPEG_EXE_CACHE = ""
    return ""


def _wav_bytes_to_ogg_opus(wav_bytes: bytes) -> tuple[bytes, str]:
    """Compress WAV to 48kbps Opus-in-OGG (~12x smaller, transparent speech fidelity); fallback to WAV if no ffmpeg."""
    ff = _find_ffmpeg_exe()
    if not ff:
        return wav_bytes, ".wav"
    try:
        proc = subprocess.run(
            [
                ff, "-hide_banner", "-loglevel", "error",
                "-f", "wav", "-i", "pipe:0",
                "-c:a", "libopus", "-b:a", "48k", "-vbr", "on", "-application", "voip",
                "-f", "ogg", "pipe:1",
            ],
            input=wav_bytes,
            capture_output=True,
            timeout=15.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0 and len(proc.stdout) > 500:
            return proc.stdout, ".ogg"
    except Exception:
        pass
    return wav_bytes, ".wav"


def _ensure_dir_once(d: Path) -> None:
    if d not in _ENSURED_DIRS:
        d.mkdir(parents=True, exist_ok=True)
        _ENSURED_DIRS.add(d)


def _static_audio_path(line_id: int, lang: str, ext: str = ".ogg", ensure_dir: bool = True) -> Path:
    lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
    d = VOICE_PACK_DIR / "static" / lang_k
    if ensure_dir:
        _ensure_dir_once(d)
    return d / f"line_{int(line_id):04d}{ext}"


def _dynamic_audio_path(text_key: str, lang: str, ext: str = ".ogg", ensure_dir: bool = True) -> Path:
    lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
    d = VOICE_PACK_DIR / "dynamic" / lang_k
    if ensure_dir:
        _ensure_dir_once(d)
    return d / f"{text_key}{ext}"


def text_audio_hash(text: str, lang: str) -> str:
    lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
    norm = " ".join((text or "").strip().split())
    return hashlib.sha1(f"rinne_v5|{lang_k}|{norm}".encode("utf-8")).hexdigest()[:24]


_PROTECTED_UI_HASHES: dict[str, set[str]] = {
    "zh": {text_audio_hash(u_zh, "zh") for _, u_zh, _ in _EXTRA_UI_CLIPS if u_zh},
    "ja": {text_audio_hash(u_ja, "ja") for _, _, u_ja in _EXTRA_UI_CLIPS if u_ja},
}


def invalidate_live_db_snapshot() -> None:
    """Force the next dynamic-voice expiry check to re-read live game states from SQLite."""
    global _DB_SNAP_CACHE, _DB_SNAP_TS
    with _DB_SNAP_LOCK:
        _DB_SNAP_CACHE = None
        _DB_SNAP_TS = 0.0


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    """Atomically write binary audio clips so concurrent readers never observe half-written files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        tmp.write_bytes(data)
        for attempt in range(3):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 2:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _is_valid_audio_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 500
    except OSError:
        return False


def _get_live_db_snapshot(force: bool = False) -> dict[str, Any]:
    """Fast 15s-cached view of live game records & totals for dynamic voice drift validation."""
    global _DB_SNAP_CACHE, _DB_SNAP_TS
    now_m = time.monotonic()
    if not force:
        with _DB_SNAP_LOCK:
            if _DB_SNAP_CACHE is not None and (now_m - _DB_SNAP_TS) < _DB_SNAP_TTL:
                return _DB_SNAP_CACHE

    try:
        all_games = db.list_games(slim=True)
        settings = db.get_all_settings()
    except Exception:
        return {
            "games_by_id": {},
            "games_by_name_all": {},
            "recent_top_ids": set(),
            "total_count": 0,
            "total_hours": 0,
            "db_error": True,
        }

    hide_demos = bool(settings.get("hide_demo_games", True))
    games = [g for g in all_games if not (hide_demos and is_demo_or_trial_game(str(g.get("name") or "")))]

    games_by_id: dict[int, dict[str, Any]] = {}
    games_by_name_all: dict[str, list[dict[str, Any]]] = {}
    recent_rank: list[tuple[bool, str, float, int]] = []
    total_sec = 0.0

    for g in games:
        gid = int(g.get("id") or 0)
        name = str(g.get("name") or "").strip()
        if not name:
            continue
        sec = float(g.get("total_seconds") or 0.0)
        hrs = round(sec / 3600.0, 2)
        total_sec += sec
        status = str(g.get("status") or "").strip().lower()
        score = int(round(float(g.get("gc_score") or 0.0)))
        last_p = str(g.get("last_played_at") or g.get("last_played") or "")
        rec = {
            "id": gid,
            "name": name,
            "status": status,
            "hours": hrs,
            "score": score,
            "platform": str(g.get("sub_platform") or g.get("platform") or "PC").strip() or "PC",
        }
        if gid > 0:
            games_by_id[gid] = rec
            recent_rank.append((last_p != "", last_p, sec, gid))
        games_by_name_all.setdefault(name.lower(), []).append(rec)

    recent_rank.sort(reverse=True)
    snap = {
        "games_by_id": games_by_id,
        "games_by_name_all": games_by_name_all,
        "recent_top_ids": {x[3] for x in recent_rank[:20]},
        "total_count": len(games),
        "total_hours": int(round(total_sec / 3600.0)),
        "db_error": False,
    }
    with _DB_SNAP_LOCK:
        _DB_SNAP_CACHE = snap
        _DB_SNAP_TS = time.monotonic()
    return snap


def _infer_source_type(item: dict[str, Any]) -> str:
    st = str(item.get("source_type") or "").strip().lower()
    if st in ("ai", "dynamic_tpl"):
        return st
    cid = str(item.get("id") or "")
    cat = str(item.get("cat") or "").strip().lower()
    if item.get("ephemeral") or cat == "live_ai" or cid.startswith("ai_"):
        return "ai"
    return "dynamic_tpl"


def _audio_exists_for_lang(txt: str, lang_k: str) -> Path | None:
    cleaned = (txt or "").strip()
    if not cleaned:
        return None
    h = text_audio_hash(cleaned, lang_k)
    for ext in (".ogg", ".wav"):
        p = _dynamic_audio_path(h, lang_k, ext, ensure_dir=False)
        if p.is_file() and p.stat().st_size > 500:
            return p
    return None


def _probe_audio_mtime(item: dict[str, Any]) -> float | None:
    mtimes: list[float] = []
    for lang_k in ("zh", "ja"):
        p = _audio_exists_for_lang(str(item.get(lang_k) or ""), lang_k)
        if p is not None:
            try:
                mtimes.append(float(p.stat().st_mtime))
            except OSError:
                pass
    return min(mtimes) if mtimes else None


def _template_placeholders_by_id() -> dict[int, set[str]]:
    global _DYN_TPL_PLACEHOLDERS
    if _DYN_TPL_PLACEHOLDERS is None:
        mp: dict[int, set[str]] = {}
        for t in get_dynamic_template_lines():
            keys = set(re.findall(r"\{([a-z_]+)\}", (t.get("zh") or "") + " " + (t.get("ja") or "")))
            mp[int(t["id"])] = keys
        _DYN_TPL_PLACEHOLDERS = mp
    return _DYN_TPL_PLACEHOLDERS


_DYN_TPL_PLACEHOLDERS: dict[int, set[str]] | None = None


def _ttl_for_roles(source_type: str, text_all: str, roles: set[str], has_lib_binding: bool) -> int:
    if source_type == "ai":
        return AI_NEWS_TTL_SEC if _REALTIME_AI_RE.search(text_all) else AI_DEFAULT_TTL_SEC
    ttls: list[int] = []
    if "recent" in roles:
        ttls.append(DYN_RECENT_TTL_SEC)
    if "unfinished" in roles:
        ttls.append(DYN_UNFINISHED_TTL_SEC)
    if "backlog" in roles or has_lib_binding:
        ttls.append(DYN_DEFAULT_TTL_SEC)
    if "favorite" in roles or "retro" in roles:
        ttls.append(DYN_FAV_TTL_SEC)
    if ttls:
        return min(ttls)
    return LEGACY_DYN_TTL_SEC


def _extract_bindings_from_text(
    zh: str,
    ja: str,
    snap: dict[str, Any],
    template_id: int | None = None,
) -> dict[str, Any]:
    """Infer DB game bindings for AI lines, queued dynamic lines, or legacy manifest entries."""
    text_all = f"{zh} {ja}"
    tpl_keys: set[str] = set()
    if template_id is not None:
        tpl_keys = _template_placeholders_by_id().get(int(template_id), set())

    matched_games: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    by_name = snap.get("games_by_name_all") or {}
    for m in _QUOTED_GAME_RE.finditer(text_all):
        raw_title = (m.group(1) or m.group(2) or "").strip()
        if not raw_title:
            continue
        recs = by_name.get(raw_title.lower())
        if not recs:
            continue
        # Pick the primary record (highest hours if duplicated across platforms)
        rec = max(recs, key=lambda r: (r["hours"], r["score"]))
        gid = int(rec["id"])
        if gid in seen_ids:
            continue
        seen_ids.add(gid)

        role = "mentioned"
        hours_mentioned = False
        if "backlog_game" in tpl_keys or (_BACKLOG_HINT_RE.search(text_all) and rec["hours"] < 1.5 and rec["status"] not in ("completed", "perfect", "dropped")):
            role = "backlog"
        elif "unfinished_game" in tpl_keys or (_UNFINISHED_HINT_RE.search(text_all) and 1.5 <= rec["hours"] <= 60.0 and rec["status"] in ("playing", "paused", "")):
            role = "unfinished"
            hours_mentioned = ("unfinished_hours" in tpl_keys) or ("小时" in zh or "時間" in ja)
        elif "fav_game" in tpl_keys:
            role = "favorite"
            hours_mentioned = ("fav_hours" in tpl_keys) or ("小时" in zh or "時間" in ja)
        elif "retro_game" in tpl_keys:
            role = "retro"
        elif "game" in tpl_keys:
            role = "recent"

        matched_games.append({
            "role": role,
            "game_id": gid,
            "name": rec["name"],
            "status": rec["status"],
            "hours": rec["hours"],
            "hours_mentioned": hours_mentioned,
        })

    bindings: dict[str, Any] = {}
    if matched_games:
        bindings["games"] = matched_games
    return bindings


def enrich_dynamic_entry(
    item: dict[str, Any],
    snap: dict[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Ensure every dynamic/AI voice entry carries standardized source_type, created_at, expires_at & bindings."""
    out = dict(item)
    now_ts = float(now if now is not None else time.time())
    zh = str(out.get("zh") or "").strip()
    ja = str(out.get("ja") or "").strip()
    out["zh"] = zh
    out["ja"] = ja

    source_type = _infer_source_type(out)
    out["source_type"] = source_type

    bindings = out.get("bindings")
    if not isinstance(bindings, dict):
        s = snap if snap is not None else _get_live_db_snapshot()
        tpl_id_raw = out.get("template_id")
        tpl_id: int | None = None
        if tpl_id_raw is not None:
            try:
                tpl_id = int(tpl_id_raw)
            except (ValueError, TypeError):
                tpl_id = None
        bindings = _extract_bindings_from_text(zh, ja, s, template_id=tpl_id)
        if bindings:
            out["bindings"] = bindings

    roles = {str(g.get("role") or "") for g in (bindings.get("games") or []) if isinstance(g, dict)} if isinstance(bindings, dict) else set()
    has_lib = bool(isinstance(bindings, dict) and isinstance(bindings.get("library"), dict))

    ttl_sec = int(out.get("ttl_sec") or 0)
    if ttl_sec <= 0:
        ttl_sec = _ttl_for_roles(source_type, f"{zh} {ja}", roles, has_lib)
    out["ttl_sec"] = ttl_sec

    created_at = float(out.get("created_at") or 0.0)
    if created_at <= 0.0:
        mtime = _probe_audio_mtime(out)
        created_at = mtime if (mtime and mtime > 0) else now_ts
    out["created_at"] = round(created_at, 1)

    expires_at = float(out.get("expires_at") or 0.0)
    if expires_at <= 0.0:
        expires_at = created_at + float(ttl_sec)
    out["expires_at"] = round(expires_at, 1)
    return out


def evaluate_dynamic_entry_expiry(
    item: dict[str, Any],
    now: float | None = None,
    snap: dict[str, Any] | None = None,
    require_audio: bool = False,
) -> tuple[bool, str]:
    """Return (is_expired, reason) checking both time TTL and live game-library state drift."""
    now_ts = float(now if now is not None else time.time())
    zh = str(item.get("zh") or "").strip()
    ja = str(item.get("ja") or "").strip()
    if not zh and not ja:
        return True, "empty_text"

    # 1. Explicit TTL check (or fallback mtime-based TTL for legacy entries)
    expires_at = float(item.get("expires_at") or 0.0)
    if expires_at <= 0.0:
        source_type = _infer_source_type(item)
        ttl_fallback = AI_DEFAULT_TTL_SEC if source_type == "ai" else LEGACY_DYN_TTL_SEC
        created_at = float(item.get("created_at") or 0.0) or (_probe_audio_mtime(item) or now_ts)
        expires_at = created_at + float(ttl_fallback)
    if now_ts >= expires_at:
        return True, "ttl_expired"

    # 2. Disk audio check (when validating already-baked pool entries)
    if require_audio:
        has_any = (_audio_exists_for_lang(zh, "zh") is not None) or (_audio_exists_for_lang(ja, "ja") is not None)
        if not has_any:
            return True, "audio_missing"

    # 3. Live DB game-state & library-stat drift checks
    bindings = item.get("bindings")
    if not isinstance(bindings, dict):
        return False, ""

    s = snap if snap is not None else _get_live_db_snapshot()
    # Skip drift checks ONLY on transient DB read failure (not when library is genuinely empty)
    if s.get("db_error"):
        return False, ""

    games_by_id = s.get("games_by_id") or {}
    games_by_name = s.get("games_by_name_all") or {}
    recent_top_ids = s.get("recent_top_ids") or set()
    created_at_val = float(item.get("created_at") or now_ts)

    for bg in (bindings.get("games") or []):
        if not isinstance(bg, dict):
            continue
        gid = int(bg.get("game_id") or 0)
        b_name = str(bg.get("name") or "").strip()
        role = str(bg.get("role") or "mentioned")
        cur: dict[str, Any] | None = None
        if gid > 0:
            cur = games_by_id.get(gid)
        if cur is None and b_name:
            recs = games_by_name.get(b_name.lower())
            if recs:
                cur = max(recs, key=lambda r: (r["hours"], r["score"]))
        if cur is None:
            return True, "game_deleted"
        if gid > 0 and b_name and cur["name"].strip().lower() != b_name.lower():
            return True, "game_renamed"

        cur_status = str(cur.get("status") or "").lower()
        bound_status = str(bg.get("status") or "").lower()
        cur_hours = float(cur.get("hours") or 0.0)
        bound_hours = float(bg.get("hours") or 0.0)

        if role == "backlog":
            # Note: DB default status for imported 0h games is 'playing', aligned with rinne_persona backlog_gems
            if (
                cur_hours >= 1.5
                or cur_status in ("completed", "perfect", "dropped")
                or (bound_status == "wishlist" and cur_status == "playing")
            ):
                return True, "backlog_started_or_done"
        elif role == "unfinished":
            if cur_status in ("completed", "perfect", "dropped"):
                return True, "unfinished_done_or_dropped"
            if bg.get("hours_mentioned") and abs(cur_hours - bound_hours) >= max(2.5, bound_hours * 0.20):
                return True, "hours_drifted"
        elif role == "favorite":
            if bg.get("hours_mentioned") and abs(cur_hours - bound_hours) >= max(8.0, bound_hours * 0.15):
                return True, "hours_drifted"
        elif role == "recent":
            if cur_status == "dropped":
                return True, "game_dropped"
            if gid > 0 and recent_top_ids and gid not in recent_top_ids and (now_ts - created_at_val) > 2 * 86400:
                return True, "no_longer_recent"
        elif role == "retro":
            if cur_status == "dropped":
                return True, "game_dropped"

    lib_b = bindings.get("library")
    if isinstance(lib_b, dict):
        if lib_b.get("count") is not None:
            bc = int(lib_b["count"])
            if abs(int(s["total_count"]) - bc) >= max(10, int(bc * 0.05)):
                return True, "library_stats_drifted"
        if lib_b.get("hours") is not None:
            bh = int(lib_b["hours"])
            if abs(int(s["total_hours"]) - bh) >= max(15, int(bh * 0.08)):
                return True, "library_stats_drifted"

    return False, ""


def find_baked_audio(text: str, lang: str, line_id: int | str | None = None) -> tuple[bytes, str] | None:
    """Instant 0ms lookup in static voice pack OR non-expired dynamic baked pool (zero GPU wake-up!)."""
    lang_k = "ja" if str(lang or "").lower().startswith("ja") else "zh"

    # 1. Exact static line_id match (static 1,000-line pack NEVER expires)
    if line_id is not None:
        try:
            lid = int(line_id)
            for ext, mime in ((".ogg", "audio/ogg"), (".wav", "audio/wav")):
                p = _static_audio_path(lid, lang_k, ext)
                if p.is_file() and p.stat().st_size > 500:
                    return p.read_bytes(), mime
        except (ValueError, TypeError):
            pass

    # 2. Match static corpus by exact text (covers calls that didn't pass line_id)
    cleaned = (text or "").strip()
    if cleaned:
        lid_match = _lookup_static_line_id(cleaned, lang_k)
        if lid_match is not None:
            for ext, mime in ((".ogg", "audio/ogg"), (".wav", "audio/wav")):
                p = _static_audio_path(lid_match, lang_k, ext)
                if p.is_file() and p.stat().st_size > 500:
                    return p.read_bytes(), mime

        # 3. Match built-in protected UI clips OR valid non-expired dynamic/AI pre-baked audio by content hash
        h = text_audio_hash(cleaned, lang_k)
        if h not in _PROTECTED_UI_HASHES.get(lang_k, set()):
            if baker.is_dynamic_hash_expired(h, lang_k):
                return None
        for ext, mime in ((".ogg", "audio/ogg"), (".wav", "audio/wav")):
            p = _dynamic_audio_path(h, lang_k, ext)
            if p.is_file() and p.stat().st_size > 500:
                return p.read_bytes(), mime

    return None


_STATIC_TEXT_INDEX: dict[tuple[str, str], int] | None = None


def _lookup_static_line_id(text: str, lang: str) -> int | None:
    global _STATIC_TEXT_INDEX
    if _STATIC_TEXT_INDEX is None:
        idx: dict[tuple[str, str], int] = {}
        for x in rinne_persona.get_all_lines():
            zh = (x.get("zh") or "").strip()
            ja = (x.get("ja") or "").strip()
            if "{" in zh or "{" in ja:
                continue
            lid = int(x["id"])
            idx[("zh", zh)] = lid
            idx[("ja", ja)] = lid
        _STATIC_TEXT_INDEX = idx
    return _STATIC_TEXT_INDEX.get((lang, text))


def invalidate_static_index() -> None:
    global _STATIC_TEXT_INDEX
    _STATIC_TEXT_INDEX = None


def get_static_lines() -> list[dict[str, Any]]:
    return [
        x for x in rinne_persona.get_all_lines()
        if "{" not in (x.get("zh") or "") and "{" not in (x.get("ja") or "")
    ]


def get_dynamic_template_lines() -> list[dict[str, Any]]:
    return [
        x for x in rinne_persona.get_all_lines()
        if "{" in (x.get("zh") or "") or "{" in (x.get("ja") or "")
    ]


def get_voice_pack_stats(force: bool = False) -> dict[str, Any]:
    """Count baked static clips & VALID non-expired personalized dynamic/AI clips, cached for 5s."""
    global _PACK_STATS_CACHE, _PACK_STATS_TS
    now = time.monotonic()
    if not force:
        with _PACK_STATS_LOCK:
            if _PACK_STATS_CACHE is not None and (now - _PACK_STATS_TS) < _PACK_STATS_TTL:
                return dict(_PACK_STATS_CACHE)

    static_lines = get_static_lines()
    total_static = len(static_lines)
    static_stems = {f"line_{int(x['id']):04d}" for x in static_lines}

    def _count_static(lang_k: str) -> int:
        d = VOICE_PACK_DIR / "static" / lang_k
        if not d.is_dir():
            return 0
        found: set[str] = set()
        try:
            with os.scandir(d) as it:
                for ent in it:
                    if not ent.is_file():
                        continue
                    name = ent.name
                    if name.endswith(".ogg") or name.endswith(".wav"):
                        stem = name[:-4]
                        if stem in static_stems:
                            found.add(stem)
        except OSError:
            pass
        return len(found)

    # Count ONLY valid, non-expired personalized dynamic/AI lines whose audio exists on disk
    # (strictly excluding the 5 built-in UI/greeting/audition clips and stale/expired files).
    dyn_zh_valid = 0
    dyn_ja_valid = 0
    dyn_ai_valid = 0
    dyn_tpl_valid = 0
    dyn_expired = 0
    now_epoch = time.time()
    snap = _get_live_db_snapshot()
    if DYNAMIC_POOL_PATH.is_file():
        try:
            raw = baker._read_dynamic_pool_raw()
            for item in raw:
                expired, _ = evaluate_dynamic_entry_expiry(item, now=now_epoch, snap=snap, require_audio=True)
                if expired:
                    dyn_expired += 1
                    continue
                has_zh = _audio_exists_for_lang(str(item.get("zh") or ""), "zh") is not None
                has_ja = _audio_exists_for_lang(str(item.get("ja") or ""), "ja") is not None
                if has_zh:
                    dyn_zh_valid += 1
                if has_ja:
                    dyn_ja_valid += 1
                if has_zh or has_ja:
                    if _infer_source_type(item) == "ai":
                        dyn_ai_valid += 1
                    else:
                        dyn_tpl_valid += 1
        except Exception:
            pass

    last_prune = dict(getattr(baker, "_last_prune_stats", {}) or {})
    stats = {
        "static_total": total_static,
        "static_zh_baked": _count_static("zh"),
        "static_ja_baked": _count_static("ja"),
        "dynamic_zh_baked": dyn_zh_valid,
        "dynamic_ja_baked": dyn_ja_valid,
        "dynamic_ai_count": dyn_ai_valid,
        "dynamic_tpl_count": dyn_tpl_valid,
        "dynamic_expired_count": dyn_expired,
        "last_pruned_removed": int(last_prune.get("removed_entries") or 0),
        "last_pruned_files": int(last_prune.get("deleted_files") or 0),
        "policy": {
            "ai_news_ttl_hours": AI_NEWS_TTL_SEC // 3600,
            "ai_ttl_hours": AI_DEFAULT_TTL_SEC // 3600,
            "recent_ttl_days": DYN_RECENT_TTL_SEC // 86400,
            "unfinished_ttl_days": DYN_UNFINISHED_TTL_SEC // 86400,
            "dynamic_ttl_days": DYN_DEFAULT_TTL_SEC // 86400,
            "favorite_ttl_days": DYN_FAV_TTL_SEC // 86400,
        },
    }
    with _PACK_STATS_LOCK:
        _PACK_STATS_CACHE = stats
        _PACK_STATS_TS = time.monotonic()
    return dict(stats)


def _is_worker_port_open(timeout: float = 0.35) -> bool:
    import socket
    try:
        with socket.create_connection((WORKER_HOST, WORKER_PORT), timeout=timeout):
            return True
    except Exception:
        return False


def _worker_health(timeout: float = 0.35, use_cache: bool = False) -> dict[str, Any] | None:
    """Fast loopback health probe (uses trust_env=False keepalive client + optional 3s cache)."""
    global _WORKER_HEALTH_CACHE, _WORKER_HEALTH_TS
    now = time.monotonic()
    if use_cache:
        with _WORKER_HEALTH_LOCK:
            if _WORKER_HEALTH_TS > 0.0 and (now - _WORKER_HEALTH_TS) < _WORKER_HEALTH_TTL:
                return dict(_WORKER_HEALTH_CACHE) if _WORKER_HEALTH_CACHE is not None else None
    result: dict[str, Any] | None = None
    try:
        r = _get_worker_http_client().get(f"{WORKER_URL}/health", timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict):
                result = data
    except Exception:
        result = None
    with _WORKER_HEALTH_LOCK:
        _WORKER_HEALTH_CACHE = dict(result) if result is not None else None
        _WORKER_HEALTH_TS = time.monotonic()
    return result


def ensure_worker_started() -> bool:
    """Start the isolated GPU worker subprocess lazily ONLY if hardware >= 0.6B-Base and venv exists.

    Automatically restarts the worker cleanly if a running instance holds a different `model_id`
    than the user's currently selected tier.
    """
    hw = detect_hardware_tier()
    if not hw["ready"]:
        return False
    target_model_id = str(hw.get("model_id") or "").strip()

    wh = _worker_health(2.5)
    if wh is not None:
        running_model_id = str(wh.get("model_id") or "").strip()
        if not target_model_id or not running_model_id or running_model_id == target_model_id:
            return True
        shutdown_worker()
    elif _is_worker_port_open(0.5):
        wh2 = _worker_health(1.5)
        if wh2 is None:
            return True
        running_model_id = str(wh2.get("model_id") or "").strip()
        if not target_model_id or not running_model_id or running_model_id == target_model_id:
            return True
        shutdown_worker()

    with _WORKER_LOCK:
        wh_locked = _worker_health(2.5)
        if wh_locked is not None:
            running_model_id = str(wh_locked.get("model_id") or "").strip()
            if not target_model_id or not running_model_id or running_model_id == target_model_id:
                return True
            shutdown_worker()
        elif _is_worker_port_open(0.5):
            return True
        global _WORKER_PROC, _WORKER_MODEL_ID
        if _WORKER_PROC is not None and _WORKER_PROC.poll() is None:
            if _WORKER_MODEL_ID and target_model_id and _WORKER_MODEL_ID != target_model_id:
                shutdown_worker()
            else:
                return True
        worker_script = Path(__file__).resolve().parent / "local_voice_worker.py"
        if not worker_script.is_file():
            return False
        log_path = LOCAL_TTS_DIR / "worker.log"
        LOCAL_TTS_DIR.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(LOCAL_TTS_VENV_PY),
            str(worker_script),
            "--host", WORKER_HOST,
            "--port", str(WORKER_PORT),
            "--model", hw["model_id"],
            "--idle-unload", "360",
            "--parent-pid", str(os.getpid()),
        ]
        LOCAL_TTS_HF_CACHE.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["HF_HOME"] = str(LOCAL_TTS_HF_CACHE)
        env["HUGGINGFACE_HUB_CACHE"] = str(LOCAL_TTS_HF_CACHE / "hub")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            with open(log_path, "ab") as lf:
                _WORKER_PROC = subprocess.Popen(
                    cmd,
                    cwd=str(Path(__file__).resolve().parent.parent),
                    stdin=subprocess.DEVNULL,
                    stdout=lf,
                    stderr=subprocess.STDOUT,
                    env=env,
                    creationflags=flags,
                )
            _WORKER_MODEL_ID = target_model_id
        except Exception:
            _WORKER_MODEL_ID = ""
            return False

        # Wait up to 12s for FastAPI worker socket to come alive (model itself loads lazily)
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline:
            if _worker_health(0.8):
                return True
            if _WORKER_PROC and _WORKER_PROC.poll() is not None:
                return False
            time.sleep(0.35)
    return bool(_worker_health(0.8))


def unload_worker_vram() -> bool:
    """Immediately free 100% of GPU VRAM (called when a PC game starts or user clicks release)."""
    _invalidate_worker_health_cache()
    try:
        r = _get_worker_http_client().post(f"{WORKER_URL}/unload", timeout=4.0)
        return r.status_code == 200
    except Exception:
        return True


def shutdown_worker() -> None:
    global _WORKER_PROC, _WORKER_MODEL_ID
    _invalidate_worker_health_cache()
    try:
        _get_worker_http_client().post(f"{WORKER_URL}/shutdown", timeout=2.0)
    except Exception:
        pass
    with _WORKER_LOCK:
        proc = _WORKER_PROC
        _WORKER_PROC = None
        _WORKER_MODEL_ID = ""
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
    # Wait briefly for worker socket to close so an immediate tier-switch restart never hits port-in-use
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and _is_worker_port_open(0.2):
        time.sleep(0.15)
    _invalidate_worker_health_cache()


def _shape_natural_speech_text(text: str, lang: str) -> str:
    """Subtle breath-pause punctuation shaping ONLY for TTS synthesis (never changes displayed subtitles)."""
    s = (text or "").strip()
    # Turn em-dash into ellipsis so autoregressive Qwen3-TTS inserts a genuine soft breath pause
    s = s.replace("——", "……").replace("――", "……").replace("--", "……")
    return s


def _organic_seed_for_text(text: str) -> int:
    import zlib
    return 20260400 + (zlib.crc32((text or "").encode("utf-8")) % 9973)


def synthesize_via_local_clone(text: str, lang: str, seed: int | None = None, timeout: float = 90.0) -> bytes | None:
    """Call local Qwen3-TTS worker to synthesize WAV bytes in Rinne's locked bilingual voice."""
    lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
    ref, ref_txt, xvec = get_reference_anchor(lang_k)
    ja_master = get_reference_audio_path()
    if not ref.is_file():
        return None
    if not ensure_worker_started():
        return None
    shaped = _shape_natural_speech_text(text, lang_k)
    eff_seed = int(seed) if seed is not None else _organic_seed_for_text(shaped)
    try:
        r = _get_worker_http_client().post(
            f"{WORKER_URL}/synthesize",
            json={
                "text": shaped,
                "lang": lang_k,
                "ref_audio": str(ref.resolve()),
                "ref_text": ref_txt,
                "seed": eff_seed,
                "x_vector_only": bool(xvec),
                "spk_ref_audio": str(ja_master.resolve()) if ja_master.is_file() else "",
            },
            timeout=timeout,
        )
        if r.status_code == 200 and len(r.content) > 1024:
            return r.content
    except Exception:
        return None
    return None


def synthesize_batch_via_local_clone(
    texts: list[str],
    lang: str,
    seed: int | None = None,
    timeout: float = 180.0,
) -> list[bytes] | None:
    """Batched GPU synthesis (4-8x faster than single-line calls on RTX 40/50 series!)."""
    import base64
    if not texts:
        return []
    lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
    ref, ref_txt, xvec = get_reference_anchor(lang_k)
    ja_master = get_reference_audio_path()
    if not ref.is_file():
        return None
    if not ensure_worker_started():
        return None
    shaped_list = [_shape_natural_speech_text(t, lang_k) for t in texts]
    eff_seed = int(seed) if seed is not None else _organic_seed_for_text(shaped_list[0])
    try:
        r = _get_worker_http_client().post(
            f"{WORKER_URL}/synthesize-batch",
            json={
                "texts": shaped_list,
                "lang": lang_k,
                "ref_audio": str(ref.resolve()),
                "ref_text": ref_txt,
                "seed": eff_seed,
                "x_vector_only": bool(xvec),
                "spk_ref_audio": str(ja_master.resolve()) if ja_master.is_file() else "",
            },
            timeout=timeout,
        )
        if r.status_code == 200:
            j = r.json()
            arr = j.get("wavs_b64") or []
            if len(arr) == len(texts):
                return [base64.b64decode(b) for b in arr]
    except Exception:
        return None
    return None


def _is_game_running_cb_default() -> bool:
    return False


class RinneIdleBaker:
    """Asynchronous background voice baker with strict game-aware VRAM yielding.

    - Supports on-demand full static voice-pack baking (1,000 ZH + 1,000 JA) with live progress & pause/resume.
    - Runs a quiet low-priority idle loop that automatically pre-bakes personalized dynamic library lines
      (and pending AI lines) ONLY when Windows is idle (>= 90s) AND no PC game is running!
    - Immediately pauses & frees GPU VRAM the instant a game session starts.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._pause_for_game = threading.Event()
        self._is_game_running_fn = _is_game_running_cb_default
        self._idle_thread: threading.Thread | None = None
        self._pending_ai_queue: list[dict[str, Any]] = []
        self._last_prune_ts: float = 0.0
        self._last_prune_stats: dict[str, Any] = {
            "last_prune_at": 0.0,
            "removed_entries": 0,
            "deleted_files": 0,
            "reasons": {},
            "valid_entries": 0,
        }
        self._state: dict[str, Any] = {
            "baking_static": False,
            "baking_dynamic": False,
            "current_lang": "",
            "done": 0,
            "total": 0,
            "last_line": "",
            "paused_reason": "",
            "last_error": "",
        }

    def attach_game_running_check(self, fn: Any) -> None:
        self._is_game_running_fn = fn

    def notify_game_started(self) -> None:
        """Called by GameTracker the moment a game launches -> pause baking & free GPU VRAM immediately."""
        self._pause_for_game.set()
        threading.Thread(target=unload_worker_vram, name="UnloadTTSVram", daemon=True).start()

    def notify_game_ended(self) -> None:
        self._pause_for_game.clear()

    def start_idle_daemon(self) -> None:
        with self._lock:
            if self._idle_thread and self._idle_thread.is_alive():
                return
            self._stop_event.clear()
            self._idle_thread = threading.Thread(target=self._idle_loop, name="RinneIdleVoiceBaker", daemon=True)
            self._idle_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        shutdown_worker()

    def enqueue_ai_lines(self, lines: list[dict[str, Any]]) -> None:
        """Queue freshly generated ephemeral AI/dynamic lines for quiet idle pre-baking (only on GPU >= 0.6B)."""
        if not detect_hardware_tier()["ready"]:
            return
        now_ts = time.time()
        snap = _get_live_db_snapshot()
        with self._lock:
            for item in lines:
                if item and ((item.get("zh") or "").strip() or (item.get("ja") or "").strip()):
                    enriched = enrich_dynamic_entry(item, snap=snap, now=now_ts)
                    expired, _ = evaluate_dynamic_entry_expiry(enriched, now=now_ts, snap=snap, require_audio=False)
                    if not expired:
                        self._pending_ai_queue.append(enriched)
            self._pending_ai_queue = self._pending_ai_queue[-24:]

    def _read_dynamic_pool_raw(self) -> list[dict[str, Any]]:
        with self._lock:
            if not DYNAMIC_POOL_PATH.is_file():
                return []
            try:
                raw = json.loads(DYNAMIC_POOL_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [x for x in raw if isinstance(x, dict)]
            except Exception:
                pass
            return []

    def _write_dynamic_pool_raw(self, entries: list[dict[str, Any]]) -> None:
        with self._lock:
            DYNAMIC_POOL_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = DYNAMIC_POOL_PATH.parent / f".{DYNAMIC_POOL_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
                for attempt in range(3):
                    try:
                        os.replace(tmp, DYNAMIC_POOL_PATH)
                        return
                    except PermissionError:
                        if attempt == 2:
                            raise
                        time.sleep(0.02 * (attempt + 1))
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass

    def is_dynamic_hash_expired(self, text_hash: str, lang_k: str) -> bool:
        """Fast guard for find_baked_audio(): blocks serving expired dynamic/AI clips even before disk GC runs."""
        if text_hash in _PROTECTED_UI_HASHES.get(lang_k, set()):
            return False
        entries = self._read_dynamic_pool_raw()
        if not entries:
            return False
        now_ts = time.time()
        snap = _get_live_db_snapshot()
        matched_any = False
        for item in entries:
            txt = str(item.get(lang_k) or "").strip()
            if not txt:
                continue
            if text_audio_hash(txt, lang_k) == text_hash:
                matched_any = True
                expired, _ = evaluate_dynamic_entry_expiry(item, now=now_ts, snap=snap, require_audio=False)
                if not expired:
                    return False
        return matched_any

    def prune_expired_dynamic_pool(self, force_disk_gc: bool = True, force_db: bool = False) -> dict[str, Any]:
        """Validate every dynamic/AI voice entry against TTL + live DB state and GC expired/orphan audio files.

        STRICTLY preserves the 5 built-in UI/greeting/audition clips (`_PROTECTED_UI_HASHES`) and static pack.
        """
        with self._lock:
            now_ts = time.time()
            snap = _get_live_db_snapshot(force=force_db)
            raw = self._read_dynamic_pool_raw()

            valid: list[dict[str, Any]] = []
            seen_keys: dict[tuple[str, str], int] = {}
            reasons: dict[str, int] = {}
            removed_entries = 0
            dirty = False

            for item in raw:
                had_meta = (
                    isinstance(item.get("created_at"), (int, float))
                    and isinstance(item.get("expires_at"), (int, float))
                    and bool(item.get("source_type"))
                )
                enriched = enrich_dynamic_entry(item, snap=snap, now=now_ts)
                if not had_meta:
                    dirty = True
                expired, reason = evaluate_dynamic_entry_expiry(
                    enriched, now=now_ts, snap=snap, require_audio=True
                )
                if expired:
                    removed_entries += 1
                    reasons[reason or "expired"] = reasons.get(reason or "expired", 0) + 1
                    continue

                dedup_k = (enriched["zh"], enriched["ja"])
                if dedup_k in seen_keys:
                    prev_idx = seen_keys[dedup_k]
                    if float(enriched.get("expires_at") or 0) > float(valid[prev_idx].get("expires_at") or 0):
                        valid[prev_idx] = enriched
                    dirty = True
                    continue
                seen_keys[dedup_k] = len(valid)
                valid.append(enriched)

            # Cap at 160 valid lines, evicting the soonest-to-expire entries first
            if len(valid) > 160:
                valid.sort(key=lambda x: (float(x.get("expires_at") or 0), float(x.get("created_at") or 0)))
                evicted = len(valid) - 160
                valid = valid[-160:]
                removed_entries += evicted
                reasons["pool_cap_evicted"] = reasons.get("pool_cap_evicted", 0) + evicted
                dirty = True

            # Also drop any already-expired items from pending idle queue
            if self._pending_ai_queue:
                kept_q: list[dict[str, Any]] = []
                for q_item in self._pending_ai_queue:
                    q_exp, _ = evaluate_dynamic_entry_expiry(q_item, now=now_ts, snap=snap, require_audio=False)
                    if not q_exp:
                        kept_q.append(q_item)
                self._pending_ai_queue = kept_q

            if dirty or removed_entries > 0:
                self._write_dynamic_pool_raw(valid)

            # Disk garbage collection: delete expired / evicted / orphan clips in dynamic/{zh,ja}/
            deleted_files = 0
            can_gc = force_disk_gc and not self._state["baking_static"] and not self._state["baking_dynamic"]
            if can_gc:
                keep_hashes: dict[str, set[str]] = {
                    "zh": set(_PROTECTED_UI_HASHES["zh"]),
                    "ja": set(_PROTECTED_UI_HASHES["ja"]),
                }
                for entry in (*valid, *self._pending_ai_queue):
                    for lk in ("zh", "ja"):
                        t = str(entry.get(lk) or "").strip()
                        if t:
                            keep_hashes[lk].add(text_audio_hash(t, lk))

                for lk in ("zh", "ja"):
                    d = VOICE_PACK_DIR / "dynamic" / lk
                    if not d.is_dir():
                        continue
                    try:
                        for f in list(d.iterdir()):
                            if not f.is_file():
                                continue
                            if f.suffix.lower() not in (".ogg", ".wav"):
                                continue
                            if f.stem not in keep_hashes[lk]:
                                try:
                                    f.unlink()
                                    deleted_files += 1
                                except OSError:
                                    pass
                    except OSError:
                        pass

            self._last_prune_ts = time.monotonic()
            summary = {
                "ok": True,
                "last_prune_at": round(now_ts, 1),
                "removed_entries": removed_entries,
                "deleted_files": deleted_files,
                "reasons": reasons,
                "valid_entries": len(valid),
            }
            self._last_prune_stats = summary
            if removed_entries > 0 or deleted_files > 0 or dirty:
                invalidate_voice_pack_stats()
            return summary

    def get_ready_dynamic_pool(self, lang: str) -> list[dict[str, Any]]:
        """Return valid non-expired pre-baked dynamic library & AI lines whose audio exists on disk (0ms playback!)."""
        lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
        if not DYNAMIC_POOL_PATH.is_file():
            return []
        try:
            data = self._read_dynamic_pool_raw()
            if not data:
                return []
            now_ts = time.time()
            snap = _get_live_db_snapshot()
            ready: list[dict[str, Any]] = []
            needs_prune = False
            for item in data:
                if not item.get("expires_at") or not item.get("source_type"):
                    needs_prune = True
                expired, _ = evaluate_dynamic_entry_expiry(item, now=now_ts, snap=snap, require_audio=False)
                if expired:
                    needs_prune = True
                    continue
                txt = (item.get(lang_k) or "").strip()
                if not txt:
                    continue
                if _audio_exists_for_lang(txt, lang_k) is not None:
                    enriched = enrich_dynamic_entry(item, snap=snap, now=now_ts)
                    ready.append(enriched)
            if needs_prune and not self._state["baking_static"] and not self._state["baking_dynamic"]:
                self.prune_expired_dynamic_pool(force_disk_gc=True, force_db=False)
            return ready
        except Exception:
            return []

    def _save_dynamic_pool_entry(self, item: dict[str, Any]) -> None:
        with self._lock:
            now_ts = time.time()
            snap = _get_live_db_snapshot()
            enriched = enrich_dynamic_entry(item, snap=snap, now=now_ts)
            zh = enriched["zh"]
            ja = enriched["ja"]
            if not zh and not ja:
                return

            cur = self._read_dynamic_pool_raw()
            updated = False
            for idx, existing in enumerate(cur):
                e_zh = str(existing.get("zh") or "").strip()
                e_ja = str(existing.get("ja") or "").strip()
                if (zh and e_zh == zh) or (not zh and ja and e_ja == ja):
                    # Merge bilingual text & refresh expiration metadata
                    merged = dict(existing)
                    merged.update(enriched)
                    if not merged.get("zh") and e_zh:
                        merged["zh"] = e_zh
                    if not merged.get("ja") and e_ja:
                        merged["ja"] = e_ja
                    cur[idx] = merged
                    updated = True
                    break
            if not updated:
                cur.append(enriched)

            # Evict oldest-to-expire entries if exceeding 160 cap
            if len(cur) > 160:
                cur.sort(key=lambda x: (float(x.get("expires_at") or 0), float(x.get("created_at") or 0)))
                cur = cur[-160:]
            self._write_dynamic_pool_raw(cur)

    def _materialize_dynamic_candidates(self, limit: int = 45) -> list[dict[str, Any]]:
        """Fill dynamic templates with user's REAL library data + structured drift bindings & TTL."""
        ctx = rinne_persona.get_library_context(force=True)
        if int(ctx.get("count") or 0) < 1:
            return []
        templates = get_dynamic_template_lines()
        if not templates:
            return []

        snap = _get_live_db_snapshot(force=True)
        now_ts = time.time()

        recents = ctx.get("recent_games") or ctx.get("favorites") or []
        backlogs = ctx.get("backlog_gems") or []
        unfins = ctx.get("unfinished") or []
        favs = ctx.get("favorites") or []
        retros = ctx.get("retro_gems") or []
        plats = ctx.get("platforms") or ["PC"]
        genres = ctx.get("top_genres") or ["角色扮演"]

        # Track existing valid hashes so repeated manual/idle bakes expand fresh library coverage
        existing_texts: set[str] = set()
        for entry in self._read_dynamic_pool_raw():
            exp, _ = evaluate_dynamic_entry_expiry(entry, now=now_ts, snap=snap, require_audio=False)
            if not exp:
                if entry.get("zh"):
                    existing_texts.add(str(entry["zh"]).strip())
                if entry.get("ja"):
                    existing_texts.add(str(entry["ja"]).strip())

        def _game_binding(g: dict[str, Any], role: str, hours_mentioned: bool = False) -> dict[str, Any] | None:
            gid = int(g.get("id") or 0)
            name = str(g.get("name") or "").strip()
            if not name:
                return None
            live = snap["games_by_id"].get(gid) if gid > 0 else None
            return {
                "role": role,
                "game_id": gid,
                "name": name,
                "status": str((live or {}).get("status") or ""),
                "hours": float((live or {}).get("hours") if live is not None else (g.get("hours") or 0.0)),
                "hours_mentioned": bool(hours_mentioned),
            }

        # Rotate slot offset by day & current pool size so each batch covers diverse games
        slot_offset = (int(now_ts // 86400) + len(existing_texts)) % max(1, len(templates))

        fresh_out: list[dict[str, Any]] = []
        fallback_out: list[dict[str, Any]] = []
        for idx, tpl in enumerate(templates):
            keys = set(re.findall(r"\{([a-z_]+)\}", (tpl["zh"] or "") + " " + (tpl["ja"] or "")))
            # Skip templates whose required game category is empty so we never generate mismatched or self-expiring lines
            if "game" in keys and not recents:
                continue
            if "backlog_game" in keys and not backlogs:
                continue
            if "unfinished_game" in keys and not unfins:
                continue
            if "fav_game" in keys and not favs:
                continue
            if "retro_game" in keys and not retros:
                continue

            i = idx + slot_offset
            g_rec = recents[i % len(recents)] if recents else {"id": 0, "name": "心爱的游戏", "platform": "PC", "hours": 1.0}
            g_back = backlogs[i % len(backlogs)] if backlogs else g_rec
            g_unf = unfins[i % len(unfins)] if unfins else g_rec
            g_fav = favs[i % len(favs)] if favs else g_rec
            g_ret = retros[i % len(retros)] if retros else g_rec

            def _apply(s: str) -> str:
                return (
                    s.replace("{game}", str(g_rec.get("name") or "心爱的游戏"))
                    .replace("{platform}", str(g_rec.get("platform") or plats[i % len(plats)]))
                    .replace("{count}", str(ctx.get("count") or 1))
                    .replace("{hours}", str(ctx.get("hours") or 1))
                    .replace("{backlog_game}", str(g_back.get("name") or "心仪佳作"))
                    .replace("{backlog_score}", str(g_back.get("score") or 88))
                    .replace("{backlog_plat}", str(g_back.get("platform") or plats[0]))
                    .replace("{unfinished_game}", str(g_unf.get("name") or "未完冒险"))
                    .replace("{unfinished_hours}", str(g_unf.get("hours") or 12))
                    .replace("{fav_game}", str(g_fav.get("name") or "本命佳作"))
                    .replace("{fav_hours}", str(g_fav.get("hours") or 60))
                    .replace("{fav_genre}", str(genres[i % len(genres)]))
                    .replace("{retro_game}", str(g_ret.get("name") or "经典老游"))
                    .replace("{retro_sub}", str(g_ret.get("sub_platform") or g_ret.get("platform") or "复古主机"))
                )

            zh = _apply(tpl["zh"])
            ja = _apply(tpl["ja"])

            bound_games: list[dict[str, Any]] = []
            if "game" in keys:
                b = _game_binding(g_rec, "recent", False)
                if b:
                    bound_games.append(b)
            if "backlog_game" in keys:
                b = _game_binding(g_back, "backlog", False)
                if b:
                    bound_games.append(b)
            if "unfinished_game" in keys:
                b = _game_binding(g_unf, "unfinished", "unfinished_hours" in keys)
                if b:
                    bound_games.append(b)
            if "fav_game" in keys:
                b = _game_binding(g_fav, "favorite", "fav_hours" in keys)
                if b:
                    bound_games.append(b)
            if "retro_game" in keys:
                b = _game_binding(g_ret, "retro", False)
                if b:
                    bound_games.append(b)

            bindings: dict[str, Any] = {}
            if bound_games:
                bindings["games"] = bound_games
            if "count" in keys or "hours" in keys:
                bindings["library"] = {
                    "count": int(ctx.get("count") or 0) if "count" in keys else None,
                    "hours": int(ctx.get("hours") or 0) if "hours" in keys else None,
                }

            roles = {g["role"] for g in bound_games}
            ttl_sec = _ttl_for_roles("dynamic_tpl", f"{zh} {ja}", roles, "library" in bindings)
            cand = {
                "id": f"dyn_{tpl['id']}_{text_audio_hash(zh or ja, 'zh')[:8]}",
                "template_id": int(tpl["id"]),
                "zh": zh,
                "ja": ja,
                "mood": tpl["mood"],
                "cat": tpl["cat"],
                "dynamic_baked": True,
                "source_type": "dynamic_tpl",
                "created_at": round(now_ts, 1),
                "ttl_sec": ttl_sec,
                "expires_at": round(now_ts + ttl_sec, 1),
                "bindings": bindings,
            }
            if zh in existing_texts and ja in existing_texts:
                fallback_out.append(cand)
            else:
                fresh_out.append(cand)

        return (fresh_out + fallback_out)[:limit]

    def _can_bake_now(self, require_idle: bool = False, allow_during_dynamic: bool = False) -> tuple[bool, str]:
        if self._stop_event.is_set():
            return False, "stopped"
        if self._state.get("baking_static"):
            return False, "静态语音库正在烘焙中，已自动让路"
        if not allow_during_dynamic and self._state.get("baking_dynamic"):
            return False, "专属语音已在生成中"
        if self._pause_for_game.is_set() or self._is_game_running_fn():
            return False, "正在游玩游戏，已自动暂停并释放显存"
        if not detect_hardware_tier()["ready"]:
            return False, "本地克隆引擎未就绪"
        if require_idle:
            idle_s = _get_windows_idle_seconds()
            if idle_s < 90.0:
                return False, f"等待系统空闲 ({int(idle_s)}s/90s)"
        return True, ""

    def bake_static_voice_pack(
        self,
        langs: list[str] | None = None,
        progress_cb: Any = None,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Bake all 1,000 pure static lines (checkpointed & resumable, auto-pauses when gaming!)."""
        hw = detect_hardware_tier(force=True)
        if not hw["ready"]:
            raise RuntimeError("当前设备未启用本地 Qwen3-TTS 引擎（需 ≥ 4 GB N 卡并完成本地环境安装）")

        target_langs = [l for l in (langs or ["zh", "ja"]) if l in ("zh", "ja")]
        if not target_langs:
            target_langs = ["zh", "ja"]

        static_lines = get_static_lines()
        # Also include the core built-in UI greeting / awakening / audition clips so 100% of UI speech is 0ms instant!
        extra_ui_clips = _EXTRA_UI_CLIPS
        total = len(static_lines) * len(target_langs)
        done = 0
        baked_now = 0
        skipped = 0
        failed = 0

        self._state.update({
            "baking_static": True,
            "total": total,
            "done": 0,
            "paused_reason": "",
            "last_error": "",
        })
        try:
            # First bake the 5 tiny UI/audition clips into the dynamic hash store (and bundled ZH audition)
            for _tag, u_zh, u_ja in extra_ui_clips:
                for lang_k, u_txt in (("zh", u_zh), ("ja", u_ja)):
                    if lang_k not in target_langs or not u_txt:
                        continue
                    if cancel_event and cancel_event.is_set():
                        break
                    h = text_audio_hash(u_txt, lang_k)
                    if any(_is_valid_audio_file(_dynamic_audio_path(h, lang_k, e)) for e in (".ogg", ".wav")):
                        continue
                    if _tag == "ui_audition" and lang_k == "ja" and get_reference_audio_path().is_file():
                        continue
                    wav = synthesize_via_local_clone(u_txt, lang_k, seed=None)
                    if wav:
                        comp, ext = _wav_bytes_to_ogg_opus(wav)
                        _write_bytes_atomic(_dynamic_audio_path(h, lang_k, ext), comp)
                        if _tag == "ui_audition" and lang_k == "zh":
                            try:
                                _write_bytes_atomic(WEB_DIR / "mascots" / f"rinne_cool_muse_audition_zh{ext}", comp)
                            except Exception:
                                pass

            # Choose optimal GPU batch size automatically by VRAM tier:
            # 16G+ (RTX 4080/5080/4090/5090): batch 12 hits ~3x throughput at ~5.5 GB VRAM (zero PCIe spill)
            # 12G: batch 6 | 8G: batch 4 | <8G: batch 2
            vram_mb = int(hw.get("vram_mb") or 0)
            if vram_mb >= 14500:
                batch_sz = 12
            elif vram_mb >= 11500:
                batch_sz = 6
            elif vram_mb >= 7500:
                batch_sz = 4
            else:
                batch_sz = 2
            t_bake_start = time.perf_counter()

            for lang_k in target_langs:
                self._state["current_lang"] = lang_k
                pending_items: list[tuple[int, str]] = []
                for item in static_lines:
                    lid = int(item["id"])
                    if any(_is_valid_audio_file(_static_audio_path(lid, lang_k, e)) for e in (".ogg", ".wav")):
                        done += 1
                        skipped += 1
                        continue
                    txt = (item.get(lang_k) or "").strip()
                    if not txt:
                        done += 1
                        continue
                    pending_items.append((lid, txt))

                # Sort similar lengths together so GPU batch padding waste is minimal!
                pending_items.sort(key=lambda pair: len(pair[1]))

                for b_start in range(0, len(pending_items), batch_sz):
                    if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                        break

                    # Gaming-safe pause gate between every batch!
                    while self._pause_for_game.is_set() or self._is_game_running_fn():
                        if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                            break
                        self._state["paused_reason"] = "检测到正在玩游戏，已暂停烘焙并释放显存"
                        unload_worker_vram()
                        if progress_cb:
                            pct = int((done / max(1, total)) * 100)
                            progress_cb(pct, f"游戏中自动暂停 ({done}/{total}) · 显存已释放")
                        time.sleep(4.0)
                    self._state["paused_reason"] = ""
                    if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                        break

                    batch = pending_items[b_start : b_start + batch_sz]
                    b_texts = [t for _, t in batch]
                    self._state["last_line"] = b_texts[0][:36]

                    wavs = synthesize_batch_via_local_clone(b_texts, lang_k, seed=None)
                    if wavs and len(wavs) == len(batch):
                        for (lid, _), wav in zip(batch, wavs):
                            comp, ext = _wav_bytes_to_ogg_opus(wav)
                            _write_bytes_atomic(_static_audio_path(lid, lang_k, ext), comp)
                            baked_now += 1
                            done += 1
                    else:
                        # Safe per-item fallback if a batch call ever hits an error
                        for lid, txt in batch:
                            if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                                break
                            wav = synthesize_via_local_clone(txt, lang_k, seed=None)
                            if wav:
                                comp, ext = _wav_bytes_to_ogg_opus(wav)
                                _write_bytes_atomic(_static_audio_path(lid, lang_k, ext), comp)
                                baked_now += 1
                            else:
                                failed += 1
                            done += 1

                    self._state["done"] = done
                    if progress_cb:
                        pct = min(99, int((done / max(1, total)) * 100))
                        lbl = "日语" if lang_k == "ja" else "中文"
                        elapsed = max(1.0, time.perf_counter() - t_bake_start)
                        rate = baked_now / elapsed
                        rem_items = max(0, total - done)
                        eta_min = int(round((rem_items / max(rate, 0.05)) / 60.0)) if baked_now > 0 else 0
                        eta_str = f" · 预计剩余约 {eta_min} 分钟" if eta_min > 0 else ""
                        progress_cb(
                            pct,
                            f"批处理烘焙{lbl}静态音声库 {done}/{total}（新烤 {baked_now} · 失败 {failed}{eta_str}）",
                        )
                if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                    break
        finally:
            self._state["baking_static"] = False
            self._state["paused_reason"] = ""
            invalidate_voice_pack_stats()
            unload_worker_vram()

        return {
            "ok": True,
            "total": total,
            "done": done,
            "baked_now": baked_now,
            "skipped": skipped,
            "failed": failed,
            "stats": get_voice_pack_stats(force=True),
        }

    def bake_dynamic_pool_batch(
        self,
        langs: list[str] | None = None,
        max_new: int = 24,
        require_idle: bool = False,
        progress_cb: Any = None,
        cancel_event: threading.Event | None = None,
        auto_bootstrap: bool = False,
    ) -> dict[str, Any]:
        """Prune expired/drifted lines first, then pre-render fresh dynamic library + queued AI lines.

        When `auto_bootstrap=True` (explicit manual user trigger), automatically installs the isolated
        GPU venv and downloads the selected Qwen3-TTS model before pruning and baking in one seamless task.
        """
        bake_start_pct = 0
        bake_prefix = ""

        if auto_bootstrap:
            if self._stop_event.is_set():
                return {"ok": False, "skipped_reason": "stopped", "baked_now": 0}
            if self._state.get("baking_static"):
                return {"ok": False, "skipped_reason": "静态语音库正在烘焙中，已自动让路", "baked_now": 0}
            if self._state.get("baking_dynamic"):
                return {"ok": False, "skipped_reason": "专属语音已在生成中", "baked_now": 0}
            if self._pause_for_game.is_set() or self._is_game_running_fn():
                return {"ok": False, "skipped_reason": "正在游玩游戏，已自动暂停并释放显存", "baked_now": 0}

            invalidate_hardware_cache(reset_gpu=False)
            hw = detect_hardware_tier(force=False)
            if not hw["can_local_clone"]:
                return {"ok": False, "skipped_reason": "当前设备未检测到 ≥ 4 GB NVIDIA 显卡", "baked_now": 0}

            need_env = not hw["env_installed"]
            need_model = not hw["model_downloaded"]
            if need_env or need_model:
                if need_env and need_model:
                    env_span = (0, 30)
                    mdl_span = (30, 65)
                    bake_start_pct = 65
                    env_tag, mdl_tag, bake_prefix = "[1/3 环境] ", "[2/3 模型] ", "[3/3 生成] "
                elif need_env:
                    env_span = (0, 50)
                    mdl_span = (50, 50)
                    bake_start_pct = 50
                    env_tag, mdl_tag, bake_prefix = "[1/2 环境] ", "", "[2/2 生成] "
                else:
                    env_span = (0, 0)
                    mdl_span = (0, 55)
                    bake_start_pct = 55
                    env_tag, mdl_tag, bake_prefix = "", "[1/2 模型] ", "[2/2 生成] "

                if need_env:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("已取消生成专属语音")

                    def _env_prog(p: int, msg: str) -> None:
                        if progress_cb:
                            lo, hi = env_span
                            mapped = lo + int(round((max(0, min(100, p)) / 100.0) * (hi - lo)))
                            progress_cb(min(hi, mapped), f"{env_tag}{msg}")

                    ensure_local_tts_env(progress_cb=_env_prog, cancel_event=cancel_event)

                if need_model:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("已取消生成专属语音")

                    def _mdl_prog(p: int, msg: str) -> None:
                        if progress_cb:
                            lo, hi = mdl_span
                            mapped = lo + int(round((max(0, min(100, p)) / 100.0) * (hi - lo)))
                            progress_cb(min(hi, mapped), f"{mdl_tag}{msg}")

                    download_local_model(
                        model_id=str(hw.get("model_id") or ""),
                        tier=str(hw.get("tier") or ""),
                        progress_cb=_mdl_prog,
                        cancel_event=cancel_event,
                    )

                invalidate_hardware_cache(reset_gpu=False)
                detect_hardware_tier(force=False)

        def _emit_bake(raw_pct: int, msg: str) -> None:
            if not progress_cb:
                return
            clamped = max(0, min(100, int(raw_pct)))
            mapped = bake_start_pct + int(round((clamped / 100.0) * (100 - bake_start_pct)))
            if clamped < 100:
                mapped = min(99, mapped)
            progress_cb(mapped, f"{bake_prefix}{msg}")

        ok, reason = self._can_bake_now(require_idle=require_idle)
        if not ok:
            return {"ok": False, "skipped_reason": reason, "baked_now": 0}

        # Step 1: Always clean expired / game-state-drifted entries & orphaned files before baking new ones
        pruned = self.prune_expired_dynamic_pool(force_disk_gc=True, force_db=True)
        if progress_cb and (pruned.get("removed_entries") or pruned.get("deleted_files")):
            _emit_bake(
                5,
                f"已自动清理 {pruned.get('removed_entries', 0)} 条过期语音 / {pruned.get('deleted_files', 0)} 个旧音频，准备生成新语音...",
            )

        target_langs = [l for l in (langs or ["zh", "ja"]) if l in ("zh", "ja")]
        now_ts = time.time()
        snap = _get_live_db_snapshot()
        with self._lock:
            raw_ai_items = list(self._pending_ai_queue)
            self._pending_ai_queue.clear()

        ai_items: list[dict[str, Any]] = []
        for ai_it in raw_ai_items:
            enriched_ai = enrich_dynamic_entry(ai_it, snap=snap, now=now_ts)
            exp, _ = evaluate_dynamic_entry_expiry(enriched_ai, now=now_ts, snap=snap, require_audio=False)
            if not exp:
                ai_items.append(enriched_ai)

        candidates = ai_items + self._materialize_dynamic_candidates(limit=55)
        baked_now = 0
        self._state["baking_dynamic"] = True
        try:
            for idx, item in enumerate(candidates):
                if baked_now >= max_new:
                    break
                if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                    break
                ok_now, _ = self._can_bake_now(require_idle=require_idle, allow_during_dynamic=True)
                if not ok_now:
                    if self._pause_for_game.is_set() or self._is_game_running_fn():
                        unload_worker_vram()
                    break

                any_ready = False
                baked_this_item = False
                for lang_k in target_langs:
                    txt = (item.get(lang_k) or "").strip()
                    if not txt:
                        continue
                    h = text_audio_hash(txt, lang_k)
                    if any(_is_valid_audio_file(_dynamic_audio_path(h, lang_k, e)) for e in (".ogg", ".wav")):
                        any_ready = True
                        continue
                    wav = synthesize_via_local_clone(txt, lang_k, seed=None)
                    if wav:
                        comp, ext = _wav_bytes_to_ogg_opus(wav)
                        _write_bytes_atomic(_dynamic_audio_path(h, lang_k, ext), comp)
                        baked_now += 1
                        baked_this_item = True
                        any_ready = True
                        if progress_cb:
                            pct = min(99, int((baked_now / max(1, max_new)) * 100))
                            _emit_bake(pct, f"正在为你游戏库生成专属语音 {baked_now}/{max_new} · {txt[:22]}...")
                if any_ready:
                    if baked_this_item:
                        now_save = time.time()
                        ttl = int(item.get("ttl_sec") or 0)
                        if ttl > 0:
                            item = dict(item)
                            item["created_at"] = round(now_save, 1)
                            item["expires_at"] = round(now_save + ttl, 1)
                    self._save_dynamic_pool_entry(item)
        finally:
            self._state["baking_dynamic"] = False
            invalidate_voice_pack_stats()
            if require_idle:
                unload_worker_vram()

        return {
            "ok": True,
            "baked_now": baked_now,
            "pruned": pruned,
            "stats": get_voice_pack_stats(force=True),
        }

    def _idle_loop(self) -> None:
        """Quiet background scheduler: periodically prunes expired dynamic/AI clips and bakes fresh lines when idle."""
        time.sleep(15.0)
        # Initial startup expiration sweep so stale clips from previous sessions are cleaned promptly
        try:
            self.prune_expired_dynamic_pool(force_disk_gc=True, force_db=False)
        except Exception:
            pass
        time.sleep(10.0)
        while not self._stop_event.is_set():
            try:
                # Periodic expiration + disk GC every 15 minutes even if auto-idle baking is turned off
                if (
                    not self._state["baking_static"]
                    and not self._state["baking_dynamic"]
                    and (time.monotonic() - self._last_prune_ts) >= 900.0
                ):
                    self.prune_expired_dynamic_pool(force_disk_gc=True, force_db=False)

                settings = db.get_all_settings()
                auto_idle = bool(settings.get("rinne_idle_bake_enabled", True))
                hw_idle = detect_hardware_tier()
                if (
                    auto_idle
                    and not self._state["baking_static"]
                    and not self._state["baking_dynamic"]
                    and hw_idle["ready"]
                    and hw_idle["model_downloaded"]
                ):
                    ok, _ = self._can_bake_now(require_idle=True)
                    if ok:
                        pref_lang = "ja" if str(settings.get("rinne_voice_lang") or "zh").lower() == "ja" else "zh"
                        other_lang = "zh" if pref_lang == "ja" else "ja"
                        # Prioritize user's current language first (small batch of 6 lines per idle window)
                        self.bake_dynamic_pool_batch(langs=[pref_lang, other_lang], max_new=6, require_idle=True)
            except Exception:
                pass
            # Check again every 75 seconds
            for _ in range(15):
                if self._stop_event.is_set():
                    return
                time.sleep(5.0)

    def status(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        hw = detect_hardware_tier()
        wh = _worker_health(timeout=0.35, use_cache=True) if hw["ready"] else None
        if wh is None and (self._state.get("baking_static") or self._state.get("baking_dynamic")):
            wh = {"loaded": True, "vram_mb": 0, "busy": True}
        s = settings if settings is not None else db.get_all_settings()
        return {
            "ok": True,
            "hardware": hw,
            "worker": wh or {"loaded": False, "vram_mb": 0, "busy": False},
            "pack": get_voice_pack_stats(),
            "baker": dict(self._state),
            "idle_bake_enabled": bool(s.get("rinne_idle_bake_enabled", True)),
        }


baker = RinneIdleBaker()


# =============================================================================
# Automatic Static Voice Pack ZIP Extraction & One-Click Release Installer
# =============================================================================

_VOICE_PACK_LINE_RE = re.compile(r"^(?:.*/)?(zh|ja)/(line_\d{4}\.(?:ogg|wav))$", re.IGNORECASE)
_VOICE_PACK_ZIP_LOCK = threading.Lock()
_ALLOWED_VOICE_PACK_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


def find_local_voice_pack_zips() -> list[Path]:
    """Locate downloaded Rinne static voice pack ZIPs in app root, parent folder (e.g. Downloads), or data/."""
    candidates: list[Path] = []
    seen: set[str] = set()
    search_dirs = [BASE_DIR, BASE_DIR.parent, BASE_DIR.parent.parent, DATA_DIR, VOICE_PACK_DIR]
    for d in search_dirs:
        if not d or not d.is_dir():
            continue
        try:
            for p in d.iterdir():
                if not p.is_file():
                    continue
                nl = p.name.lower()
                if not nl.endswith(".zip"):
                    continue
                if "rinne" in nl and "voice" in nl:
                    rp = str(p.resolve())
                    if rp not in seen:
                        seen.add(rp)
                        candidates.append(p)
        except OSError:
            continue
    candidates.sort(key=lambda x: x.stat().st_mtime if x.exists() else 0.0, reverse=True)
    return candidates


def extract_static_voice_pack_zip(
    zip_path: Path,
    progress_cb: Any = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Safely extract validated `line_XXXX.ogg/wav` clips from a voice-pack ZIP into `data/rinne_voice_pack/static/`."""
    zp = Path(zip_path)
    if not zp.is_file():
        raise FileNotFoundError(f"未找到语音包压缩文件：{zp}")

    with _VOICE_PACK_ZIP_LOCK:
        with zipfile.ZipFile(zp, "r") as zf:
            matched: list[tuple[zipfile.ZipInfo, str, str]] = []
            for info in zf.infolist():
                if info.is_dir():
                    continue
                norm = info.filename.replace("\\", "/").lstrip("/")
                if ".." in norm.split("/"):
                    continue
                m = _VOICE_PACK_LINE_RE.match(norm)
                if not m:
                    continue
                lang_k = m.group(1).lower()
                fname = m.group(2).lower()
                matched.append((info, lang_k, fname))

            if not matched:
                raise ValueError("该压缩包内未找到有效的凛音静态语音文件（zh/ja line_XXXX.ogg）")

            total = len(matched)
            extracted = 0
            skipped = 0
            zh_dir = VOICE_PACK_DIR / "static" / "zh"
            ja_dir = VOICE_PACK_DIR / "static" / "ja"
            zh_dir.mkdir(parents=True, exist_ok=True)
            ja_dir.mkdir(parents=True, exist_ok=True)

            if progress_cb:
                progress_cb(5, f"正在解压凛音语音包（共 {total} 条语音）...")

            for idx, (info, lang_k, fname) in enumerate(matched, start=1):
                if cancel_event is not None and cancel_event.is_set():
                    break
                dst = (zh_dir if lang_k == "zh" else ja_dir) / fname
                if dst.is_file() and dst.stat().st_size == info.file_size and info.file_size > 256:
                    skipped += 1
                else:
                    tmp = dst.with_suffix(dst.suffix + ".tmp")
                    with zf.open(info, "r") as src_f, tmp.open("wb") as out_f:
                        shutil.copyfileobj(src_f, out_f, length=65536)
                    tmp.replace(dst)
                    extracted += 1
                if progress_cb and (idx % 100 == 0 or idx == total):
                    pct = 5 + int(idx / max(1, total) * 94)
                    progress_cb(pct, f"正在解压语音包：{idx}/{total}（新解压 {extracted}，跳过已有 {skipped}）")

        invalidate_voice_pack_stats()
        stats = get_voice_pack_stats(force=True)
        if progress_cb:
            progress_cb(
                100,
                f"凛音静态语音包就绪：中 {stats['static_zh_baked']}/{stats['static_total']} · 日 {stats['static_ja_baked']}/{stats['static_total']}",
            )
        return {
            "ok": True,
            "zip_name": zp.name,
            "matched": total,
            "extracted": extracted,
            "skipped": skipped,
            "static_zh_baked": stats["static_zh_baked"],
            "static_ja_baked": stats["static_ja_baked"],
            "static_total": stats["static_total"],
            "summary_text": f"凛音语音包解压完成（新解压 {extracted} 条，共就绪中 {stats['static_zh_baked']} / 日 {stats['static_ja_baked']} 句）",
        }


def auto_extract_local_voice_pack_if_needed(verbose: bool = False) -> dict[str, Any]:
    """Fast-path startup hook: if static pack is incomplete and a local voice-pack ZIP exists, auto-extract it."""
    static_total = len(get_static_lines())
    zh_dir = VOICE_PACK_DIR / "static" / "zh"
    ja_dir = VOICE_PACK_DIR / "static" / "ja"
    # Fast existence check (<1ms when already installed)
    zh_cnt = sum(1 for _ in zh_dir.glob("line_*.ogg")) if zh_dir.is_dir() else 0
    ja_cnt = sum(1 for _ in ja_dir.glob("line_*.ogg")) if ja_dir.is_dir() else 0
    if zh_cnt >= static_total and ja_cnt >= static_total:
        return {"ok": True, "already_complete": True, "extracted": 0}

    zips = find_local_voice_pack_zips()
    if not zips:
        return {"ok": True, "already_complete": False, "found_zip": False, "extracted": 0}

    target_zip = zips[0]
    if verbose:
        print(f"[GameChronicle] 检测到凛音语音包 {target_zip.name}，正在自动解压 2,000 句语音...", flush=True)
    try:
        res = extract_static_voice_pack_zip(target_zip)
        if verbose:
            print(f"[GameChronicle] {res['summary_text']}", flush=True)
        return res
    except Exception as exc:
        if verbose:
            print(f"[GameChronicle] 语音包自动解压跳过（{exc}）", flush=True)
        return {"ok": False, "error": str(exc), "zip_name": target_zip.name}


def install_static_voice_pack(progress_cb: Any = None, cancel_event: Any = None) -> dict[str, Any]:
    """Install the 2,000-line static voice pack: auto-extract local ZIP if found, else download from GitHub Releases (dual-route Proxy <-> Direct)."""
    from app.version import DEFAULT_UPDATE_REPO

    local_zips = find_local_voice_pack_zips()
    if local_zips:
        if progress_cb:
            progress_cb(3, f"发现本地语音压缩包 {local_zips[0].name}，直接解压安装...")
        return extract_static_voice_pack_zip(local_zips[0], progress_cb=progress_cb, cancel_event=cancel_event)

    settings = db.get_all_settings()
    proxy = _normalize_proxy_url(settings.get("ai_proxy"))
    repo = str(settings.get("update_repo") or DEFAULT_UPDATE_REPO).strip() or DEFAULT_UPDATE_REPO
    repo = re.sub(r"^https?://github\.com/", "", repo, flags=re.IGNORECASE).strip("/").removesuffix(".git")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        repo = DEFAULT_UPDATE_REPO

    sys_has_proxy = False
    try:
        import urllib.request as _ur
        sys_has_proxy = bool(_ur.getproxies())
    except Exception:
        sys_has_proxy = False

    route_cfgs: list[tuple[str, dict[str, Any]]] = []
    if proxy:
        route_cfgs.append(("代理", {"proxy": proxy, "trust_env": False}))
    elif sys_has_proxy:
        route_cfgs.append(("系统代理", {"trust_env": True}))
    route_cfgs.append(("直连", {"trust_env": False}))

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "GameChronicle-VoicePack/1.0",
    }

    if progress_cb:
        progress_cb(2, "正在连接 GitHub Releases 查找凛音语音包...")

    dl_url = ""
    asset_name = ""
    asset_size = 0
    last_err = ""
    api_url = f"https://api.github.com/repos/{repo}/releases?per_page=8"
    for r_label, r_cfg in route_cfgs:
        try:
            with httpx.Client(timeout=httpx.Timeout(15.0, connect=8.0), follow_redirects=True, headers=headers, **r_cfg) as cli:
                resp = cli.get(api_url)
                if resp.status_code != 200:
                    last_err = f"{r_label} HTTP {resp.status_code}"
                    continue
                rels = resp.json() or []
                for rel in rels:
                    for asset in (rel.get("assets") or []):
                        an = str(asset.get("name") or "").lower()
                        au = str(asset.get("browser_download_url") or "").strip()
                        if an.endswith(".zip") and "rinne" in an and "voice" in an and au:
                            parsed = urllib.parse.urlparse(au)
                            host = (parsed.hostname or "").lower()
                            if parsed.scheme == "https" and (host in _ALLOWED_VOICE_PACK_HOSTS or host.endswith(".githubusercontent.com")):
                                dl_url = au
                                asset_name = str(asset.get("name") or "rinne-voice-pack.zip")
                                asset_size = int(asset.get("size") or 0)
                                break
                    if dl_url:
                        break
            if dl_url:
                break
        except Exception as exc:
            last_err = f"{r_label}: {exc}"

    if not dl_url:
        raise RuntimeError(f"未在 GitHub Releases 找到凛音语音包（{last_err or '可能尚未上传附件'}），可手动下载后放进程序目录重启自动解压")

    tmp_dir = DATA_DIR / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip = tmp_dir / f"dl_{asset_name}"

    downloaded_ok = False
    for r_label, r_cfg in route_cfgs:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("任务已取消")
        if progress_cb:
            progress_cb(6, f"正在通过{r_label}下载 {asset_name}...")
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=12.0), follow_redirects=True, headers={"User-Agent": "GameChronicle-VoicePack/1.0"}, **r_cfg) as cli:
                with cli.stream("GET", dl_url) as r:
                    r.raise_for_status()
                    total_b = int(r.headers.get("Content-Length") or asset_size or 0)
                    got = 0
                    t0 = time.monotonic()
                    last_tick = 0.0
                    with tmp_zip.open("wb") as fp:
                        for chunk in r.iter_bytes(chunk_size=131072):
                            if cancel_event is not None and cancel_event.is_set():
                                raise RuntimeError("任务已取消")
                            fp.write(chunk)
                            got += len(chunk)
                            now_t = time.monotonic()
                            if progress_cb and (now_t - last_tick >= 0.4 or (total_b > 0 and got >= total_b)):
                                last_tick = now_t
                                spd = (got / max(0.1, now_t - t0)) / (1024 * 1024)
                                pct = 6 + (int(got / total_b * 68) if total_b > 0 else 30)
                                tot_s = f"/{total_b / (1024 * 1024):.1f} MB" if total_b > 0 else ""
                                progress_cb(min(74, pct), f"{r_label}下载 {asset_name}：{got / (1024 * 1024):.1f}{tot_s} ({spd:.1f} MB/s)")
            if tmp_zip.is_file() and tmp_zip.stat().st_size > 100000:
                downloaded_ok = True
                break
        except Exception as exc:
            last_err = f"{r_label}: {exc}"
            try:
                if tmp_zip.exists():
                    tmp_zip.unlink()
            except OSError:
                pass

    if not downloaded_ok:
        raise RuntimeError(f"语音包下载失败（直连与代理均不可用：{last_err}）")

    try:
        def _ext_cb(p: int, d: str) -> None:
            if progress_cb:
                progress_cb(75 + int(max(0, min(100, p)) * 0.25), d)

        res = extract_static_voice_pack_zip(tmp_zip, progress_cb=_ext_cb, cancel_event=cancel_event)
        return res
    finally:
        try:
            if tmp_zip.exists():
                tmp_zip.unlink()
        except OSError:
            pass
