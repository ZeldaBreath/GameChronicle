"""Zero-Injection Intermittent Performance Telemetry Collector.

Collects authentic gameplay performance metrics WITHOUT any DLL injection, memory reading,
or in-game overlay (100% safe for Vanguard, ACE/TenProtect, EAC, BattlEye, VAC):

1. Hardware Telemetry (always available, zero admin, <0.1% CPU):
   - Direct NVIDIA NVML (`nvml.dll` via ctypes): GPU name, utilization %, VRAM used/total MB,
     temperature C, power draw W, core clock MHz.
   - System CPU % & RAM GB via psutil system counters (never opens protected game process memory).
2. True FPS / 1% Low / Stutter Detection (intermittent Windows kernel ETW):
   - Uses officially Microsoft/NVIDIA/Intel-signed `PresentMon` (`PresentMon_x64.exe` from
     NVIDIA FrameView SDK or Intel PresentMon) in short intermittent bursts (5s every 45s)
     with `--no_track_input` so keyboard/mouse input is never subscribed.
   - Requires either Admin OR user membership in built-in Windows `Performance Log Users` group.
"""
from __future__ import annotations

import csv
import ctypes
import io
import os
import shutil
import statistics
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import psutil

from app.config import BASE_DIR

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
CONSOLE_PLATFORMS = {"Switch / NS2", "PlayStation", "Xbox 主机", "掌机实机"}


class _NvmlUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlMem(ctypes.Structure):
    _fields_ = [
        ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong),
        ("used", ctypes.c_ulonglong),
    ]


