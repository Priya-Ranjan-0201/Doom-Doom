"""Phase 2 Voice tests: EchoGuard, barge-in, wake word, DOOM stop/ruko, clarification."""

from __future__ import annotations

import asyncio
import math
import struct

from doom import instant
from doom.audio.echo import EchoGuard
from doom.audio.stt import FakeSTT
from doom.audio.voice import VoicePipeline
from doom.audio.wake import match_wake_or_stop
from doom.decide.fake import FakeDecider


def _pcm_tone(seconds: float, *, rate: int = 16000, hz: float = 440.0, amp: int = 6000) -> bytes:
    n = int(rate * seconds)
    return b"".join(struct.pack("<h", int(amp * math.sin(2 * math.pi * hz * i / rate))) for i in range(n))


def test_echo_guard_suppresses_self_voice_and_allows_user_voice():
    eg = EchoGuard(tail_s=0.5, memory_s=8.0)
    eg.record_spoken("It is 5:10 PM.", est_duration_s=2.0)
    assert eg.is_speaking() is True
    assert eg.is_self_echo("It is 5:10 PM") is True
    assert eg.is_self_echo("open YouTube") is False
    eg.clear_speaking()
    assert eg.is_speaking() is False


def test_voice_pipeline_drops_self_echo():
    eg = EchoGuard(tail_s=0.5, memory_s=8.0)
    eg.record_spoken("Opened YouTube in your browser", est_duration_s=3.0)
    stt = FakeSTT("Opened YouTube in your browser")
    seen: list[str] = []
    pipe = VoicePipeline(
        stt,
        FakeDecider(),
        on_final=lambda t: seen.append(t),
        echo_guard=eg,
    )

    async def chunks():
        yield _pcm_tone(1.0, rate=16000, hz=440.0, amp=6000), 16000
        yield b"\x00\x00" * 16000, 16000

    events = asyncio.run(pipe.run(chunks()))
    assert seen == []
    assert any(ev.kind == "echo_dropped" for ev in events)


def test_local_stop_commands_en_and_hindi():
    for phrase in ("DOOM DOOM stop", "DOOM DOOM ruko", "DOOM stop", "DOOM ruko", "ruko", "band karo"):
        assert instant.is_stop_command(phrase)
        intent = instant.match(phrase)
        assert intent is not None and intent.kind == "stop"
        assert instant.plan(intent, 1280, 720) == ['say "Stopped."', 'done "stopped by user"']


def test_wake_word_detection_and_self_echo_filter():
    assert match_wake_or_stop("Hey DOOM DOOM open YouTube") == "wake"
    assert match_wake_or_stop("Open DOOM DOOM") == "wake"
    assert match_wake_or_stop("DOOM DOOM") == "wake"
    assert match_wake_or_stop("DOOM DOOM ruko") == "stop"
    assert match_wake_or_stop("DOOM DOOM stop") == "stop"
    # False triggers must NOT wake DOOM DOOM
    for false_trigger in (
        "the weather is sunny",
        "doom is a classic video game",
        "that spelled doom for the project",
        "doomsday clock is ticking",
        "clean the room and bloom",
    ):
        assert match_wake_or_stop(false_trigger) is None, f"False wake on {false_trigger!r}"


def test_clarify_if_ambiguous_en_and_hinglish():
    assert instant.clarify_if_ambiguous("open") == "What would you like me to open?"
    assert instant.clarify_if_ambiguous("kholo") == "Kya kholna hai? App ya website bataiye."
    assert instant.clarify_if_ambiguous("open YouTube") is None


def test_gui_parse_hotkey_variants():
    from doom.gui import DoomDesktopApp

    assert DoomDesktopApp._parse_hotkey("alt+d") == (0x0001, ord("D"))
    assert DoomDesktopApp._parse_hotkey("ctrl+shift+k") == (0x0002 | 0x0004, ord("K"))
    assert DoomDesktopApp._parse_hotkey("win+space") == (0x0008, ord("D"))


def test_local_decider_accepts_hinglish_voice_commands():
    from doom.decide.base import Question
    from doom.decide.local import LocalDecider

    q = Question("addressed_to_agent", "predicate", "Is this for the agent?")
    decider = LocalDecider()
    for phrase in ("youtube kholo", "awaz badhao", "time kya hai", "gaana bajao", "volume down"):
        ans = asyncio.run(decider.decide([q], text=phrase))[0]
        assert ans.probability >= 0.8, f"expected >=0.8 for {phrase!r}, got {ans.probability}"
    chatter = asyncio.run(decider.decide([q], text="nice weather today"))[0]
    assert chatter.probability < 0.5


def test_mic_device_resolution():
    from doom.audio.sources import _resolve_device

    class FakeSD:
        def query_devices(self):
            return [
                {"name": "Microsoft Sound Mapper", "max_input_channels": 2},
                {"name": "Microphone Array (AMD)", "max_input_channels": 2},
                {"name": "Headset (Nirvana Crystl)", "max_input_channels": 1},
            ]

    sd = FakeSD()
    assert _resolve_device(sd, "[2] Headset (Nirvana Crystl) (Windows DirectSound)") == 2
    assert _resolve_device(sd, "Nirvana") == 2
    assert _resolve_device(sd, "auto (Windows Default Mic)") is None


def test_devanagari_hindi_wake_stop_and_decider():
    from doom.audio.utterance import is_stop
    from doom.decide.base import Question
    from doom.decide.local import LocalDecider

    assert match_wake_or_stop("हे डूम डूम यूट्यूब खोलो") == "wake"
    assert match_wake_or_stop("डूम डूम रुको") == "stop"
    assert instant.is_stop_command("डूम डूम बंद करो")
    assert is_stop("डूम डूम रुको")

    q = Question("addressed_to_agent", "predicate", "Is this for the agent?")
    decider = LocalDecider()
    for phrase in ("यूट्यूब खोलो", "नीचे स्क्रॉल करो", "बैटरी कितनी है"):
        ans = asyncio.run(decider.decide([q], text=phrase))[0]
        assert ans.probability >= 0.8


def test_whisper_pcm_conditioning_boosts_quiet_speech_without_boosting_silence():
    import pytest

    np = pytest.importorskip("numpy")
    from doom.audio.stt import _prepare_whisper_pcm

    # Soft speech (~0.02 peak with DC bias) gets boosted cleanly toward ~0.70 peak and centered
    t = np.linspace(0, 0.5, 8000, endpoint=False)
    soft_dc = ((0.02 * np.sin(2 * np.pi * 220 * t) + 0.05) * 32768.0).astype(np.int16).tobytes()
    out = _prepare_whisper_pcm(soft_dc, 16000)
    assert abs(float(np.mean(out))) < 1e-4
    assert float(np.max(np.abs(out))) > 0.15

    # Pure quiet noise (~0.0005 peak) stays quiet (not amplified into fake speech)
    quiet = (0.0005 * np.sin(2 * np.pi * 60 * t) * 32768.0).astype(np.int16).tobytes()
    q_out = _prepare_whisper_pcm(quiet, 16000)
    assert float(np.max(np.abs(q_out))) < 0.002
