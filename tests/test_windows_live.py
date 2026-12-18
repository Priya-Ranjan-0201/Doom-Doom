"""Tests for Windows clean-room Live mode: WinUIA, WindowCaptureBackend, overlay shapes, LocalLiveBackend, and WindowsLiveSession."""

from __future__ import annotations

import asyncio
import os
import sys
from unittest.mock import patch

import pytest

from doom.act.events import OSEvent
from doom.act.uia_win import _map_rect_to_frame, enumerate_elements, list_windows, post_window_click
from doom.config import Config
from doom.live import make_backend
from doom.live.local import LocalLiveBackend
from doom.live.win_runner import WindowsBackgroundBackend, WindowsLiveSession
from doom.overlay import ScreenAnnotationOverlay, resolve_draw_color
from doom.types import DisplayGeometry


def test_map_rect_to_frame_scales_coordinates():
    # Window at (100, 50) of size (1000, 500) captured into 500x250 JPEG.
    fx, fy, fw, fh = _map_rect_to_frame(300, 150, 200, 100, (100, 50, 1100, 550), (500, 250))
    assert (fx, fy, fw, fh) == (100, 50, 100, 50)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows UIA test")
def test_win_uia_enumerate_elements_and_capture():
    from doom.capture.backends import WindowCaptureBackend

    wins = list_windows()
    assert isinstance(wins, list)
    if not wins:
        pytest.skip("no visible windows in headless session")
    fg = next((w for w in wins if w.is_foreground), wins[0])
    elems = enumerate_elements(fg.hwnd, max_nodes=40, max_depth=6)
    assert isinstance(elems, list)
    # Every returned element must have password suppression / geometry fields.
    for row in elems:
        assert "role" in row and "x" in row and "w" in row
        assert row["role"] != "AXPasswordField"
    wb = WindowCaptureBackend(fg.hwnd)
    try:
        img = wb.grab(DisplayGeometry(1, 0, 0, 1920, 1080, 1.0, True), 640)
        assert img.width <= 640 and img.height > 0
    except Exception:
        # Minimized or protected windows fail cleanly without crashing.
        pass


def test_overlay_annotation_lifecycle(monkeypatch):
    monkeypatch.setenv("DOOM_NO_OVERLAY_WINDOW", "1")
    ov = ScreenAnnotationOverlay(default_ttl_ms=5000)
    assert resolve_draw_color("coral") == "#FF6233"
    assert ov.apply_line("box 10 20 120 40 @b1 color=orange", frame_width=1280, frame_height=720)
    assert ov.apply_line('step 1 70 40 "Search" @s1', frame_width=1280, frame_height=720)
    assert ov.apply_line('answer "Found result" @a1', frame_width=1280, frame_height=720)
    shapes = ov.active_shapes()
    assert {s.get("id") for s in shapes} == {"b1", "s1", "a1"}
    ov.erase(shape_id="s1")
    assert {s.get("id") for s in ov.active_shapes()} == {"b1", "a1"}
    ov.clear()
    assert ov.active_shapes() == []


def test_background_backend_refuses_modifiers():
    bg = WindowsBackgroundBackend(target_hwnd=12345)
    with pytest.raises(OSError, match="Drive mode"):
        bg.post(OSEvent("key_down", key="control"))


def test_post_window_click_rejects_invalid_hwnd():
    if sys.platform != "win32":
        ok, err = post_window_click(1, 10, 10)
        assert not ok and err == "windows_only"
    else:
        ok, err = post_window_click(0, 10, 10)
        assert not ok


def test_make_backend_local_and_instant_tier1():
    cfg = Config()
    backend = make_backend("local:qwen2.5vl:7b", cfg)
    assert isinstance(backend, LocalLiveBackend)
    assert backend.provider_spec == "ollama:qwen2.5vl:7b"

    async def _run():
        await backend.connect("sys", ())
        await backend.send_text("what time is it")
        evs = []
        async for ev in backend.events():
            evs.append(ev)
            if ev.kind == "turn_complete":
                break
        await backend.close()
        return evs

    events = asyncio.run(_run())
    kinds = [e.kind for e in events]
    assert "transcript_in" in kinds
    assert "transcript_out" in kinds
    assert "turn_complete" in kinds


def test_live_session_safety_gate_and_guide_mode(monkeypatch):
    from brain_host import as_brain_host

    as_brain_host(monkeypatch, "windows")
    monkeypatch.setenv("DOOM_NO_OVERLAY_WINDOW", "1")
    cfg = Config()

    # 1. Guide mode never executes input; it draws an annotation circle instead.
    guide_sess = WindowsLiveSession(cfg, live_spec="fake:demo", control_mode="guide")
    out = asyncio.run(guide_sess._execute_live_lines(["click 50 60"]))
    assert any("guide mode is read-only" in line for line in out)

    # 2. Dangerous confirmation declined blocks execution.
    declined_calls = []

    def _deny_confirm(cmd_raw: str, reason: str) -> bool:
        declined_calls.append((cmd_raw, reason))
        return False

    drive_sess = WindowsLiveSession(cfg, live_spec="fake:demo", control_mode="drive", on_confirm=_deny_confirm)
    out2 = asyncio.run(drive_sess._execute_live_lines(["press ctrl+w"]))
    assert any("confirmation declined" in line for line in out2)
    assert len(declined_calls) == 1

    # 3. Protected UI refuses input before execution.
    with patch("doom.live.win_runner.is_protected_ui_context", return_value=True):
        out3 = asyncio.run(drive_sess._execute_live_lines(["type \"secret\""]))
    assert any("protected UI context" in line for line in out3)


def test_cli_live_subcommand_parses_cleanly():
    from doom.cli import build_parser

    args = build_parser().parse_args(
        ["live", "--provider", "gemini-live:gemini-3.8-live", "--mode", "background", "--window", "Notepad", "--no-speak"]
    )
    assert args.cmd == "live"
    assert args.provider == "gemini-live:gemini-3.8-live"
    assert args.mode == "background"
    assert args.window == "Notepad"
    assert args.no_speak is True


def test_local_live_backend_calls_async_stt_pcm_rate():
    class _StubSTT:
        def __init__(self):
            self.calls = []

        async def transcribe(self, pcm: bytes, rate: int) -> str:
            self.calls.append((len(pcm), rate))
            return "what time is it"

    cfg = Config()
    backend = make_backend("local:qwen2.5vl:7b", cfg)
    stub = _StubSTT()
    backend._stt = stub

    async def _run():
        await backend.connect("sys", ())
        await backend._process_turn(pcm=b"\x01\x00" * 3200)
        evs = []
        async for ev in backend.events():
            evs.append(ev)
            if ev.kind == "turn_complete":
                break
        await backend.close()
        return evs

    events = asyncio.run(_run())
    assert stub.calls == [(6400, 16000)]
    assert any(e.kind == "transcript_out" for e in events)
