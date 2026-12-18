"""Tests for Step 2 testlog tool + live user fixes (camera, terminal, bare DOOM DOOM wake reply)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from doom.instant import clarify_if_ambiguous
from doom.testlog import format_summary, load_trials, record_trial, summarize_trials


def test_bare_wake_word_returns_listening_reply():
    assert clarify_if_ambiguous("DOOM DOOM,") == "Yes, I'm listening! What should I do?"
    assert clarify_if_ambiguous("DOOM DOOM") == "Yes, I'm listening! What should I do?"
    assert clarify_if_ambiguous("Hey DOOM DOOM!") == "Yes, I'm listening! What should I do?"


def test_executor_resolves_windows_camera_and_terminal_aliases():
    import asyncio
    import sys

    from doom.act.backend import DryRunBackend
    from doom.act.executor import Executor
    from doom.clock import SessionClock
    from doom.commands import Command

    if sys.platform != "win32":
        return
    ex = Executor(DryRunBackend(), SessionClock(), live=True)
    ex.allow_cli_open = True
    launched: list[str] = []
    with patch("os.startfile", side_effect=lambda t: launched.append(t)):
        asyncio.run(ex.execute(Command("open", {"text": "camera"}, 'open "camera"', 0), None))
        asyncio.run(ex.execute(Command("open", {"text": "Terminal"}, 'open "Terminal"', 1), None))
    assert launched[0] == "microsoft.windows.camera:"
    assert launched[1] in {"wt.exe", "powershell.exe"}


def test_testlog_record_and_summary(tmp_path: Path):
    lp = tmp_path / "testlog.jsonl"
    record_trial(command="open camera", language="en", happened="ok", correct=True, seconds=1.2, log_path=lp)
    record_trial(command="camera kholo", language="hi", happened="err", correct=False, seconds=4.5, false_trigger=True, log_path=lp)
    rows = load_trials(lp)
    assert len(rows) == 2
    s = summarize_trials(rows, idle_hours=2.0)
    assert s["total_trials"] == 2
    assert s["accuracy_by_language"]["en"]["accuracy_pct"] == 100.0
    assert s["accuracy_by_language"]["hi"]["accuracy_pct"] == 0.0
    assert s["false_triggers_per_hour"] == 0.5
    assert len(s["worst_5_failures"]) == 1
    assert "DOOM DOOM Test Log Summary" in format_summary(s)
