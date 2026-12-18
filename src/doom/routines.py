"""Smart features for DOOM DOOM: saved routines, timers/reminders/notes, undo, teach mode, Home Assistant."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .sysctrl import is_safe_user_path


@dataclass
class Routine:
    name: str
    commands: list[str]
    created_at: float = 0.0


class RoutineStore:
    """User-visible saved routines and Teach Mode recordings (~/.doom/routines.json)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (Path.home() / ".doom" / "routines.json")

    def _load(self) -> dict[str, Routine]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            return {
                k: Routine(name=str(v.get("name", k)), commands=list(v.get("commands", [])), created_at=float(v.get("created_at", 0.0)))
                for k, v in raw.items()
                if isinstance(v, dict)
            }
        except Exception:
            return {}

    def _save(self, data: dict[str, Routine]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: asdict(v) for k, v in data.items()}, indent=2), encoding="utf-8")

    def save(self, name: str, commands: list[str]) -> Routine:
        key = " ".join((name or "").lower().split())
        if not key or not commands:
            raise ValueError("routine needs a name and at least one command")
        data = self._load()
        r = Routine(name=name.strip(), commands=list(commands), created_at=time.time())
        data[key] = r
        self._save(data)
        return r

    def get(self, name: str) -> Routine | None:
        key = " ".join((name or "").lower().split())
        return self._load().get(key)

    def list_all(self) -> list[Routine]:
        return list(self._load().values())

    def delete(self, name: str) -> bool:
        key = " ".join((name or "").lower().split())
        data = self._load()
        if key not in data:
            return False
        del data[key]
        self._save(data)
        return True


class TeachRecorder:
    """Teach Mode: record safe user tasks once and save them as a named routine."""

    def __init__(self) -> None:
        self.recording_name: str | None = None
        self.steps: list[str] = []

    def start(self, name: str) -> None:
        cleaned = (name or "").strip()
        if not cleaned:
            raise ValueError("routine name cannot be empty")
        self.recording_name = cleaned
        self.steps = []

    def add_step(self, cmd_text: str) -> None:
        if self.recording_name is None:
            raise RuntimeError("TeachRecorder is not active")
        cleaned = (cmd_text or "").strip()
        if cleaned:
            self.steps.append(cleaned)

    def finish(self, store: RoutineStore) -> Routine:
        if self.recording_name is None:
            raise RuntimeError("TeachRecorder is not active")
        name = self.recording_name
        steps = list(self.steps)
        self.recording_name = None
        self.steps = []
        return store.save(name, steps)


@dataclass
class TimerItem:
    id: str
    label: str
    duration_s: float
    fire_at: float
    cancelled: bool = False
    fired: bool = False


class TimerManager:
    """In-process local timers and reminders with callback notification."""

    def __init__(self) -> None:
        self._timers: dict[str, TimerItem] = {}
        self._handles: dict[str, threading.Timer] = {}
        self._lock = threading.Lock()

    def set_timer(self, seconds: float, label: str = "Timer", on_fire: Callable[[TimerItem], None] | None = None) -> TimerItem:
        sec = max(0.05, float(seconds))
        tid = uuid.uuid4().hex[:8]
        item = TimerItem(id=tid, label=label.strip() or "Timer", duration_s=sec, fire_at=time.time() + sec)

        def _fire() -> None:
            with self._lock:
                if item.cancelled:
                    return
                item.fired = True
            if on_fire is not None:
                try:
                    on_fire(item)
                except Exception:
                    pass

        t = threading.Timer(sec, _fire)
        t.daemon = True
        with self._lock:
            self._timers[tid] = item
            self._handles[tid] = t
        t.start()
        return item

    def cancel(self, tid: str) -> bool:
        with self._lock:
            item = self._timers.get(tid)
            handle = self._handles.get(tid)
            if item is None:
                return False
            item.cancelled = True
            if handle is not None:
                handle.cancel()
            return True

    def active(self) -> list[TimerItem]:
        now = time.time()
        with self._lock:
            return [t for t in self._timers.values() if not t.cancelled and not t.fired and t.fire_at > now]


@dataclass
class UndoRecord:
    op: str  # "move" | "write"
    src: str
    dst: str = ""
    previous_text: str | None = None
    label: str = ""


class UndoStack:
    """Reversible undo stack for Careful file and text actions."""

    def __init__(self) -> None:
        self._items: list[UndoRecord] = []

    def push(self, rec: UndoRecord) -> None:
        self._items.append(rec)

    def can_undo(self) -> bool:
        return bool(self._items)

    def undo_last(self) -> tuple[bool, str]:
        if not self._items:
            return False, "nothing to undo"
        rec = self._items.pop()
        if rec.op == "move":
            src_p, dst_p = Path(rec.src), Path(rec.dst)
            if not is_safe_user_path(src_p) or not is_safe_user_path(dst_p):
                return False, "refused undo outside safe user directories"
            if not src_p.exists():
                return False, f"file missing for undo: {src_p}"
            dst_p.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src_p), str(dst_p))
            return True, f"restored {dst_p.name}"
        if rec.op == "write":
            p = Path(rec.src)
            if not is_safe_user_path(p):
                return False, "refused text undo outside safe user directories"
            if rec.previous_text is None:
                p.unlink(missing_ok=True)
                return True, f"removed newly created {p.name}"
            p.write_text(rec.previous_text, encoding="utf-8")
            return True, f"reverted {p.name}"
        return False, f"unsupported undo op: {rec.op}"


def call_home_assistant(
    domain: str,
    service: str,
    entity_id: str,
    *,
    base_url: str | None = None,
    token: str | None = None,
    timeout_s: float = 4.0,
) -> tuple[bool, str]:
    """Optional Home Assistant REST API call (off by default unless URL + token configured)."""
    url = (base_url or os.environ.get("HA_URL") or "").strip().rstrip("/")
    tok = (token or os.environ.get("HA_TOKEN") or "").strip()
    if not url or not tok:
        return False, "Home Assistant not configured (set HA_URL and HA_TOKEN)"
    if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        return False, "refused non-TLS Home Assistant URL"
    endpoint = f"{url}/api/services/{domain}/{service}"
    body = json.dumps({"entity_id": entity_id}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= resp.status < 300, f"HTTP {resp.status}"
    except Exception as exc:
        return False, f"Home Assistant request failed ({type(exc).__name__})"
