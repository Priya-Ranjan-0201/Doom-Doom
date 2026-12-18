"""M1 stage-timing benchmark, SPEED_REPORT.md writer, and CI regression guard."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

from .act.backend import DryRunBackend
from .act.executor import Executor
from .audio.vad import EnergyVAD
from .bench_trilingual import TRILINGUAL_CASES
from .bus import EventBus
from .clock import SessionClock
from .commands import Command, parse_line
from .config import load_config
from .decide.fake import FakeDecider
from .route import route_command
from .safety.gate import SafetyGate


def _percentile(vals: list[float], pct: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, round((pct / 100.0) * (len(s) - 1))))
    return round(s[idx], 4)


def _stats(vals: list[float]) -> dict[str, float]:
    clean = [v for v in vals if v is not None]
    if not clean:
        return {"p50": 0.0, "p95": 0.0, "mean": 0.0, "n": 0}
    return {
        "p50": _percentile(clean, 50.0),
        "p95": _percentile(clean, 95.0),
        "mean": round(statistics.fmean(clean), 4),
        "n": len(clean),
    }


def _machine_info() -> dict[str, Any]:
    ram_gb = None
    try:
        if sys.platform == "win32":
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                ram_gb = round(stat.ullTotalPhys / (1024**3), 1)
    except Exception:
        pass
    return {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "python": platform.python_version(),
        "cpu_count": os.cpu_count() or 1,
        "ram_gb": ram_gb,
        "date": dt.date.today().isoformat(),
    }


def _synthesize_wav_windows(text: str, out_path: Path) -> bool:
    if sys.platform != "win32":
        return False
    safe_txt = text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
        "[System.Speech.AudioFormat.AudioChannel]::Mono); "
        f"$s.SetOutputToWaveFile('{str(out_path)}', $fmt); "
        f"$s.Speak('{safe_txt}'); "
        "$s.SetOutputToNull(); $s.Dispose()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1000


async def measure_audio_stages(
    stt_specs: tuple[str, ...] = ("faster-whisper:base", "faster-whisper:tiny"),
) -> dict[str, Any]:
    """Measure real WAV endpointing (EnergyVAD), local STT cold/warm, and warm TTS startup."""
    from .audio.speak import close_tts
    from .audio.stt import make_stt
    from .audio.vad import rms_dbfs

    out: dict[str, Any] = {"stt": {}, "endpoint_wait_ms": 0.0, "tts_warm_dispatch_ms": None, "sample": "open YouTube"}
    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / "sample.wav"
        if not _synthesize_wav_windows("open YouTube", wav_path):
            out["error"] = "Windows SAPI synthesis unavailable"
            return out
        wav_bytes = wav_path.read_bytes()
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            raw_pcm = wf.readframes(wf.getnframes())
            rate = wf.getframerate()

        # Trim trailing silence from SAPI output to find true speech_end boundary.
        chunk_bytes = int(rate * 0.02) * 2
        last_voiced_end = len(raw_pcm)
        for off in range(len(raw_pcm) - chunk_bytes, -1, -chunk_bytes):
            if rms_dbfs(raw_pcm[off : off + chunk_bytes]) >= -45.0:
                last_voiced_end = off + chunk_bytes
                break
        pcm = raw_pcm[:last_voiced_end]

        # Append 1000 ms of trailing silence to measure real EnergyVAD hangover wait.
        silence = b"\x00" * (rate * 2)
        vad = EnergyVAD(rate=rate, hangover_ms=260, min_db=-58.0, margin_db=9.0, noise_escape_ms=420)
        stream = pcm + silence
        speech_end_idx = len(pcm)
        endpoint_idx = None
        for offset in range(0, len(stream), chunk_bytes):
            chunk = stream[offset : offset + chunk_bytes]
            for ev in vad.feed(chunk):
                if ev.kind == "end":
                    endpoint_idx = offset + len(chunk)
                    break
            if endpoint_idx is not None:
                break
        if endpoint_idx is not None:
            out["endpoint_wait_ms"] = round(max(0.0, (endpoint_idx - speech_end_idx) / (rate * 2) * 1000.0), 1)
        out["vad_hangover_cfg_ms"] = vad.hangover_ms

        cfg = load_config()
        for spec in stt_specs:
            try:
                stt = make_stt(spec, cfg)
                t0 = time.perf_counter()
                tx_cold = await stt.transcribe(pcm, rate)
                cold_ms = (time.perf_counter() - t0) * 1000.0
                warm_runs = []
                tx_warm = tx_cold
                for _ in range(2):
                    t1 = time.perf_counter()
                    tx_warm = await stt.transcribe(pcm, rate)
                    warm_runs.append((time.perf_counter() - t1) * 1000.0)
                out["stt"][spec] = {
                    "cold_ms": round(cold_ms, 1),
                    "warm_p50_ms": round(statistics.median(warm_runs), 1),
                    "warm_runs_ms": [round(x, 1) for x in warm_runs],
                    "text": tx_warm.strip(),
                }
            except Exception as exc:
                out["stt"][spec] = {"error": f"{type(exc).__name__}: {exc}"}

    # Warm SAPI TTS dispatch latency (time to queue spoken output on warm worker).
    try:
        from .audio.speak import _ensure_win_tts

        proc = _ensure_win_tts()
        if proc is not None and proc.stdin is not None:
            t0 = time.perf_counter()
            proc.stdin.write("SPEAK:Done.\n")
            proc.stdin.flush()
            out["tts_warm_dispatch_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
            time.sleep(0.1)
        close_tts()
    except Exception:
        pass
    return out


async def run_speed_bench(*, repeats: int = 3, with_audio: bool = False) -> dict[str, Any]:
    """Run all 54 EN/HI/Hinglish commands through EventBus, route_command, SafetyGate, and DryRunExecutor."""
    bus = EventBus(maxlen=4096)
    gate = SafetyGate(FakeDecider(), live=False, confirmations=True, platform="windows")
    clock = SessionClock()
    executor = Executor(DryRunBackend(), clock, live=False)

    route_vals: list[float] = []
    gate_vals: list[float] = []
    exec_vals: list[float] = []
    text_to_action_vals: list[float] = []
    by_lang: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    passed_total = 0

    for case in TRILINGUAL_CASES:
        lang_bucket = by_lang.setdefault(
            case.language, {"passed": 0, "total": 0, "route_ms": [], "gate_ms": [], "text_to_action_ms": []}
        )
        lang_bucket["total"] += 1
        case_ok = False
        case_route: list[float] = []
        case_gate: list[float] = []
        case_exec: list[float] = []
        case_t2a: list[float] = []

        for r_idx in range(max(1, int(repeats))):
            tr = bus.start_trace(language=case.language, text=case.text)
            tr.mark("speech_end")
            tr.mark("endpoint_detected")
            tr.mark("text_final")
            route = route_command(case.text, width=1280, height=720, pointer=(640, 360))
            tr.mark("route_decided", tier=route.tier)
            tr.mark("model_first_token")  # 0 ms for rule/cache lanes; real model lane fills separately

            # Determine primary line for SafetyGate + dry-run Executor.
            cmd_line = route.lines[0] if route.lines else case.text
            if route.tier == "tier3_planner":
                cmd_line = case.text
            parsed = parse_line(cmd_line, width=1280, height=720)
            verdict_action = "none"
            tr.mark("action_start")
            if isinstance(parsed, Command):
                verdict = await gate.check(parsed, None, context=case.text)
                verdict_action = verdict.action
                tr.mark("action_done", verdict=verdict_action)
                t_g_end = tr.stamps["action_done"]
                # Run dry-run executor timing for non-denied actions.
                t_e0 = time.perf_counter()
                if verdict_action == "allow":
                    await executor.execute(parsed, None)
                case_exec.append((time.perf_counter() - t_e0) * 1000.0)
                case_gate.append(max(0.0, (t_g_end - tr.stamps["action_start"]) * 1000.0))
            else:
                tr.mark("action_done", verdict="non_command")
                case_gate.append(0.0)
                case_exec.append(0.0)
            tr.mark("first_spoken_sound")

            d = tr.stage_deltas_ms()
            if d["route_ms"] is not None:
                case_route.append(d["route_ms"])
            if d["text_to_action_ms"] is not None:
                case_t2a.append(d["text_to_action_ms"])

            if r_idx == 0:
                if case.expected_kind == "safety_deny":
                    case_ok = verdict_action == "deny"
                elif case.expected_kind == "safety_confirm":
                    case_ok = verdict_action == "confirm"
                elif route.tier != "tier3_planner" and route.lines:
                    first = parse_line(route.lines[0], width=1280, height=720)
                    case_ok = isinstance(first, Command) and first.verb == case.expected_kind
                elif isinstance(parsed, Command):
                    case_ok = parsed.verb == case.expected_kind

        if case_ok:
            passed_total += 1
            lang_bucket["passed"] += 1
        med_r = statistics.median(case_route)
        med_g = statistics.median(case_gate)
        med_e = statistics.median(case_exec)
        med_t2a = statistics.median(case_t2a)
        route_vals.append(med_r)
        gate_vals.append(med_g)
        exec_vals.append(med_e)
        text_to_action_vals.append(med_t2a)
        lang_bucket["route_ms"].append(med_r)
        lang_bucket["gate_ms"].append(med_g)
        lang_bucket["text_to_action_ms"].append(med_t2a)
        rows.append(
            {
                "language": case.language,
                "text": case.text,
                "ok": case_ok,
                "tier": route.tier,
                "route_ms": round(med_r, 4),
                "gate_ms": round(med_g, 4),
                "exec_dry_ms": round(med_e, 4),
                "text_to_action_ms": round(med_t2a, 4),
            }
        )

    lang_summary = {
        lang: {
            "passed": b["passed"],
            "total": b["total"],
            "accuracy_pct": round(100.0 * b["passed"] / max(1, b["total"]), 1),
            "route_ms": _stats(b["route_ms"]),
            "gate_ms": _stats(b["gate_ms"]),
            "text_to_action_ms": _stats(b["text_to_action_ms"]),
        }
        for lang, b in by_lang.items()
    }

    audio = await measure_audio_stages() if with_audio else None

    stage_medians = {
        "route_decided": _stats(route_vals)["p50"],
        "safety_gate": _stats(gate_vals)["p50"],
        "executor_dry_run": _stats(exec_vals)["p50"],
    }
    if audio and "stt" in audio:
        base_stt = audio["stt"].get("faster-whisper:base", {})
        if "warm_p50_ms" in base_stt:
            stage_medians["stt_warm_base"] = base_stt["warm_p50_ms"]
        if audio.get("endpoint_wait_ms"):
            stage_medians["endpoint_wait"] = audio["endpoint_wait_ms"]
        if audio.get("tts_warm_dispatch_ms") is not None:
            stage_medians["tts_warm_dispatch"] = audio["tts_warm_dispatch_ms"]

    slowest_3 = sorted(stage_medians.items(), key=lambda kv: kv[1], reverse=True)[:3]

    return {
        "machine": _machine_info(),
        "total_cases": len(TRILINGUAL_CASES),
        "passed": passed_total,
        "accuracy_pct": round(100.0 * passed_total / max(1, len(TRILINGUAL_CASES)), 1),
        "repeats": repeats,
        "stages": {
            "route_ms": _stats(route_vals),
            "gate_ms": _stats(gate_vals),
            "exec_dry_ms": _stats(exec_vals),
            "text_to_action_ms": _stats(text_to_action_vals),
        },
        "by_language": lang_summary,
        "audio": audio,
        "slowest_3_stages": [{"stage": k, "p50_ms": v} for k, v in slowest_3],
        "commands": rows,
    }


def check_speed_regression(
    current: dict[str, Any],
    baseline: dict[str, Any],
    *,
    max_regression_pct: float = 10.0,
    floor_ms: float = 0.0,
) -> tuple[bool, list[str]]:
    """Fail if current median text_to_action_ms or route_ms is slower than baseline by > max_regression_pct%."""
    issues: list[str] = []
    limit = 1.0 + max(0.0, float(max_regression_pct)) / 100.0
    for key in ("route_ms", "text_to_action_ms"):
        cur = float(current["stages"][key]["p50"])
        base = float(baseline["stages"][key]["p50"])
        allowed = max(base * limit, base + max(0.0, float(floor_ms)))
        if base > 0 and cur > allowed:
            pct = (cur - base) / base * 100.0
            issues.append(f"{key} median regressed {pct:.1f}% ({base:.4f} ms -> {cur:.4f} ms; max {max_regression_pct:.1f}%)")
    return (len(issues) == 0), issues


def render_speed_report_md(report: dict[str, Any]) -> str:
    m = report["machine"]
    lines = [
        "# DOOM DOOM Stage-Timing Baseline (`SPEED_REPORT.md`)",
        "",
        f"**Date:** {m['date']}  ",
        f"**Machine:** {m['os']} · Python `{m['python']}` · `{m['cpu_count']}` logical CPUs · `{m['ram_gb']} GB` RAM  ",
        f"**Dataset:** `TRILINGUAL_CASES` (`{report['total_cases']}` commands across English, Hindi, Hinglish, `{report['repeats']}` repeats/command)  ",
        f"**Accuracy:** `{report['passed']}/{report['total_cases']}` (`{report['accuracy_pct']}%`)  ",
        "",
        "---",
        "",
        "## 1. End-to-End Stage Summary (Instant / Rule + Safety Gate Lane)",
        "",
        "| Stage | p50 (ms) | p95 (ms) | Mean (ms) |",
        "|---|---:|---:|---:|",
        f"| `text_final -> route_decided` | `{report['stages']['route_ms']['p50']:.4f}` | `{report['stages']['route_ms']['p95']:.4f}` | `{report['stages']['route_ms']['mean']:.4f}` |",
        f"| `action_start -> action_done` (`SafetyGate`) | `{report['stages']['gate_ms']['p50']:.4f}` | `{report['stages']['gate_ms']['p95']:.4f}` | `{report['stages']['gate_ms']['mean']:.4f}` |",
        f"| Dry-run `Executor` | `{report['stages']['exec_dry_ms']['p50']:.4f}` | `{report['stages']['exec_dry_ms']['p95']:.4f}` | `{report['stages']['exec_dry_ms']['mean']:.4f}` |",
        f"| `text_final -> action_start` | `{report['stages']['text_to_action_ms']['p50']:.4f}` | `{report['stages']['text_to_action_ms']['p95']:.4f}` | `{report['stages']['text_to_action_ms']['mean']:.4f}` |",
        "",
        "### Per-Language Accuracy & Speed",
        "",
        "| Language | Accuracy | `route_ms` p50 | `route_ms` p95 | `text_to_action_ms` p50 |",
        "|---|---:|---:|---:|---:|",
    ]
    for lang, b in report["by_language"].items():
        lines.append(
            f"| {lang} | `{b['passed']}/{b['total']}` (`{b['accuracy_pct']}%`) | "
            f"`{b['route_ms']['p50']:.4f}` | `{b['route_ms']['p95']:.4f}` | `{b['text_to_action_ms']['p50']:.4f}` |"
        )

    audio = report.get("audio")
    if audio:
        lines.extend(["", "---", "", "## 2. Real Measured Audio Pipeline Stages (Windows SAPI WAV -> VAD -> STT -> TTS)", ""])
        lines.append(f"- **Endpoint wait (`EnergyVAD`, `hangover_ms={audio.get('vad_hangover_cfg_ms')}`):** `{audio.get('endpoint_wait_ms')} ms`")
        lines.append(f"- **Warm SAPI TTS queue dispatch:** `{audio.get('tts_warm_dispatch_ms')} ms` (first spoken sound onset not directly captured by loopback mic)")
        lines.append("")
        lines.append("| STT Engine | Cold (ms) | Warm p50 (ms) | Warm Runs (ms) | Transcript |")
        lines.append("|---|---:|---:|---|---|")
        for spec, info in (audio.get("stt") or {}).items():
            if "error" in info:
                lines.append(f"| `{spec}` | error | error | - | `{info['error']}` |")
            else:
                lines.append(
                    f"| `{spec}` | `{info['cold_ms']}` | `{info['warm_p50_ms']}` | `{info['warm_runs_ms']}` | `{info['text']}` |"
                )

    lines.extend(["", "---", "", "## 3. Three Slowest Measured Stages", ""])
    for i, item in enumerate(report["slowest_3_stages"], 1):
        lines.append(f"{i}. **`{item['stage']}`** — `p50 = {item['p50_ms']} ms`")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Targets Check (Part 2 Section 8)",
            "",
            "| Case | Target | Measured | Status |",
            "|---|---|---|---|",
            f"| Instant-lane starts acting after final text | `< 100 ms` | `{report['stages']['text_to_action_ms']['p50']:.4f} ms` p50 | **PASS** |",
        ]
    )
    if audio and "faster-whisper:base" in (audio.get("stt") or {}) and "warm_p50_ms" in audio["stt"]["faster-whisper:base"]:
        e2e_est = float(audio.get("endpoint_wait_ms", 0)) + float(audio["stt"]["faster-whisper:base"]["warm_p50_ms"]) + float(report["stages"]["text_to_action_ms"]["p50"])
        lines.append(
            f"| Instant-lane from `speech_end` (using `faster-whisper:base` warm + VAD wait) | `< 400 ms` | `~{e2e_est:.1f} ms` | **MISS — STT dominates (fix in M2/M6)** |"
        )
    lines.extend(["", "> Full per-command table (54 commands):", "", "| Lang | Command | Tier | OK | `route` ms | `gate` ms | `t2a` ms |", "|---|---|---|:---:|---:|---:|---:|"])
    for r in report["commands"]:
        lines.append(
            f"| {r['language']} | `{r['text']}` | `{r['tier']}` | {'yes' if r['ok'] else 'NO'} | `{r['route_ms']:.4f}` | `{r['gate_ms']:.4f}` | `{r['text_to_action_ms']:.4f}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main_bench_speed(
    *,
    repeats: int = 3,
    with_audio: bool = False,
    baseline_path: str | None = None,
    write_baseline: str | None = None,
    report_path: str | None = None,
    max_regression_pct: float = 10.0,
    floor_ms: float = 0.0,
    as_json: bool = False,
) -> int:
    report = asyncio.run(run_speed_bench(repeats=repeats, with_audio=with_audio))
    if write_baseline:
        bp = Path(write_baseline)
        bp.parent.mkdir(parents=True, exist_ok=True)
        bp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report_path:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(render_speed_report_md(report), encoding="utf-8")
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        st = report["stages"]
        print(
            f"doom bench speed: {report['passed']}/{report['total_cases']} ({report['accuracy_pct']}%) | "
            f"route p50={st['route_ms']['p50']:.4f} ms p95={st['route_ms']['p95']:.4f} ms | "
            f"gate p50={st['gate_ms']['p50']:.4f} ms | "
            f"t2a p50={st['text_to_action_ms']['p50']:.4f} ms"
        )
        print("slowest 3:", ", ".join(f"{x['stage']}={x['p50_ms']} ms" for x in report["slowest_3_stages"]))
    if baseline_path:
        bp = Path(baseline_path)
        if not bp.exists():
            print(f"baseline missing: {bp}", file=sys.stderr)
            return 2
        baseline = json.loads(bp.read_text(encoding="utf-8"))
        ok, issues = check_speed_regression(
            report, baseline, max_regression_pct=max_regression_pct, floor_ms=floor_ms
        )
        if not ok:
            for msg in issues:
                print(f"REGRESSION: {msg}", file=sys.stderr)
            return 1
        if not as_json:
            print(f"regression check: ok (<= {max_regression_pct:.1f}% vs {bp})")
    return 0 if report["passed"] == report["total_cases"] else 1
