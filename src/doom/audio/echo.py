"""Echo suppression and barge-in tracking so DOOM never obeys its own voice."""

from __future__ import annotations

import re
import threading
import time
from collections import deque

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def _tokens(text: str) -> list[str]:
    cleaned = _PUNCT.sub(" ", (text or "").lower()).split()
    return [t for t in cleaned if t]


class EchoGuard:
    """Tracks recent TTS playback to suppress acoustic self-echoes."""

    def __init__(self, tail_s: float = 0.45, memory_s: float = 8.0) -> None:
        self.tail_s = tail_s
        self.memory_s = memory_s
        self._lock = threading.Lock()
        self._speaking_until = 0.0
        self._recent: deque[tuple[float, str, set[str]]] = deque(maxlen=12)

    def record_spoken(self, text: str, est_duration_s: float | None = None) -> None:
        msg = (text or "").strip()
        if not msg:
            return
        words = _tokens(msg)
        if est_duration_s is None:
            # ~2.8 words/sec conservative speech rate + tail
            est_duration_s = max(0.8, len(words) / 2.8) + self.tail_s
        now = time.monotonic()
        with self._lock:
            self._speaking_until = max(self._speaking_until, now + est_duration_s)
            self._recent.append((now, msg.lower(), set(words)))

    def clear_speaking(self) -> None:
        with self._lock:
            self._speaking_until = 0.0

    def is_speaking(self) -> bool:
        with self._lock:
            return time.monotonic() < self._speaking_until

    def is_self_echo(self, transcript: str) -> bool:
        """True if `transcript` closely matches something DOOM recently spoke."""
        cand_tokens = _tokens(transcript)
        if not cand_tokens:
            return False
        cand_set = set(cand_tokens)
        cand_low = " ".join(cand_tokens)
        now = time.monotonic()
        with self._lock:
            active = now < self._speaking_until
            for ts, spoken_low, spoken_set in list(self._recent):
                if now - ts > self.memory_s:
                    continue
                if not spoken_set:
                    continue
                if cand_low in spoken_low or spoken_low in cand_low:
                    return True
                overlap = len(cand_set & spoken_set) / max(1, len(cand_set))
                if overlap >= (0.55 if active else 0.72):
                    return True
        return False


GLOBAL_ECHO_GUARD = EchoGuard()
