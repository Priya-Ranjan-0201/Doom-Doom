"""Section 8 controlled terminal runner: read-only runs directly, all others require approval."""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

from .permissions import PermissionStore
from .redact import redact

_CHAINING = re.compile(r"(?:[;&|`<>]|\$\(|>\s*>|2>)")

_BLOCKED_TERMINAL = re.compile(
    r"(?:\brm\s+-[rf]*r[rf]*\b|\bdel\s+/[sqf]|\brd\s+/s|\brmdir\s+/s|\bformat\b|\breg\s+delete\b|"
    r"\bnetsh\s+(?:adv)?firewall|\bset-mppreference\b|\bdisable\w*defender\b|\bsudo\s+rm\b|"
    r"\b(?:curl|wget|iwr|invoke-webrequest)\b[^|]*\|\s*(?:sh|bash|zsh|pwsh|powershell|iex)\b|"
    r"\b(?:iex|invoke-expression)\b|-(?:e|enc|encodedcommand)\b|"
    r"\b(?:gemini_api_key|openai_api_key|anthropic_api_key|id_rsa|\.ssh|memory\.key)\b)",
    re.I,
)

_READONLY_PREFIXES: tuple[str, ...] = (
    "ls",
    "dir",
    "pwd",
    "whoami",
    "hostname",
    "date",
    "time",
    "echo",
    "uname",
    "ipconfig",
    "ifconfig",
    "systeminfo",
    "tasklist",
    "nvidia-smi",
    "git status",
    "git log",
    "git diff",
    "git branch",
    "python --version",
    "python3 --version",
    "doom doctor",
    "doom bench trilingual",
    "get-childitem",
    "get-process",
    "get-date",
    "get-psdrive",
)


@dataclass(frozen=True)
class TerminalResult:
    command: str
    classification: str  # "read_only" | "needs_approval" | "blocked"
    executed: bool
    returncode: int | None
    stdout: str
    stderr: str
    reason: str = ""


def classify_terminal_command(cmd: str) -> str:
    """Classify a command into 'blocked' | 'read_only' | 'needs_approval'."""
    raw = (cmd or "").strip()
    if not raw or "\n" in raw or "\r" in raw:
        return "blocked"
    if _BLOCKED_TERMINAL.search(raw):
        return "blocked"
    if _CHAINING.search(raw):
        return "needs_approval"
    low = " ".join(raw.lower().split())
    for prefix in _READONLY_PREFIXES:
        if low == prefix or low.startswith(prefix + " "):
            # Prevent git diff/log --output or dangerous flags
            if "git " in low and any(bad in low for bad in ("--ext-diff", "--exec", "-c ")):
                return "needs_approval"
            return "read_only"
    return "needs_approval"


def _exec_argv(cmd: str) -> list[str]:
    low = cmd.strip().lower()
    if sys.platform == "win32":
        if low.startswith(("get-", "dir ", "dir")) or low == "dir":
            return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd]
        return shlex.split(cmd, posix=False)
    return shlex.split(cmd)


def run_terminal(
    cmd: str,
    perms: PermissionStore,
    *,
    approve_fn: Callable[[str], bool] | None = None,
    audit_log=None,
    timeout_s: float = 15.0,
) -> TerminalResult:
    """Run read-only terminal commands directly; require explicit user approval for all others."""
    perms.require("terminal")
    cls = classify_terminal_command(cmd)
    if cls == "blocked":
        if audit_log is not None:
            audit_log.record("terminal", redact(cmd), level="blocked", permission="terminal", status="blocked")
        return TerminalResult(cmd, cls, False, None, "", "", "blocked by safety policy")

    if cls == "needs_approval":
        approved = bool(approve_fn and approve_fn(cmd))
        if not approved:
            if audit_log is not None:
                audit_log.record("terminal", redact(cmd), level="careful", permission="terminal", status="denied_by_user")
            return TerminalResult(cmd, cls, False, None, "", "", "user did not approve mutating terminal command")

    try:
        argv = _exec_argv(cmd)
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
        )
        out = redact(proc.stdout or "")
        err = redact(proc.stderr or "")
        if audit_log is not None:
            audit_log.record("terminal", redact(cmd), level="safe" if cls == "read_only" else "careful", permission="terminal", status=f"exit_{proc.returncode}")
        return TerminalResult(cmd, cls, True, proc.returncode, out, err, "ok")
    except Exception as exc:
        if audit_log is not None:
            audit_log.record("terminal", redact(cmd), level="careful", permission="terminal", status="error", detail=str(exc))
        return TerminalResult(cmd, cls, False, None, "", redact(str(exc)), f"execution failed: {type(exc).__name__}")
