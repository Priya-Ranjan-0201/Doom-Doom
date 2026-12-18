"""Tests for multi-step observe-think-act-verify live loop, UIA context, pre-roll, and safety halts."""

from __future__ import annotations

import asyncio
import json
import struct
import time

from doom.config import Config
from doom.live.local import LocalLiveBackend
from doom.live.win_runner import WindowsLiveSession
from doom.types import DisplayGeometry, Frame


class _ScriptedProvider:
    """Fake streaming LLM returning scripted JSON steps and recording prompts."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.prompts: list[str] = []

    async def stream(self, messages, images=None, max_tokens=280):
        self.prompts.append(messages[-1].content)
        yield self._responses.pop(0) if self._responses else '{"tool":"none","done":true,"reply":"Done."}'


def _make_frame(t: float) -> Frame:
    return Frame(
        jpeg=b"\xff\xd8\xff",
        width=1280,
        height=720,
        t=t,
        display=DisplayGeometry(1, 0.0, 0.0, 1280.0, 720.0, 1.0),
    )


def _pcm(amp: int, ms: int, rate: int = 16_000) -> bytes:
    n = int(rate * ms / 1000)
    return struct.pack(f"<{n}h", *([amp] * n))


def test_multistep_chains_steps_with_uia_context_and_outcomes() -> None:
    async def _run() -> None:
        backend = LocalLiveBackend(spec="fake:demo", config=Config(), silence_ms=260, max_steps=5)
        prov = _ScriptedProvider([
            json.dumps({"tool": "act", "args": {"lines": ['click @"Address bar"']}, "done": False, "reply": "Opening bar."}),
            json.dumps({"tool": "act", "args": {"lines": ['type "laptops"']}, "done": True, "reply": "Typed laptops."}),
        ])
        backend._provider = prov
        steps: list[tuple[str, str]] = []
        backend.set_step_callback(lambda st, detail: steps.append((st, detail)))
        ctxs = [
            'Active window: Chrome\nVisible UI controls: Edit: "Address bar"',
            'Active window: Chrome\nVisible UI controls: Edit: "Search"',
        ]
        backend.set_context_provider(lambda: ctxs.pop(0) if ctxs else "Active window: Chrome")
        await backend.connect("sys", ())
        await backend.send_frame(_make_frame(1.0))

        events = []

        async def _consumer() -> None:
            async for ev in backend.events():
                events.append(ev)
                if ev.kind == "tool_call":
                    await backend.send_tool_result(ev.call_id, ev.name, {"ok": True, "outcomes": ["ok"]})
                if ev.kind == "turn_complete":
                    return

        task = asyncio.create_task(_consumer())
        await backend.send_text("Compare top laptops in the open Chrome tab and write summary in Excel")
        await asyncio.wait_for(task, timeout=3.0)
        await backend.close()

        assert len(prov.prompts) == 2
        assert "Address bar" in prov.prompts[0]
        assert "Previous step outcomes:" in prov.prompts[1]
        assert any(s == "Click" for s, _ in steps)
        assert any(s == "Type" for s, _ in steps)
        assert any(s == "Verify" for s, _ in steps)
        finals = [e.text for e in events if e.kind == "transcript_out" and e.final]
        assert finals == ["Typed laptops."]

    asyncio.run(_run())


def test_multistep_halts_on_auth_qr_handoff_before_model() -> None:
    async def _run() -> None:
        backend = LocalLiveBackend(spec="fake:demo", config=Config(), max_steps=5)
        prov = _ScriptedProvider(['{"tool":"act","args":{"lines":["click @\\"Next\\""]},"done":false}'])
        backend._provider = prov
        backend.set_context_provider(lambda: "Active window: WhatsApp Web — Please scan the QR code")
        await backend.connect("sys", ())

        events = []

        async def _consumer() -> None:
            async for ev in backend.events():
                events.append(ev)
                if ev.kind == "turn_complete":
                    return

        task = asyncio.create_task(_consumer())
        await backend.send_text("Send report on WhatsApp")
        await asyncio.wait_for(task, timeout=2.0)
        await backend.close()

        assert prov.prompts == []  # Never wasted a model call or clicked behind QR login
        assert any("Manual action needed" in (e.text or "") for e in events if e.kind == "transcript_out")

    asyncio.run(_run())


def test_multistep_halts_on_user_confirmation_decline() -> None:
    async def _run() -> None:
        backend = LocalLiveBackend(spec="fake:demo", config=Config(), max_steps=5)
        prov = _ScriptedProvider([
            json.dumps({"tool": "act", "args": {"lines": ['type "rm"']}, "done": False, "reply": "Step 1"}),
            json.dumps({"tool": "act", "args": {"lines": ['press enter']}, "done": True, "reply": "Step 2"}),
        ])
        backend._provider = prov
        await backend.connect("sys", ())

        async def _consumer() -> None:
            async for ev in backend.events():
                if ev.kind == "tool_call":
                    await backend.send_tool_result(
                        ev.call_id,
                        ev.name,
                        {"ok": True, "outcomes": ["type \"rm\" (denied: confirmation declined)"]},
                    )
                if ev.kind == "turn_complete":
                    return

        task = asyncio.create_task(_consumer())
        await backend.send_text("Do risky edit")
        await asyncio.wait_for(task, timeout=2.0)
        await backend.close()

        assert len(prov.prompts) == 1  # Stopped cleanly after user declined

    asyncio.run(_run())


def test_preroll_preserves_leading_audio_before_vad_trigger() -> None:
    async def _run() -> None:
        backend = LocalLiveBackend(spec="fake:demo", config=Config(), silence_ms=260)
        # Quiet pre-roll chunk (below threshold) then loud speech chunk (above threshold)
        quiet = _pcm(20, 100)
        loud = _pcm(2500, 100)
        await backend.send_audio(quiet, 16_000)
        assert not backend._speaking
        assert backend._preroll_bytes > 0
        await backend.send_audio(loud, 16_000)
        assert backend._speaking
        assert len(backend._speech_buf) >= len(quiet) + len(loud)
        await backend.close()

    asyncio.run(_run())


def test_multistep_respects_max_steps_bound() -> None:
    async def _run() -> None:
        backend = LocalLiveBackend(spec="fake:demo", config=Config(), max_steps=3)
        prov = _ScriptedProvider([
            json.dumps({"tool": "act", "args": {"lines": ["wait 10"]}, "done": False, "reply": f"s{i}"})
            for i in range(6)
        ])
        backend._provider = prov
        await backend.connect("sys", ())

        async def _consumer() -> None:
            async for ev in backend.events():
                if ev.kind == "tool_call":
                    await backend.send_tool_result(ev.call_id, ev.name, {"ok": True})
                if ev.kind == "turn_complete":
                    return

        task = asyncio.create_task(_consumer())
        await backend.send_text("Keep checking")
        await asyncio.wait_for(task, timeout=3.0)
        await backend.close()

        assert len(prov.prompts) == 3

    asyncio.run(_run())


def test_win_runner_wait_for_fresh_frame_returns_immediately(monkeypatch) -> None:
    import brain_host

    brain_host.as_brain_host(monkeypatch, "windows")

    async def _run() -> None:
        sess = WindowsLiveSession(Config(), live_spec="fake:demo")
        sess.ring.push(_make_frame(1.0))

        async def _push_later() -> None:
            await asyncio.sleep(0.04)
            sess.ring.push(_make_frame(2.0))

        t0 = time.monotonic()
        asyncio.create_task(_push_later())
        nf = await sess._wait_for_fresh_frame(1.0, timeout_s=0.55)
        dt = time.monotonic() - t0
        assert nf is not None and nf.t == 2.0
        assert dt < 0.35  # Returned right when fresh frame arrived

    asyncio.run(_run())


def test_adaptive_vad_triggers_on_quiet_headset_speech() -> None:
    """Headset speech at ~-48 dBFS (amp ~130) must trigger adaptive VAD instead of being dropped."""
    async def _run() -> None:
        backend = LocalLiveBackend(spec="fake:demo", config=Config(), silence_ms=260)
        # Quiet room ambient (~-70 dBFS)
        await backend.send_audio(_pcm(10, 200), 16_000)
        assert not backend._speaking
        # Quiet Bluetooth headset speech (~-48 dBFS — used to fail -42 dBFS hardcoded gate!)
        await backend.send_audio(_pcm(130, 120), 16_000)
        assert backend._speaking
        await backend.close()

    asyncio.run(_run())


def test_prepare_whisper_pcm_boosts_quiet_headset_not_silence() -> None:
    import math
    import numpy as np
    from doom.audio.stt import _prepare_whisper_pcm

    # 300 Hz speech-like tone at amp=150 (peak ~0.0046, soft headset voice)
    samples = [int(150 * math.sin(2 * math.pi * 300 * i / 16_000)) for i in range(8000)]
    quiet_speech = struct.pack(f"<{len(samples)}h", *samples)
    boosted = _prepare_whisper_pcm(quiet_speech, 16_000)
    assert float(np.max(np.abs(boosted))) > 0.05  # clearly boosted up

    dead_mic = _pcm(1, 500)  # dead microphone array
    unchanged = _prepare_whisper_pcm(dead_mic, 16_000)
    assert float(np.max(np.abs(unchanged))) < 0.001  # never amplifies dead silence
