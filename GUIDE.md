# DOOM DOOM — Complete Usage Guide (Windows & macOS)

DOOM DOOM is a **zero-cost, local-first voice & screen desktop agent** for **English, Hindi, and Hinglish**.  
**DOOM DOOM is owned and maintained by Priya Ranjan** (MIT License; see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

---

## First Voice Command in 60 Seconds (Windows)

1. Launch **DOOM DOOM** from your Desktop shortcut (`DOOM DOOM.lnk` / `Doom.lnk`), Start Menu, or `%LOCALAPPDATA%\Programs\Doom\Doom.exe` (or run `.\.venv\Scripts\python.exe -m doom app`).
2. The **First-Run Setup Wizard** automatically checks your microphone, local offline `faster-whisper:base` speech recognizer, API key availability, and Windows UI controls.
3. Notice the **Privacy indicator** in the top card:
   - **Offline / Local Mode:** Microphone & screenshots never leave your computer (`ollama:*` + `faster-whisper:base`).
   - **Cloud Mode:** Shows explicitly when audio or screenshots go to `gemini:gemini-3.1-flash-lite` or another cloud provider.
4. Press **`Alt+D`** (configurable via `hotkey` in `~/.config/doom/config.toml`), enable **👂 Wake** (`"DOOM DOOM"` / `"Open DOOM DOOM"`), click **`🎤 Talk`**, or launch continuous **`Live Stream`** / **`Pill HUD`** (also via CLI: `python -m doom live --mode drive|background|guide`), then say:
   - `"open YouTube"` or `"youtube kholo"`
   - `"system status"` or `"awaz badhao"`
   - `"DOOM DOOM stop"` / `"DOOM DOOM ruko"` (or press **`Esc` twice within 1 second**) to stop immediately.
5. **Screen Scope & Live Action Modes:** Select **`Full Screen`** or an individual open window (via `WindowCaptureBackend`), and choose **`drive`** (cursor + keyboard), **`background`** (targets a window via Win32/UIA messages without moving the mouse cursor), or **`guide`** (read-only on-screen highlight rings without injecting OS input).

---

## Launching the Desktop Apps (Windows & macOS)

### 1. Windows App (`windows-app/` → `dist/Doom.exe`)
- **Standalone App:** Double-click `Doom.exe` (64-bit Win32 system tray icon + `Alt+D` global hotkey + optional **🚀 Autostart** on login via `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`).
- **From Source (Python 3.12+):**
  ```powershell
  uv venv --python 3.12 .venv
  .\.venv\Scripts\Activate.ps1
  uv pip install -e ".[dev,voice,local-stt]" faster-whisper pyinstaller
  python -m doom app
  ```

### 2. macOS App (`app/` → `Doom.app`)
- **Source only on this Windows build host** (requires macOS 14+ & Xcode CLT to compile and test):
  ```bash
  make app
  open app/build/Doom.app
  ```

---

## Section 1: Complete Free Options (₹0 / \$0)

| Rank | Option | Speed (Measured) | Offline? | Notes |
|---|---|---|---|---|
| **1 (Rule Routing)** | **Tier 1 Instant Rules + App Cache** | **~0.03–0.05 ms** match (`< 15 ms` GUI in-process) | **Yes (100% Offline)** | English, Hindi (Romanized & Devanagari) & Hinglish instant commands (`youtube kholo`, `scroll down`, `awaz badhao`, cached Start Menu apps). |
| **2 (Multilingual Voice)** | **`faster-whisper:base`** (Default STT) | **~1.43 s** warm (Windows CPU) | **Yes (100% Offline)** | Tested `4/4` exact on synthesized command samples (`scripts/bench_stt_hindi.py`), pre-warmed in GUI RAM. |
| **3 (Cloud Option)** | **Google Gemini Free Tier** (`gemini:gemini-3.1-flash-lite`) | **~1.4–2.0 s** ping / **~3.2 s** screen | No | Reads `GEMINI_API_KEY` from OS environment / credential store. |
| **4 (Local Offline VLM)** | **Ollama** (`ollama:qwen2.5vl:7b`) / **LM Studio** / **llama.cpp** | Hardware dependent | **Yes (100% Offline)** | Loopback-only HTTP by default; auto-started locally when Ollama is installed. |
| **5 (Offline Demo)** | **`fake:demo`** | Instant | **Yes (100% Offline)** | Safe dry-run and capture/gate testing with zero model cost. |

---

## Section 2: Paid Options (Frontier Reasoning)

Select from **Model Preset** or configure in `~/.config/doom/config.toml`:
- **OpenAI:** `openai:gpt-6-luna` (requires `OPENAI_API_KEY`)
- **Anthropic Claude:** `anthropic:claude-haiku-5.5` (requires `ANTHROPIC_API_KEY`)
- **OpenRouter / DeepSeek / ChatGPT CLI (`chatgpt:`):** set respective env keys (`OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`).

---

## Safety & Security Guarantees

- **Untrusted Screen & Media Isolation:** Web page text, emails, files, and audio in videos saying `"DOOM DOOM delete my files"` are data, never commands.
- **Locked Safety Gate Outside the Model:** Four strict tiers (`Safe`, `Careful`, `Dangerous`, `Blocked`). Payments, deletes, sends, and security changes always require explicit confirmation (and payments/security changes require physical key press or click — voice alone is refused).
- **Protected Screens:** DOOM DOOM refuses input on Windows Lock screens, UAC prompts, CAPTCHAs, and password fields.
- **Encrypted Memory (`~/.doom/memory.enc`):** Protected with Fernet + Windows DPAPI; automatically blocks saving passwords, OTPs, API tokens, or card numbers.
- **Emergency Stop:** **`Esc` twice within 1 second** or saying **`"DOOM DOOM stop"` / `"DOOM DOOM ruko"`**.
