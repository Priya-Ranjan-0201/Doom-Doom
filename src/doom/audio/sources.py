"""Audio sources yielding mono PCM16 chunks: WAV files (real-time paced or
fast) and the live microphone (optional `voice` extra)."""

from __future__ import annotations

import array
import asyncio
import os
import wave
from pathlib import Path
from typing import AsyncIterator

CHUNK_MS = 30


def read_wav(path: str | Path) -> tuple[bytes, int]:
    """Return (mono PCM16LE bytes, sample_rate). Reject incomplete frames before transcription."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("only 16-bit PCM WAV is supported")
        rate = w.getframerate()
        ch = w.getnchannels()
        frames = w.getnframes()
        data = w.readframes(frames)
        if len(data) != frames * ch * 2:
            raise ValueError("truncated PCM WAV: audio ends before the declared frame count")
        # getnframes() rounds down. A further read stays inside the WAV data chunk.
        if w.readframes(1):
            raise ValueError("truncated PCM WAV: incomplete final frame")
    if ch == 1:
        return data, rate
    samples = array.array("h")
    samples.frombytes(data)
    mono = array.array("h", (sum(samples[i : i + ch]) // ch for i in range(0, len(samples), ch)))
    return mono.tobytes(), rate


def write_wav(path: str | Path, pcm: bytes, rate: int) -> None:
    if rate <= 0:
        raise ValueError("WAV sample rate must be positive")
    if len(pcm) % 2:
        raise ValueError("PCM16 audio must contain whole samples")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def resample(pcm: bytes, src: int, dst: int) -> bytes:
    """Linear resampling of mono PCM16, good enough for speech."""
    if src == dst:
        return pcm
    s = array.array("h")
    s.frombytes(pcm)
    n = int(len(s) * dst / src)
    if src > dst > 0 and src % dst == 0:
        # Every output lands on an input sample. Keep the same floor length.
        step = src // dst
        return s[: n * step : step].tobytes()
    out = array.array("h", [0]) * n
    if 2 * src == 3 * dst:
        # 24 kHz to 16 kHz: each triple yields its first sample and the midpoint
        # of the other two. A trailing pair contributes only its first sample.
        out[::2] = s[:-1:3]
        for i, a, b in zip(range(1, n, 2), s[1::3], s[2::3]):
            out[i] = int((a + b) / 2)  # truncate toward zero, including negative halves
        return out.tobytes()
    for i in range(n):
        pos = i * src / dst
        j = int(pos)
        frac = pos - j
        a = s[j] if j < len(s) else 0
        b = s[j + 1] if j + 1 < len(s) else a
        out[i] = int(a + (b - a) * frac)
    return out.tobytes()


async def wav_chunks(
    path: str | Path, realtime: bool = True, chunk_ms: int = CHUNK_MS
) -> AsyncIterator[tuple[bytes, int]]:
    # PowerShell can pass ~ through to --voice-file. Keep explicit ./~/ paths literal.
    source = Path(path).expanduser() if str(path).startswith(("~/", "~" + os.sep)) else path
    try:
        pcm, rate = read_wav(source)
    except OSError as exc:
        # Keep the user's spelling in errors so a profile name cannot break redirected output.
        if exc.filename == str(source):
            exc.filename = str(path)
        raise
    step = rate * chunk_ms // 1000 * 2
    for i in range(0, len(pcm), step):
        if realtime:
            await asyncio.sleep(chunk_ms / 1000)
        yield pcm[i : i + step], rate


def _resolve_device(sd, device: int | str | None) -> int | None:
    if device is None:
        env_dev = (os.environ.get("DOOM_MIC_DEVICE") or "").strip()
        if not env_dev or env_dev.lower().startswith("auto"):
            return None
        device = env_dev
    if isinstance(device, int):
        return device
    if str(device).strip().lower().startswith("auto"):
        return None
    if str(device).isdigit():
        return int(device)
    # Match "[index] Name" or substring cleanly (preferring DirectSound/WASAPI over lagging MME BT)
    m = __import__("re").match(r"^\[(\d+)\]", str(device).strip())
    if m:
        return int(m[1])
    needle = str(device).strip().lower()
    for idx, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0 and needle in str(d.get("name", "")).lower():
            return idx
    return None


def _is_directsound_or_safe(name: str, api: str) -> bool:
    if api == "Windows WDM-KS":
        return False
    # Bluetooth HFP devices on MME can hang OpenStream and on WASAPI throw -9992; DirectSound works cleanly.
    if "headset" in name.lower() and api in {"MME", "Windows WASAPI"}:
        return False
    return True


def list_input_devices() -> list[str]:
    """Return formatted UI options ['auto (Best Active Mic)', '[idx] Device Name (HostAPI)', ...]."""
    out = ["auto (Best Active Mic)"]
    try:
        import sounddevice as sd

        apis = sd.query_hostapis()
        seen: set[str] = set()
        for idx, d in enumerate(sd.query_devices()):
            if int(d.get("max_input_channels", 0)) <= 0:
                continue
            name = str(d.get("name", "")).strip()
            api = str(apis[d["hostapi"]]["name"]) if d.get("hostapi") is not None else ""
            if not _is_directsound_or_safe(name, api):
                continue
            label = f"[{idx}] {name} ({api})"
            if label not in seen:
                seen.add(label)
                out.append(label)
    except Exception:
        pass
    return out


def _sample_peak(sd, dev_idx: int | None, duration_s: float = 0.2) -> tuple[float, int, str]:
    import struct
    from .vad import rms_dbfs

    info = sd.query_devices(dev_idx, kind="input")
    sr = int(info.get("default_samplerate") or 16000)
    frames = max(160, int(sr * duration_s))
    rec = sd.rec(frames, samplerate=sr, channels=1, dtype="int16", device=dev_idx)
    sd.wait()
    pcm = rec.tobytes()
    samples = struct.unpack(f"<{len(pcm)//2}h", pcm) if pcm else (0,)
    peak = max((abs(s) for s in samples), default=0)
    return rms_dbfs(pcm), peak, str(info.get("name", "Default Mic"))


_CACHED_LIVE_DEV: tuple[int | None, str] | None = None


def auto_select_live_device(sd, *, force_refresh: bool = False) -> tuple[int | None, str]:
    """Return cached active mic quickly, else default mic, else DirectSound active mic."""
    global _CACHED_LIVE_DEV
    if not force_refresh and _CACHED_LIVE_DEV is not None:
        c_idx, c_name = _CACHED_LIVE_DEV
        try:
            _db0, peak0, _ = _sample_peak(sd, c_idx, duration_s=0.06)
            if peak0 > 4:
                return c_idx, c_name
        except Exception:
            _CACHED_LIVE_DEV = None
    try:
        _db, peak, name = _sample_peak(sd, None, duration_s=0.14)
        if peak > 4:
            _CACHED_LIVE_DEV = (None, name)
            return None, name
    except Exception:
        name = "Default Mic"
    try:
        apis = sd.query_hostapis()
        for idx, d in enumerate(sd.query_devices()):
            if int(d.get("max_input_channels", 0)) <= 0:
                continue
            dname = str(d.get("name", "")).strip()
            api = str(apis[d["hostapi"]]["name"]) if d.get("hostapi") is not None else ""
            if api != "Windows DirectSound" or "primary sound capture" in dname.lower():
                continue
            try:
                _db2, peak2, real_name = _sample_peak(sd, idx, duration_s=0.16)
                if peak2 > 4:
                    sel = (idx, f"[{idx}] {real_name}")
                    _CACHED_LIVE_DEV = sel
                    return sel
            except Exception:
                continue
    except Exception:
        pass
    return None, name


def probe_mic_level(device: int | str | None = None, duration_s: float = 0.6) -> tuple[float, int, str]:
    """Sample microphone briefly and return (dbfs, peak, device_name)."""
    import sounddevice as sd

    dev_idx = _resolve_device(sd, device)
    if dev_idx is None and (device is None or str(device).startswith("auto")):
        dev_idx, _ = auto_select_live_device(sd)
    return _sample_peak(sd, dev_idx, duration_s=duration_s)


async def mic_chunks(
    rate: int = 16000,
    chunk_ms: int = CHUNK_MS,
    device: int | str | None = None,
    on_silent_mic=None,
    on_device_selected=None,
) -> AsyncIterator[tuple[bytes, int]]:
    """Live microphone via sounddevice (pip install 'doom[voice]')."""
    try:
        import sounddevice as sd
    except ImportError as exc:  # pragma: no cover - optional
        raise RuntimeError("live mic needs the voice extra: pip install 'doom[voice]'") from exc
    import struct
    from .vad import rms_dbfs

    dev_idx = _resolve_device(sd, device)
    dev_label = "Default Mic"
    if dev_idx is None:
        dev_idx, dev_label = await asyncio.to_thread(auto_select_live_device, sd)
    else:
        try:
            dev_label = str(sd.query_devices(dev_idx, kind="input").get("name", dev_idx))
        except Exception:
            dev_label = str(dev_idx)
    if on_device_selected is not None:
        on_device_selected(dev_label)
    hw_rate = rate
    try:
        sd.check_input_settings(device=dev_idx, samplerate=rate, channels=1, dtype="int16")
    except Exception:
        info = sd.query_devices(dev_idx, kind="input")
        hw_rate = int(info.get("default_samplerate") or 48000)

    loop = asyncio.get_running_loop()
    q: asyncio.Queue[bytes] = asyncio.Queue()

    def cb(indata, frames, t, status):  # pragma: no cover - needs hardware
        loop.call_soon_threadsafe(q.put_nowait, bytes(indata))

    blocksize = hw_rate * chunk_ms // 1000
    silent_chunks = 0
    warned_silent = False
    with sd.RawInputStream(
        samplerate=hw_rate,
        channels=1,
        dtype="int16",
        blocksize=blocksize,
        device=dev_idx,
        callback=cb,
    ):
        while True:
            raw = await q.get()
            pcm = resample(raw, hw_rate, rate) if hw_rate != rate else raw
            if on_silent_mic is not None and not warned_silent:
                samples = struct.unpack(f"<{len(pcm)//2}h", pcm) if pcm else (0,)
                peak = max((abs(s) for s in samples), default=0)
                if peak <= 4:
                    silent_chunks += 1
                    if silent_chunks >= 50:  # ~1.5 s of zeroed digital audio
                        warned_silent = True
                        on_silent_mic(rms_dbfs(pcm))
                else:
                    silent_chunks = 0
            yield pcm, rate
