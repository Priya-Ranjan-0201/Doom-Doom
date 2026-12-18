"""Allowlisted Windows system controls, sensitive-context guards, and action verification."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .act.uia_win import foreground_summary, list_windows

_PROTECTED_CONTEXT = re.compile(
    r"\b(?:lock\s+screen|windows\s+default\s+lock\s+screen|user\s+account\s+control|"
    r"consent\s+ui|captcha|verify\s+you\s+are\s+human|recaptcha|turnstile|hcaptcha|"
    r"enter\s+password|one-time\s+password|enter\s+otp|enter\s+pin)\b",
    re.I,
)
_AUTH_HANDOFF = re.compile(
    r"\b(?:sign\s+in|log\s+in|scan\s+(?:the\s+)?qr|two-factor|2fa|verification\s+code|"
    r"authenticate\s+to\s+continue|allow\s+access|grant\s+permission)\b",
    re.I,
)


def detect_auth_prompt(text: str) -> str | None:
    """Return a friendly handoff message when manual login, QR scan, or permission is required."""
    m = _AUTH_HANDOFF.search(text or "")
    if not m:
        return None
    return (
        f"Manual action needed ({m.group(0)}). Please finish signing in or allowing access, "
        "then tell me to continue."
    )
_PASSWORD_ROLES = frozenset({"axpasswordfield", "password", "passwordbox", "pinbox"})

_ALLOWED_SETTINGS_URIS: dict[str, str] = {
    "wifi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth",
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "power": "ms-settings:powersleep",
}


def is_protected_ui_context(window_title: str = "", focused_role: str = "") -> bool:
    """True when the foreground UI is a Lock screen, UAC prompt, CAPTCHA, or password field."""
    if (focused_role or "").strip().lower() in _PASSWORD_ROLES:
        return True
    return bool(_PROTECTED_CONTEXT.search(window_title or ""))


def is_safe_user_path(path: Path) -> bool:
    """True only for non-hidden targets strictly inside the user's home directory (excluding system dirs)."""
    try:
        resolved = path.expanduser().resolve()
        home = Path.home().resolve()
        resolved.relative_to(home)
    except Exception:
        return False
    lower_parts = {p.lower() for p in resolved.parts}
    forbidden = {"appdata", "windows", "system32", ".ssh", ".gnupg", ".aws", ".doom"}
    return resolved != Path.home().resolve() and not (lower_parts & forbidden)


def safe_create_folder(path: Path) -> tuple[bool, str]:
    if not is_safe_user_path(path):
        return False, f"refused path outside user workspace: {path}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        return verify_action("path_exists", str(path))
    except OSError as exc:
        return False, str(exc)


def backup_file(path: Path, backup_dir: Path | None = None) -> Path | None:
    """Create a timestamped backup in ~/.doom/backups before mutating an existing file."""
    if not path.exists() or not path.is_file():
        return None
    dest_dir = backup_dir or (Path.home() / ".doom" / "backups")
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"{path.stem}.{stamp}{path.suffix}"
    shutil.copy2(str(path), str(dest))
    return dest


def safe_write_file(path: Path, content: str, *, backup_dir: Path | None = None) -> tuple[bool, str, Path | None]:
    """Careful-level write inside safe user paths; always backs up existing files first."""
    if not is_safe_user_path(path):
        return False, "refused path outside safe user directories", None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        bk = backup_file(path, backup_dir=backup_dir)
        path.write_text(content, encoding="utf-8")
        ok, detail = verify_action("path_exists", str(path))
        return ok, detail, bk
    except OSError as exc:
        return False, str(exc), None


def safe_move_file(src: Path, dst: Path) -> tuple[bool, str, dict[str, str] | None]:
    """Careful-level move inside user directories; backs up and returns (ok, detail, undo_record)."""
    if not is_safe_user_path(src) or not is_safe_user_path(dst):
        return False, "refused path outside safe user directories", None
    if not src.exists():
        return False, f"source does not exist: {src}", None
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        backup_file(dst)
        final_dst = Path(shutil.move(str(src), str(dst)))
        ok, detail = verify_action("path_exists", str(final_dst))
        undo = {"op": "move", "src": str(final_dst), "dst": str(src)} if ok else None
        return ok, detail, undo
    except OSError as exc:
        return False, str(exc), None


def verify_action(
    kind: str,
    expected: str,
    *,
    retry_fn: Callable[[], None] | None = None,
    attempts: int = 2,
    delay_s: float = 0.25,
) -> tuple[bool, str]:
    """Verify an OS action took effect; retry once via `retry_fn` before failing honestly."""
    for idx in range(max(1, attempts)):
        if kind == "path_exists":
            p = Path(expected)
            if p.exists():
                return True, f"verified path exists: {p.name}"
        elif kind == "window_open":
            q = expected.lower()
            if any(q in w.title.lower() for w in list_windows()) or q in foreground_summary().lower():
                return True, f"verified window active: {expected}"
        else:
            return False, f"unknown verification kind: {kind}"
        if idx == 0 and retry_fn is not None:
            try:
                retry_fn()
            except Exception:
                pass
            time.sleep(delay_s)
    return False, f"verification failed for {kind} ({expected})"


def open_system_setting(kind: str) -> tuple[bool, str]:
    """Open an allowlisted Windows Settings URI (zero shell interpolation)."""
    uri = _ALLOWED_SETTINGS_URIS.get((kind or "").strip().lower())
    if not uri:
        return False, f"unsupported setting: {kind}"
    if sys.platform != "win32":
        return False, f"Windows-only URI: {uri}"
    try:
        os.startfile(uri)  # type: ignore[attr-defined]
        return True, f"opened {uri}"
    except OSError as exc:
        return False, str(exc)


def set_brightness_pct(pct: int) -> tuple[bool, str]:
    """Set laptop display brightness (0..100) via WMI (no arbitrary shell)."""
    clamped = max(0, min(100, int(pct)))
    if sys.platform != "win32":
        return False, "brightness control is Windows-only"
    ps = (
        f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
        f".WmiSetBrightness(1, {clamped})"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0:
            return True, f"brightness set to {clamped}%"
        return False, (res.stderr or res.stdout or "WMI brightness failed").strip()
    except Exception as exc:
        return False, str(exc)


def wifi_status() -> str:
    """Return read-only Wi-Fi interface summary on Windows."""
    if sys.platform != "win32":
        return "Wi-Fi check only available on Windows"
    try:
        res = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for line in res.stdout.splitlines():
            if "State" in line or "SSID" in line and "BSSID" not in line:
                return line.strip()
        return "Wi-Fi status checked"
    except Exception as exc:
        return f"Wi-Fi check failed: {exc}"
