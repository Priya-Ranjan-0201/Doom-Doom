"""Permission-declared plugin system for DOOM."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ALLOWED_PERMISSIONS = frozenset(
    {
        "read_screen",
        "notify",
        "open_url",
        "notes",
        "smart_home",
        "timers",
    }
)


@dataclass(frozen=True)
class PluginManifest:
    name: str
    version: str
    permissions: frozenset[str]
    entrypoint: str
    description: str = ""
    author: str = ""


@dataclass
class LoadedPlugin:
    manifest: PluginManifest
    run: Callable[[dict[str, Any]], Any]


class PluginPermissionError(ValueError):
    """Raised when a plugin declares forbidden or unknown permissions."""


def validate_manifest(data: dict[str, Any]) -> PluginManifest:
    name = str(data.get("name", "")).strip()
    version = str(data.get("version", "0.1.0")).strip()
    entrypoint = str(data.get("entrypoint", "")).strip()
    raw_perms = data.get("permissions", [])
    if not name or not entrypoint:
        raise PluginPermissionError("plugin manifest requires 'name' and 'entrypoint'")
    if not isinstance(raw_perms, list):
        raise PluginPermissionError("plugin 'permissions' must be a list")
    perms = frozenset(str(p).strip() for p in raw_perms if str(p).strip())
    unknown = perms - ALLOWED_PERMISSIONS
    if unknown:
        raise PluginPermissionError(f"plugin {name!r} requested forbidden permissions: {sorted(unknown)}")
    return PluginManifest(
        name=name,
        version=version,
        permissions=perms,
        entrypoint=entrypoint,
        description=str(data.get("description", "")),
        author=str(data.get("author", "")),
    )


class PluginRegistry:
    """Loads plugins from ~/.doom/plugins only after permission manifest checks."""

    def __init__(self, plugins_dir: Path | None = None) -> None:
        self.plugins_dir = plugins_dir or (Path.home() / ".doom" / "plugins")
        self.loaded: dict[str, LoadedPlugin] = {}
        self.rejected: dict[str, str] = {}

    def discover(self) -> list[PluginManifest]:
        self.loaded.clear()
        self.rejected.clear()
        if not self.plugins_dir.exists():
            return []
        accepted: list[PluginManifest] = []
        for manifest_path in sorted(self.plugins_dir.glob("*.json")):
            try:
                raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest = validate_manifest(raw)
            except Exception as exc:
                self.rejected[manifest_path.stem] = str(exc)
                continue
            ep_path = (self.plugins_dir / manifest.entrypoint).resolve()
            try:
                ep_path.relative_to(self.plugins_dir.resolve())
            except ValueError:
                self.rejected[manifest.name] = "entrypoint escapes plugins directory"
                continue
            if not ep_path.exists():
                self.rejected[manifest.name] = f"missing entrypoint {manifest.entrypoint}"
                continue
            spec = importlib.util.spec_from_file_location(f"doom_plugin_{manifest.name}", ep_path)
            if spec is None or spec.loader is None:
                self.rejected[manifest.name] = "could not load module spec"
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            handler = getattr(mod, "handle", None)
            if not callable(handler):
                self.rejected[manifest.name] = "plugin entrypoint lacks callable handle(ctx)"
                continue
            self.loaded[manifest.name] = LoadedPlugin(manifest=manifest, run=handler)
            accepted.append(manifest)
        return accepted

    def invoke(self, name: str, required_permission: str, payload: dict[str, Any]) -> Any:
        plug = self.loaded.get(name)
        if plug is None:
            raise KeyError(f"plugin not loaded: {name}")
        if required_permission not in plug.manifest.permissions:
            raise PluginPermissionError(
                f"plugin {name!r} lacks permission {required_permission!r} (granted: {sorted(plug.manifest.permissions)})"
            )
        return plug.run(payload)
