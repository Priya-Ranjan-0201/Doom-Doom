"""Compare 3 Hindi/Hinglish/English STT engines on synthesized WAV samples with WER."""

from __future__ import annotations

import asyncio
import io
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from doom.audio.stt import make_stt
from doom.config import load_config

SAMPLES: list[tuple[str, str]] = [
    ("english", "open YouTube"),
    ("english", "what time is it"),
    ("english", "scroll down"),
    ("english", "doom doom stop"),
    ("hinglish", "open Google Chrome"),
    ("hinglish", "show my desktop"),
]


def _word_error_rate(ref: str, hyp: str) -> float:
    r = [w.strip(".,!?;:\"'").lower() for w in ref.split() if w.strip(".,!?;:\"'")]
    h = [w.strip(".,!?;:\"'").lower() for w in hyp.split() if w.strip(".,!?;:\"'")]
    if not r:
        return 0.0 if not h else 1.0
    dp = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev = dp[0]
        dp[0] = i
        for j, hw in enumerate(h, 1):
            cur = dp[j]
            cost = 0 if rw == hw else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[-1] / len(r)


def _synth_wav(text: str, out: Path) -> bytes:
    safe = text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
        "[System.Speech.AudioFormat.AudioChannel]::Mono); "
        f"$s.SetOutputToWaveFile('{str(out)}', $fmt); "
        f"$s.Speak('{safe}'); "
        "$s.SetOutputToNull(); $s.Dispose()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        check=True,
        capture_output=True,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return out.read_bytes()


async def main() -> int:
    if sys.platform != "win32":
        print("Windows SAPI synthesis required.")
        return 2
    cfg = load_config()
    wavs: list[tuple[str, str, bytes, int]] = []
    with tempfile.TemporaryDirectory() as td:
        for idx, (lang, text) in enumerate(SAMPLES):
            raw = _synth_wav(text, Path(td) / f"s{idx}.wav")
            with wave.open(io.BytesIO(raw), "rb") as wf:
                wavs.append((lang, text, wf.readframes(wf.getnframes()), wf.getframerate()))

    engines = ["faster-whisper:tiny", "faster-whisper:base", "whisper:small"]
    for spec in engines:
        try:
            stt = make_stt(spec, cfg)
            # Warmup once
            t0 = time.perf_counter()
            await stt.transcribe(wavs[0][2], wavs[0][3])
            cold_ms = (time.perf_counter() - t0) * 1000.0
            times: list[float] = []
            wers: list[float] = []
            for _lang, ref, pcm, rate in wavs:
                ts = time.perf_counter()
                hyp = await stt.transcribe(pcm, rate)
                times.append((time.perf_counter() - ts) * 1000.0)
                wers.append(_word_error_rate(ref, hyp))
            print(
                f"{spec:22s} cold={cold_ms:7.1f} ms  warm_p50={statistics.median(times):6.1f} ms  "
                f"mean_WER={statistics.fmean(wers)*100:5.1f}%"
            )
        except Exception as exc:
            print(f"{spec:22s} ERROR: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
