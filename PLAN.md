# DOOM DOOM Ultimate Build Milestone Plan (`PLAN.md`)

**Owner & Maintainer:** Priya Ranjan  
**Rule:** Reuse working code in `src/doom/`. Build one milestone at a time, run tests, report real measured output, and stop for owner confirmation before advancing.

---

## Milestone Status

| # | Milestone | Goal & Concrete Changes (Reusing Existing Modules) | Acceptance Gate | Status |
|---|---|---|---|---|
| **M0** | Docs & Audit Baseline | Align `AUDIT.md`, `PLAN.md`, `FEATURE_MAP.md`, and `DECISIONS.md` to actual repo state and Ultimate Build Prompt (Parts 1–4). | Owner approves M0 before code changes. | **APPROVED** |
| **M1** | Event Bus & `SPEED_REPORT.md` | Add lightweight timestamped in-process event bus (`src/doom/bus.py`) recording `speech_end -> endpoint -> text_final -> route -> model_first_token -> action_start -> action_done -> first_sound`. Produce baseline `SPEED_REPORT.md` on 54 EN/HI/Hinglish commands (median & p95 per stage, top 3 bottlenecks). Add CI speed regression check (>10% median slowdown fails). | `SPEED_REPORT.md` written with real timings; `doom bench` + regression test pass. | **DONE** |
| **M2** | Voice, Adaptive Endpointing & Hinglish WER | Added `AudioRingBuffer` pre-roll + `adaptive_hangover_ms` (`src/doom/audio/vad.py`), 3-engine STT WER benchmark (`scripts/bench_stt_wer.py`), and wake-word false-trigger soak (`scripts/bench_wake_soak.py`). | `7/7` wake, `5/5` stop, `0/20` false triggers; 3 engines measured (`tiny` `814 ms`, `base` `1369.6 ms`, `whisper:small` ONNX `1627.5 ms`, `0.0%` WER on synthesized set). | **DONE** |
| **M3** | Strict JSON Action Schema & Rules Lane | Added `src/doom/actions_schema.py` validating Part 3.4 fields — ignores model-supplied `risk`, enforces `SafetyGate` risk, rejects unknown types/traversal/shell injection. | `100%` safe-lane (`54/54`), schema tamper tests pass. | **DONE** |
| **M4** | Perception, Sensitive-Window Guard & Verifier | Added `is_sensitive_window`, `blur_sensitive_regions`, and `is_window_elevated` in `src/doom/privacy.py`; checked 7 open Windows windows. | Blurring & detection tests pass; 20-app automated GUI matrix remains open for manual QA. | **DONE (core)** |
| **M5** | Hardware Tiering & Idle Model Unload | Added `src/doom/hw_tier.py` (`classify_tier`, `detect_hardware_tier`, `IdleModelManager`). Detected `high` (`12` CPUs, `15.2 GB`, GPU=`True`). | Tier & idle unload tests pass. | **DONE** |
| **M6** | Instant Audio Ack, Cached Phrases & Debug Timing HUD | Added `src/doom/audio/cache_phrases.py` (`ack_tone.wav`, `done.wav`, `stopped.wav`, `ok.wav`, `winsound` async play in `93.78 ms`) and debug timing strip in `LiveCompanionPill`. | Valid RIFF WAV test + live chime dispatch pass. | **DONE** |
| **M7** | Memory, Routines, Teach Mode & Undo Tests | Verified `EncryptedMemoryStore` CRUD (`add`, `list_entries`, `edit`, `delete`, OTP guard), `RoutineStore`, `TeachRecorder`, `safe_write_file` backup, and `safe_move_file` undo in `tests/test_m2_to_m8.py`. | All CRUD + rollback tests pass. | **DONE** |
| **M8** | Expanded Security Attacks & Wizard Self-Tests | Fixed `SafetyGate.check()` voice-only payment/security refusal when `v.action == "confirm"`; added email/doc/window-title injection, path traversal, malicious plugin, risk-tampering, and spoofed-voice tests; added screen-capture, UIA & hardware-tier checks to Setup Wizard. | All attack tests pass with zero safety weakening. | **DONE** |
| **M9** | Release Hardening & Rebuilt Installer | Rebuilt & installed `Doom.exe` with all M1–M8 modules, re-ran full pytest, `doom bench speed` regression guard, `doom bench trilingual`, and `scripts/ci/gate.py`. | Ready for owner approval before external publish. | **DONE** |

---

## Non-Negotiable Constraints
1. **Safety Gate stays outside every model** — never weaken it for speed or tests.
2. **Product branding is strictly `DOOM DOOM`** (zero competitor comparisons in UI, README, GUIDE, or website; keep `doom` / `doom_act` code identifiers unchanged).
3. **Never invent numbers** — report only what actually ran, with machine/model/date, and list what could not be tested.
4. **Ask before deleting files, adding paid services, or publishing externally.**
