"""Startup & persistent cache for installed apps, shortcuts, and common folders."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class CachedTarget:
    name: str
    kind: str  # "app" | "folder"
    path: str


_DEFAULT_CACHE = Path.home() / ".doom" / "app_cache.json"

_WELL_KNOWN_FOLDERS: tuple[tuple[tuple[str, ...], Path], ...] = (
    (("downloads", "download"), Path.home() / "Downloads"),
    (("documents", "docs", "document", "my documents"), Path.home() / "Documents"),
    (("desktop",), Path.home() / "Desktop"),
    (("pictures", "photos"), Path.home() / "Pictures"),
    (("music",), Path.home() / "Music"),
    (("videos",), Path.home() / "Videos"),
)


def _norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


class AppCache:
    """Fast in-memory + JSON-cached index of local apps and folders."""

    def __init__(self, cache_path: Path | None = None) -> None:
        self.cache_path = cache_path or _DEFAULT_CACHE
        self._lock = threading.Lock()
        self._entries: dict[str, CachedTarget] = {}
        self._loaded_at: float = 0.0
        self._load_disk()

    def _load_disk(self) -> None:
        try:
            if self.cache_path.exists():
                raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    entries: dict[str, CachedTarget] = {}
                    for k, v in raw.get("entries", {}).items():
                        if isinstance(v, dict) and v.get("path"):
                            entries[k] = CachedTarget(
                                name=str(v.get("name", k)),
                                kind=str(v.get("kind", "app")),
                                path=str(v["path"]),
                            )
                    with self._lock:
                        self._entries = entries
                        self._loaded_at = float(raw.get("updated_at", 0.0))
        except Exception:
            pass

    def _save_disk(self, entries: dict[str, CachedTarget]) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "updated_at": time.time(),
                "entries": {k: asdict(v) for k, v in entries.items()},
            }
            self.cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception:
            pass

    def seed(self, targets: list[CachedTarget]) -> None:
        """Explicitly insert targets (useful for tests and instant refreshes)."""
        with self._lock:
            for t in targets:
                self._entries[_norm_key(t.name)] = t
            self._loaded_at = time.time()

    def refresh(self) -> int:
        """Scan standard OS app directories and user folders; return item count."""
        found: dict[str, CachedTarget] = {}
        for aliases, folder in _WELL_KNOWN_FOLDERS:
            if folder.exists():
                t = CachedTarget(name=aliases[0], kind="folder", path=str(folder))
                for alias in aliases:
                    found[_norm_key(alias)] = t

        scan_roots: list[tuple[Path, str]] = []
        if sys.platform == "win32":
            appdata = os.environ.get("APPDATA")
            progdata = os.environ.get("PROGRAMDATA")
            localapp = os.environ.get("LOCALAPPDATA")
            if appdata:
                scan_roots.append((Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs", ".lnk"))
            if progdata:
                scan_roots.append((Path(progdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs", ".lnk"))
            if localapp:
                scan_roots.append((Path(localapp) / "Programs", ".exe"))
        elif sys.platform == "darwin":
            scan_roots.append((Path("/Applications"), ".app"))
            scan_roots.append((Path.home() / "Applications", ".app"))

        for root, ext in scan_roots:
            if not root.exists():
                continue
            try:
                for p in root.rglob(f"*{ext}"):
                    stem = p.stem.strip()
                    key = _norm_key(stem)
                    if not key or "uninstall" in key or "readme" in key:
                        continue
                    found.setdefault(key, CachedTarget(name=stem, kind="app", path=str(p)))
            except OSError:
                continue

        with self._lock:
            self._entries.update(found)
            snapshot = dict(self._entries)
            self._loaded_at = time.time()
        self._save_disk(snapshot)
        return len(snapshot)

    def refresh_async(self) -> None:
        threading.Thread(target=self.refresh, daemon=True).start()

    def resolve(self, query: str) -> CachedTarget | None:
        """Resolve an app or folder name in < 1 ms from the in-memory index (with fuzzy fallback)."""
        import difflib

        q = _norm_key(query)
        if not q:
            return None
        q_compact = q.replace(" ", "")
        with self._lock:
            if q in self._entries:
                return self._entries[q]
            # Spaceless exact match (e.g. "anti gravity" / "anti-gravity" -> "antigravity")
            for k, v in self._entries.items():
                if k.replace(" ", "") == q_compact:
                    return v
            # Prefix / substring match (preferring shorter/cleaner names)
            candidates = [
                (len(k), v)
                for k, v in self._entries.items()
                if q in k or q_compact in k.replace(" ", "") or (len(k) >= 3 and k in q)
            ]
            keys_snapshot = list(self._entries.keys())
            entries_snapshot = dict(self._entries)
        if candidates:
            candidates.sort(key=lambda pair: pair[0])
            return candidates[0][1]
        # Typo-tolerant fallback (e.g. STT "sntigravity" -> "antigravity")
        if len(q) >= 4 and keys_snapshot:
            matches = difflib.get_close_matches(q, keys_snapshot, n=1, cutoff=0.72)
            if matches:
                return entries_snapshot[matches[0]]
        return None

    def count(self) -> int:
        with self._lock:
            return len(self._entries)


GLOBAL_APP_CACHE = AppCache()