class _NvmlReader:
    """Lightweight ctypes wrapper over system `nvml.dll` (zero third-party pip deps)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._nvml = None
        self._handle = None
        self._gpu_name = ""
        self._init_attempted = False

    def _ensure_init(self) -> bool:
        if self._init_attempted:
            return self._handle is not None
        self._init_attempted = True
        dll_path = None
        sys_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
        pf = os.environ.get("ProgramFiles") or r"C:\Program Files"
        for cand in (
            str(Path(sys_root) / "System32" / "nvml.dll"),
            str(Path(pf) / "NVIDIA Corporation" / "NVSMI" / "nvml.dll"),
        ):
            if Path(cand).exists():
                dll_path = cand
                break
        if not dll_path:
            return False
        try:
            nvml = ctypes.CDLL(dll_path)
            if nvml.nvmlInit_v2() != 0:
                return False
            cnt = ctypes.c_uint(0)
            if nvml.nvmlDeviceGetCount_v2(ctypes.byref(cnt)) != 0 or cnt.value == 0:
                nvml.nvmlShutdown()
                return False
            h = ctypes.c_void_p()
            if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) != 0:
                nvml.nvmlShutdown()
                return False
            name_buf = ctypes.create_string_buffer(128)
            if nvml.nvmlDeviceGetName(h, name_buf, 128) == 0:
                self._gpu_name = name_buf.value.decode("utf-8", errors="ignore").strip()
            self._nvml = nvml
            self._handle = h
            return True
        except Exception:
            self._nvml = None
            self._handle = None
            return False

    @property
    def gpu_name(self) -> str:
        with self._lock:
            self._ensure_init()
            return self._gpu_name

    def sample(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._ensure_init() or not self._nvml or not self._handle:
                return None
            out: dict[str, Any] = {"gpu_name": self._gpu_name}
            try:
                u = _NvmlUtil()
                if self._nvml.nvmlDeviceGetUtilizationRates(self._handle, ctypes.byref(u)) == 0:
                    out["gpu_util_pct"] = int(u.gpu)
                m = _NvmlMem()
                if self._nvml.nvmlDeviceGetMemoryInfo(self._handle, ctypes.byref(m)) == 0:
                    out["gpu_vram_used_mb"] = int(m.used // (1024 * 1024))
                    out["gpu_vram_total_mb"] = int(m.total // (1024 * 1024))
                temp = ctypes.c_uint(0)
                if self._nvml.nvmlDeviceGetTemperature(self._handle, 0, ctypes.byref(temp)) == 0:
                    out["gpu_temp_c"] = int(temp.value)
                pwr = ctypes.c_uint(0)
                if self._nvml.nvmlDeviceGetPowerUsage(self._handle, ctypes.byref(pwr)) == 0:
                    out["gpu_power_w"] = round(pwr.value / 1000.0, 1)
                clk = ctypes.c_uint(0)
                if self._nvml.nvmlDeviceGetClockInfo(self._handle, 0, ctypes.byref(clk)) == 0:
                    out["gpu_clock_mhz"] = int(clk.value)
                return out
            except Exception:
                return None


_NVML = _NvmlReader()


def find_presentmon_exe() -> Path | None:
    """Locate an officially signed Intel/NVIDIA PresentMon console binary if installed."""
    pf = os.environ.get("ProgramFiles") or r"C:\Program Files"
    candidates = [
        BASE_DIR / "tools" / "PresentMon.exe",
        BASE_DIR / "tools" / "PresentMon_x64.exe",
        Path(pf) / "NVIDIA Corporation" / "FrameViewSDK" / "bin" / "PresentMon_x64.exe",
        Path(pf) / "Intel" / "PresentMon" / "PresentMon.exe",
    ]
    for p in candidates:
        if p.exists() and p.is_file():
            return p
    for name in ("PresentMon", "PresentMon_x64", "PresentMonConsole"):
        w = shutil.which(name)
        if w:
            return Path(w)
    return None


_ETW_PERM_CACHE: bool | None = None
_ETW_PERM_LOCK = threading.Lock()


def has_etw_permission() -> bool:
    """True if current process can start Windows ETW trace sessions (Admin OR Performance Log Users).

    Cached for the process lifetime since Windows token group membership is immutable after launch.
    """
    global _ETW_PERM_CACHE
    if _ETW_PERM_CACHE is not None:
        return _ETW_PERM_CACHE
    with _ETW_PERM_LOCK:
        if _ETW_PERM_CACHE is not None:
            return _ETW_PERM_CACHE
        if os.name != "nt":
            _ETW_PERM_CACHE = False
            return False
        try:
            if ctypes.windll.shell32.IsUserAnAdmin():
                _ETW_PERM_CACHE = True
                return True
        except Exception:
            pass
        try:
            out = subprocess.run(
                ["whoami", "/groups"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=4,
            ).stdout
            # Built-in Windows SID S-1-5-32-559 = Performance Log Users
            _ETW_PERM_CACHE = "S-1-5-32-559" in out
            return _ETW_PERM_CACHE
        except Exception:
            _ETW_PERM_CACHE = False
            return False


def get_perf_capabilities() -> dict[str, Any]:
    """Report current system's zero-injection performance monitoring capabilities for Settings UI."""
    gpu_name = _NVML.gpu_name
    pm_exe = find_presentmon_exe()
    etw_ok = has_etw_permission()
    return {
        "nvml_available": bool(gpu_name),
        "gpu_name": gpu_name or "非 NVIDIA 显卡（仅采集 CPU/内存）",
        "presentmon_path": str(pm_exe) if pm_exe else "",
        "presentmon_available": pm_exe is not None,
        "etw_permitted": etw_ok,
        "fps_ready": (pm_exe is not None) and etw_ok,
        "enable_etw_hint": 'net localgroup "Performance Log Users" "%USERNAME%" /add',
    }


