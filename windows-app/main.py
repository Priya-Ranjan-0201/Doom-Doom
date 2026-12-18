"""Standalone entrypoint for the Doom Windows Desktop App."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path


def _log_boot_error(exc: BaseException) -> None:
    try:
        log_dir = Path.home() / ".doom"
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / "crash.log").open("a", encoding="utf-8") as fh:
            fh.write("\n--- DOOM frozen boot crash ---\n")
            fh.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except Exception:
        pass


def main() -> int:
    try:
        from doom.crashlog import install_excepthook

        install_excepthook()
        # When frozen with PyInstaller, Doom.exe spawns itself with
        # `["-m", "doom", ...]` for background CLI tasks and `doctor`.
        if len(sys.argv) >= 3 and sys.argv[1] == "-m" and sys.argv[2] == "doom":
            from doom.cli import main as cli_main

            return cli_main(sys.argv[3:])
        from doom.gui import launch_app

        return launch_app()
    except BaseException as exc:
        _log_boot_error(exc)
        raise


if __name__ == "__main__":
    sys.exit(main())
