# Changelog — DOOM DOOM

**DOOM DOOM is owned and maintained by Priya Ranjan.**

## `0.1.0-beta` — 2026-12-19

### Added
- **Clean-room Live multi-step loop:** Observe → Think → Act → Verify loop (`max_steps=8`) with active window title + bounded Windows UI Automation context, `240 ms` pre-roll VAD, fresh post-action frame sync, pulsing click pointer overlay, live step-chip HUD (`Capture › Think › Click › Type › Verify`), and manual auth/QR/2FA handoff detection.
- **Safe multi-app workspace workflows:** 1-page cafe site generator, playable HTML5 canvas platformer, Excel-ready UTF-8-SIG CSV writer, dry-run/apply/undo folder organizer (`undo organize`), and sanitized TradingView chart links (`src/doom/workflows.py`).
- **CUDA 12 GPU STT auto-detection:** Checks `ctranslate2` + `cublas64_12.dll` (including pip-installed `nvidia/*/bin`) with automatic fallback to CPU `int8` (`src/doom/audio/stt.py`).
- **Security hardening:** Unseen HTTP/HTTPS domains rated `careful` on first visit (`src/doom/safety/gate.py`), end-to-end injected webpage delete test (`test_14` — `14/14` safety tests passing), updated `SECURITY.md` documenting Windows UIPI `Esc×2` elevated-window limits and honest limits of optional voice-only speaker matching.
- **Launch & contributor kit:** `README.hi.md`, `docs/PLATFORMS.md`, `docs/ADD_COMMAND.md`, `docs/GOOD_FIRST_ISSUES.md`, `docs/assets/social-preview.png` (`1280×640`), `.github/ISSUE_TEMPLATE/*.yml`, and `docs/launch/`.

### Fixed
- **Voice capture & recognition on quiet headsets:** Live mode now calls `auto_select_live_device()` instead of opening a silent default mic array (`-96.7 dBFS, peak=1`), uses adaptive noise-floor VAD (`min_db=-58, margin_db=9`), opens Bluetooth headsets natively at `16 kHz`, boosts soft speech cleanly before Whisper, and shortens the post-reply echo lock.
- **Instant EN/HI/Hinglish routing (`120/150` → `150/150` = `100.0%`):** Fixed everyday browser/scroll rules and stopped Hindi/Hinglish time, date, and battery queries from accidentally triggering Google Search (`p50 = 0.0483 ms`).
- **UIA context latency:** Reduced fresh walk from `413.9 ms` → `189.9 ms` (`-54%`) with a `1 s` TTL cache invalidated after actions.
- **Built-in Windows aliases:** Fixed `"open camera"`, `"open terminal"`, and bare `"DOOM DOOM,"` reply.

### Known Issues
- `Doom.exe` is **unsigned** (Windows SmartScreen may warn; verify `SHA256SUMS.txt`).
- Windows 10 clean VM install, real noisy Hindi/Hinglish WER recordings, and 8-hour idle soak test remain open.
- macOS Swift app is **experimental, untested**; Linux desktop control is **not yet supported**.
- Elevated (`Run as Administrator`) windows, UAC prompts, Lock Screen, and CAPTCHAs are intentionally not bypassed (`Esc×2` does not fire over elevated windows; use `"DOOM DOOM stop"`).
