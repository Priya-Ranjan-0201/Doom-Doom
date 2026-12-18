# DOOM DOOM Technical Decisions & License Log (`DECISIONS.md`)

**Owner & Maintainer:** Priya Ranjan  
Every dependency, engine, API, and model listed below matches what is actually installed or pinned in this repository (`pyproject.toml`, `THIRD_PARTY_NOTICES.md`). Unverified libraries are marked explicitly as candidates to evaluate later.

---

## 1. Core Architecture Decisions

| Area | Decision | Reason | License |
|---|---|---|---|
| **Base Codebase & Protocol** | Reuse existing MIT `src/doom/` Python engine + `windows-app/` PyInstaller wrapper | Avoid rewriting working code; fast Windows iteration without requiring Rust/macOS toolchains on this host | MIT (`Copyright (c) 2026 Priya Ranjan`; upstream Freefall MIT notice retained) |
| **Windows UI Automation (`WinUIA`)** | Pure-`ctypes` COM wrapper over `UIAutomationCore.dll` (`IUIAutomation` + `ControlViewWalker` + `GetCurrentPropertyValue`) | Zero extra pip packages, works inside `Doom.exe`, `38` Chrome elements read in `195.5 ms`, enforces `IsPassword` & `under_password` exclusion | Windows OS system API |
| **Windows Single-Window Capture** | `WindowCaptureBackend` via Win32 `PrintWindow(..., PW_RENDERFULLCONTENT=2)` with `mss` crop fallback | Captures occluded/background windows privately without exposing full desktop; `mss` (`10.2.0`) covers full-screen capture | OS API + `mss` (MIT) |
| **Windows Input & Background Control** | `SendInput` (`WindowsBackend`) for `drive` mode; UIA Invoke/Toggle/Select + Win32 `PostMessageW` (`WindowsBackgroundBackend`) for `background` mode | Background mode avoids moving physical cursor; `SendInput` carries `OUR_TAG` so low-level hooks distinguish agent vs user input | Windows OS system API |
| **Screen Annotation Overlay** | Layered click-through Tk/Win32 canvas (`WS_EX_LAYERED \| WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`) | Zero extra GUI toolkit needed; supports `draw.py` shapes (`box`, `circle`, `arrow`, `step`, `label`, `card`, `answer`) and auto-hides when empty | Python stdlib `tkinter` (PSF) |
| **Cloud Live API Backend** | `gemini-live:gemini-3.8-live` over `BidiGenerateContent` WebSocket (user-selectable from config) | Verified live with user's `GEMINI_API_KEY`: returned streaming `audio_out` + `transcript_out` + `turn_complete` (`gemini-2.5-flash-native-audio-preview-12-2025` timed out on this test) | Proprietary API (paid/free-tier quota per Google terms) |
| **Offline Local Live Backend** | `LocalLiveBackend` (`local:` / `ollama:` / `lmstudio:`) pairing `EnergyVAD` + `faster-whisper` + `route_command` + Ollama vision (`qwen2.5vl:7b`) | Enables zero-cost offline continuous Live mode; verified live reading desktop frame via Ollama | `faster-whisper` (MIT), `ctranslate2` (MIT), `Qwen2.5-VL-7B` weights (Apache-2.0) |
| **Audio Capture & Playback** | `sounddevice==0.5.6` (PortAudio WASAPI path on Windows) | Already pinned and verified in `.venv` and bundled into `Doom.exe`; supports 16 kHz/24 kHz low-latency PCM callbacks | MIT |
| **VAD & Endpointing** | Pure-Python `EnergyVAD` (`src/doom/audio/vad.py`) with adaptive noise floor, hangover (`260–500 ms`), and noise-escape | Zero extra dependencies and zero model load time; **candidate to benchmark in M2:** Silero VAD (MIT) if adaptive noise handling improves Hinglish endpointing | Internal (MIT) |
| **STT Engine** | `faster-whisper:base` (default) / `faster-whisper:tiny` / `whisper:small` ONNX (`onnx-asr==0.13.0`) | Verified offline multilingual English/Hindi/Hinglish; `tiny` ~`0.89 s` warm, `base` ~`1.43–1.59 s` warm; **candidate to compare in M2:** `whisper.cpp` (MIT) + real recorded Hinglish WER | `faster-whisper` (MIT), `onnx-asr` (MIT), `onnxruntime` (MIT), OpenAI Whisper weights (MIT) |
| **Wake Word & Local Stop** | `WakeWordListener` (`EnergyVAD` + local STT regex trigger `"DOOM DOOM"` / `"Open DOOM DOOM"`) | Already implemented and passing false-trigger unit tests; **candidate to evaluate in M2:** dedicated tiny wake model (`openWakeWord`, Apache-2.0) for false-triggers/hour soak | Internal (MIT) |
| **TTS Engine** | Warm hidden Windows `System.Speech` SAPI5 worker (`src/doom/audio/speak.py`) | Zero extra cost, stays warm across utterances; **candidate to evaluate in M6:** Piper local neural TTS (MIT) + cached WAV confirmation clips | Windows OS built-in voice |
| **Memory Encryption** | `cryptography==51.0.1` (`Fernet`) + Windows DPAPI protection (`src/doom/memory.py`) | Encrypts user memory on disk; blocks passwords, OTPs, and card numbers before storage | Apache-2.0 OR BSD-3-Clause |
| **MCP Server** | `mcp==1.30.0` (off by default, loopback-only, bearer token auth) | All `doom_act` calls route through `SafetyGate` | MIT |
| **Windows Packaging** | `PyInstaller==6.22.3` (`windows-app/Doom.spec`) -> `%LOCALAPPDATA%\Programs\Doom\Doom.exe` | Per-user install with no admin prompt, embeds `doom.ico`, `LICENSE`, and `THIRD_PARTY_NOTICES.md` | GPLv2-or-later with bundling exception |

---

## 2. Explicit Non-Decisions / Deferred Evaluations

- **No Rust rewrite of hot path yet:** `cargo`/`rustc` is not installed on this Windows machine. `clients/windows/` remains in-tree as source; Python hot-path profiling in **M1** (`SPEED_REPORT.md`) will determine whether native compilation is needed.
- **No Linux desktop control claim:** WSL2 Linux tests Python rules/capture (`mss`), not live desktop input/accessibility.
- **No forced third-party cloud fallback:** Fallback occurs only to providers configured/allowed by the user.
- **No hardware AEC library bundled yet:** Currently using software speaking echo-guard + dBFS barge-in threshold; evaluate maintained AEC options in **M2**.
