"""Section 8 unified revocable permission store for DOOM."""

from __future__ import annotations

import json
import time
from pathlib import Path

CAPABILITIES: tuple[tuple[str, str], ...] = (
    ("screen", "View screen / captures"),
    ("mouse_keyboard", "Control mouse & keyboard"),
    ("user_files", "Read, back up & organize user files"),
    ("apps", "Open & focus desktop apps"),
    ("browser", "Open websites & browser navigation"),
    ("email_calendar", "Check calendar & compose drafts"),
    ("system_settings", "Volume, media, display & quick settings"),
    ("terminal", "Run read-only or approved terminal commands"),
    ("smart_home", "Control configured Home Assistant devices"),
)
CAPABILITY_KEYS = frozenset(k for k, _ in CAPABILITIES)


class PermissionDeniedError(PermissionError):
    """Raised when a capability is revoked/ungranted or when a model tries to self-grant."""


class PermissionStore:
    """User-controlled capability grant/revoke store (~/.doom/permissions.json).

    DOOM never grants itself new permissions; only explicit user actions do.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (Path.home() / ".doom" / "permissions.json")
        self._state: dict[str, bool] = self._load()

    def _load(self) -> dict[str, bool]:
        if not self.path.exists():
            return {k: False for k, _ in CAPABILITIES}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            perms = raw.get("permissions", raw) if isinstance(raw, dict) else {}
            return {k: bool(perms.get(k, False)) for k, _ in CAPABILITIES}
        except Exception:
            return {k: False for k, _ in CAPABILITIES}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"updated_at": time.time(), "permissions": dict(self._state)}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def is_granted(self, capability: str) -> bool:
        return bool(self._state.get(capability, False))

    def require(self, capability: str) -> None:
        if capability not in CAPABILITY_KEYS:
            raise PermissionDeniedError(f"unknown capability: {capability}")
        if not self.is_granted(capability):
            raise PermissionDeniedError(f"permission {capability!r} is not granted (grant it in DOOM Permissions)")

    def grant(self, capability: str, *, caller: str = "user") -> None:
        if caller != "user":
            raise PermissionDeniedError("DOOM cannot grant itself new permissions")
        if capability not in CAPABILITY_KEYS:
            raise ValueError(f"unknown capability: {capability}")
        self._state[capability] = True
        self._save()

    def revoke(self, capability: str) -> None:
        if capability not in CAPABILITY_KEYS:
            raise ValueError(f"unknown capability: {capability}")
        self._state[capability] = False
        self._save()

    def grant_defaults(self, *, caller: str = "user", include_smart_home: bool = False) -> None:
        """One-time setup grant triggered by explicit user confirmation."""
        if caller != "user":
            raise PermissionDeniedError("DOOM cannot grant itself new permissions")
        for cap, _desc in CAPABILITIES:
            if cap == "smart_home" and not include_smart_home:
                continue
            self._state[cap] = True
        self._save()

    def snapshot(self) -> dict[str, bool]:
        return dict(self._state)