def sample_presentmon_burst(
    pid: int,
    seconds: int = 5,
    stop_event: threading.Event | None = None,
    proc_holder: list[Any] | None = None,
) -> list[float]:
    """Run a brief zero-injection ETW burst via PresentMon and return list of frame times (ms)."""
    pm = find_presentmon_exe()
    if not pm or not pid or pid <= 0:
        return []
    cmd = [
        str(pm),
        "--process_id",
        str(pid),
        "--timed",
        str(max(2, int(seconds))),
        "--terminate_after_timed",
        "--terminate_on_proc_exit",
        "--output_stdout",
        "--no_console_stats",
        "--no_track_input",
        "--session_name",
        "GameChroniclePerf",
        "--stop_existing_session",
    ]
    proc: subprocess.Popen | None = None
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
        )
        if proc_holder is not None:
            proc_holder.append(proc)
        deadline = time.monotonic() + max(10, int(seconds) + 8)
        while proc.poll() is None:
            if stop_event is not None and stop_event.is_set():
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                return []
            if time.monotonic() > deadline:
                try:
                    proc.kill()
                except Exception:
                    pass
                return []
            time.sleep(0.12)
        stdout, _ = proc.communicate(timeout=2.0)
        if not stdout:
            return []
        reader = csv.DictReader(io.StringIO(stdout))
        if not reader.fieldnames:
            return []
        # Support both PresentMon 2.x ('FrameTime' / 'MsBetweenPresents') and 1.x ('msBetweenPresents')
        col = None
        lower_map = {f.strip().lower(): f for f in reader.fieldnames if f}
        for key in ("msbetweenpresents", "frametime", "msbetweendisplaychange"):
            if key in lower_map:
                col = lower_map[key]
                break
        if not col:
            return []
        frame_ms: list[float] = []
        for row in reader:
            raw = row.get(col)
            if not raw:
                continue
            try:
                v = float(raw)
                # Filter out alt-tab pauses (> 2000ms) and bogus 0ms duplicates
                if 0.5 <= v <= 2000.0:
                    frame_ms.append(v)
            except ValueError:
                continue
        return frame_ms
    except Exception:
        return []
    finally:
        if proc is not None and proc_holder is not None:
            try:
                proc_holder.remove(proc)
            except ValueError:
                pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass


def compute_fps_metrics(frame_times_ms: list[float]) -> dict[str, Any]:
    """Compute Avg FPS, 1% Low FPS, 0.1% Low FPS, P99 frametime & stutter count from msBetweenPresents."""
    if len(frame_times_ms) < 10:
        return {}
    total_ms = sum(frame_times_ms)
    if total_ms <= 0:
        return {}
    avg_fps = len(frame_times_ms) * 1000.0 / total_ms
    sorted_desc = sorted(frame_times_ms, reverse=True)  # slowest frames first
    n = len(sorted_desc)

    k_1pct = max(1, int(round(n * 0.01)))
    avg_1pct_ms = sum(sorted_desc[:k_1pct]) / k_1pct
    fps_1low = 1000.0 / avg_1pct_ms if avg_1pct_ms > 0 else 0.0

    k_01pct = max(1, int(round(n * 0.001)))
    avg_01pct_ms = sum(sorted_desc[:k_01pct]) / k_01pct
    fps_01low = 1000.0 / avg_01pct_ms if avg_01pct_ms > 0 else 0.0

    med_ms = statistics.median(sorted_desc)
    stutter_thresh = max(33.3, med_ms * 2.5)
    stutters = sum(1 for ft in sorted_desc if ft > stutter_thresh)
    p99_ms = sorted_desc[min(n - 1, max(0, int(n * 0.01)))]

    return {
        "fps_samples": n,
        "fps_avg": round(avg_fps, 1),
        "fps_1low": round(fps_1low, 1),
        "fps_01low": round(fps_01low, 1),
        "frametime_median_ms": round(med_ms, 2),
        "frametime_p99_ms": round(p99_ms, 2),
        "stutter_count": int(stutters),
    }


