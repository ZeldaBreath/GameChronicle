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
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from app import db, rinne_persona
from app.config import DATA_DIR, WEB_DIR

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

_HW_LOCK = threading.Lock()
_HW_CACHE: dict[str, Any] | None = None
_WORKER_LOCK = threading.RLock()
_WORKER_PROC: subprocess.Popen[bytes] | None = None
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
_FFMPEG_EXE_CACHE: str | None = None
_ENSURED_DIRS: set[Path] = set()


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


def detect_hardware_tier(force: bool = False) -> dict[str, Any]:
    """Probe NVIDIA GPU & VRAM via nvidia-smi without importing PyTorch in the main lightweight process."""
    global _HW_CACHE
    with _HW_LOCK:
        if _HW_CACHE is not None and not force:
            return dict(_HW_CACHE)
        prev = dict(_HW_CACHE) if _HW_CACHE is not None else None

    # Physical GPU & VRAM don't hot-swap mid-process; only invoke nvidia-smi if not yet detected
    if prev is not None and int(prev.get("vram_mb") or 0) > 0:
        gpu_name = str(prev.get("gpu_name") or "")
        vram_mb = int(prev.get("vram_mb") or 0)
    else:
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

    vram_gb = round(vram_mb / 1024.0, 1) if vram_mb > 0 else 0.0
    if vram_mb >= 7600:
        tier = "1.7B"
        model_id = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
        can_clone = True
        tier_label = f"高阶显卡 · Qwen3-TTS 1.7B ({gpu_name}, {vram_gb} GB)"
    elif vram_mb >= 3800:
        tier = "0.6B"
        model_id = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
        can_clone = True
        tier_label = f"标准独显 · Qwen3-TTS 0.6B ({gpu_name}, {vram_gb} GB)"
    else:
        tier = "static_only"
        model_id = ""
        can_clone = False
        tier_label = "仅静态音声库模式（宁缺勿滥：需 ≥ 4 GB N 卡才启用动态克隆）"

    env_installed = LOCAL_TTS_VENV_PY.is_file()
    short_name = model_id.split("/")[-1] if model_id else ""
    model_downloaded = bool(
        short_name
        and (LOCAL_TTS_MODELS_DIR / short_name / "model.safetensors").is_file()
        and (LOCAL_TTS_MODELS_DIR / short_name / "speech_tokenizer" / "model.safetensors").is_file()
    )
    info = {
        "gpu_name": gpu_name,
        "vram_mb": vram_mb,
        "vram_gb": vram_gb,
        "tier": tier,
        "model_id": model_id,
        "can_local_clone": can_clone,
        "env_installed": env_installed,
        "model_downloaded": model_downloaded,
        "ready": bool(can_clone and env_installed),
        "tier_label": tier_label,
    }
    with _HW_LOCK:
        _HW_CACHE = info
    return dict(info)


