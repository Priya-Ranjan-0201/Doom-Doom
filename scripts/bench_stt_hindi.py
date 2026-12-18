"""Benchmark 3 Hindi-capable STT engines on Hinglish/English WAV samples."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from doom.audio.stt import make_stt
from doom.config import Config

SAMPLES = [
    ("open_youtube", "open youtube"),
    ("time_hinglish", "what time is it"),
    ("doom_stop", "doom stop"),
    ("scroll_down", "scroll down"),
]


def _synth_wav(text: str, out_path: Path) -> None:
    safe_txt = text.replace("'", "''")
    safe_path = str(out_path).replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
        f"$s.SetOutputToWaveFile('{safe_path}', $fmt); "
        f"$s.Speak('{safe_txt}'); "
        "$s.SetOutputToNull(); $s.Dispose()"
    )
    subprocess.check_call(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _load_pcm(wav_path: Path) -> tuple[bytes, int]:
    with wave.open(str(wav_path), "rb") as w:
        return w.readframes(w.getnframes()), w.getframerate()


async def main() -> None:
    cfg = Config()
    env_key = os.environ.get("GEMINI_API_KEY", "")
    engines = ["whisper:small", "faster-whisper:base"]
    if env_key:
        engines.append("gemini:gemini-3.1-flash-lite")

    with tempfile.TemporaryDirectory() as td:
        wavs: list[tuple[str, str, bytes, int]] = []
        for name, phrase in SAMPLES:
            p = Path(td) / f"{name}.wav"
            _synth_wav(phrase, p)
            pcm, rate = _load_pcm(p)
            wavs.append((name, phrase, pcm, rate))

        report: dict[str, list[dict]] = {}
        for spec in engines:
            stt = make_stt(spec, cfg)
            rows = []
            for name, phrase, pcm, rate in wavs:
                t0 = time.perf_counter()
                try:
                    got = await stt.transcribe(pcm, rate)
                except Exception as exc:
                    got = f"ERROR: {exc}"
                ms = round((time.perf_counter() - t0) * 1000, 1)
                rows.append({"sample": name, "expected": phrase, "got": got, "ms": ms})
            report[spec] = rows

    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