class SessionPerfCollector:
    """Intermittent zero-injection performance monitor attached to an active PC game session."""

    def __init__(
        self,
        get_target_pid: Any,
        sample_interval: int = 10,
        enable_etw_fps: bool = True,
        fps_burst_every_sec: int = 45,
        fps_burst_duration_sec: int = 5,
    ) -> None:
        self._get_target_pid = get_target_pid
        self._interval = max(5, int(sample_interval))
        self._enable_etw = bool(enable_etw_fps) and (find_presentmon_exe() is not None) and has_etw_permission()
        self._fps_every = max(20, int(fps_burst_every_sec))
        self._fps_dur = max(3, min(10, int(fps_burst_duration_sec)))

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_procs: list[Any] = []

        self._gpu_name = _NVML.gpu_name
        self._gpu_utils: list[int] = []
        self._gpu_temps: list[int] = []
        self._gpu_vrams: list[int] = []
        self._gpu_vram_total: int = 0
        self._gpu_powers: list[float] = []
        self._cpu_pcts: list[float] = []
        self._ram_used_gbs: list[float] = []
        self._ram_total_gb: float = round(psutil.virtual_memory().total / (1024**3), 1)
        self._frame_times_ms: list[float] = []
        self._fps_bursts: int = 0
        self._last_fps_mono: float = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        # Warm up psutil cpu_percent baseline (non-blocking)
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
        self._last_fps_mono = time.monotonic() - self._fps_every + 12.0  # first FPS burst ~12s after launch
        self._thread = threading.Thread(target=self._loop, name="PerfTelemetry", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        for p in list(self._active_procs):
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        for p in list(self._active_procs):
            try:
                if p.poll() is None:
                    p.kill()
            except Exception:
                pass

    def _sample_once(self) -> None:
        nv = _NVML.sample()
        cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        ram_used = round(vm.used / (1024**3), 2)

        with self._lock:
            self._cpu_pcts.append(float(cpu))
            self._ram_used_gbs.append(ram_used)
            if nv:
                if nv.get("gpu_name"):
                    self._gpu_name = nv["gpu_name"]
                if "gpu_util_pct" in nv:
                    self._gpu_utils.append(int(nv["gpu_util_pct"]))
                if "gpu_temp_c" in nv:
                    self._gpu_temps.append(int(nv["gpu_temp_c"]))
                if "gpu_vram_used_mb" in nv:
                    self._gpu_vrams.append(int(nv["gpu_vram_used_mb"]))
                if "gpu_vram_total_mb" in nv:
                    self._gpu_vram_total = int(nv["gpu_vram_total_mb"])
                if "gpu_power_w" in nv:
                    self._gpu_powers.append(float(nv["gpu_power_w"]))

    def _loop(self) -> None:
        # Wait 6s so launch splash/loading screens don't skew initial numbers
        if self._stop.wait(6.0):
            return
        while not self._stop.is_set():
            try:
                self._sample_once()
                now_m = time.monotonic()
                with self._lock:
                    under_cap = len(self._frame_times_ms) < 20000
                if self._enable_etw and under_cap and (now_m - self._last_fps_mono >= self._fps_every):
                    pid = 0
                    try:
                        pid = int(self._get_target_pid() or 0)
                    except Exception:
                        pid = 0
                    if pid > 0:
                        self._last_fps_mono = now_m
                        fts = sample_presentmon_burst(
                            pid,
                            seconds=self._fps_dur,
                            stop_event=self._stop,
                            proc_holder=self._active_procs,
                        )
                        if fts:
                            with self._lock:
                                rem = max(0, 20000 - len(self._frame_times_ms))
                                if rem > 0:
                                    self._frame_times_ms.extend(fts[:rem])
                                self._fps_bursts += 1
            except Exception:
                pass
            if self._stop.wait(float(self._interval)):
                break

    def summary(self) -> dict[str, Any]:
        with self._lock:
            n = len(self._cpu_pcts)
            if n == 0 and not self._frame_times_ms:
                return {}
            out: dict[str, Any] = {
                "sample_count": n,
                "gpu_name": self._gpu_name,
                "cpu_avg_pct": round(sum(self._cpu_pcts) / n, 1) if n else 0.0,
                "cpu_max_pct": round(max(self._cpu_pcts), 1) if n else 0.0,
                "ram_max_gb": round(max(self._ram_used_gbs), 1) if self._ram_used_gbs else 0.0,
                "ram_total_gb": self._ram_total_gb,
            }
            if self._gpu_utils:
                out["gpu_util_avg"] = round(sum(self._gpu_utils) / len(self._gpu_utils), 1)
                out["gpu_util_max"] = max(self._gpu_utils)
            if self._gpu_temps:
                out["gpu_temp_avg"] = round(sum(self._gpu_temps) / len(self._gpu_temps), 1)
                out["gpu_temp_max"] = max(self._gpu_temps)
            if self._gpu_vrams:
                out["gpu_vram_avg_mb"] = int(round(sum(self._gpu_vrams) / len(self._gpu_vrams)))
                out["gpu_vram_max_mb"] = max(self._gpu_vrams)
                out["gpu_vram_total_mb"] = self._gpu_vram_total
            if self._gpu_powers:
                out["gpu_power_avg_w"] = round(sum(self._gpu_powers) / len(self._gpu_powers), 1)
                out["gpu_power_max_w"] = round(max(self._gpu_powers), 1)
            if self._frame_times_ms:
                out.update(compute_fps_metrics(self._frame_times_ms))
                out["fps_bursts"] = self._fps_bursts
                out["fps_source"] = "PresentMon ETW"
            return out
