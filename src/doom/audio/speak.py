"""Non-blocking local text-to-speech for DOOM with barge-in & echo tracking.

Uses built-in OS speech synthesis at ₹0 / $0 cost:
- Windows: System.Speech.Synthesis via PowerShell (SAPI5)
- macOS: /usr/bin/say
- Linux: espeak-ng / espeak / spd-say
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading

from .echo import GLOBAL_ECHO_GUARD

_PROC_LOCK = threading.Lock()
_ACTIVE_PROC: subprocess.Popen[bytes] | None = None
_WIN_TTS_LOCK = threading.Lock()
_WIN_TTS_WORKER: subprocess.Popen[str] | None = None


def _ensure_win_tts() -> subprocess.Popen[str] | None:
    """Return a warm hidden Windows SAPI worker process, spawning it once on demand."""
    global _WIN_TTS_WORKER
    if sys.platform != "win32":
        return None
    with _WIN_TTS_LOCK:
        if _WIN_TTS_WORKER is not None and _WIN_TTS_WORKER.poll() is None:
            return _WIN_TTS_WORKER
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 2; "
            "Write-Output 'READY'; [Console]::Out.Flush(); "
            "while (($line = [Console]::In.ReadLine()) -ne $null) { "
            "  if ($line -eq '__QUIT__') { break }; "
            "  if ($line -eq '__STOP__') { $s.SpeakAsyncCancelAll(); continue }; "
            "  if ($line.StartsWith('SPEAK:')) { "
            "    $s.SpeakAsyncCancelAll(); "
            "    $null = $s.SpeakAsync($line.Substring(6)) "
            "  } "
            "}"
        )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
            )
            assert proc.stdout is not None
            if proc.stdout.readline().strip() == "READY":
                _WIN_TTS_WORKER = proc
                return proc
            proc.kill()
        except Exception:
            return None
    return None


def warm_tts() -> None:
    """Pre-warm the OS TTS engine in a background thread so replies start in < 20 ms."""
    if sys.platform == "win32":
        threading.Thread(target=_ensure_win_tts, daemon=True).start()


def close_tts() -> None:
    """Shut down any warm TTS worker process cleanly."""
    global _WIN_TTS_WORKER
    stop_speaking()
    with _WIN_TTS_LOCK:
        w = _WIN_TTS_WORKER
        _WIN_TTS_WORKER = None
        if w is not None and w.poll() is None:
            try:
                if w.stdin is not None:
                    w.stdin.write("__QUIT__\n")
                    w.stdin.flush()
                w.wait(timeout=0.5)
            except Exception:
                try:
                    w.kill()
                except Exception:
                    pass


import atexit
atexit.register(close_tts)


def stop_speaking() -> bool:
    """Immediately cancel active TTS playback (barge-in / DOOM stop).

    Returns True if an active speech process or utterance was interrupted.
    """
    global _ACTIVE_PROC
    stopped = False
    with _WIN_TTS_LOCK:
        w = _WIN_TTS_WORKER
        if w is not None and w.poll() is None and w.stdin is not None:
            try:
                w.stdin.write("__STOP__\n")
                w.stdin.flush()
                stopped = True
            except Exception:
                pass
    with _PROC_LOCK:
        proc = _ACTIVE_PROC
        _ACTIVE_PROC = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                stopped = True
            except Exception:
                pass
    GLOBAL_ECHO_GUARD.clear_speaking()
    return stopped


def speak_async(text: str) -> None:
    """Speak `text` asynchronously, canceling any prior utterance cleanly."""
    global _ACTIVE_PROC
    msg = " ".join((text or "").splitlines()).strip()
    if not msg:
        return
    if len(msg) > 280:
        msg = msg[:277] + "..."
    stop_speaking()
    GLOBAL_ECHO_GUARD.record_spoken(msg)
    try:
        if sys.platform == "win32":
            worker = _ensure_win_tts()
            if worker is not None and worker.stdin is not None:
                with _WIN_TTS_LOCK:
                    worker.stdin.write(f"SPEAK:{msg}\n")
                    worker.stdin.flush()
                return
            safe = msg.replace("'", "''")
            ps_cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 2; "
                f"$s.Speak('{safe}')"
            )
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            with _PROC_LOCK:
                _ACTIVE_PROC = proc
            return
        proc = None
        if sys.platform == "darwin":
            proc = subprocess.Popen(["say", msg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            for bin_name in ("espeak-ng", "espeak", "spd-say"):
                if shutil.which(bin_name):
                    proc = subprocess.Popen([bin_name, msg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    break
        if proc is not None:
            with _PROC_LOCK:
                _ACTIVE_PROC = proc
    except Exception:
        pass
