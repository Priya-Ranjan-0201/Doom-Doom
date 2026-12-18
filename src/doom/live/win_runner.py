"""Native in-process Windows Live session runner for DOOM DOOM.

Wires together continuous screen/window capture, Microsoft UI Automation (WinUIA)
target resolution, continuous mic PCM streaming, speaker playback with echo
guard, SafetyGate approval enforcement, and click-through screen annotations.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from contextlib import contextmanager, suppress
from typing import Any, Callable

from .. import draw
from ..act.backend import live_backend as win_drive_backend
from ..act.events import HeldState, OSEvent
from ..act.executor import Executor
from ..act.interrupt import UserInputMonitor
from ..act.mapping import Mapping
from ..act.uia_win import (
    GLOBAL_WIN_UIA,
    enumerate_elements,
    foreground_summary,
    post_window_click,
    post_window_scroll,
    post_window_text,
)
from ..audio.speak import speak_async, stop_speaking
from ..audio.vad import rms_dbfs
from ..capture.backends import MSSBackend, WindowCaptureBackend
from ..capture.capturer import Capturer
from ..capture.displays import pick_display
from ..capture.ring import FrameRing
from ..clock import SessionClock
from ..commands import Command, Rejected, parse_line
from ..config import Config, split_spec
from ..decide import get_decider
from ..overlay import GLOBAL_ANNOTATION_OVERLAY, GLOBAL_POINTER_OVERLAY
from ..safety.gate import SafetyGate
from ..safety.killswitch import KillSwitch
from ..sysctrl import is_protected_ui_context
from ..tasks import TaskStore
from ..types import Frame
from .agent import LiveAgent
from .base import resample_pcm16
from . import make_backend
from .resolve import ProviderGrounder, Resolver


class WindowsBackgroundBackend:
    """Target-window background input backend (posts window messages without cursor hijack)."""

    name = "background-window"

    def __init__(self, target_hwnd: int | None = None) -> None:
        self.target_hwnd = target_hwnd
        self._cursor: tuple[int, int] = (0, 0)

    def _hwnd(self) -> int:
        if self.target_hwnd:
            return int(self.target_hwnd)
        if sys.platform == "win32":
            import ctypes

            return int(ctypes.windll.user32.GetForegroundWindow() or 0)
        return 0

    def post(self, e: OSEvent) -> None:
        if e.kind == "sleep":
            time.sleep(e.ms / 1000.0)
            return
        if e.x is not None and e.y is not None:
            self._cursor = (int(e.x), int(e.y))
        hwnd = self._hwnd()
        if not hwnd:
            raise OSError("no target window handle")
        gx, gy = self._cursor
        if e.kind == "mouse_move":
            return
        if e.kind == "mouse_down":
            # Perform UIA Invoke / Selection first when available, else PostMessage click.
            if e.button == "left":
                ok_uia, _ = GLOBAL_WIN_UIA.invoke_at_point(gx, gy)
                if ok_uia:
                    return
            ok, err = post_window_click(hwnd, gx, gy, button=e.button or "left")
            if not ok:
                raise OSError(f"background click failed: {err}")
            return
        if e.kind == "mouse_up":
            return
        if e.kind == "scroll":
            ok, err = post_window_scroll(hwnd, gx, gy, dx=int(e.dx or 0), dy=int(e.dy or 0))
            if not ok:
                raise OSError(f"background scroll failed: {err}")
            return
        if e.kind == "unicode":
            ok, err = post_window_text(hwnd, e.text or "")
            if not ok:
                raise OSError(f"background text failed: {err}")
            return
        raise OSError(f"shortcut/key '{e.kind}' requires Drive mode (modifiers cannot post to background window)")


class _AudioPlayer:
    """Non-blocking PCM16 output player for native Live voice audio."""

    def __init__(self, sample_rate: int = 24_000) -> None:
        self.sample_rate = sample_rate
        self._stream = None
        self._lock = threading.Lock()
        self.speaking_until = 0.0

    def play_pcm(self, pcm: bytes) -> None:
        if not pcm:
            return
        dur = len(pcm) / 2.0 / max(1, self.sample_rate)
        self.speaking_until = max(self.speaking_until, time.monotonic() + dur + 0.25)
        try:
            import sounddevice as sd

            with self._lock:
                if self._stream is None:
                    self._stream = sd.RawOutputStream(samplerate=self.sample_rate, channels=1, dtype="int16")
                    self._stream.start()
                self._stream.write(pcm)
        except Exception:
            pass

    def stop(self) -> None:
        self.speaking_until = 0.0
        with self._lock:
            if self._stream is not None:
                with suppress(Exception):
                    self._stream.stop()
                    self._stream.close()
                self._stream = None


class _WinLiveHost:
    """In-process Session-compatible host connecting LiveAgent to Windows."""

    def __init__(self, runner: "WindowsLiveSession") -> None:
        self._r = runner
        self.clock = runner.clock
        self.ring = runner.ring
        self.tasks = runner.tasks
        self.live: LiveAgent | None = None
        self.job: asyncio.Task | None = None
        self._acting = False
        self._acting_owner: asyncio.Task | None = None

    @contextmanager
    def live_turn(self):
        owner = asyncio.current_task()
        if self._acting and self._acting_owner is owner:
            yield True
            return
        if self._acting:
            yield False
            return
        self._acting, self._acting_owner = True, owner
        try:
            yield True
        finally:
            self._acting, self._acting_owner = False, None

    async def emit(self, event_type: str, **data: Any) -> None:
        if event_type == "live.transcript":
            role = str(data.get("role") or "")
            text = str(data.get("text") or "").strip()
            final = bool(data.get("final"))
            self._r._emit_transcript(role, text, final)
            if role == "agent" and final and text and not self._r.native_audio_active:
                self._r.speak_text(text)
        elif event_type == "live.activity":
            who = str(data.get("who") or "")
            active = bool(data.get("active"))
            interrupted = bool(data.get("interrupted"))
            if interrupted or (who == "user" and active):
                self._r.player.stop()
                stop_speaking()
            if who == "user" and active:
                self._r._set_state("Listening")
            elif who == "user" and not active:
                self._r._set_state("Thinking")
        elif event_type == "say":
            txt = str(data.get("text") or "").strip()
            if txt:
                GLOBAL_ANNOTATION_OVERLAY.add_shape("answer", {"text": txt}, ttl_ms=7000)
                self._r._emit_transcript("agent", txt, True)
        elif event_type == "ink.draw":
            shape = str(data.get("shape") or "circle")
            params = dict(data.get("params") or {})
            if "color" in data:
                params["color"] = data["color"]
            mapped = self._r._map_shape_to_screen(shape, params)
            GLOBAL_ANNOTATION_OVERLAY.add_shape(shape, mapped, ttl_ms=int(data.get("ttl_ms") or 1200))

    async def emit_media(self, channel: int, payload: bytes) -> None:
        if channel == 3 and payload:
            self._r.native_audio_active = True
            self._r.player.play_pcm(payload)

    async def live_act(self, lines: list[str]) -> list[str]:
        return await self._r._execute_live_lines(lines)

    async def start(self, text: str, user: bool = False) -> dict:
        t = self.tasks.add(text)
        return {"task_id": t.id, "state": "queued"}

    async def stop(self, notify: bool = True) -> None:
        self._r.request_stop()

    async def publish_tasks(self) -> None:
        return None

    def describe(self, t) -> dict:
        if t is None:
            return {"task_id": 0, "state": "done", "notes": []}
        return {"task_id": t.id, "title": t.title, "state": t.status, "notes": self.tasks.notes(t.id)}

    async def live_stop(self, notify: bool = True, *, disconnected: bool = False) -> None:
        self._r.request_stop()


class WindowsLiveSession:
    """Complete live voice + screen Skydive-style session for Windows DOOM DOOM."""

    def __init__(
        self,
        config: Config,
        *,
        live_spec: str | None = None,
        control_mode: str = "drive",
        target_hwnd: int | None = None,
        target_title: str = "Full Screen",
        mic_index: int | None = None,
        speak: bool = True,
        on_state: Callable[[str], None] | None = None,
        on_transcript: Callable[[str, str, bool], None] | None = None,
        on_action: Callable[[str], None] | None = None,
        on_confirm: Callable[[str, str], bool] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_step: Callable[[str, str], None] | None = None,
    ) -> None:
        self.cfg = config
        self.live_spec = live_spec or getattr(config, "live_provider", "local:qwen2.5vl:7b")
        self.control_mode = control_mode if control_mode in {"drive", "background", "guide"} else "drive"
        self.target_hwnd = int(target_hwnd) if target_hwnd else None
        self.target_title = target_title or "Full Screen"
        self.mic_index = mic_index
        self.speak = speak
        self.on_state = on_state
        self.on_transcript = on_transcript
        self.on_action = on_action
        self.on_confirm = on_confirm
        self.on_error = on_error
        self.on_step = on_step

        self.clock = SessionClock()
        self.ring = FrameRing(getattr(config, "ring_size", 4) or 4)
        self.tasks = TaskStore()
        self.killswitch = KillSwitch()
        self.player = _AudioPlayer(24_000)
        self.native_audio_active = False
        self._speak_guard_until = 0.0
        self._stop_req = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._agent: LiveAgent | None = None
        self._capturer: Capturer | None = None
        self._capture_backend: Any = None
        self._tap = None
        self._mic_stream = None

        self.decider = get_decider(getattr(config, "decider", "local") or "local", config)
        self.gate = SafetyGate(self.decider, confirmations=True, platform="windows")
        self._executor: Executor | None = None
        self._host = _WinLiveHost(self)
        self._uia_cache: tuple[float, str, str] = (0.0, "", "")

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_req.is_set()

    def _set_state(self, state: str) -> None:
        if self.on_state:
            with suppress(Exception):
                self.on_state(state)

    def _emit_transcript(self, role: str, text: str, final: bool) -> None:
        if self.on_transcript:
            with suppress(Exception):
                self.on_transcript(role, text, final)

    def _emit_action(self, text: str) -> None:
        if self.on_action:
            with suppress(Exception):
                self.on_action(text)

    def speak_text(self, text: str) -> None:
        if not self.speak or not text.strip():
            return
        words = max(1, len(text.split()))
        self._speak_guard_until = time.monotonic() + min(3.5, words * 0.30 + 0.35)
        speak_async(text)

    def _frame_screen_mapping(self, frame: Frame | None) -> tuple[tuple[int, int], tuple[float, float]]:
        if frame is None:
            return (0, 0), (1.0, 1.0)
        if self._capture_backend is not None and hasattr(self._capture_backend, "last_rect"):
            rx0, ry0, rx1, ry1 = self._capture_backend.last_rect
            rw = max(1, rx1 - rx0)
            rh = max(1, ry1 - ry0)
            return (rx0, ry0), (rw / max(1, frame.width), rh / max(1, frame.height))
        m = Mapping.for_frame(frame)
        return (int(m.x0), int(m.y0)), (m.scale_x, m.scale_y)

    def _map_shape_to_screen(self, shape: str, params: dict[str, Any]) -> dict[str, Any]:
        frame = self.ring.newest()
        (ox, oy), (sx, sy) = self._frame_screen_mapping(frame)
        mapped = dict(params)
        for kx, ky in (("x", "y"), ("x1", "y1"), ("x2", "y2")):
            if kx in mapped:
                mapped[kx] = round(ox + float(mapped[kx]) * sx)
                mapped[ky] = round(oy + float(mapped[ky]) * sy)
        if "w" in mapped:
            mapped["w"] = max(2, round(float(mapped["w"]) * sx))
            mapped["h"] = max(2, round(float(mapped["h"]) * sy))
        if "r" in mapped:
            mapped["r"] = max(4, round(float(mapped["r"]) * ((sx + sy) / 2.0)))
        return mapped

    async def _ax_query(self) -> list[dict] | None:
        frame = self.ring.newest()
        if frame is None:
            return []
        rect = None
        if self._capture_backend is not None and hasattr(self._capture_backend, "last_rect"):
            rect = self._capture_backend.last_rect
        else:
            d = frame.display
            rect = (int(d.x), int(d.y), int(d.x + d.width_pt), int(d.y + d.height_pt))
        return await asyncio.to_thread(
            enumerate_elements,
            self.target_hwnd,
            max_nodes=120,
            max_depth=8,
            frame_rect=rect,
            frame_size=(frame.width, frame.height),
        )

    async def _build_ui_context(self) -> str:
        """Compact active window + named UIA controls snapshot (1 s TTL cache, bounded walk)."""
        fg = foreground_summary()
        now = time.monotonic()
        c_t, c_fg, c_val = self._uia_cache
        if c_val and c_fg == fg and (now - c_t) < 1.0:
            return c_val
        parts: list[str] = []
        if fg:
            parts.append(f"Active window: {fg[:160]}")
        with suppress(Exception):
            frame = self.ring.newest()
            rect = None
            if self._capture_backend is not None and hasattr(self._capture_backend, "last_rect"):
                rect = self._capture_backend.last_rect
            elif frame is not None:
                d = frame.display
                rect = (int(d.x), int(d.y), int(d.x + d.width_pt), int(d.y + d.height_pt))
            elems = await asyncio.to_thread(
                enumerate_elements,
                self.target_hwnd,
                max_nodes=64,
                max_depth=6,
                frame_rect=rect,
                frame_size=(frame.width, frame.height) if frame else None,
            ) or []
            seen: list[str] = []
            for el in elems:
                title = str(el.get("title") or el.get("name") or "").strip()
                role = str(el.get("role") or "").strip()
                if not title or len(title) > 64:
                    continue
                label = f'{role}: "{title}"' if role else f'"{title}"'
                if label not in seen:
                    seen.append(label)
                if len(seen) >= 24:
                    break
            if seen:
                parts.append("Visible UI controls: " + ", ".join(seen))
        val = "\n".join(parts)
        self._uia_cache = (now, fg, val)
        return val

    async def _wait_for_fresh_frame(self, prev_t: float, timeout_s: float = 0.55) -> Frame | None:
        """Wait briefly for a newer frame after acting instead of a blind sleep."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._stop_req.is_set() or self.killswitch.stopped:
                return None
            nf = self.ring.newest()
            if nf is not None and nf.t > prev_t:
                return nf
            await asyncio.sleep(0.025)
        return self.ring.newest()

    def _make_executor(self) -> Executor:
        if self.control_mode == "background":
            backend = WindowsBackgroundBackend(self.target_hwnd)
            ex = Executor(backend, self.clock, self.killswitch, live=True)
        else:
            ex = Executor(win_drive_backend(), self.clock, self.killswitch, live=True)
        ex.allow_cli_open = True
        ex.check_protected_ui = True
        return ex

    async def _execute_live_lines(self, lines: list[str]) -> list[str]:
        if self.killswitch.stopped or self._stop_req.is_set():
            return ["denied: stopped"]
        self._set_state("Acting")
        frame = self.ring.newest()
        # Update Mapping display origin cleanly when capturing a target window.
        if frame is not None and self._capture_backend is not None and hasattr(self._capture_backend, "last_rect"):
            rx0, ry0, rx1, ry1 = self._capture_backend.last_rect
            frame.display.x = float(rx0)
            frame.display.y = float(ry0)
            frame.display.width_pt = float(max(1, rx1 - rx0))
            frame.display.height_pt = float(max(1, ry1 - ry0))
            frame.display.scale = 1.0

        ex = self._executor or self._make_executor()
        self._executor = ex
        outcomes: list[str] = []
        held = list(ex.held.keys)
        (ox, oy), (sx, sy) = self._frame_screen_mapping(frame)
        pre_frame_t = frame.t if frame is not None else -1.0
        any_acted = False

        for raw in lines:
            if self.killswitch.stopped or self._stop_req.is_set():
                outcomes.append("stopped")
                break
            cmd = parse_line(
                raw,
                width=frame.width if frame else None,
                height=frame.height if frame else None,
            )
            if isinstance(cmd, Rejected):
                outcomes.append(f"{raw} (denied: {cmd.reason})")
                continue
            if cmd is None:
                continue

            # Handle drawing commands without touching OS mouse/keyboard.
            if cmd.verb in draw.ALL_DRAW_VERBS:
                ok = GLOBAL_ANNOTATION_OVERLAY.apply_line(
                    cmd.raw,
                    frame_width=frame.width if frame else None,
                    frame_height=frame.height if frame else None,
                    screen_origin=(ox, oy),
                    scale_xy=(sx, sy),
                )
                outcomes.append(f"{cmd.raw} ({'ok' if ok else 'not drawn'})")
                self._emit_action(f"Draw: {cmd.raw}")
                continue

            # Guide mode never injects real OS input.
            if self.control_mode == "guide":
                if "x" in cmd.args and "y" in cmd.args:
                    gx = round(ox + cmd.args["x"] * sx)
                    gy = round(oy + cmd.args["y"] * sy)
                    GLOBAL_ANNOTATION_OVERLAY.add_shape("circle", {"x": gx, "y": gy, "r": 24, "color": "orange"}, ttl_ms=2600)
                outcomes.append(f"{cmd.raw} (refused: guide mode is read-only)")
                self._emit_action(f"Guide hint: {cmd.raw}")
                continue

            # Protected UI guard outside the model.
            if is_protected_ui_context(foreground_summary()):
                outcomes.append(f"{cmd.raw} (denied: protected UI context)")
                self._emit_action("Blocked on protected UI")
                continue

            verdict = await self.gate.check(cmd, frame, context=self.target_title)
            if verdict.action == "deny":
                outcomes.append(f"{cmd.raw} (denied: {verdict.reason})")
                self._emit_action(f"Blocked: {verdict.reason}")
                continue
            if verdict.action == "confirm":
                self._set_state("Waiting Approval")
                approved = False
                if self.on_confirm is not None:
                    approved = await asyncio.to_thread(self.on_confirm, cmd.raw, verdict.reason or "Sensitive action")
                if not approved:
                    outcomes.append(f"{cmd.raw} (denied: confirmation declined)")
                    self._emit_action(f"Declined: {cmd.raw}")
                    continue
                self._set_state("Acting")

            # Show pulsing click ring right before Drive-mode pointer actions.
            if self.control_mode == "drive" and cmd.verb in {"click", "double", "right", "move"} and "x" in cmd.args and "y" in cmd.args:
                gx = round(ox + cmd.args["x"] * sx)
                gy = round(oy + cmd.args["y"] * sy)
                with suppress(Exception):
                    GLOBAL_POINTER_OVERLAY.show(gx, gy)

            res = await ex.execute(cmd, frame)
            any_acted = True
            if res.error:
                outcomes.append(f"{cmd.raw} (error: {res.error})")
                self._emit_action(f"Error: {cmd.raw} -> {res.error}")
            else:
                outcomes.append(f"{cmd.raw} (ok)")
                self._emit_action(f"Ran: {cmd.raw}")
        if any_acted and self._agent is not None:
            self._uia_cache = (0.0, "", "")  # invalidate UIA cache right after acting
            fresh = await self._wait_for_fresh_frame(pre_frame_t, timeout_s=0.55)
            if fresh is not None:
                with suppress(Exception):
                    await self._agent.backend.send_frame(fresh, note="post-action")
        self._set_state("Listening")
        return outcomes

    def send_text(self, text: str) -> None:
        """Send dual text input mid-session alongside voice."""
        clean = (text or "").strip()
        if not clean or not self._loop or not self._agent:
            return
        asyncio.run_coroutine_threadsafe(self._agent.backend.send_text(clean), self._loop)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_req.clear()
        self.killswitch.stopped = False
        self._thread = threading.Thread(target=self._run_thread, name="doom-win-live", daemon=True)
        self._thread.start()

    def request_stop(self) -> None:
        self._stop_req.set()
        self.killswitch.trip("user_stop")
        self.player.stop()
        stop_speaking()
        GLOBAL_ANNOTATION_OVERLAY.clear()
        if self._loop and self._loop.is_running():
            if self._agent is not None:
                with suppress(Exception):
                    asyncio.run_coroutine_threadsafe(self._agent.close(), self._loop)

    def stop(self, timeout: float = 3.0) -> None:
        self.request_stop()
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=timeout)
        self._set_state("Stopped")

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._async_main())
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            if self.on_error:
                with suppress(Exception):
                    self.on_error(msg)
            self._set_state("Error")
        finally:
            with suppress(Exception):
                loop.close()
            self._loop = None

    async def _async_main(self) -> None:
        self._set_state("Connecting")
        disp = pick_display(1)
        self._capture_backend = WindowCaptureBackend(self.target_hwnd) if self.target_hwnd else MSSBackend()
        self._capturer = Capturer(self._capture_backend, disp, self.clock, self.ring, fps=4.0, max_edge=1280)
        self._capturer.start()

        # Install Win32 Esc×2 killswitch hook safely when available.
        if sys.platform == "win32" and os.environ.get("DOOM_NO_GLOBAL_HOOKS") != "1":
            with suppress(Exception):
                from ..act.interrupt_win import start_windows_tap

                monitor = UserInputMonitor()
                self._tap = start_windows_tap(monitor, on_panic=self.request_stop)

        grounder = None
        gspec = getattr(self.cfg, "grounder", "")
        vendor = split_spec(self.live_spec)[0]
        if gspec and vendor not in {"local", "ollama", "lmstudio"}:
            with suppress(Exception):
                grounder = ProviderGrounder(gspec, self.cfg)

        backend = make_backend(
            self.live_spec,
            self.cfg,
            silence_ms=getattr(self.cfg, "live_silence_ms", 260),
        )
        if hasattr(backend, "set_context_provider"):
            backend.set_context_provider(self._build_ui_context)
        if hasattr(backend, "set_step_callback") and self.on_step is not None:
            backend.set_step_callback(self.on_step)
        resolver = Resolver(self._ax_query, grounder, self.ring.newest, chooser=self.decider)
        agent = LiveAgent(self._host, backend, resolver, self.decider, speak=self.speak)
        self._host.live = agent
        self._agent = agent
        await agent.start()
        self._set_state("Listening")

        # Stream continuous mic audio (auto-selecting active mic, never a dead default array).
        try:
            import struct
            import sounddevice as sd
            from ..audio.sources import auto_select_live_device

            dev_idx = self.mic_index
            dev_label = str(dev_idx)
            if dev_idx is None:
                dev_idx, dev_label = await asyncio.to_thread(auto_select_live_device, sd)
            else:
                with suppress(Exception):
                    dev_label = f"[{dev_idx}] {sd.query_devices(dev_idx, kind='input').get('name', dev_idx)}"

            hw_rate = 16_000
            try:
                sd.check_input_settings(device=dev_idx, samplerate=hw_rate, channels=1, dtype="int16")
            except Exception:
                try:
                    info = sd.query_devices(dev_idx, kind="input")
                    hw_rate = int(info.get("default_samplerate") or 24_000)
                except Exception:
                    hw_rate = 24_000
            block = max(160, int(hw_rate * 0.04))  # 40ms frames
            self._emit_action(f"Mic active: {dev_label} ({hw_rate} Hz)")
            dead_chunks = 0
            warned_dead = False

            def _audio_cb(indata, frames, time_info, status):
                nonlocal dead_chunks, warned_dead
                if self._stop_req.is_set():
                    return
                raw = bytes(indata)
                if not warned_dead:
                    samples = struct.unpack(f"<{len(raw)//2}h", raw) if raw else (0,)
                    if max((abs(s) for s in samples), default=0) <= 4:
                        dead_chunks += 1
                        if dead_chunks >= 40:  # ~1.6 s digital silence
                            warned_dead = True
                            if self.on_error:
                                self.on_error(f"Mic {dev_label} looks silent/muted — pick your headset mic!")
                    else:
                        dead_chunks = 0
                pcm24 = resample_pcm16(raw, hw_rate, 24_000) if hw_rate != 24_000 else raw
                now = time.monotonic()
                db = rms_dbfs(raw)
                # Echo suppression with reachable barge-in threshold for quiet headsets.
                speaking_now = now < max(self._speak_guard_until, self.player.speaking_until)
                if speaking_now and db < -38.0:
                    return
                if speaking_now and db >= -38.0:
                    self.player.stop()
                    stop_speaking()
                agent.feed_audio(pcm24)

            self._mic_stream = sd.RawInputStream(
                samplerate=hw_rate,
                blocksize=block,
                device=dev_idx,
                channels=1,
                dtype="int16",
                callback=_audio_cb,
            )
            self._mic_stream.start()
        except Exception as exc:
            if self.on_error:
                self.on_error(f"Mic stream unavailable (text dual-input still works): {exc}")

        try:
            while not self._stop_req.is_set() and not agent.closed:
                await asyncio.sleep(0.08)
        finally:
            if self._mic_stream is not None:
                with suppress(Exception):
                    self._mic_stream.stop()
                    self._mic_stream.close()
                self._mic_stream = None
            if self._tap is not None:
                with suppress(Exception):
                    self._tap.stop()
                self._tap = None
            if self._capturer is not None:
                with suppress(Exception):
                    self._capturer.stop()
                self._capturer = None
            with suppress(Exception):
                await agent.close()
            self.player.stop()
            GLOBAL_ANNOTATION_OVERLAY.clear()
            self._set_state("Stopped")
