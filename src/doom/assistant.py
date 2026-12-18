"""Section 8 assistant runtime: audit action log, background tasks, proactive offers, pattern learning."""

from __future__ import annotations

import json
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from .redact import redact
from .routines import RoutineStore


class AuditActionLog:
    """Append-only redacted action log (~/.doom/actions.jsonl)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (Path.home() / ".doom" / "actions.jsonl")
        self._lock = threading.Lock()

    def record(
        self,
        action: str,
        summary: str,
        *,
        level: str = "safe",
        permission: str = "",
        status: str = "ok",
        detail: str = "",
    ) -> dict[str, Any]:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "action": action,
            "summary": redact(summary),
            "level": level,
            "permission": permission,
            "status": status,
            "detail": redact(detail),
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line)
        return entry

    def tail(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, limit) :]
        out: list[dict[str, Any]] = []
        for ln in lines:
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
        return out


@dataclass
class BackgroundJob:
    id: str
    name: str
    status: str = "running"  # "running" | "done" | "failed" | "stopped"
    result: str = ""
    error: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0


class BackgroundTaskManager:
    """Runs long jobs in the background and notifies when finished; stops cleanly on DOOM DOOM stop."""

    def __init__(self, audit_log: AuditActionLog | None = None) -> None:
        self.audit_log = audit_log
        self._jobs: dict[str, BackgroundJob] = {}
        self._cancel_flags: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def submit(
        self,
        name: str,
        fn: Callable[[threading.Event], str],
        *,
        on_done: Callable[[BackgroundJob], None] | None = None,
    ) -> BackgroundJob:
        jid = uuid.uuid4().hex[:8]
        cancel_ev = threading.Event()
        job = BackgroundJob(id=jid, name=name, status="running", started_at=time.time())
        with self._lock:
            self._jobs[jid] = job
            self._cancel_flags[jid] = cancel_ev

        def _worker() -> None:
            try:
                res = fn(cancel_ev)
                job.status = "stopped" if cancel_ev.is_set() else "done"
                job.result = redact(str(res or ""))
            except Exception as exc:
                job.status = "failed"
                job.error = redact(str(exc))
            finally:
                job.finished_at = time.time()
                if self.audit_log is not None:
                    self.audit_log.record(
                        "background_job",
                        job.name,
                        status=job.status,
                        detail=job.result or job.error,
                    )
                if on_done is not None:
                    try:
                        on_done(job)
                    except Exception:
                        pass

        threading.Thread(target=_worker, daemon=True).start()
        return job

    def stop_all(self) -> int:
        count = 0
        with self._lock:
            for jid, ev in self._cancel_flags.items():
                if self._jobs[jid].status == "running":
                    ev.set()
                    self._jobs[jid].status = "stopped"
                    count += 1
        return count

    def list_jobs(self) -> list[BackgroundJob]:
        with self._lock:
            return list(self._jobs.values())


@dataclass(frozen=True)
class ProactiveOffer:
    kind: str  # "low_battery" | "meeting_soon" | "failed_download" | "routine_suggestion"
    message: str
    auto_executed: bool = False  # Always False: "Offer, do not act."


class ProactiveMonitor:
    """Observes helpful hints (low battery, meeting soon, failed download) and ONLY offers help."""

    def __init__(self, *, low_battery_pct: int = 20, downloads_dir: Path | None = None) -> None:
        self.low_battery_pct = low_battery_pct
        self.downloads_dir = downloads_dir or (Path.home() / "Downloads")

    @staticmethod
    def read_battery() -> tuple[int | None, bool | None]:
        """Return (percent, charging) on Windows or (None, None) elsewhere."""
        if sys.platform != "win32":
            return None, None
        import ctypes

        class SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_byte),
                ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte),
                ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_uint32),
                ("BatteryFullLifeTime", ctypes.c_uint32),
            ]

        sps = SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            pct = int(sps.BatteryLifePercent)
            if 0 <= pct <= 100:
                return pct, (sps.ACLineStatus == 1)
        return None, None

    def check(
        self,
        *,
        battery: tuple[int | None, bool | None] | None = None,
        events: Sequence[tuple[str, float]] = (),
        now: float | None = None,
    ) -> list[ProactiveOffer]:
        offers: list[ProactiveOffer] = []
        pct, charging = battery if battery is not None else self.read_battery()
        if pct is not None and pct <= self.low_battery_pct and charging is False:
            offers.append(
                ProactiveOffer(
                    kind="low_battery",
                    message=f"Battery is at {pct}% and unplugged. Would you like me to open power settings?",
                )
            )
        now_ts = time.time() if now is None else now
        for title, start_ts in events:
            delta_min = (start_ts - now_ts) / 60.0
            if 0 <= delta_min <= 15.0:
                offers.append(
                    ProactiveOffer(
                        kind="meeting_soon",
                        message=f"'{title}' starts in {int(round(delta_min))} min. Want me to open it?",
                    )
                )
        if self.downloads_dir.exists():
            stale = []
            for pat in ("*.crdownload", "*.part", "*.tmp"):
                stale.extend(self.downloads_dir.glob(pat))
            failed = [p for p in stale if (now_ts - p.stat().st_mtime) > 120]
            if failed:
                offers.append(
                    ProactiveOffer(
                        kind="failed_download",
                        message=f"'{failed[0].name}' looks stalled in Downloads. Want me to inspect your downloads?",
                    )
                )
        return offers


class PatternLearner:
    """Detects repeated commands/workflows (>= threshold) and offers to save them as routines."""

    def __init__(self, freq_path: Path | None = None, threshold: int = 3) -> None:
        self.freq_path = freq_path or (Path.home() / ".doom" / "pattern_counts.json")
        self.threshold = threshold

    def _load(self) -> dict[str, int]:
        if not self.freq_path.exists():
            return {}
        try:
            raw = json.loads(self.freq_path.read_text(encoding="utf-8"))
            return {str(k): int(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def _save(self, data: dict[str, int]) -> None:
        self.freq_path.parent.mkdir(parents=True, exist_ok=True)
        self.freq_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def observe(self, command: str, routine_store: RoutineStore | None = None) -> ProactiveOffer | None:
        norm = " ".join((command or "").strip().lower().split())
        if not norm:
            return None
        data = self._load()
        data[norm] = data.get(norm, 0) + 1
        self._save(data)
        if data[norm] == self.threshold:
            already = routine_store.get(norm) if routine_store is not None else None
            if already is None:
                return ProactiveOffer(
                    kind="routine_suggestion",
                    message=f"You run '{command.strip()}' often. Want me to save it as a routine?",
                )
        return None
