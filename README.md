<p align="center">
  <img src="docs/assets/doom-logo.png" alt="DOOM DOOM logo" width="116">
</p>

<h1 align="center">DOOM DOOM</h1>

<p align="center">
  <b>Talk. It clicks.</b><br>
  A free, open-source voice &amp; screen desktop agent for <b>Windows &amp; macOS</b>.<br>
  Speak <b>English, Hindi, or Hinglish</b> — it sees your screen, plans, and acts safely.
</p>

<p align="center">
  <a href="https://github.com/Priya-Ranjan-0201/Doom-Doom/stargazers"><img src="https://img.shields.io/github/stars/Priya-Ranjan-0201/Doom-Doom?style=flat-square&color=ff6233&labelColor=071a31" alt="GitHub Stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-1fa971?style=flat-square&labelColor=071a31" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/release-0.1.0--beta-ff6233?style=flat-square&labelColor=071a31" alt="0.1.0-beta">
  <img src="https://img.shields.io/badge/Windows%2011-verified-1fa971?style=flat-square&labelColor=071a31" alt="Windows 11 verified">
  <img src="https://img.shields.io/badge/macOS-experimental-f2a600?style=flat-square&labelColor=071a31" alt="macOS experimental">
  <img src="https://img.shields.io/badge/typed%20rules-dev%20150%2F150%20%7C%20held--out%2022%2F110-f2a600?style=flat-square&labelColor=071a31" alt="Rule routing on typed phrases: dev 150/150, held-out 22/110">
  <img src="https://img.shields.io/badge/safety-14%2F14-0078d4?style=flat-square&labelColor=071a31" alt="14/14 Safety Tests">
</p>

<p align="center">
  <a href="README.hi.md"><b>हिन्दी</b></a> ·
  <a href="#-install">Install</a> ·
  <a href="#-modes">Modes</a> ·
  <a href="#-commands">Commands</a> ·
  <a href="#-how-it-works">Architecture</a> ·
  <a href="#-benchmarks">Benchmarks</a> ·
  <a href="#-safety">Safety</a> ·
  <a href="GUIDE.md">Guide</a> ·
  <a href="https://github.com/Priya-Ranjan-0201/Doom-Doom/discussions">Discussions</a>
</p>

<p align="center">
  <img src="docs/assets/social-preview.png" alt="DOOM DOOM — Free, open-source voice and screen agent for Windows and macOS" width="100%">
</p>

---

