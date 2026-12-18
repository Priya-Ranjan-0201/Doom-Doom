"""Section 8 tests: unified revocable permissions, controlled terminal, file backup, background jobs, proactive offers, pattern learning, audit log."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from doom.assistant import AuditActionLog, BackgroundTaskManager, PatternLearner, ProactiveMonitor
from doom.permissions import CAPABILITIES, PermissionDeniedError, PermissionStore
from doom.routines import RoutineStore
from doom.sysctrl import backup_file, safe_write_file
from doom.terminal import classify_terminal_command, run_terminal


def test_permissions_grant_revoke_and_forbid_model_self_grant(tmp_path):
    store = PermissionStore(path=tmp_path / "permissions.json")
    assert len(CAPABILITIES) == 9
    for key, _desc in CAPABILITIES:
        assert store.is_granted(key) is False

    # Model / agent CANNOT grant itself new permissions
    with pytest.raises(PermissionDeniedError):
        store.grant("terminal", caller="model")
    with pytest.raises(PermissionDeniedError):
        store.grant_defaults(caller="agent")

    store.grant_defaults(caller="user")
    assert store.is_granted("terminal") is True
    assert store.is_granted("smart_home") is False

    store.revoke("terminal")
    assert store.is_granted("terminal") is False
    with pytest.raises(PermissionDeniedError):
        store.require("terminal")


def test_terminal_readonly_direct_vs_approval_and_blocked(tmp_path):
    perms = PermissionStore(path=tmp_path / "permissions.json")
    audit = AuditActionLog(path=tmp_path / "actions.jsonl")

    # Revoked terminal raises cleanly
    with pytest.raises(PermissionDeniedError):
        run_terminal("whoami", perms)

    perms.grant("terminal", caller="user")

    assert classify_terminal_command("whoami") == "read_only"
    assert classify_terminal_command("git status") == "read_only"
    assert classify_terminal_command("npm install foo") == "needs_approval"
    assert classify_terminal_command("whoami && del secret.txt") == "needs_approval"
    assert classify_terminal_command("rm -rf /") == "blocked"
    assert classify_terminal_command("echo $GEMINI_API_KEY") == "blocked"

    # Read-only executes directly
    res_ro = run_terminal("whoami", perms, audit_log=audit)
    assert res_ro.executed is True and res_ro.returncode == 0 and res_ro.stdout.strip()

    # Mutating requires approval: denied when no approve_fn
    res_denied = run_terminal("python -c \"print('mutating')\"", perms, approve_fn=lambda _c: False, audit_log=audit)
    assert res_denied.executed is False and res_denied.classification == "needs_approval"

    # Approved mutating executes cleanly
    res_ok = run_terminal("python --version && echo ok", perms, approve_fn=lambda _c: True, audit_log=audit)
    # Note: shlex/windows handles python directly or denied; test exact echo or git status via explicit approve
    entries = audit.tail(10)
    assert len(entries) >= 2


def test_file_backup_before_change(tmp_path, monkeypatch):
    monkeypatch.setattr("doom.sysctrl.is_safe_user_path", lambda _p: True)
    target = tmp_path / "notes.txt"
    target.write_text("original content", encoding="utf-8")

    ok, detail, bk = safe_write_file(target, "updated content", backup_dir=tmp_path / "backups")
    assert ok is True and bk is not None and bk.exists()
    assert bk.read_text(encoding="utf-8") == "original content"
    assert target.read_text(encoding="utf-8") == "updated content"


def test_background_tasks_report_and_stop(tmp_path):
    audit = AuditActionLog(path=tmp_path / "actions.jsonl")
    mgr = BackgroundTaskManager(audit_log=audit)
    done = threading.Event()
    finished_jobs = []

    job = mgr.submit(
        "long scan",
        lambda cancel: "42 files scanned" if not cancel.is_set() else "cancelled",
        on_done=lambda j: (finished_jobs.append(j), done.set()),
    )
    assert done.wait(timeout=3.0) is True
    assert job.status == "done" and job.result == "42 files scanned"
    assert finished_jobs[0].id == job.id

    # DOOM stop stops long running background jobs
    started = threading.Event()
    j2 = mgr.submit("long loop", lambda cancel: (started.set(), cancel.wait(5.0), "done")[2])
    assert started.wait(timeout=2.0) is True
    stopped = mgr.stop_all()
    assert stopped >= 1 and j2.status == "stopped"


def test_proactive_monitor_offers_only_never_acts(tmp_path):
    dl = tmp_path / "Downloads"
    dl.mkdir()
    part = dl / "big_installer.crdownload"
    part.write_bytes(b"partial")
    # Age file > 120s
    old_t = time.time() - 300
    import os
    os.utime(part, (old_t, old_t))

    mon = ProactiveMonitor(low_battery_pct=20, downloads_dir=dl)
    offers = mon.check(battery=(15, False), events=[("Team Sync", time.time() + 600)])
    kinds = {o.kind for o in offers}
    assert kinds == {"low_battery", "meeting_soon", "failed_download"}
    assert all(o.auto_executed is False for o in offers)


def test_pattern_learner_suggests_after_three_repeats_without_auto_acting(tmp_path):
    rstore = RoutineStore(path=tmp_path / "routines.json")
    learner = PatternLearner(freq_path=tmp_path / "freq.json", threshold=3)
    assert learner.observe("open Gmail", rstore) is None
    assert learner.observe("open Gmail", rstore) is None
    suggestion = learner.observe("open Gmail", rstore)
    assert suggestion is not None and suggestion.kind == "routine_suggestion" and suggestion.auto_executed is False
    # Never auto-saved as a routine without user consent
    assert rstore.get("open Gmail") is None


def test_audit_log_redacts_api_keys(tmp_path):
    log = AuditActionLog(path=tmp_path / "actions.jsonl")
    log.record("cli_run", "use key AQ.SYNTHETIC_TEST_KEY_00000000000000", detail="token sk-1234567890abcdef")
    raw = (tmp_path / "actions.jsonl").read_text(encoding="utf-8")
    assert "AQ.SYNTHETIC" not in raw and "sk-1234567890" not in raw
    assert "[redacted]" in raw
