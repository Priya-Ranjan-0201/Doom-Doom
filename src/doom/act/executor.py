"""Executor: runs validated commands as OS input (live) or prints them (dry-run)."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Callable

from ..clock import SessionClock
from ..commands import ELEMENT_VERBS, Command
from ..safety.killswitch import KillSwitch
from ..types import Frame
from .events import HeldState, OSEvent, plan_events, release_all
from .mapping import Mapping

INPUT_VERBS = {"move", "click", "double", "drag", "scroll", "type", "press", "hold", "release", "wait"}


@dataclass
class ExecResult:
    command: Command
    events: list[OSEvent] = field(default_factory=list)
    posted_t: float | None = None  # session time the last OS event was posted
    # A remote client's own clock when it posted the input (its ack's `at`),
    # comparable with frames' `captured`; None for local input.
    posted_client_t: float | None = None
    injected: bool = False
    error: str | None = None
    opened_app: str | None = None


class Executor:
    def __init__(self, backend, clock: SessionClock, killswitch: KillSwitch | None = None, live: bool = False):
        self.backend = backend
        self.clock = clock
        self.killswitch = killswitch or KillSwitch()
        self.live = live
        self.user_event_count: Callable[[], int] | None = None
        self.held = HeldState()
        # Where the last posted pointer event went, and where the held mouse
        # button went down: release_all lets go there.
        self.pointer: tuple[float, float] | None = None
        self.pressed_at: tuple[float, float] | None = None

    async def execute(self, cmd: Command, frame: Frame | None) -> ExecResult:
        res = ExecResult(cmd)
        if cmd.verb in ELEMENT_VERBS:
            # Only a client that sent the element table can act on its ids.
            res.error = "element commands need a client with an element table"
            return res
        if cmd.verb == "open" and self.live:
            if not getattr(self, "allow_cli_open", False):
                res.error = "open needs the Doom app client"
                return res
            import os
            import subprocess
            import sys
            import webbrowser
            from pathlib import Path

            target = str(cmd.args.get("text", "")).strip()
            if not target:
                res.error = "open target is empty"
                return res
            try:
                if target.lower().startswith(("http://", "https://", "mailto:")):
                    webbrowser.open(target)
                elif target.lower() in {"doom", "doom doom", "doom.exe"} and sys.platform == "win32":
                    installed = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Doom" / "Doom.exe"
                    if installed.exists():
                        subprocess.Popen([str(installed)])
                    else:
                        subprocess.Popen([sys.executable, "-m", "doom", "app"])
                elif sys.platform == "win32":
                    import shutil

                    from ..cache import GLOBAL_APP_CACHE

                    _win_aliases = {
                        "camera": "microsoft.windows.camera:",
                        "webcam": "microsoft.windows.camera:",
                        "terminal": "wt.exe",
                        "windows terminal": "wt.exe",
                        "command prompt": "cmd.exe",
                        "cmd": "cmd.exe",
                        "powershell": "powershell.exe",
                        "settings": "ms-settings:",
                        "windows settings": "ms-settings:",
                        "store": "ms-windows-store:",
                        "microsoft store": "ms-windows-store:",
                        "photos": "ms-photos:",
                        "clock": "ms-clock:",
                        "alarms": "ms-clock:",
                        "snipping tool": "ms-screenclip:",
                        "calculator": "calc.exe",
                        "calc": "calc.exe",
                        "notepad": "notepad.exe",
                        "paint": "mspaint.exe",
                        "file explorer": "explorer.exe",
                        "explorer": "explorer.exe",
                        "files": "explorer.exe",
                        "task manager": "taskmgr.exe",
                        "control panel": "control.exe",
                        "edge": "msedge.exe",
                        "microsoft edge": "msedge.exe",
                    }
                    t_low = target.lower().rstrip(".!?").strip()
                    resolved_target = target
                    if t_low in _win_aliases:
                        cand = _win_aliases[t_low]
                        if cand == "wt.exe" and not shutil.which("wt.exe"):
                            cand = "powershell.exe"
                        resolved_target = cand
                    elif not Path(target).exists():
                        cached = GLOBAL_APP_CACHE.resolve(target)
                        if cached is not None and Path(cached.path).exists():
                            resolved_target = cached.path
                    os.startfile(resolved_target)  # type: ignore[attr-defined]
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", target])
                else:
                    subprocess.Popen(["xdg-open", target])
                res.posted_t = self.clock.now()
            except Exception as exc:
                res.error = f"could not open {target!r}: {exc}"
            return res
        if cmd.verb == "copy" and self.live:
            res.error = "copy needs the Doom app client"
            return res
        if cmd.verb not in INPUT_VERBS:
            res.posted_t = self.clock.now()
            return res
        if self.live and getattr(self, "check_protected_ui", True):
            from ..sysctrl import is_protected_ui_context
            from .uia_win import foreground_summary

            if getattr(self.backend, "name", "") == "sendinput" and is_protected_ui_context(foreground_summary()):
                res.error = "refused on protected UI (Lock screen, UAC, CAPTCHA, or password field)"
                return res
        try:
            mapping = Mapping.for_frame(frame) if frame is not None else None
            res.events = plan_events(cmd, mapping, deepcopy(self.held))
        except Exception as exc:
            res.error = str(exc)
            return res
        if self.live and getattr(self.backend, "name", "") == "sendinput" and cmd.verb in {"click", "double"}:
            import os

            if os.environ.get("DOOM_SHOW_POINTER", "1") != "0":
                from ..overlay import GLOBAL_POINTER_OVERLAY

                for ev in res.events:
                    if ev.x is not None and ev.y is not None:
                        GLOBAL_POINTER_OVERLAY.show_target(ev.x, ev.y)
                        break
        try:
            await self._post_events(res)
        except BaseException:
            self.release_all()
            raise
        if res.error:
            self.release_all()
        res.posted_t = self.clock.now()
        res.injected = self.live and res.error is None
        return res

    async def _post_events(self, res: ExecResult) -> None:
        prev: OSEvent | None = None
        count = self.user_event_count if self.live and res.command.verb == "type" else None
        before = count() if count is not None else 0
        posted = 0
        for index, ev in enumerate(res.events, 1):
            if self.killswitch.stopped:
                res.error = "stopped by kill switch"
                break
            if ev.kind == "sleep":
                await asyncio.sleep(ev.ms / 1000.0)
                continue
            if self.live and prev is not None and prev.kind == "mouse_move" and ev.kind == "mouse_down":
                await asyncio.sleep(0.015)  # let the target see hover before the press
            if self.killswitch.stopped:
                res.error = "stopped by kill switch"
                break
            self.backend.post(ev)
            posted = index
            if self.live and ev.kind == "unicode":
                # Backends pace each chunk synchronously. Let queued stops run
                # before the next chunk or a following command such as Enter.
                await asyncio.sleep(0)
                if self.killswitch.stopped:
                    res.error = "stopped by kill switch"
                    break
                if count is not None and count() != before:
                    res.error = "typing interrupted by user input"
                    break
            if ev.kind == "key_down" and ev.key not in self.held.keys:
                self.held.keys.append(ev.key)
            elif ev.kind == "key_up" and ev.key in self.held.keys:
                self.held.keys.remove(ev.key)
            elif ev.kind == "mouse_down":
                self.held.button = ev.button
                # `hold mouse` goes down where the last move left the pointer.
                self.pressed_at = (ev.x, ev.y) if ev.x is not None and ev.y is not None else self.pointer
            elif ev.kind == "mouse_up":
                self.held.button = None
                self.pressed_at = None
            if ev.x is not None and ev.y is not None:
                self.pointer = (ev.x, ev.y)
            prev = ev
        if self.live and res.error:
            # The CLI reports these events as posted. Omit the unsent tail.
            del res.events[posted:]

    def release_all(self) -> list[OSEvent]:
        """Let go of every held key and button: Esc twice, a stop, a failed
        line, a lost screen or the end of a run. A held mouse button is
        dragged back to where it went down and let go there, since a button
        fires where it is released. Posts even after the kill switch: it only
        lets go. A `release all` line from the planner is planned like any
        line and lets go where the pointer is."""
        back = self.pressed_at if self.held.button else None
        self.pressed_at = None
        evs = release_all(self.held)
        if back is not None:
            x, y = back
            evs = [OSEvent("mouse_drag", x, y, button=evs[0].button)] + [
                OSEvent("mouse_up", x, y, button=e.button) if e.kind == "mouse_up" else e for e in evs
            ]
            self.pointer = back
        for ev in evs:
            try:
                self.backend.post(ev)
            except Exception:
                pass
        return evs
