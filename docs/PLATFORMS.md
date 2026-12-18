# Platform Support & Permissions (`docs/PLATFORMS.md`)

**DOOM DOOM is owned and maintained by Priya Ranjan.**  
We label every platform strictly by what has been built and tested on real hardware.

---

## 1. Support Matrix

| Platform | Status | What Was Tested | Honest Limits |
| --- | --- | --- | --- |
| **Windows 11 (`x64`)** | **Verified (`0.1.0-beta`)** | PyInstaller `Doom.exe` build, GUI boot (`t=8s–12s`), live mic auto-selection (`[9] Headset`), `150/150` trilingual rule bench (`30` repeats), `14/14` safety tests, multi-step Live loop unit tests | Unsigned beta (SmartScreen warning); cannot control elevated (`Run as Administrator`) windows, UAC prompts, Lock Screen, or CAPTCHAs; CUDA 12 STT needs `nvidia-cublas-cu12` (`cublas64_12.dll`) |
| **Windows 10 (`x64`)** | **Not yet tested on clean VM** | Uses standard Win32 / UI Automation / SAPI5 APIs compatible with Windows 10 | Must be tested on a clean Windows 10 machine/VM before claiming verified support |
| **macOS** | **Experimental, untested** | Swift source exists under `app/` from the MIT upstream base | No Mac build host was available — **not compiled, signed, or tested on macOS** |
| **Linux** | **Not yet supported** | Headless pytest compatibility only (`tkinter` optional) | Live desktop capture, global hotkeys, and UI Automation are not built or tested on Linux |

---

## 2. Permissions Per Platform

### Windows 10 / 11
1. **Microphone:** Settings → Privacy & security → Microphone → Allow desktop apps. Tested inside DOOM DOOM First-Run Setup / **`🎚 Test Mic`**. Note: if the Windows default mic array is silent/muted, leave **Mic Input** on `auto (Best Active Mic)` or pick your active headset.
2. **Screen Capture:** No special OS popup for standard desktop capture (`mss` / `PrintWindow`). Protected DRM windows and UAC/Lock screens appear black or blocked intentionally.
3. **UI Automation / Accessibility:** Standard per-user UI Automation works without admin rights for non-elevated apps. Elevated windows require OS-level elevation and are intentionally not bypassed.
4. **Global Hotkey (`Alt+D`) & `Esc×2` Emergency Stop:** Works on non-elevated windows. Windows UIPI blocks `Esc×2` when an Admin window has focus — use **`"DOOM DOOM stop"`** as the backup.

### macOS *(Experimental, Untested)*
If you build from source on a Mac yourself, macOS requires granting **Microphone**, **Screen Recording**, **Accessibility**, and **Input Monitoring** to your terminal/app in System Settings → Privacy & Security.

---

## 3. Free Offline vs Optional Cloud Models

- **Free (`₹0` / `$0`):** The DOOM DOOM app itself is free and MIT-licensed with **no account and no subscription**. Common English, Hindi, and Hinglish commands run **100% offline** using local rules (`< 1 ms`) + local `faster-whisper` speech recognition, and offline visual tasks can run with **Ollama** (`ollama:qwen2.5vl:7b`) or **LM Studio**.
- **Optional Cloud Providers:** Selecting `gemini:*`, `gemini-live:*`, `openai:*`, `anthropic:*`, `openrouter:*`, or `deepseek:*` uses **your own API key**. Audio and screenshots are sent to that provider when you use it, and usage above free tiers **may cost money**. Set billing caps in your provider dashboard.
