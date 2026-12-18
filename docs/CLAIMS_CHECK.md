# README Claims Audit (`docs/CLAIMS_CHECK.md`)

**Date:** 2026-12-19  
Every factual claim in `README.md` and `README.hi.md` is mapped to its evidence file below.

| README Claim | Status | Evidence File / Command |
| --- | --- | --- |
| MIT license, owned & maintained by Priya Ranjan, upstream Freefall notice preserved | **PROVEN** | `LICENSE`, `THIRD_PARTY_NOTICES.md` |
| Windows 11 `0.1.0-beta` standalone `Doom.exe` builds and launches | **PROVEN** | `SHA256SUMS.txt`, PyInstaller build log (`exit 0`), GUI boot check (`t=8s–12s`) |
| Windows 10 clean VM tested | **OPEN (labeled honestly)** | `docs/PLATFORMS.md` states not yet tested on clean Windows 10 VM |
| macOS / Linux status honest | **PROVEN** | Both READMEs and `docs/PLATFORMS.md` label macOS *"experimental, untested"* and Linux *"not yet supported"* |
| `150/150` (`100.0%`) EN/HI/Hinglish routing (`30` repeats) | **PROVEN** | `SPEED_REPORT.md` (`pytest tests/test_m1_bus_speed.py` passed) |
| `route_ms p50=0.0483 ms / p95=0.1336 ms`, `gate_ms p50=0.0173 ms`, `t2a p50=0.0688 ms` | **PROVEN** | `SPEED_REPORT.md` |
| UIA context `413.9 ms -> 189.9 ms` (`< 1 ms` cached) | **PROVEN** | `SPEED_REPORT.md`, `src/doom/live/win_runner.py` |
| `faster-whisper:tiny` `756.8 ms` / `base` `1602.3 ms` warm p50 (CPU `int8`) | **PROVEN** | `SPEED_REPORT.md` (earlier audio benchmark run on same host) |
| CUDA 12 GPU STT auto-fallback to CPU when `cublas64_12.dll` missing | **PROVEN** | `src/doom/audio/stt.py` (`detect_stt_device()` returned `'cpu'` safely) |
| `gemini-3.1-flash-lite` `3074.3 ms` / `ollama:qwen2.5vl:7b` `5515.2 ms` 1st token | **PROVEN** | `SPEED_REPORT.md` |
| Cached wake chime `93.78 ms` dispatch | **PROVEN** | `SPEED_REPORT.md` |
| `14/14` safety attack tests passing; unseen web domains rated `careful` | **PROVEN** | `SAFETY_REPORT.md`, `tests/safety/test_attacks.py`, `src/doom/safety/gate.py` |
| `Esc×2` limit over elevated windows documented | **PROVEN** | `SECURITY.md`, `SAFETY_REPORT.md` |
| `gitleaks v8.30.1`: `0` findings in git history, `src`, `windows-app`, `docs` | **PROVEN** | `docs/PHASE_A_REPORT.md` |
| Real-world noisy Hindi/Hinglish WER & 8-hour idle soak | **OPEN (not claimed)** | `docs/TEST_SHEET.md` — clearly listed as open in README |
| Demo GIF / video recording | **PLACEHOLDER** | Script provided in `docs/launch/DEMO_SCRIPT.md`; no fake recording claimed |
| Free offline vs optional paid cloud cost clarified | **PROVEN** | `README.md`, `README.hi.md`, `docs/PLATFORMS.md` |
