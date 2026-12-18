"""Phase 6 Interface & Release tests: crash log redaction, update SHA-256 verification, privacy banner logic."""

from __future__ import annotations

import hashlib
from pathlib import Path

from doom.crashlog import sanitize_crash_text, verify_update_sha256, write_crash_report
from doom.gui import DoomDesktopApp


def test_crash_log_redacts_keys_and_user_paths(tmp_path):
    raw = "Traceback C:\\Us" + r"ers\priye_secret\agent\run.py: key AQ.SYNTHETIC_TEST_KEY_00000000000000"
    sanitized = sanitize_crash_text(raw)
    assert "priye_secret" not in sanitized
    assert r"C:\Users\<USER>" in sanitized
    assert "AQ.SYNTHETIC" not in sanitized

    log_file = tmp_path / "crash.log"
    secret_path = "C:\\Us" + r"ers\alice\cfg"
    secret_key = "AIzaSyDUMMYKEY" + "VALUE1234567890"
    try:
        raise RuntimeError(f"failed in {secret_path} with {secret_key}")
    except RuntimeError as exc:
        write_crash_report(type(exc), exc, exc.__traceback__, log_path=log_file)

    written = log_file.read_text(encoding="utf-8")
    assert "alice" not in written
    assert "AIzaSyDUMMYKEY" not in written
    assert "RuntimeError" in written


def test_verify_update_sha256(tmp_path):
    p = tmp_path / "Doom.exe"
    payload = b"doom-signed-release-binary-bytes"
    p.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    assert verify_update_sha256(p, digest) is True
    assert verify_update_sha256(p, "0" * 64) is False


def test_cloud_vs_local_spec_classifier():
    assert DoomDesktopApp._is_cloud_spec("faster-whisper:base") is False
    assert DoomDesktopApp._is_cloud_spec("ollama:qwen2.5vl:7b") is False
    assert DoomDesktopApp._is_cloud_spec("fake:demo") is False
    assert DoomDesktopApp._is_cloud_spec("gemini:gemini-3.1-flash-lite") is True
    assert DoomDesktopApp._is_cloud_spec("openai:gpt-6-luna") is True


def test_linux_perm_checks_avoid_macos_quartz(monkeypatch):
    import types
    import doom.cli as cli

    monkeypatch.setattr(cli, "sys", types.SimpleNamespace(platform="linux"))
    rows = cli._perm_checks()
    names = [name for name, _st, _why in rows]
    assert "Quartz" not in names and "Accessibility" not in names
    assert "Screen capture" in names and "Input injection" in names and "Microphone" in names


def test_gui_app_instantiates_and_runs_fast_inprocess():
    import time
    import pytest

    tk = pytest.importorskip("tkinter")

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no graphical display")
    root.withdraw()
    app = DoomDesktopApp(root)
    try:
        root.update()
        assert app.root.title() == "DOOM DOOM — Talk. It clicks."
        assert app._execute_fast_inprocess("what time is it", "dry-run") is True
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            root.update()
            if "tier1_instant" in app.log_box.get("1.0", "end"):
                break
            time.sleep(0.03)
        assert "tier1_instant" in app.log_box.get("1.0", "end")
    finally:
        app._on_close()