def download_local_model(
    model_id: str = "",
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Download Qwen3-TTS weights from ModelScope (6-way Range concurrent + live progress bar & MB/s ETA)."""
    import concurrent.futures

    hw = detect_hardware_tier(force=True)
    repo = (model_id or hw.get("model_id") or "").strip()
    if not repo:
        raise RuntimeError("当前硬件未达到 0.6B-Base 最低显存要求（≥ 4 GB NVIDIA 显卡）")

    short_name = repo.split("/")[-1]
    dst = LOCAL_TTS_MODELS_DIR / short_name
    dst.mkdir(parents=True, exist_ok=True)

    r = httpx.get(
        f"https://www.modelscope.cn/api/v1/models/{repo}/repo/files",
        params={"Recursive": "True"},
        timeout=15.0,
    )
    r.raise_for_status()
    files = [f for f in (r.json().get("Data", {}).get("Files") or []) if f.get("Type") == "blob"]
    total_bytes = max(1, sum(int(f.get("Size") or 0) for f in files))
    done_bytes = 0
    t_start = time.perf_counter()

    for f in files:
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("已取消下载")
        rel_path = str(f["Path"])
        size = int(f.get("Size") or 0)
        target = dst / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and size > 0 and target.stat().st_size == size:
            done_bytes += size
            continue

        url = f"https://www.modelscope.cn/models/{repo}/resolve/master/{rel_path}"
        tmp = target.with_suffix(target.suffix + ".part")
        if size >= 64 * 1024 * 1024:
            n_parts = 6
            chunk = (size + n_parts - 1) // n_parts
            part_files = [dst / f".tmp_{rel_path.replace('/', '_')}.p{i}" for i in range(n_parts)]
            part_done = [0] * n_parts

            def _dl_part(i: int) -> None:
                s = i * chunk
                e = min(size - 1, (i + 1) * chunk - 1)
                if s > e:
                    return
                pf = part_files[i]
                cur = pf.stat().st_size if pf.is_file() else 0
                part_done[i] = cur
                if s + cur > e:
                    return
                headers = {"Range": f"bytes={s + cur}-{e}"}
                with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=60.0) as resp:
                    resp.raise_for_status()
                    with open(pf, "ab") as fp:
                        for b in resp.iter_bytes(262144):
                            if cancel_event and cancel_event.is_set():
                                return
                            fp.write(b)
                            part_done[i] += len(b)

            with concurrent.futures.ThreadPoolExecutor(max_workers=n_parts) as ex:
                futs = [ex.submit(_dl_part, i) for i in range(n_parts)]
                while any(not fut.done() for fut in futs):
                    time.sleep(0.8)
                    cur_tot = done_bytes + sum(part_done)
                    elapsed = max(0.1, time.perf_counter() - t_start)
                    bps = cur_tot / elapsed
                    spd_mb = bps / 1048576.0
                    pct = min(99, int(cur_tot / total_bytes * 100))
                    eta = max(0, int((total_bytes - cur_tot) / max(1.0, bps)))
                    if progress_cb:
                        progress_cb(
                            pct,
                            f"ModelScope 6路并发下载 {short_name} · {cur_tot/1048576:.0f}/{total_bytes/1048576:.0f} MB · {spd_mb:.1f} MB/s · 预计剩余 {eta}s",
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
            with httpx.stream("GET", url, follow_redirects=True, timeout=30.0) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as fp:
                    for b in resp.iter_bytes(65536):
                        fp.write(b)
            tmp.replace(target)
            done_bytes += size

    detect_hardware_tier(force=True)
    if progress_cb:
        progress_cb(100, f"{short_name} 下载完成（{total_bytes/1048576:.0f} MB）")
    return {"ok": True, "model_id": repo, "path": str(dst), "total_mb": round(total_bytes / 1048576.0, 1)}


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


def find_baked_audio(text: str, lang: str, line_id: int | str | None = None) -> tuple[bytes, str] | None:
    """Instant 0ms lookup in static voice pack OR dynamic baked pool (zero GPU wake-up!)."""
    lang_k = "ja" if str(lang or "").lower().startswith("ja") else "zh"

    # 1. Exact static line_id match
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

        # 3. Match dynamic/AI pre-baked audio by content hash
        h = text_audio_hash(cleaned, lang_k)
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
    """Count baked static & dynamic clips via fast single-pass os.scandir(), cached for 5s."""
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

    def _count_dynamic(lang_k: str) -> int:
        d = VOICE_PACK_DIR / "dynamic" / lang_k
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
                        found.add(name[:-4])
        except OSError:
            pass
        return len(found)

    stats = {
        "static_total": total_static,
        "static_zh_baked": _count_static("zh"),
        "static_ja_baked": _count_static("ja"),
        "dynamic_zh_baked": _count_dynamic("zh"),
        "dynamic_ja_baked": _count_dynamic("ja"),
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
    """Start the isolated GPU worker subprocess lazily ONLY if hardware >= 0.6B-Base and venv exists."""
    hw = detect_hardware_tier()
    if not hw["ready"]:
        return False
    if _worker_health(2.5) or _is_worker_port_open(0.5):
        return True

    with _WORKER_LOCK:
        if _worker_health(2.5) or _is_worker_port_open(0.5):
            return True
        global _WORKER_PROC
        if _WORKER_PROC is not None and _WORKER_PROC.poll() is None:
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
        except Exception:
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
    global _WORKER_PROC
    _invalidate_worker_health_cache()
    try:
        _get_worker_http_client().post(f"{WORKER_URL}/shutdown", timeout=2.0)
    except Exception:
        pass
    with _WORKER_LOCK:
        proc = _WORKER_PROC
        _WORKER_PROC = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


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
        with self._lock:
            for item in lines:
                if item and ((item.get("zh") or "").strip() or (item.get("ja") or "").strip()):
                    self._pending_ai_queue.append(item)
            self._pending_ai_queue = self._pending_ai_queue[-24:]

    def get_ready_dynamic_pool(self, lang: str) -> list[dict[str, Any]]:
        """Return pre-baked personalized dynamic library & AI lines whose audio already exists on disk (0ms playback!)."""
        lang_k = "ja" if str(lang).lower().startswith("ja") else "zh"
        if not DYNAMIC_POOL_PATH.is_file():
            return []
        try:
            data = json.loads(DYNAMIC_POOL_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                return []
            ready: list[dict[str, Any]] = []
            for item in data:
                txt = (item.get(lang_k) or "").strip()
                if not txt:
                    continue
                h = text_audio_hash(txt, lang_k)
                if any(_dynamic_audio_path(h, lang_k, e).is_file() for e in (".ogg", ".wav")):
                    ready.append(item)
            return ready
        except Exception:
            return []

    def _save_dynamic_pool_entry(self, item: dict[str, Any]) -> None:
        with self._lock:
            cur: list[dict[str, Any]] = []
            if DYNAMIC_POOL_PATH.is_file():
                try:
                    raw = json.loads(DYNAMIC_POOL_PATH.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        cur = raw
                except Exception:
                    cur = []
            zh = (item.get("zh") or "").strip()
            ja = (item.get("ja") or "").strip()
            if not zh and not ja:
                return
            dup = any(
                (zh and (x.get("zh") or "").strip() == zh)
                or (not zh and ja and (x.get("ja") or "").strip() == ja)
                for x in cur
            )
            if not dup:
                cur.append(item)
            # Keep up to 160 personalized baked dynamic lines cleanly
            if len(cur) > 160:
                cur = cur[-160:]
            DYNAMIC_POOL_PATH.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")

    def _materialize_dynamic_candidates(self, limit: int = 36) -> list[dict[str, Any]]:
        """Fill dynamic templates with user's REAL library data (backlog gems, favorites, unfinished, retro)."""
        ctx = rinne_persona.get_library_context()
        if int(ctx.get("count") or 0) < 1:
            return []
        templates = get_dynamic_template_lines()
        if not templates:
            return []

        recents = ctx.get("recent_games") or ctx.get("favorites") or []
        backlogs = ctx.get("backlog_gems") or recents
        unfins = ctx.get("unfinished") or recents
        favs = ctx.get("favorites") or recents
        retros = ctx.get("retro_gems") or backlogs
        plats = ctx.get("platforms") or ["PC"]
        genres = ctx.get("top_genres") or ["角色扮演"]

        def _fmt(s: str, i: int) -> str:
            g_rec = recents[i % len(recents)] if recents else {"name": "心爱的游戏", "platform": "PC"}
            g_back = backlogs[i % len(backlogs)] if backlogs else g_rec
            g_unf = unfins[i % len(unfins)] if unfins else g_rec
            g_fav = favs[i % len(favs)] if favs else g_rec
            g_ret = retros[i % len(retros)] if retros else g_back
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

        out: list[dict[str, Any]] = []
        for idx, tpl in enumerate(templates[:limit]):
            zh = _fmt(tpl["zh"], idx)
            ja = _fmt(tpl["ja"], idx)
            out.append({
                "id": f"dyn_{tpl['id']}_{idx}",
                "zh": zh,
                "ja": ja,
                "mood": tpl["mood"],
                "cat": tpl["cat"],
                "dynamic_baked": True,
            })
        return out

    def _can_bake_now(self, require_idle: bool = False) -> tuple[bool, str]:
        if self._stop_event.is_set():
            return False, "stopped"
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
        extra_ui_clips = [
            ("ui_audition", "窗外的雪落得真安静……手冷了吧？过来让我给你暖暖。", "外の雪、すごく静かだね……手、冷たくない？こっちにおいで、温めてあげる。"),
            ("ui_awaken", "哼哼……你居然真的穿越风雪，推开了这扇藏在角落的雪窗呀。初次见面，我是凛音。", "ふふ……本当に雪を越えて、この秘密の窓を開けてくれたんだね。はじめまして、凛音だよ。"),
            ("ui_lang_ja", "好呀，接下来就用日语陪你聊吧。", "うん、ここからは日本語でお話ししようね。"),
            ("ui_lang_zh", "切回普通话了，这样听起来还习惯吗？", "中国語に戻したよ、こっちのほうが馴染むかな？"),
            ("ui_back", "欢迎回到雪窗边。", "雪窓へおかえりなさい。"),
        ]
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
                    if any(_dynamic_audio_path(h, lang_k, e).is_file() for e in (".ogg", ".wav")):
                        continue
                    if _tag == "ui_audition" and lang_k == "ja" and get_reference_audio_path().is_file():
                        continue
                    wav = synthesize_via_local_clone(u_txt, lang_k, seed=None)
                    if wav:
                        comp, ext = _wav_bytes_to_ogg_opus(wav)
                        _dynamic_audio_path(h, lang_k, ext).write_bytes(comp)
                        if _tag == "ui_audition" and lang_k == "zh":
                            try:
                                (WEB_DIR / "mascots" / f"rinne_cool_muse_audition_zh{ext}").write_bytes(comp)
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
                    if any(_static_audio_path(lid, lang_k, e).is_file() for e in (".ogg", ".wav")):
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
                            _static_audio_path(lid, lang_k, ext).write_bytes(comp)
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
                                _static_audio_path(lid, lang_k, ext).write_bytes(comp)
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
    ) -> dict[str, Any]:
        """Pre-render personalized dynamic library lines + queued AI lines asynchronously."""
        ok, reason = self._can_bake_now(require_idle=require_idle)
        if not ok:
            return {"ok": False, "skipped_reason": reason, "baked_now": 0}

        target_langs = [l for l in (langs or ["zh", "ja"]) if l in ("zh", "ja")]
        with self._lock:
            ai_items = list(self._pending_ai_queue)
            self._pending_ai_queue.clear()

        candidates = ai_items + self._materialize_dynamic_candidates(limit=45)
        baked_now = 0
        self._state["baking_dynamic"] = True
        try:
            for idx, item in enumerate(candidates):
                if baked_now >= max_new:
                    break
                if (cancel_event and cancel_event.is_set()) or self._stop_event.is_set():
                    break
                ok_now, _ = self._can_bake_now(require_idle=require_idle)
                if not ok_now:
                    if self._pause_for_game.is_set() or self._is_game_running_fn():
                        unload_worker_vram()
                    break

                any_ready = False
                for lang_k in target_langs:
                    txt = (item.get(lang_k) or "").strip()
                    if not txt:
                        continue
                    h = text_audio_hash(txt, lang_k)
                    if any(_dynamic_audio_path(h, lang_k, e).is_file() for e in (".ogg", ".wav")):
                        any_ready = True
                        continue
                    wav = synthesize_via_local_clone(txt, lang_k, seed=None)
                    if wav:
                        comp, ext = _wav_bytes_to_ogg_opus(wav)
                        _dynamic_audio_path(h, lang_k, ext).write_bytes(comp)
                        baked_now += 1
                        any_ready = True
                        if progress_cb:
                            pct = min(99, int((baked_now / max(1, max_new)) * 100))
                            progress_cb(pct, f"正在为你游戏库生成专属语音 {baked_now}/{max_new} · {txt[:22]}...")
                if any_ready:
                    self._save_dynamic_pool_entry(item)
        finally:
            self._state["baking_dynamic"] = False
            invalidate_voice_pack_stats()
            if require_idle:
                unload_worker_vram()

        return {"ok": True, "baked_now": baked_now, "stats": get_voice_pack_stats(force=True)}

    def _idle_loop(self) -> None:
        """Quiet background scheduler: only wakes when Windows is idle (>= 90s), no game running, and GPU >= 0.6B."""
        time.sleep(25.0)
        while not self._stop_event.is_set():
            try:
                settings = db.get_all_settings()
                auto_idle = bool(settings.get("rinne_idle_bake_enabled", True))
                if (
                    auto_idle
                    and not self._state["baking_static"]
                    and not self._state["baking_dynamic"]
                    and detect_hardware_tier()["ready"]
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
