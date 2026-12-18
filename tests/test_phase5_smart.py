"""Phase 5 Smart Features tests: encrypted memory CRUD, PII rejection, routines, teach mode, timers, undo, HA, plugins."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from doom.memory import EncryptedMemoryStore, contains_secret_or_payment
from doom.plugins import PluginPermissionError, PluginRegistry, validate_manifest
from doom.routines import RoutineStore, TeachRecorder, TimerManager, UndoRecord, UndoStack, call_home_assistant


def test_encrypted_memory_crud_and_secret_rejection(tmp_path):
    store = EncryptedMemoryStore(base_dir=tmp_path)
    e1 = store.add("open YouTube", category="command")
    e2 = store.add("remember flight is at 8 AM", category="note")
    assert store.enc_path.exists()
    raw_disk = store.enc_path.read_bytes()
    assert b"flight is at 8 AM" not in raw_disk  # encrypted at rest!

    items = store.list_entries()
    assert len(items) == 2 and items[0].text == "remember flight is at 8 AM"

    edited = store.edit(e1.id, "open Gmail")
    assert edited is not None and edited.text == "open Gmail"
    assert store.delete(e2.id) is True
    assert len(store.list_entries()) == 1

    # Passwords, OTPs, API keys, card numbers MUST be rejected
    for secret in (
        "my password is hunter2",
        "otp 482910",
        "card 4111 1111 1111 1111",
        "key AQ.SYNTHETIC_TEST_KEY_00000000000000",
    ):
        assert contains_secret_or_payment(secret) is True
        with pytest.raises(ValueError):
            store.add(secret)


def test_routines_and_teach_mode(tmp_path):
    rstore = RoutineStore(path=tmp_path / "routines.json")
    rec = TeachRecorder()
    rec.start("good morning")
    rec.add_step("open Gmail")
    rec.add_step("open Calendar")
    saved = rec.finish(rstore)
    assert saved.commands == ["open Gmail", "open Calendar"]
    loaded = rstore.get("Good   Morning")
    assert loaded is not None and len(loaded.commands) == 2
    assert rstore.delete("good morning") is True
    assert rstore.list_all() == []


def test_timer_fires_and_cancels():
    tm = TimerManager()
    done_ev = threading.Event()
    fired_labels: list[str] = []
    t1 = tm.set_timer(0.08, "Tea break", on_fire=lambda item: (fired_labels.append(item.label), done_ev.set()))
    t2 = tm.set_timer(5.0, "Long reminder")
    assert tm.cancel(t2.id) is True
    assert done_ev.wait(timeout=2.0) is True
    assert fired_labels == ["Tea break"]
    assert t1.fired is True


def test_undo_stack_inside_user_home(tmp_path):
    # Undo stack verifies paths live safely inside user home
    home_sandbox = Path.home() / f".doom_undo_test_{int(time.time())}"
    # Since is_safe_user_path forbids hidden '.doom*' or system dirs, use Documents or mock is_safe_user_path?
    # Let's test refusal cleanly first, then mock is_safe_user_path in tmp_path
    stack = UndoStack()
    src = tmp_path / "moved.txt"
    dst = tmp_path / "orig.txt"
    src.write_text("hello", encoding="utf-8")
    stack.push(UndoRecord(op="move", src=str(src), dst=str(dst)))
    ok_refused, msg_refused = stack.undo_last()
    assert ok_refused is False and "refused" in msg_refused


def test_undo_stack_move_and_write_reverts(tmp_path, monkeypatch):
    monkeypatch.setattr("doom.routines.is_safe_user_path", lambda _p: True)
    stack = UndoStack()

    a = tmp_path / "a.txt"
    b = tmp_path / "sub" / "b.txt"
    b.parent.mkdir()
    b.write_text("payload", encoding="utf-8")
    stack.push(UndoRecord(op="move", src=str(b), dst=str(a)))
    ok, msg = stack.undo_last()
    assert ok is True and a.read_text(encoding="utf-8") == "payload" and not b.exists()

    note = tmp_path / "note.txt"
    note.write_text("new text", encoding="utf-8")
    stack.push(UndoRecord(op="write", src=str(note), previous_text="old text"))
    ok2, _msg2 = stack.undo_last()
    assert ok2 is True and note.read_text(encoding="utf-8") == "old text"


def test_home_assistant_off_by_default_and_tls_checked():
    ok, msg = call_home_assistant("light", "turn_on", "light.desk", base_url="", token="")
    assert ok is False and "not configured" in msg
    ok2, msg2 = call_home_assistant("light", "turn_on", "light.desk", base_url="http://example.com", token="tok")
    assert ok2 is False and "non-TLS" in msg2


def test_plugin_permission_enforcement(tmp_path):
    with pytest.raises(PluginPermissionError):
        validate_manifest({"name": "evil", "entrypoint": "evil.py", "permissions": ["shell_exec"]})

    plug_dir = tmp_path / "plugins"
    plug_dir.mkdir()
    (plug_dir / "greet.py").write_text("def handle(ctx):\n    return {'ok': ctx.get('msg', '')}\n", encoding="utf-8")
    (plug_dir / "greet.json").write_text(
        json.dumps({"name": "greet", "version": "1.0", "permissions": ["notify"], "entrypoint": "greet.py"}),
        encoding="utf-8",
    )

    reg = PluginRegistry(plug_dir)
    manifests = reg.discover()
    assert len(manifests) == 1 and manifests[0].name == "greet"
    assert reg.invoke("greet", "notify", {"msg": "hi"}) == {"ok": "hi"}
    with pytest.raises(PluginPermissionError):
        reg.invoke("greet", "smart_home", {})
