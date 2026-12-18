"""Record and summarize real-world human voice test trials (`doom testlog`)."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

DEFAULT_LOG = Path.home() / ".doom" / "testlog.jsonl"


def record_trial(
    *,
    command: str,
    language: str,
    happened: str,
    correct: bool,
    seconds: float,
    category: str = "command",
    notes: str = "",
    false_trigger: bool = False,
    log_path: Path | None = None,
) -> dict[str, Any]:
    path = log_path or DEFAULT_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "category": category,
        "language": language.lower().strip(),
        "command": command.strip(),
        "happened": happened.strip(),
        "correct": bool(correct),
        "seconds": round(max(0.0, float(seconds)), 3),
        "false_trigger": bool(false_trigger),
        "notes": notes.strip(),
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def load_trials(log_path: Path | None = None) -> list[dict[str, Any]]:
    path = log_path or DEFAULT_LOG
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
        except Exception:
            continue
    return rows


def summarize_trials(
    trials: list[dict[str, Any]],
    *,
    idle_hours: float = 0.0,
    extra_false_wakes: int = 0,
) -> dict[str, Any]:
    by_lang: dict[str, dict[str, Any]] = {}
    all_secs: list[float] = []
    failures: list[dict[str, Any]] = []
    false_triggers = int(extra_false_wakes)

    for row in trials:
        lang = str(row.get("language") or "unknown").lower()
        b = by_lang.setdefault(lang, {"total": 0, "correct": 0, "secs": []})
        b["total"] += 1
        secs = float(row.get("seconds") or 0.0)
        b["secs"].append(secs)
        all_secs.append(secs)
        if row.get("correct"):
            b["correct"] += 1
        else:
            failures.append(row)
        if row.get("false_trigger"):
            false_triggers += 1

    # Rank five worst failures by response time descending.
    worst = sorted(failures, key=lambda r: float(r.get("seconds") or 0.0), reverse=True)[:5]
    lang_summary = {
        lang: {
            "total": b["total"],
            "correct": b["correct"],
            "accuracy_pct": round(100.0 * b["correct"] / max(1, b["total"]), 1),
            "median_s": round(statistics.median(b["secs"]), 3) if b["secs"] else 0.0,
        }
        for lang, b in sorted(by_lang.items())
    }
    total_hours = float(idle_hours)
    ft_per_hr = round(false_triggers / total_hours, 2) if total_hours > 0 else None
    return {
        "total_trials": len(trials),
        "accuracy_by_language": lang_summary,
        "median_response_s": round(statistics.median(all_secs), 3) if all_secs else 0.0,
        "false_triggers": false_triggers,
        "false_triggers_per_hour": ft_per_hr,
        "worst_5_failures": worst,
    }


def format_summary(summary: dict[str, Any]) -> str:
    lines = [
        f"DOOM DOOM Test Log Summary ({summary['total_trials']} trials)",
        f"  Median response time: {summary['median_response_s']:.3f} s",
        f"  False triggers: {summary['false_triggers']}"
        + (f" ({summary['false_triggers_per_hour']}/hr)" if summary["false_triggers_per_hour"] is not None else " (pass --idle-hours to compute /hr)"),
        "  Accuracy by language:",
    ]
    for lang, info in summary["accuracy_by_language"].items():
        lines.append(f"    - {lang:<10} {info['correct']}/{info['total']} ({info['accuracy_pct']:.1f}%)  median={info['median_s']:.3f} s")
    lines.append("  Five worst failures:")
    if not summary["worst_5_failures"]:
        lines.append("    (none)")
    for i, f in enumerate(summary["worst_5_failures"], 1):
        lines.append(
            f"    {i}. [{f.get('language')}] {f.get('command')!r} -> {f.get('happened')!r} ({f.get('seconds')} s) {f.get('notes','')}"
        )
    return "\n".join(lines)
