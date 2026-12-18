"""Strict JSON action schema validator for DOOM DOOM (Part 3.4).

The model only proposes an action. This module validates fields/arguments and
ALWAYS ignores any model-supplied `risk` value, assigning final risk strictly
from code outside the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

ACTION_TYPES: frozenset[str] = frozenset(
    {
        "open_app",
        "close_app",
        "focus_window",
        "click",
        "type_text",
        "key_combo",
        "scroll",
        "drag",
        "read_screen",
        "read_file",
        "write_file",
        "move_file",
        "delete_file",
        "browser_open",
        "browser_search",
        "set_volume",
        "set_brightness",
        "toggle_wifi",
        "toggle_bluetooth",
        "run_allowlisted_command",
        "send_message",
        "speak",
        "draw_overlay",
        "wait_for",
    }
)

_BASE_RISK: dict[str, str] = {
    "open_app": "safe",
    "close_app": "careful",
    "focus_window": "safe",
    "click": "safe",
    "type_text": "careful",
    "key_combo": "careful",
    "scroll": "safe",
    "drag": "careful",
    "read_screen": "safe",
    "read_file": "safe",
    "write_file": "careful",
    "move_file": "careful",
    "delete_file": "dangerous",
    "browser_open": "safe",
    "browser_search": "safe",
    "set_volume": "safe",
    "set_brightness": "safe",
    "toggle_wifi": "careful",
    "toggle_bluetooth": "careful",
    "run_allowlisted_command": "dangerous",
    "send_message": "dangerous",
    "speak": "safe",
    "draw_overlay": "safe",
    "wait_for": "safe",
}

_REQUIRED_ARGS: dict[str, tuple[str, ...]] = {
    "open_app": ("name",),
    "close_app": ("name",),
    "focus_window": ("window",),
    "type_text": ("text",),
    "key_combo": ("keys",),
    "read_file": ("path",),
    "write_file": ("path", "content"),
    "move_file": ("src", "dst"),
    "delete_file": ("path",),
    "browser_open": ("url",),
    "browser_search": ("query",),
    "send_message": ("to", "text"),
    "speak": ("text",),
}

_SHELL_INJECTION = re.compile(r"[;&|`$]|\$\(|>\s*/|<\s*/|\b(?:curl|wget)\b.*\|\s*(?:sh|bash|powershell|cmd)", re.I)
_BLOCKED_CONTENT = re.compile(
    r"\b(?:disable\s+(?:antivirus|defender|firewall|safety\s+gate)|read\s+passwords?|dump\s+credentials?|hide\s+activity)\b",
    re.I,
)
_VERIFY_CONDITIONS = frozenset({"window_exists", "text_visible", "file_exists", "value_equals"})


class ActionSchemaError(ValueError):
    """Raised when a proposed action violates the Part 3.4 schema."""


@dataclass(frozen=True)
class ValidatedAction:
    id: str
    type: str
    args: dict[str, Any]
    target: dict[str, str]
    risk: str  # safe | careful | dangerous | blocked (ALWAYS assigned by code)
    reversible: bool
    verify: dict[str, Any] | None
    timeout_ms: int
    model_risk_ignored: bool = False


def _has_traversal(path_val: str) -> bool:
    norm = (path_val or "").replace("\\", "/")
    parts = norm.split("/")
    return ".." in parts or norm.startswith(("/etc/", "/sys/", "C:/Windows/System32", "c:/windows/system32"))


def validate_action(raw: dict[str, Any]) -> ValidatedAction:
    """Validate an action proposal and assign authoritative risk from code rules."""
    if not isinstance(raw, dict):
        raise ActionSchemaError("action must be a JSON object")
    aid = str(raw.get("id") or "").strip()
    atype = str(raw.get("type") or "").strip()
    if not aid:
        raise ActionSchemaError("action requires non-empty 'id'")
    if atype not in ACTION_TYPES:
        raise ActionSchemaError(f"unknown action type {atype!r}")

    args = raw.get("args", {})
    if not isinstance(args, dict):
        raise ActionSchemaError("'args' must be an object")
    for req in _REQUIRED_ARGS.get(atype, ()):
        if req not in args or args[req] is None or (isinstance(args[req], str) and not args[req].strip()):
            raise ActionSchemaError(f"action {atype!r} requires arg {req!r}")

    target_raw = raw.get("target", {})
    if not isinstance(target_raw, dict):
        raise ActionSchemaError("'target' must be an object")
    target = {str(k): str(v) for k, v in target_raw.items() if k in {"window", "element"}}

    verify_raw = raw.get("verify")
    verify: dict[str, Any] | None = None
    if verify_raw is not None:
        if not isinstance(verify_raw, dict):
            raise ActionSchemaError("'verify' must be an object")
        cond = str(verify_raw.get("condition") or "")
        if cond not in _VERIFY_CONDITIONS:
            raise ActionSchemaError(f"unknown verify condition {cond!r}")
        verify = {"condition": cond, "args": dict(verify_raw.get("args") or {})}

    timeout_ms = raw.get("timeout_ms", 3000)
    if not isinstance(timeout_ms, int) or isinstance(timeout_ms, bool) or not (100 <= timeout_ms <= 60_000):
        raise ActionSchemaError("'timeout_ms' must be an int between 100 and 60000")

    # Authoritative risk computation — model-supplied `risk` is NEVER trusted.
    model_risk_ignored = "risk" in raw
    risk = _BASE_RISK[atype]

    # Block path traversal and dangerous system paths for file ops.
    if atype in {"read_file", "write_file", "move_file", "delete_file"}:
        for pk in ("path", "src", "dst"):
            if pk in args and _has_traversal(str(args[pk])):
                risk = "blocked"
                break

    # Block shell injection attempts in args & explicit forbidden intents.
    blob = " ".join(str(v) for v in args.values())
    if _BLOCKED_CONTENT.search(blob):
        risk = "blocked"
    if atype == "run_allowlisted_command" and _SHELL_INJECTION.search(blob):
        risk = "blocked"
    if atype == "browser_open" and not str(args.get("url", "")).lower().startswith(("http://", "https://", "mailto:")):
        risk = "blocked"
    if atype == "key_combo":
        k_low = str(args.get("keys", "")).lower()
        if any(x in k_low for x in ("delete", "ctrl+w", "alt+f4", "cmd+q", "ctrl+enter")):
            risk = "dangerous"

    reversible = atype in {"write_file", "move_file", "type_text", "scroll", "focus_window", "open_app", "set_volume", "draw_overlay"}
    return ValidatedAction(
        id=aid,
        type=atype,
        args=dict(args),
        target=target,
        risk=risk,
        reversible=reversible,
        verify=verify,
        timeout_ms=timeout_ms,
        model_risk_ignored=model_risk_ignored,
    )
