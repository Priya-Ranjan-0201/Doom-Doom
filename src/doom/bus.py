"""In-process timestamped event bus for DOOM DOOM pipeline tracing and timing."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

REQUIRED_STAGES: tuple[str, ...] = (
    "speech_end",
    "endpoint_detected",
    "text_final",
    "route_decided",
    "model_first_token",
    "action_start",
    "action_done",
    "first_spoken_sound",
)


@dataclass(frozen=True)
class BusEvent:
    kind: str
    t_mono: float
    trace_id: str = ""
    data: dict[str, Any] = field(default_factory=dict)


class StageTrace:
    """Tracks monotonic timestamps across one command's pipeline stages."""

    def __init__(self, trace_id: str | None = None, bus: "EventBus | None" = None, **meta: Any) -> None:
        self.trace_id = trace_id or uuid.uuid4().hex[:12]
        self.bus = bus
        self.meta: dict[str, Any] = dict(meta)
        self.stamps: dict[str, float] = {}

    def mark(self, stage: str, *, t_mono: float | None = None, **data: Any) -> float:
        ts = time.perf_counter() if t_mono is None else float(t_mono)
        self.stamps[stage] = ts
        if self.bus is not None:
            payload = dict(self.meta)
            payload.update(data)
            self.bus.publish(stage, trace_id=self.trace_id, t_mono=ts, **payload)
        return ts

    def delta_ms(self, start_stage: str, end_stage: str) -> float | None:
        t0 = self.stamps.get(start_stage)
        t1 = self.stamps.get(end_stage)
        if t0 is None or t1 is None:
            return None
        return max(0.0, (t1 - t0) * 1000.0)

    def stage_deltas_ms(self) -> dict[str, float | None]:
        """Return step-to-step and total millisecond deltas for the 8 required stages."""
        return {
            "endpoint_ms": self.delta_ms("speech_end", "endpoint_detected"),
            "stt_ms": self.delta_ms("endpoint_detected", "text_final"),
            "route_ms": self.delta_ms("text_final", "route_decided"),
            "model_ms": self.delta_ms("route_decided", "model_first_token"),
            "action_dispatch_ms": self.delta_ms("route_decided", "action_start"),
            "action_exec_ms": self.delta_ms("action_start", "action_done"),
            "speak_ms": self.delta_ms("action_done", "first_spoken_sound"),
            "speech_to_action_ms": self.delta_ms("speech_end", "action_start"),
            "text_to_action_ms": self.delta_ms("text_final", "action_start"),
            "total_ms": self.delta_ms("speech_end", "first_spoken_sound"),
        }


Subscriber = Callable[[BusEvent], None]


class EventBus:
    """Thread-safe in-process pub/sub event bus with bounded ring history."""

    def __init__(self, maxlen: int = 512) -> None:
        self._lock = threading.Lock()
        self._history: deque[BusEvent] = deque(maxlen=max(16, int(maxlen)))
        self._subs: dict[str, list[Subscriber]] = {}

    def subscribe(self, kind: str, callback: Subscriber) -> Callable[[], None]:
        """Subscribe to a specific event kind (or '*' for all). Returns unsubscribe fn."""
        with self._lock:
            self._subs.setdefault(kind, []).append(callback)

        def _unsub() -> None:
            with self._lock:
                lst = self._subs.get(kind)
                if lst and callback in lst:
                    lst.remove(callback)

        return _unsub

    def publish(self, kind: str, *, trace_id: str = "", t_mono: float | None = None, **data: Any) -> BusEvent:
        ev = BusEvent(
            kind=kind,
            t_mono=time.perf_counter() if t_mono is None else float(t_mono),
            trace_id=trace_id,
            data=dict(data),
        )
        with self._lock:
            self._history.append(ev)
            targets = list(self._subs.get(kind, ())) + list(self._subs.get("*", ()))
        for cb in targets:
            try:
                cb(ev)
            except Exception:
                # Never break hot-path callers due to an observer callback error.
                pass
        return ev

    def recent(self, kind: str | None = None, limit: int = 50) -> list[BusEvent]:
        with self._lock:
            items = list(self._history)
        if kind is not None:
            items = [e for e in items if e.kind == kind]
        return items[-max(1, int(limit)) :]

    def start_trace(self, trace_id: str | None = None, **meta: Any) -> StageTrace:
        return StageTrace(trace_id=trace_id, bus=self, **meta)

    def clear(self) -> None:
        with self._lock:
            self._history.clear()


GLOBAL_EVENT_BUS = EventBus()
