# DOOM DOOM Clean-Room Feature Map (`FEATURE_MAP.md`)

**Owner & Maintainer:** Priya Ranjan  
**Clean-Room Rule:** Every capability below is designed from public descriptions (official help docs, public feature summaries, and normal user-facing behavior) or reused under permissive MIT licensing (preserving upstream notices in `LICENSE` and `THIRD_PARTY_NOTICES.md`). Zero third-party proprietary apps were decompiled, unpacked, intercepted, or copied.

---

## Part A: Core Live Voice-and-Screen Capabilities (Windows First)

| # | Feature | Public Concept Description | Repository Implementation | Status |
|---|---|---|---|---|
| 1 | Continuous voice, text, or dual input in one live session | Speak, type, or mix both in a single continuous turn-less session | `src/doom/live/agent.py`, `src/doom/live/local.py`, `src/doom/live/win_runner.py`, `src/doom/gui.py` (`LiveCompanionPill`) | **IMPLEMENTED** (live API + local Ollama tested; live mic soak pending M2) |
| 2 | Live screen / single-window capture & UI tree first | Continuously observe changed regions or a single target window; prefer OS UI Automation tree before pixels | `src/doom/capture/backends.py` (`MSSBackend`, `WindowCaptureBackend` via `PrintWindow`), `src/doom/capture/gate.py` (`ChangeGate`), `src/doom/act/uia_win.py` (`WinUIA.enumerate_elements`) | **IMPLEMENTED** (WinUIA `38` Chrome controls in `195.5 ms`; WGC/DXGI fallback pending M4) |
| 3 | Fast input execution & real condition waits | Batch safe actions, invoke UIA/Win32 patterns without hijacking cursor in background mode, report real timings | `src/doom/act/executor.py`, `src/doom/act/windows.py` (`SendInput`), `src/doom/act/uia_win.py` (`post_window_click`/`text`/`scroll`), `src/doom/live/win_runner.py` (`WindowsBackgroundBackend`) | **PARTIAL** (needs real-app 20-app verifier suite + CPM report in M4) |
| 4 | Mid-task interrupt & steer by voice | Speak over the assistant or say stop to halt speech and redirect immediately | `src/doom/audio/wake.py`, `src/doom/audio/echo.py`, `src/doom/live/win_runner.py` (`_audio_cb` barge-in), `src/doom/audio/speak.py` (`stop_speaking`) | **IMPLEMENTED** (software dBFS barge-in; AEC hardware/library check pending M2) |
| 5 | On-screen pointer & drawing overlay | Show where clicks land and draw boxes, circles, arrows, step badges, labels, and answer cards over apps | `src/doom/draw.py`, `src/doom/overlay.py` (`PointerOverlay`, `ScreenAnnotationOverlay`) | **IMPLEMENTED** (lifecycle tested; interactive visual pass pending M6) |
| 6 | Compact floating indicator pill | Minimal always-on-top indicator showing state (`Idle`, `Listening`, `Thinking`, `Acting`, `Waiting Approval`, `Stopped`), live transcript, and stop control | `src/doom/gui.py` (`LiveCompanionPill`, `Pill HUD` toggle) | **IMPLEMENTED** (needs debug timing strip toggle in M6) |
| 7 | Speed / risk modes | Let users pick execution scope and speed (`drive`, `background`, `guide`; local vs cloud) | `src/doom/gui.py`, `src/doom/cli.py` (`doom live --mode`), `src/doom/route.py` | **PARTIAL** (needs hardware tier auto-detection & idle model unload in M5) |
| 8 | Honest limits & protected-UI handling | Report elevated/UAC windows, lock screens, CAPTCHAs, password fields, loading errors, and timeouts cleanly | `src/doom/sysctrl.py` (`is_protected_ui_context`), `src/doom/act/uia_win.py` (`is_password` & `under_password` exclusion), `src/doom/act/windows.py` | **IMPLEMENTED** (needs sensitive banking/password-manager window blurring in M4) |
| 9 | First-run permission & hardware setup | Verify mic, local STT, API key, and Ollama availability on first launch | `src/doom/gui.py` (`_open_setup_wizard`), `src/doom/permissions.py`, `src/doom/cli.py` (`doom doctor`) | **IMPLEMENTED** (needs screen-capture + UIA live test steps inside wizard in M8) |
| 10 | Cloud usage & privacy visibility | Show clearly when audio/frames leave the computer and track live token usage/cost | `src/doom/gui.py` (`_update_privacy_banner`), `src/doom/live/base.py` (`Usage`, `PRICES`), `src/doom/live/agent.py` | **PARTIAL** (cost readout in Pill HUD pending M6) |
| 11 | Any-model adapter (local or cloud) | Swap between Ollama, LM Studio, OpenAI-compatible, Gemini, Gemini Live, OpenAI, Anthropic, OpenRouter, DeepSeek | `src/doom/providers/`, `src/doom/live/` | **IMPLEMENTED** (`gemini-live:gemini-3.8-live` & `local:qwen2.5vl:7b` verified live) |

---

## Part B: DOOM DOOM Differentiators

| # | Differentiator | Repository Implementation | Status |
|---|---|---|---|
| 1 | English, Hindi & Hinglish (Romanized + Devanagari) | `src/doom/instant.py`, `src/doom/route.py`, `src/doom/audio/stt.py`, `src/doom/bench_trilingual.py` | **PROVEN** (`54/54` rules, `p50=0.054 ms`, `p95=1.127 ms`; WAV WER test pending M2) |
| 2 | Offline zero-cost common commands & local voice | `src/doom/instant.py`, `src/doom/cache.py`, `src/doom/live/local.py`, `faster-whisper:base` | **PROVEN** (needs cached audio clips for instant `"Done"` / ack tone in M6) |
| 3 | Cross-platform structure (Windows first) | `src/doom/`, `windows-app/` (Windows verified), `app/` (macOS source only), WSL2 Linux partial | **PARTIAL** (macOS/Rust builds not tested on this Windows host) |
| 4 | Teach mode & saved routines | `src/doom/routines.py` (`RoutineStore`, `TeachRecorder`, `TimerManager`) | **IMPLEMENTED** (needs full record-replay UI test in M7) |
| 5 | Encrypted editable memory | `src/doom/memory.py` (`EncryptedMemoryStore`, Fernet + DPAPI) | **IMPLEMENTED** |
| 6 | File backup & undo stack | `src/doom/sysctrl.py` (`backup_file`, `safe_write_file`, `safe_move_file`) | **IMPLEMENTED** (needs undo-every-careful-action test sweep in M7) |
| 7 | Permission-declared plugins | `src/doom/plugins.py` (`PluginRegistry`, `validate_manifest`) | **IMPLEMENTED** (needs malicious-plugin attack test in M8) |
| 8 | External code-enforced safety gate & MCP server | `src/doom/safety/gate.py`, `src/doom/safety/killswitch.py`, `src/doom/mcp/__init__.py` | **PARTIAL** (needs strict JSON action schema + expanded attack tests in M3/M8) |
| 9 | Reproducible local benchmarks | `src/doom/bench_trilingual.py`, `src/doom/bench_live.py`, `scripts/bench_stt_hindi.py` | **PARTIAL** (`SPEED_REPORT.md` end-to-end stage table pending M1) |
