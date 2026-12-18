"""Phase 4 System Control tests: media/volume keys, verification + retry, protected UI refusal, overlay."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from doom.act.executor import Executor
from doom.act.windows import VK_NAMES
from doom.clock import SessionClock
from doom.commands import parse_line
from doom.route import route_command
from doom.sysctrl import (
    is_protected_ui_context,
    is_safe_user_path,
    open_system_setting,
    safe_create_folder,
    safe_move_file,
    verify_action,
)


def test_windows_media_and_volume_vks():
    assert VK_NAMES["volumeup"] == 0xAF
    assert VK_NAMES["volumedown"] == 0xAE
    assert VK_NAMES["mute"] == 0xAD
    assert VK_NAMES["mediaplaypause"] == 0xB3
    assert VK_NAMES["medianext"] == 0xB0
    assert VK_NAMES["mediaprev"] == 0xB1


def test_sys_routes_en_and_hinglish():
    assert route_command("awaz badhao").intent == "sys_vol_up"
    assert route_command("volume down").intent == "sys_vol_down"
    assert route_command("gaana bajao").intent == "sys_media_toggle"
    assert route_command("agla gaana").intent == "sys_media_next"
    assert route_command("wifi settings").lines[0] == "press win+a"
    assert route_command("minimize window").lines[0] == "press win+down"


def test_protected_ui_context_blocks_automation():
    assert is_protected_ui_context("Windows Default Lock Screen") is True
    assert is_protected_ui_context("User Account Control") is True
    assert is_protected_ui_context("Cloudflare Verify you are human - CAPTCHA") is True
    assert is_protected_ui_context("Sign in", focused_role="AXPasswordField") is True
    assert is_protected_ui_context("Notepad - untitled.txt") is False


def test_executor_refuses_protected_ui_when_sendinput(monkeypatch):
    class FakeSendInput:
        name = "sendinput"

        def post(self, _e):
            raise AssertionError("should not post on protected UI")

    monkeypatch.setattr("doom.act.uia_win.foreground_summary", lambda: "User Account Control")
    ex = Executor(FakeSendInput(), SessionClock(), live=True)
    res = asyncio.run(ex.execute(parse_line('type "secret"'), None))
    assert res.error is not None and "protected UI" in res.error


def test_safe_file_ops_and_verify_with_retry(tmp_path):
    # Outside user home (or disallowed path like .ssh) must be refused
    assert is_safe_user_path(Path.home() / ".ssh" / "id_rsa") is False
    ok, _detail = open_system_setting("registry_hack")
    assert ok is False

    # Retry once works when target appears after retry_fn
    target = tmp_path / "created_on_retry.txt"
    ok2, detail2 = verify_action(
        "path_exists",
        str(target),
        retry_fn=lambda: target.write_text("ok", encoding="utf-8"),
        delay_s=0.01,
    )
    assert ok2 is True and "verified path exists" in detail2

    # Honest failure if retry does not create it
    ok3, detail3 = verify_action("path_exists", str(tmp_path / "never_created.txt"), delay_s=0.01)
    assert ok3 is False and "verification failed" in detail3


def test_safe_user_file_move_inside_home():
    assert is_safe_user_path(Path.home() / "AppData" / "Local" / "test.txt") is False
    ok, detail, undo = safe_move_file(Path.home() / "AppData" / "a.txt", Path.home() / "Desktop" / "b.txt")
    assert ok is False and undo is None and "refused" in detail
