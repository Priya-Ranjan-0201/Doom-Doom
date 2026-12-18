# GitHub Repository Setup & Starter Issues (`docs/GOOD_FIRST_ISSUES.md`)

## Recommended GitHub Metadata
- **Description (`109` chars):** `Free, open-source voice & screen agent for Windows. Speak English, Hindi or Hinglish. Local-first & safe.`
- **Topics:** `voice-assistant`, `ai-agent`, `computer-use`, `desktop-automation`, `speech-to-text`, `whisper`, `ollama`, `local-llm`, `windows`, `macos`, `hindi`, `hinglish`, `open-source`, `mcp`, `accessibility`
- **Discussions Categories:** `Q&A`, `Show and tell`, `Ideas`, `Language packs`
- **Social Preview Image:** `docs/assets/social-preview.png` (`1280×640`)

---

## 12 Ready-to-Open Starter Issues (`good first issue` / `help wanted`)

| # | Title | Label | File to Change | How to Test |
| --- | --- | --- | --- | --- |
| 1 | Add 20 more everyday Hinglish browser/app commands | `good first issue`, `language-pack` | `src/doom/route.py`, `src/doom/bench_trilingual.py` | `pytest tests/test_m1_bus_speed.py -v` |
| 2 | Add Tamil (`ta`) starter phrase pack & tests | `good first issue`, `language-pack` | `src/doom/route.py`, `tests/` | `pytest tests/test_m1_bus_speed.py -v` |
| 3 | Add Marathi (`mr`) starter phrase pack & tests | `good first issue`, `language-pack` | `src/doom/route.py`, `tests/` | `pytest tests/test_m1_bus_speed.py -v` |
| 4 | Add Bengali (`bn`) starter phrase pack & tests | `good first issue`, `language-pack` | `src/doom/route.py`, `tests/` | `pytest tests/test_m1_bus_speed.py -v` |
| 5 | Test DOOM DOOM on a clean Windows 10 VM and report results | `help wanted` | `docs/PLATFORMS.md` | Follow `docs/TEST_SHEET.md` |
| 6 | Compile & test macOS Swift app (`app/`) on a real Mac | `help wanted` | `docs/PLATFORMS.md`, `app/` | Document build + mic/screen permissions |
| 7 | Contribute 10 consented noisy Hinglish WAV test samples (WER bench) | `help wanted` | `scripts/bench_stt_wer.py` | Run `python scripts/bench_stt_wer.py` |
| 8 | Add VS Code safe command shortcuts (`open terminal pane`, `command palette`) | `good first issue` | `src/doom/route.py` | `pytest tests/test_m1_bus_speed.py -v` |
| 9 | Add Spotify / media volume step controls (`volume up 10`, `mute mic`) | `good first issue` | `src/doom/route.py` | `pytest tests/test_m1_bus_speed.py -v` |
| 10 | Record a 15-second real demo GIF (Hindi/Hinglish + English) | `help wanted`, `docs` | `README.md`, `docs/assets/` | Replace demo placeholder |
| 11 | Add plugin template repository example (`hello-plugin` with manifest) | `good first issue` | `docs/` or separate repo | `pytest tests/safety/test_attacks.py -v` |
| 12 | Document Piper local Hindi TTS setup alongside Windows SAPI5 | `help wanted`, `docs` | `GUIDE.md`, `THIRD_PARTY_NOTICES.md` | Test latency & verify license |
