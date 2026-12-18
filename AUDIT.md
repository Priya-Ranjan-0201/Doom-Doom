# DOOM DOOM Repository Audit (`AUDIT.md`)

**Date:** December 18, 2026  
**Owner & Maintainer:** Priya Ranjan  
**Environment Verified:** Windows 11 (`10.0.26300`), Python `3.12.10` (`.venv`), `faster-whisper==1.2.1`, `onnx-asr==0.13.0`, `sounddevice==0.5.6`, `cryptography==51.0.1`, `pyinstaller==6.22.3`, Ollama (`qwen2.5vl:7b`), `$GEMINI_API_KEY` present, and WSL2 `Ubuntu-24.04` (earlier pass). No `cargo`/`rustc`, no macOS Xcode/CLT.

---

## 1. Existing Modules & Verified Status

| Area | Path | Observed Status |
|---|---|---|
| **Core Engine, Rules & Cache** | `src/doom/instant.py`, `src/doom/route.py`, `src/doom/cache.py` | **WORKS** — `doom bench trilingual`: `54/54` (`100.0%`), `p50=0.054 ms`, `p95=1.127 ms`. |
| **Voice Pipeline (VAD/STT/Wake/Echo/TTS)** | `src/doom/audio/` | **WORKS (Unit + Synthesized WAV)** — Needs recorded Hinglish WER, 3-engine comparison (`M2`), hardware AEC check, and cached audio clips (`M6`). |
| **Windows Live Stack & CLI** | `src/doom/live/` (`local.py`, `win_runner.py`, `gemini.py`, `agent.py`), `src/doom/cli.py` (`doom live`) | **WORKS** — `gemini-live:gemini-3.8-live` verified live (`audio_out` + `transcript_out` + `turn_complete`); `local:qwen2.5vl:7b` verified live with real screen frame; `Doom.exe -m doom live --help` exit `0`. |
| **Windows UIA, Capture & Overlay** | `src/doom/act/uia_win.py`, `src/doom/capture/backends.py`, `src/doom/overlay.py` | **WORKS (Smoke Tested)** — `WinUIA` read `38` Chrome controls in `195.5 ms`; `WindowCaptureBackend` captured Chrome `(1280, 685)`; `ScreenAnnotationOverlay` tested in headless state lifecycle. Needs 20-app verifier suite & sensitive-window blur (`M4`). |
| **Desktop App & Installer** | `src/doom/gui.py`, `windows-app/` -> `%LOCALAPPDATA%\Programs\Doom\Doom.exe` | **WORKS** — Rebuilt cleanly (`c1f1654`), launched `DOOM DOOM — Talk. It clicks.` at `t=9s`, bundles `LICENSE` & `THIRD_PARTY_NOTICES.md`. |
| **Safety Gate, Security & MCP** | `src/doom/safety/`, `src/doom/mcp/`, `src/doom/plugins.py`, `src/doom/memory.py` | **WORKS** — `167 passed, 1 skipped` (including adversarial attack tests). Needs expanded Ultimate Prompt attacks (email/doc/window-title injection, path traversal, malicious plugin, risk-tampering JSON, speaker-spoofed confirmation) in `M3`/`M8`. |
| **CI Integrity & Leak Gates** | `scripts/ci/gate.py` | **PROVEN** — `pins: ok`, `leaks: ok`, `conflicts: ok`, `workflows: ok`. |
| **macOS Swift App & Rust Clients** | `app/`, `clients/` | **NOT BUILT / NOT TESTED** — Windows host lacks macOS Xcode CLT and Rust `cargo`/`rustc`. |
| **Linux Desktop Control** | WSL2 `Ubuntu-24.04` | **PARTIAL (NOT PROVEN for live desktop)** — Rule bench and capture tested; live Linux input/UIA not built. |

---

## 2. README Claim Audit (`PROVEN` vs `NOT PROVEN`)

