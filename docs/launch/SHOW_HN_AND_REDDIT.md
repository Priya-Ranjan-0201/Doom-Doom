# Show HN & Reddit Drafts (`docs/launch/SHOW_HN_AND_REDDIT.md`)

> **Rule:** Post personally, one community at a time, spaced across days. Check each subreddit's self-promotion rules first. **Never** ask for upvotes or post identical copy everywhere.

---

## 1. Show HN

**Title:** `Show HN: DOOM DOOM – Open-source voice and screen agent for Windows (EN/HI/Hinglish)`

**First comment (factual, honest):**
> Hi HN — I'm Priya Ranjan, and I built DOOM DOOM, an MIT-licensed voice and screen desktop agent for Windows 11 (macOS Swift source exists in `app/` as experimental/untested).
>
> **What works today (measured on Windows 11, 12 CPUs, 15.2 GB RAM):**
> - Offline instant rules for 150/150 English, Hindi, and Hinglish commands (`route_ms p50 = 0.048 ms`, `p95 = 0.134 ms`, 30 repeats).
> - Local `faster-whisper` speech recognition with adaptive noise-floor VAD and CUDA 12 auto-detect + CPU `int8` fallback (`tiny` warm p50 = `757 ms`, `base` warm p50 = `1602 ms` on CPU).
> - Multi-step Live loop (`Capture › Think › Click › Type › Verify`) using Windows UI Automation context (`189.9 ms` fresh, `< 1 ms` cached) + your choice of local (`ollama:qwen2.5vl:7b`) or cloud (`gemini-3.1-flash-lite`, `gemini-live`) models.
> - Safety gate outside the model (`14/14` attack tests passing), unseen web domains rated `careful`, physical approval required for payments/security, `Esc×2` + `"DOOM DOOM stop"` emergency stop.
>
> **Honest limits:** Beta `Doom.exe` is unsigned (SmartScreen warns); cloud vision first-token latency is `~3.1 s` and local Ollama `7b` is `~5.5 s` on my hardware; real noisy Hinglish WER recordings and clean Windows 10 VM testing are still open; elevated windows and CAPTCHAs are not bypassed.
>
> **Repo & benchmarks:** `<REPO_URL>` (based on the MIT-licensed Freefall project; full notices in `THIRD_PARTY_NOTICES.md`). Feedback and PRs welcome — especially Hindi/Hinglish voice samples and Windows 10/Mac test reports.

---

## 2. Reddit Drafts (Tailored per Subreddit)

### `r/LocalLLaMA` (lead with local latency, UIA optimization, and benchmarks)
- **Title:** `Benchmarked a local-first Windows voice & screen agent (EN/HI/Hinglish): 0.048 ms rule routing, 189 ms UIA context, Ollama + faster-whisper`
- **Body focus:** Share the real bottleneck breakdown (`CPU faster-whisper:base = 1.6 s`, `Ollama qwen2.5vl:7b = 5.5 s`, `UIA walk cut from 414 ms -> 190 ms`, `cublas64_12.dll` missing fallback), link `SPEED_REPORT.md`, ask for advice on fastest small local VLM for 15 GB RAM laptops.

### `r/opensource` (lead with MIT, safety gate outside model, and contributor opportunities)
- **Title:** `DOOM DOOM (MIT): Open-source English/Hindi/Hinglish voice & screen agent with an external safety gate`
- **Body focus:** Highlight the safety architecture (`safe/careful/dangerous/blocked`, unseen domains `careful`, `14/14` tests, `gitleaks` clean export), honest beta status, and 12 `good first issue` tasks (language packs, Windows 10 VM test, Mac build test).

### `r/selfhosted` (lead with zero-cloud offline mode & loopback MCP)
- **Title:** `Offline-first desktop voice agent (no account, no telemetry, loopback-only authenticated MCP)`
- **Body focus:** Explain exact data boundaries: what stays local (`faster-whisper`, `Ollama`, encrypted `~/.doom/memory.enc`), when cloud keys are used, and why MCP is off by default with Bearer auth.

### `r/Python` (lead with engineering lessons)
- **Title:** `Lessons building a low-latency Python voice & UI Automation agent on Windows (dead default mics, BT 16 kHz resampling, and 414 ms UIA walks)`
- **Body focus:** Technical post-mortem of the 4 real bugs we caught (silent default mic array at `-96.7 dBFS`, `-42 dBFS` VAD dropping `-48 dBFS` headsets, `24 kHz` BT resampling, DC-offset bug in test waves, and `max_nodes=64` + `1 s` TTL UIA cache).

### `r/developersIndia` (lead with Hindi/Hinglish focus & real benchmarks)
- **Title:** `Built an open-source Windows voice & screen agent that understands English, Hindi & Hinglish (MIT, works offline)`
- **Body focus:** Share real EN/HI/Hinglish command table, `README.hi.md`, honest benchmark numbers on a 15 GB RAM laptop, and invite contributors for Tamil, Marathi, Bengali, and noisy Hinglish WAV test samples.
