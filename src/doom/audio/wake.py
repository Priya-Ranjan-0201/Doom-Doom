"""Local wake-word detection ("DOOM DOOM" / "Open DOOM DOOM") and mic mute state."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from typing import Callable

from ..instant import normalize_hindi_commands
from .echo import GLOBAL_ECHO_GUARD
from .vad import EnergyVAD

_WAKE_PATTERNS = re.compile(
    r"\b(?:(?:hey|ok(?:ay)?|hi)\s+doom\s+doom|open\s+doom\s+doom|doom\s+doom\s+kholo|doom\s+doom)\b",
    re.I,
)
_STOP_PATTERNS = re.compile(
    r"\b(?:doom\s+doom\s+stop|doom\s+doom\s+ruko|stop\s+doom\s+doom|ruko\s+doom\s+doom|doom\s+stop|doom\s+ruko|band\s+karo)\b",
    re.I,
)


def match_wake_or_stop(transcript: str) -> str | None:
    """Return 'stop' or 'wake' if `transcript` contains a local trigger, else None."""
    raw = (transcript or "").strip()
    if not raw or GLOBAL_ECHO_GUARD.is_self_echo(raw):
        return None
    text = normalize_hindi_commands(raw)
    if _STOP_PATTERNS.search(text):
        return "stop"
    if _WAKE_PATTERNS.search(text):
        return "wake"
    return None


class WakeWordListener:
    """Lightweight background wake-word & barge-in monitor using EnergyVAD + local STT."""

    def __init__(
        self,
        stt,
        *,
        on_wake: Callable[[str], None] | None = None,
        on_stop: Callable[[], None] | None = None,
        vad_kwargs: dict | None = None,
    ) -> None:
        self.stt = stt
        self.on_wake = on_wake
        self.on_stop = on_stop
        self.vad_kwargs = vad_kwargs or {"hangover_ms": 280, "min_db": -60.0, "margin_db": 8.0, "max_utterance_s": 4.0}
        self._muted = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def muted(self) -> bool:
        return self._muted

    def set_muted(self, value: bool) -> None:
        self._muted = bool(value)

    def start(self) -> WakeWordListener:
        if self._thread is not None and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop_event.set()

    def _run_loop(self) -> None:
        asyncio.run(self._listen_async())

    async def _listen_async(self) -> None:
        from .sources import mic_chunks

        vad: EnergyVAD | None = None
        async for pcm, rate in mic_chunks():
            if self._stop_event.is_set():
                break
            if self._muted:
                await asyncio.sleep(0.05)
                continue
            if vad is None:
                vad = EnergyVAD(rate=rate, **self.vad_kwargs)
            for ev in vad.feed(pcm, emit_speech=False):
                if ev.kind == "end" and ev.pcm:
                    t0 = time.perf_counter()
                    try:
                        text = (await self.stt.transcribe(ev.pcm, rate)).strip()
                    except Exception:
                        continue
                    kind = match_wake_or_stop(text)
                    if kind == "stop" and self.on_stop is not None:
                        self.on_stop()
                    elif kind == "wake" and self.on_wake is not None:
                        _ = (time.perf_counter() - t0) * 1000
                        self.on_wake(text)