| README Claim | Verdict | Evidence / Gap |
|---|---|---|
| Trilingual 54-command benchmark (`54/54`, `100.0%`, `p50=0.039 ms`, `p95=0.757 ms`) | **PROVEN** (minor run-to-run jitter: latest `p50=0.054 ms`, `p95=1.127 ms`) | Run via `.venv\Scripts\python.exe -m doom bench trilingual`. |
| Offline multilingual STT (`faster-whisper:base` `1.43–1.59 s` warm, `tiny` `0.89 s` warm, `whisper:small` ONNX `1.87–2.07 s` warm) | **PROVEN (Synthesized WAV)** / **NOT PROVEN (Real Hinglish WER)** | Synthesized commands tested; recorded human English/Hindi/Hinglish WER & Silero/whisper.cpp comparison still needed (`M2`). |
| Continuous Live Audio+Screen Stream (Offline Local + Gemini Live) | **PROVEN (API/Text+Frame)** / **NOT PROVEN (Live Mic Soak)** | Verified `gemini-live:gemini-3.8-live` WebSocket & `local:qwen2.5vl:7b` real frame; continuous live mic-hardware loop not yet soak-tested (`M2`/`M6`). |
| Pure-`ctypes` `WinUIA`, `WindowCaptureBackend` (`PrintWindow`), `ScreenAnnotationOverlay` | **PROVEN (Chrome Smoke + Unit)** / **NOT PROVEN (20 Real Apps)** | Verified on Chrome; needs 20-app matrix + DPI `100–200%` + multi-monitor tests (`M4`). |
| Wake word `"DOOM DOOM"` / `"Open DOOM DOOM"` + local stop | **PROVEN (Unit Tests)** / **NOT PROVEN (False Triggers/Hour)** | Unit tests pass; acoustic false-triggers/hour soak with music/video/speech not yet measured (`M2`). |
| Encrypted `Fernet` + DPAPI memory store blocking secrets | **PROVEN** | Verified by `tests/test_phase5_smart.py`. |
| Adversarial security tests (prompt injection, video delete, shell injection, unauthorized MCP, secret redaction) | **PROVEN** | Verified by `tests/test_security_attacks.py`. |
| Pre-publish clean git history | **PROVEN (`publish-clean` branch)** | Working tree + single-commit `publish-clean` branch clean (`leaks: ok`). Earlier commits on `main` keep historical test-prefix text. |
| "Talk. It clicks." end-to-end speed targets (`< 400 ms` instant from speech end, `< 1 s` small-model, `< 600 ms` spoken confirmation) | **NOT PROVEN** | Full stage-by-stage timing report (`SPEED_REPORT.md`) from `speech end` -> `first spoken sound` does not exist yet (**M1**). |

---

## 3. Open Gaps & Untested Conditions (Post-M9)

Items completed in **M1–M9** (`SPEED_REPORT.md`, `src/doom/bus.py`, `src/doom/actions_schema.py`, `src/doom/hw_tier.py`, `src/doom/audio/cache_phrases.py`, sensitive-window guard/blur in `src/doom/privacy.py`, `scripts/bench_stt_wer.py`, `scripts/bench_wake_soak.py`, expanded Part 4.2 attack suite & `SafetyGate.check()` voice-only payment fix, Setup Wizard screen/UIA/tier checks) are now passing (`178 passed, 1 skipped`).

Still open / untested on this single developer Windows 11 host:
1. **Real human-recorded noisy Hindi/Hinglish audio WER** (synthesized WAV WER measured `0.0%` across `tiny`/`base`/`whisper:small`).
2. **Continuous acoustic false-triggers/hour wake-word soak** with real music/TV playback (`0/20` negative corpus passed offline).
3. **20-app automated Windows UIA verifier matrix** (live Chrome + 7 desktop window elevation checks verified).
4. **8-hour memory/crash soak test, low-end PC benchmark, multi-monitor / `100–200%` DPI sweep, and clean Windows 10 install check.**
5. **macOS Swift app (`app/`) & Rust clients (`clients/`)** — require macOS Xcode CLT and Rust `cargo`/`rustc`.
6. **Hardware AEC library** — currently using software speaking echo-guard + dBFS barge-in threshold.
7. **Trademark Advisory:** `DOOM` alone is registered in Class 9 software/games; perform a formal USPTO / IP India Class 9 search before commercial trademark registration.