> **An independent, open-source alternative to closed voice-and-screen agents (such as OpenAI's Skydive).**  
> No account. No subscription. Common commands work **100% offline (`₹0` / `$0`)**. Bring your own local model (**Ollama**, **LM Studio**, **llama.cpp**, **faster-whisper**) or your own cloud key (**Gemini**, **OpenAI**, **Anthropic**, **OpenRouter**, **DeepSeek**).  
> **DOOM DOOM is owned and maintained by Priya Ranjan.** *Independent project — not affiliated with or endorsed by OpenAI or any other company. Product names belong to their respective owners.*

---

## 🔍 At a Glance: DOOM DOOM vs Closed Desktop Agents

*Last checked: `2026-12-19` — sources &amp; notes in [`docs/COMPARISON_SOURCES.md`](docs/COMPARISON_SOURCES.md).*

| Capability | DOOM DOOM (`0.1.0-beta`) | Closed Agents (e.g., Skydive) |
| --- | --- | --- |
| **Source & License** | **Open source (MIT)** — inspect &amp; fork every line | Not open source |
| **Price** | **Free app (`₹0` / `$0`)**; optional cloud uses your own key | Closed product (not free open-source; check vendor pricing) |
| **Offline Mode** | **Yes** — rules + `faster-whisper` + `Ollama` / `LM Studio` | Cloud-connected (offline mode not stated) |
| **Platforms** | **Windows 11 verified** · macOS source *(experimental, untested)* | macOS shown in public demo *(as of `2026-12-19`)* |
| **Languages** | **English, Hindi (Devanagari &amp; Romanized) &amp; Hinglish** (dev `150/150`, held-out `22/110` typed) | Not specified in public demo summary |
| **Safety Architecture** | External deterministic `SafetyGate` (`14/14` tests; `test_14` scripted) | Built-in closed controls (not public) |

*DOOM DOOM is an independent project, not affiliated with or endorsed by OpenAI or any other company. Product names belong to their respective owners.*

---

## ⚡ Install

### Windows 11 *(Verified — Unsigned Beta)*
> Beta `Doom.exe` is **unsigned**, so Windows SmartScreen may show a warning. Check its SHA-256 hash in [`SHA256SUMS.txt`](SHA256SUMS.txt) before running.

1. Run **`Doom.exe`** from [Releases](https://github.com/Priya-Ranjan-0201/Doom-Doom/releases) (or `%LOCALAPPDATA%\Programs\Doom\Doom.exe`).
2. Complete the First-Run Setup Wizard (checks microphone, local `faster-whisper`, screen capture, and hardware tier).
3. Press **`Alt+D`**, click **`🎤 Talk`**, or open **`Live Stream`** — and say **`"youtube kholo"`** or **`"open camera"`**.

### macOS *(Experimental — Source Provided, Untested on Real Mac)*
> Native Swift macOS app sources live in [`app/`](app/) (ScreenCaptureKit + macOS Accessibility + `say` TTS). **Not compiled, signed, or tested on a real Mac on this Windows build host** — see [`docs/PLATFORMS.md`](docs/PLATFORMS.md).

<details>
<summary><b>Run from source (Python 3.12+)</b></summary>

```powershell
git clone https://github.com/Priya-Ranjan-0201/Doom-Doom.git
cd Doom-Doom
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,voice,local-stt]" faster-whisper
python -m doom doctor
python -m doom app
```

Optional NVIDIA GPU acceleration on Windows (auto-detected with automatic CPU `int8` fallback):
```powershell
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```
</details>

---

## ✨ Why DOOM DOOM

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>⚡ Instant &amp; Offline</h3>
      Deterministic rules answer everyday English, Hindi, and Hinglish commands in <b><code>0.048 ms</code> p50</b> — zero cloud latency, zero API bill.
    </td>
    <td width="33%" valign="top">
      <h3>🖥️ Windows &amp; macOS</h3>
      Built for <b>Windows 11</b> (verified UI Automation + <code>PrintWindow</code> + SAPI5) with native <b>macOS</b> Swift source under <code>app/</code> (experimental).
    </td>
    <td width="33%" valign="top">
      <h3>🗣️ EN · HI · Hinglish</h3>
      Understands English, Hindi (Devanagari &amp; Romanized), and mixed Hinglish. Rule routing (typed): dev <code>150/150</code>, held-out <b><code>22/110</code></b> (see <a href="docs/reports/BENCHMARKS.md"><code>BENCHMARKS.md</code></a>).
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>🔌 Any Model</h3>
      Swap freely between <b>Ollama</b>, <b>LM Studio</b>, <b>llama.cpp</b>, <b>Gemini</b>, <b>Gemini Live</b>, <b>OpenAI</b>, <b>Anthropic</b>, <b>OpenRouter</b>, and <b>DeepSeek</b>.
    </td>
    <td width="33%" valign="top">
      <h3>🛡️ Safe by Design</h3>
      An external <code>SafetyGate</code> checks every action outside the model. Unseen domains start <code>careful</code>. Payments &amp; security need a real click or key press.
    </td>
    <td width="33%" valign="top">
      <h3>🧰 Real Desktop Extras</h3>
      Encrypted memory, routines, timers, teach mode, safe workspace builders (cafe site, mini-game, CSV, <code>undo organize</code>), and loopback MCP (off by default).
    </td>
  </tr>
</table>

---

## 🎛️ Modes

| Mode | What It Does | Latency / Privacy |
| --- | --- | --- |
| **Instant Lane** | Opens apps, controls tabs/scroll/volume, tells time/date/battery | `0.048 ms` routing p50 · **100% offline** |
| **Live Stream (Drive)** | Continuous voice + screen loop (`Capture › Think › Click › Type › Verify`) with pulsing click ring | Uses local `Ollama` (offline) or your own cloud key |
| **Guide Mode** | Points &amp; highlights on screen without touching your mouse or keyboard | Read-only visual coaching |
| **Workspace Workflows** | Builds a cafe page, HTML5 platformer, Excel CSV, or organizes Downloads with approval + `undo organize` | Sandboxed inside `~/Documents/DOOM_Workspace` / home folders |

---

## 🎙️ Commands

| Say in English | Hindi (Devanagari) | Hinglish | Runs On |
| --- | --- | --- | --- |
| `open camera` / `open terminal` | `यूट्यूब खोलो` | `youtube kholo` | Offline instant |
| `new tab` / `refresh page` / `go back` | `आवाज़ बढ़ाओ` | `naya tab kholo` / `wapas jao` | Offline instant |
| `what time is it` / `system status` | `तारीख बताओ` | `abhi kitne baje hain` / `battery status batao` | Offline instant |
| `scroll down` / `take a screenshot` | `नीचे स्क्रॉल करो` | `thoda scroll up karo` / `screenshot le lo` | Offline instant |
| `build a cafe website` / `organize downloads` | — | Safe multi-step file workflows (undo ready) | Built-in |
| `Compare 3 laptops on Chrome…` | Multi-step tasks | Live UIA + vision agent across apps | Live Stream |

---

## 🧠 How It Works

```mermaid
flowchart LR
    M["Mic (auto active headset + pre-roll VAD)"] --> S["STT (faster-whisper CUDA/CPU or Cloud)"]
    S --> R{"3-Tier Router"}
    R -->|"Tier 1: 0.048 ms p50"| I["Offline Rules (EN · HI · Hinglish)"]
    R -->|"Tier 2/3: Multi-Step"| L["Live Loop (UIA 190 ms + Screen Frame)"]
    I --> G["External SafetyGate (safe · careful · dangerous · blocked)"]
    L --> G
    G --> E["Action Executor + Pulsing Pointer + Verify"]
    E --> O["HUD Pill · Cached Chime · Local Reply"]
    K["Esc x2 or 'DOOM DOOM stop'"] -.->|"Emergency Stop"| E
```

---

## 📊 Benchmarks

*Measured on Windows 11 (`10.0.26300`), Python `3.12.10`, `12` logical CPUs, `15.2 GB` RAM (`NVIDIA` GPU detected; `cublas64_12.dll` missing on PATH so STT falls back cleanly to CPU `int8`). Full report: [`SPEED_REPORT.md`](docs/reports/SPEED_REPORT.md).*

| Stage / Metric | Measured | Target | Status |
| --- | --- | --- | --- |
| **`speech_end → action_start` (CPU `int8`, `faster-whisper:tiny`, 30 warm runs)** | **`p50 = 634.8 ms`** · `p95 = 701.2 ms` *(cold `2191.9 ms`)* | `< 400 ms` / `< 1 s` | ❌ MISS `<400ms` · ✅ PASS `<1s` |
| **`speech_end → action_start` (CPU `int8`, `faster-whisper:base`, 30 warm runs)** | **`p50 = 859.9 ms`** · `p95 = 911.8 ms` *(cold `1556.1 ms`)* | `< 400 ms` / `< 1 s` | ❌ MISS `<400ms` · ✅ PASS `<1s` |
| Rule routing on typed phrases (`dev_set`, 150 tuned cases) | `150/150` (`100.0%`) — EN `50`, HI `50`, Hinglish `50` | dev only | ⚠️ **Overfit to dev** |
| Rule routing on typed phrases (`heldout_set`, 110 frozen unseen cases) | **`22/110` (`20.0%`)** — positive recall `7/92` (`7.6%`), false-match rate `3/18` (`16.7%`) | honest baseline | 📊 **Baseline ([`BENCHMARKS.md`](docs/reports/BENCHMARKS.md))** |
| Real spoken audio accuracy (30 quiet + noisy clips) | *Not yet recorded* | owner recordings | ⏳ **Open** |
| *Internal stage:* rule routing (`route_ms`) | `p50 = 0.0483 ms` · `p95 = 0.1336 ms` | internal only | ✅ **Measured** |
| *Internal stage:* `SafetyGate` check (`gate_ms`) | `p50 = 0.0173 ms` · `p95 = 0.0440 ms` | internal only | ✅ **Measured** |
| *Internal stage:* text → action (`text_to_action_ms`) | `p50 = 0.0688 ms` · `p95 = 0.1815 ms` | internal only | ✅ **Measured** |
| Windows UIA context (`64` nodes, depth `6`, `1 s` cache) | **`189.9 ms` fresh** (was `413.9 ms`) · **`< 1 ms` cached** | — | ✅ **Measured** |
| VAD endpoint wait (`EnergyVAD`) | `260.0 ms` (adaptive: `220` / `300` / `560 ms`) | — | ✅ **Measured** |
| `faster-whisper:tiny` warm p50 (CPU `int8`) | `756.8 ms` (cold `2128.5 ms`) | `< 1 s` | ✅ **PASS (EN)** |
| `faster-whisper:base` warm p50 (CPU `int8`, HI default) | `1602.3 ms` (cold `8578.5 ms`) | `< 1 s` | ⏳ **CPU STT** |
| `gemini:gemini-3.1-flash-lite` 1st token (cloud) | `3074.3 ms` | `< 2 s` | ⏳ **Cloud** |
| `ollama:qwen2.5vl:7b` 1st token (`640px` local) | `5515.2 ms` | `< 2 s` | ⏳ **Local VLM** |
| Cached wake chime (`ack_tone.wav`) | `93.78 ms` dispatch | `< 600 ms` | ✅ **PASS** |

---

## 🤖 Models & Hardware Tiers

| Tier | Detected Hardware | Local STT | Recommended Model | Cost |
| --- | --- | --- | --- | --- |
| **Low** | `< 12 GB` RAM | `faster-whisper:tiny` | `gemini:gemini-3.1-flash-lite` (own key) | ₹0 offline · API billing if cloud |
| **Medium** | `>= 12 GB` RAM, `6+` CPUs | `faster-whisper:base` | `ollama:qwen2.5vl:3b` (offline) | ₹0 / $0 |
| **High** | NVIDIA GPU + `>= 15 GB` RAM | `faster-whisper:base` (CUDA w/ CPU fallback) | `ollama:qwen2.5vl:7b` (offline) or `gemini-live:gemini-3.8-live` | ₹0 offline · API billing if cloud |

---

## 🛡️ Safety

- **4 deterministic action levels:** `safe` (run), `careful` (backup/undo; first visit to any unseen web domain), `dangerous` (explicit confirmation; physical click/key required for payments &amp; security), `blocked` (never).
- **Emergency stop:** **`Esc` twice within 1 s** OR say **`"DOOM DOOM stop"` / `"DOOM DOOM ruko"`** *(Windows UIPI blocks `Esc×2` over elevated Admin windows — use voice stop there)*.
- **Zero telemetry · keys stay out of git:** Memory is encrypted locally (`~/.doom/memory.enc`); audio/screenshots leave your computer only when you select a cloud model preset.
- **Verified (source: [`docs/results.json`](docs/results.json)):** **`14/14`** automated attack tests passing ([`SAFETY_REPORT.md`](docs/reports/SAFETY_REPORT.md)) — note that `test_14` uses a **scripted mock injection response** (not a live cloud model; opt-in live test in `tests/safety/test_live_redteam_optional.py`). `gitleaks v8.30.1` clean export · [`SECURITY.md`](SECURITY.md).

---

## 🗺️ Roadmap & Platform Status

- [x] **Windows 11** standalone `Doom.exe` (unsigned beta), active-mic auto-select, adaptive VAD
- [x] **`150/150`** dev-set &amp; **`22/110`** frozen held-out baseline published honestly ([`BENCHMARKS.md`](docs/reports/BENCHMARKS.md))
- [x] **`14/14`** safety attack tests + unseen domains rated `careful`
- [x] Live multi-step HUD (`Capture › Think › Click › Type › Verify`) &amp; pulsing pointer overlay
- [ ] Clean **Windows 10** VM install &amp; voice test (`help wanted`)
- [ ] Build &amp; test native **macOS** Swift app (`app/`) on a real Mac (`help wanted`)
- [ ] Real noisy Hindi/Hinglish WER recordings ([`docs/TEST_SHEET.md`](docs/TEST_SHEET.md))
- [ ] Tamil, Marathi &amp; Bengali language packs (`good first issue`)
- [ ] Code-signing certificate for Windows installer
- [ ] Linux desktop capture, hotkeys &amp; UI automation

---

## 🤝 Contribute & Community

If **DOOM DOOM** saves you time or teaches you something about local AI agents, please give it a **⭐ Star** so more builders find it!

- **Add a command in 10 minutes:** [`docs/ADD_COMMAND.md`](docs/ADD_COMMAND.md)
- **Starter issues:** [`docs/GOOD_FIRST_ISSUES.md`](docs/GOOD_FIRST_ISSUES.md)
- **Discussions:** [Q&amp;A · Show &amp; Tell · Ideas · Language Packs](https://github.com/Priya-Ranjan-0201/Doom-Doom/discussions)
- **Documentation:** [`GUIDE.md`](GUIDE.md) · [`docs/PLATFORMS.md`](docs/PLATFORMS.md) · [`SPEED_REPORT.md`](docs/reports/SPEED_REPORT.md) · [`SAFETY_REPORT.md`](docs/reports/SAFETY_REPORT.md) · [`docs/CLAIMS_CHECK.md`](docs/CLAIMS_CHECK.md) · [`NAME_CHECK.md`](docs/reports/NAME_CHECK.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)

---

<p align="center">
  <b>DOOM DOOM is owned and maintained by Priya Ranjan.</b><br>
  MIT License (<a href="LICENSE"><code>LICENSE</code></a>) · Based on Freefall (<code>Copyright (c) 2026 Freefall contributors</code>) · <a href="THIRD_PARTY_NOTICES.md"><code>THIRD_PARTY_NOTICES.md</code></a>
</p>
