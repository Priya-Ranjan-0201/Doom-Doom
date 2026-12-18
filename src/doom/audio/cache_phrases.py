"""Instant (< 100 ms) wake chime & pre-cached spoken confirmation WAV phrases (M6)."""

from __future__ import annotations

import math
import struct
import subprocess
import sys
import wave
from pathlib import Path

CACHE_DIR = Path.home() / ".doom" / "phrase_cache"
DEFAULT_PHRASES: dict[str, str] = {
    "done": "Done.",
    "stopped": "Stopped.",
    "ok": "Okay.",
}


def generate_chime_wav(out_path: Path, *, freq_hz: float = 880.0, duration_ms: int = 65, rate: int = 16_000) -> Path:
    """Write a gentle sine ack chime WAV so wake feedback plays in < 100 ms with zero TTS cost."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(1, int(rate * duration_ms / 1000))
    frames = bytearray()
    for i in range(n_samples):
        env = math.sin(math.pi * i / n_samples)  # smooth fade-in/out (no click pop)
        sample = int(12000 * env * math.sin(2.0 * math.pi * freq_hz * i / rate))
        frames.extend(struct.pack("<h", max(-32768, min(32767, sample))))
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(frames))
    return out_path


def ensure_phrase_cache(cache_dir: Path | None = None) -> dict[str, Path]:
    """Ensure ack chime + core confirmation WAV files exist on disk."""
    cdir = cache_dir or CACHE_DIR
    cdir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    chime = cdir / "ack_tone.wav"
    if not chime.exists():
        generate_chime_wav(chime)
    paths["ack"] = chime

    if sys.platform == "win32":
        for key, text in DEFAULT_PHRASES.items():
            wav = cdir / f"{key}.wav"
            if not wav.exists():
                safe = text.replace("'", "''")
                ps = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$s.Rate = 2; "
                    f"$s.SetOutputToWaveFile('{str(wav)}'); "
                    f"$s.Speak('{safe}'); "
                    "$s.SetOutputToNull(); $s.Dispose()"
                )
                try:
                    subprocess.run(
                        ["powershell", "-NoProfile", "-Command", ps],
                        capture_output=True,
                        timeout=12,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except Exception:
                    continue
            if wav.exists() and wav.stat().st_size > 100:
                paths[key] = wav
    return paths


def play_cached_phrase(key: str, *, cache_dir: Path | None = None) -> bool:
    """Play a pre-cached WAV clip asynchronously (< 15 ms dispatch on Windows via winsound)."""
    cdir = cache_dir or CACHE_DIR
    filename = "ack_tone.wav" if key == "ack" else f"{key}.wav"
    wav = cdir / filename
    if not wav.exists():
        if key == "ack":
            generate_chime_wav(wav)
        else:
            return False
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        except Exception:
            return False
    return False
