"""Hardware tier detection (low / medium / high) and idle big-model unload policy (M5)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class HardwareTier:
    tier: str  # low | medium | high
    cpu_count: int
    ram_gb: float
    has_gpu: bool
    recommended_stt: str
    recommended_local_model: str
    idle_unload_s: float


def _detect_ram_gb() -> float:
    try:
        if sys.platform == "win32":
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024**3), 1)
    except Exception:
        pass
    try:
        if hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return round((pages * page_size) / (1024**3), 1)
    except Exception:
        pass
    return 8.0


def _detect_cuda_gpu() -> bool:
    if not shutil.which("nvidia-smi"):
        return False
    try:
        proc = subprocess.run(
            ["nvidia-smi", "-L"],
            capture_output=True,
            timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except Exception:
        return False


def classify_tier(cpu_count: int, ram_gb: float, has_gpu: bool) -> HardwareTier:
    if has_gpu and ram_gb >= 15.0:
        return HardwareTier("high", cpu_count, ram_gb, True, "faster-whisper:base", "ollama:qwen2.5vl:7b", 600.0)
    if ram_gb >= 12.0 and cpu_count >= 6:
        return HardwareTier("medium", cpu_count, ram_gb, has_gpu, "faster-whisper:base", "ollama:qwen2.5vl:3b", 300.0)
    return HardwareTier("low", cpu_count, ram_gb, has_gpu, "faster-whisper:tiny", "gemini:gemini-3.1-flash-lite", 120.0)


def detect_hardware_tier() -> HardwareTier:
    return classify_tier(os.cpu_count() or 1, _detect_ram_gb(), _detect_cuda_gpu())


class IdleModelManager:
    """Tracks model idle times and unloads heavy models while keeping rules/wake hot."""

    def __init__(self, idle_unload_s: float = 300.0) -> None:
        self.idle_unload_s = max(1.0, float(idle_unload_s))
        self._lock = threading.Lock()
        self._last_used: dict[str, float] = {}
        self._unloaders: dict[str, Callable[[], None]] = {}

    def register(self, name: str, unload_fn: Callable[[], None]) -> None:
        with self._lock:
            self._unloaders[name] = unload_fn
            self._last_used[name] = time.monotonic()

    def touch(self, name: str, now: float | None = None) -> None:
        with self._lock:
            self._last_used[name] = time.monotonic() if now is None else float(now)

    def reap_idle(self, now: float | None = None) -> list[str]:
        ts = time.monotonic() if now is None else float(now)
        unloaded: list[str] = []
        with self._lock:
            for name, fn in list(self._unloaders.items()):
                last = self._last_used.get(name, ts)
                if (ts - last) >= self.idle_unload_s:
                    unloaded.append(name)
                    self._unloaders.pop(name, None)
                    self._last_used.pop(name, None)
                    try:
                        fn()
                    except Exception:
                        pass
        return unloaded
