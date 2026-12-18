"""Ensure benchmarks/heldout_set.json stays frozen and never leaks into rule code or dev tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ci" / "check_heldout_freeze.py"


def test_heldout_set_is_frozen_and_unleaked() -> None:
    spec = importlib.util.spec_from_file_location("check_heldout_freeze", _SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.check_freeze() == []
