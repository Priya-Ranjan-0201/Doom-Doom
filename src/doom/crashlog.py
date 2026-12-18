"""Redacted crash logger and SHA-256 update verifier for DOOM."""

from __future__ import annotations

import hashlib
import re
import sys
import time
import traceback
from pathlib import Path

from .redact import redact

_DEFAULT_CRASH_LOG = Path.home() / ".doom" / "crash.log"
_WIN_USER_PATH = re.compile(r"([A-Za-z]:\\Users\\)[^\\/\r\n]+", re.I)


def sanitize_crash_text(text: str) -> str:
    """Strip API keys, tokens, emails, and OS username from crash traces."""
    cleaned = redact(text or "")
    cleaned = _WIN_USER_PATH.sub(r"\1<USER>", cleaned)
    return cleaned


def write_crash_report(exc_type, exc_value, exc_tb, *, log_path: Path | None = None) -> Path:
    dest = log_path or _DEFAULT_CRASH_LOG
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    entry = f"\n--- DOOM crash {time.strftime('%Y-%m-%dT%H:%M:%S')} ---\n{sanitize_crash_text(raw)}\n"
    with dest.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    return dest


def install_excepthook(log_path: Path | None = None) -> None:
    prev = sys.excepthook

    def _hook(exc_type, exc_value, exc_tb):
        try:
            write_crash_report(exc_type, exc_value, exc_tb, log_path=log_path)
        except Exception:
            pass
        if prev is not None:
            prev(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook


def verify_update_sha256(file_path: Path, expected_hex: str) -> bool:
    """Verify downloaded binary matches expected SHA-256 hex digest before installing."""
    if not file_path.exists() or not expected_hex:
        return False
    h = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected_hex.strip().lower()
