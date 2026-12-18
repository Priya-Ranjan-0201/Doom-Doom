"""Encrypted persistent memory store for DOOM DOOM.

Encrypts user memories/notes at rest with Fernet (key wrapped by Windows DPAPI
when running on Windows, or 0600 keyfile fallback). Refuses to store passwords,
OTPs, API keys, or payment card numbers.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from .redact import redact

_SENSITIVE_MEMORY = re.compile(
    r"(?:\b(?:password|passcode|pin|otp|cvv|cvc|secret\s+key|api\s+key|bearer)\b\s*[:=is]*"
    r"|\b(?:\d[ -]*?){13,19}\b"
    r"|\bsk-[A-Za-z0-9]{16,}\b"
    r"|\bAIza[0-9A-Za-z_-]{20,}\b"
    r"|\bAQ\.[A-Za-z0-9_-]{20,}\b)",
    re.I,
)


def contains_secret_or_payment(text: str) -> bool:
    """True when `text` looks like a password, OTP, CVV, API token, or card number."""
    if not text:
        return False
    if _SENSITIVE_MEMORY.search(text):
        return True
    return redact(text) != text


def _dpapi_protect(raw: bytes) -> bytes | None:
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DATA_BLOB(len(raw), in_buf)
    out_blob = DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "DOOM-Memory", None, None, None, 0, ctypes.byref(out_blob)):
        return None
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(enc: bytes) -> bytes | None:
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(enc, len(enc))
    in_blob = DATA_BLOB(len(enc), in_buf)
    out_blob = DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        return None
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


@dataclass
class MemoryEntry:
    id: str
    text: str
    category: str = "command"  # "command" | "note" | "preference"
    created_at: float = 0.0
    pinned: bool = False


class EncryptedMemoryStore:
    """User-visible, editable, encrypted memory (~/.doom/memory.enc)."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or (Path.home() / ".doom")
        self.enc_path = self.base_dir / "memory.enc"
        self.key_path = self.base_dir / "memory.key"
        self._legacy_json = self.base_dir / "memory.json"
        self._fernet = Fernet(self._load_or_create_key())
        self._migrate_legacy()

    def _load_or_create_key(self) -> bytes:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        if self.key_path.exists():
            raw = self.key_path.read_bytes()
            if sys.platform == "win32" and raw.startswith(b"DPAPI:"):
                unwrapped = _dpapi_unprotect(raw[6:])
                if unwrapped:
                    return unwrapped
            if not raw.startswith(b"DPAPI:"):
                return raw.strip()
        key = Fernet.generate_key()
        wrapped = _dpapi_protect(key)
        payload = (b"DPAPI:" + wrapped) if wrapped is not None else key
        self.key_path.write_bytes(payload)
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass
        return key

    def _migrate_legacy(self) -> None:
        if not self._legacy_json.exists() or self.enc_path.exists():
            return
        try:
            items = json.loads(self._legacy_json.read_text(encoding="utf-8"))
            if isinstance(items, list):
                entries = [
                    MemoryEntry(id=uuid.uuid4().hex[:10], text=str(x), category="command", created_at=time.time())
                    for x in items
                    if isinstance(x, str) and not contains_secret_or_payment(x)
                ]
                self._write_all(entries)
            self._legacy_json.unlink(missing_ok=True)
        except Exception:
            pass

    def _read_all(self) -> list[MemoryEntry]:
        if not self.enc_path.exists():
            return []
        try:
            token = self.enc_path.read_bytes()
            plain = self._fernet.decrypt(token)
            raw = json.loads(plain.decode("utf-8"))
            if not isinstance(raw, list):
                return []
            return [MemoryEntry(**item) for item in raw if isinstance(item, dict) and item.get("text")]
        except (InvalidToken, OSError, json.JSONDecodeError, TypeError):
            return []

    def _write_all(self, entries: list[MemoryEntry]) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps([asdict(e) for e in entries], ensure_ascii=False, indent=2).encode("utf-8")
        self.enc_path.write_bytes(self._fernet.encrypt(raw))

    def list_entries(self) -> list[MemoryEntry]:
        return self._read_all()

    def add(self, text: str, *, category: str = "command", pinned: bool = False) -> MemoryEntry:
        cleaned = (text or "").strip()
        if not cleaned:
            raise ValueError("memory text cannot be empty")
        if contains_secret_or_payment(cleaned):
            raise ValueError("refused: DOOM never stores passwords, OTPs, API keys, or card numbers")
        entries = self._read_all()
        entries = [e for e in entries if e.text != cleaned]
        entry = MemoryEntry(
            id=uuid.uuid4().hex[:10],
            text=cleaned,
            category=category,
            created_at=time.time(),
            pinned=pinned,
        )
        entries.insert(0, entry)
        self._write_all(entries[:50])
        return entry

    def edit(self, entry_id: str, new_text: str) -> MemoryEntry | None:
        cleaned = (new_text or "").strip()
        if not cleaned or contains_secret_or_payment(cleaned):
            raise ValueError("invalid or sensitive memory text")
        entries = self._read_all()
        for e in entries:
            if e.id == entry_id:
                e.text = cleaned
                self._write_all(entries)
                return e
        return None

    def delete(self, entry_id: str) -> bool:
        entries = self._read_all()
        kept = [e for e in entries if e.id != entry_id]
        if len(kept) == len(entries):
            return False
        self._write_all(kept)
        return True

    def clear(self) -> None:
        self._write_all([])
