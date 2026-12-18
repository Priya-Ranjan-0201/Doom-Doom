"""CI guard: verifies benchmarks/heldout_set.json is frozen and never leaked into rules/tests."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HELDOUT = ROOT / "benchmarks" / "heldout_set.json"
HASH_FILE = ROOT / "benchmarks" / "heldout_set.sha256"
CHECK_FILES = (
    ROOT / "src" / "doom" / "route.py",
    ROOT / "src" / "doom" / "instant.py",
    ROOT / "tests" / "test_m1_bus_speed.py",
)


def check_freeze() -> list[str]:
    problems: list[str] = []
    if not HELDOUT.exists():
        return [f"missing {HELDOUT}"]
    raw = HELDOUT.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    if not HASH_FILE.exists():
        problems.append(f"missing freeze hash {HASH_FILE} (expected {actual_sha})")
    else:
        expected_sha = HASH_FILE.read_text(encoding="utf-8").strip().split()[0].lower()
        if actual_sha != expected_sha:
            problems.append(f"heldout_set.json hash changed: got {actual_sha}, frozen {expected_sha}")

    cases = json.loads(raw.decode("utf-8"))
    phrases = [str(c["text"]).strip().lower() for c in cases if len(str(c["text"]).strip()) >= 12]
    for path in CHECK_FILES:
        if not path.exists():
            continue
        hay = path.read_text(encoding="utf-8", errors="ignore").lower()
        for ph in phrases:
            if ph in hay:
                problems.append(f"held-out phrase leaked verbatim into {path.relative_to(ROOT)}: {ph!r}")
    return problems


def main() -> int:
    problems = check_freeze()
    if problems:
        for p in problems:
            print(f"FAIL: {p}", file=sys.stderr)
        return 1
    print("heldout freeze: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
