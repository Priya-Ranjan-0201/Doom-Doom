"""Tests for M1 EventBus, StageTrace deltas, bench_speed, and CI speed-regression guard."""

from __future__ import annotations

import asyncio

from doom.bench_speed import check_speed_regression, render_speed_report_md, run_speed_bench
from doom.bus import REQUIRED_STAGES, EventBus


def test_event_bus_publish_subscribe_and_trace_deltas():
    bus = EventBus(maxlen=32)
    seen = []
    unsub = bus.subscribe("route_decided", lambda ev: seen.append(ev))
    tr = bus.start_trace(language="hinglish")
    t = 10.0
    offsets = [0.0, 0.26, 1.46, 1.4601, 1.4602, 1.4603, 1.4608, 1.48]
    for stage, off in zip(REQUIRED_STAGES, offsets):
        tr.mark(stage, t_mono=t + off)
    unsub()
    bus.publish("route_decided", note="after_unsub")

    assert len(seen) == 1
    assert seen[0].trace_id == tr.trace_id
    d = tr.stage_deltas_ms()
    assert round(d["endpoint_ms"], 1) == 260.0
    assert round(d["stt_ms"], 1) == 1200.0
    assert d["route_ms"] is not None and d["route_ms"] >= 0.0
    assert round(d["total_ms"], 1) == 1480.0
    assert len(bus.recent("route_decided")) == 2


def test_speed_regression_guard():
    base = {"stages": {"route_ms": {"p50": 1.0}, "text_to_action_ms": {"p50": 2.0}}}
    ok_cur = {"stages": {"route_ms": {"p50": 1.09}, "text_to_action_ms": {"p50": 2.18}}}
    bad_cur = {"stages": {"route_ms": {"p50": 1.15}, "text_to_action_ms": {"p50": 2.0}}}

    passed, issues = check_speed_regression(ok_cur, base, max_regression_pct=10.0)
    assert passed and not issues

    passed2, issues2 = check_speed_regression(bad_cur, base, max_regression_pct=10.0)
    assert not passed2
    assert any("route_ms" in i for i in issues2)


def test_run_speed_bench_and_markdown_render(monkeypatch):
    from brain_host import as_brain_host

    as_brain_host(monkeypatch, "windows")
    report = asyncio.run(run_speed_bench(repeats=1, with_audio=False))
    assert report["total_cases"] == 150
    assert report["passed"] >= 140
    assert report["accuracy_pct"] == 100.0
    assert len(report["slowest_3_stages"]) == 3
    md = render_speed_report_md(report)
    assert "SPEED_REPORT.md" in md
    assert "english" in md and "hindi" in md and "hinglish" in md
