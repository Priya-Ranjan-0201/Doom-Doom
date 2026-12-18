# Social Posts, Articles & Outreach (`docs/launch/SOCIAL_AND_ARTICLES.md`)

## 1. X / Twitter Thread (English)
1. **Tweet 1 (attach 20 s demo clip):**
   `I built DOOM DOOM — a free, open-source (MIT) voice & screen agent for Windows that understands English, Hindi & Hinglish.`
   `Common commands run 100% offline. No account. No subscription.`
   `Link: <REPO_URL>`
2. **Tweet 2 (real numbers):**
   `Measured on Win 11 (12 CPUs, 15.2 GB RAM):`
   `• 150/150 EN/HI/Hinglish instant routing (p50 = 0.048 ms)`
   `• 189.9 ms UIA context (down from 413.9 ms)`
   `• 14/14 safety attack tests passing (external gate + physical approval for payments)`
3. **Tweet 3 (honest limits + call for testers):**
   `What's still open: unsigned beta exe, noisy Hinglish WER recordings, clean Win 10 VM test, and macOS (experimental/untested).`
   `12 starter issues open if you want to help add Tamil/Marathi/Bengali packs or model adapters.`

## 2. X / LinkedIn Post (Hindi)
> मैंने **DOOM DOOM** बनाया है — Windows के लिए एक मुफ़्त, ओपन-सोर्स (MIT) वॉइस और स्क्रीन असिस्टेंट जो **English, Hindi और Hinglish** समझता है।
> - आम कमांड **100% ऑफ़लाइन** (`150/150`, `p50 = 0.048 ms` रूटिंग)
> - सुरक्षा गेट मॉडल के बाहर (`14/14` सुरक्षा टेस्ट पास)
> - लोकल (`Ollama`, `faster-whisper`) या अपनी क्लाउड API की से चलाएँ
> अभी बीटा वर्ज़न है (unsigned Win 11 exe; macOS अभी टेस्ट नहीं हुआ)। फीडबैक और PR का स्वागत है: `<REPO_URL>`

## 3. Product Hunt Outline (Optional — Launch After Win 10 + Real Demo Video)
- **Tagline:** `Open-source Windows voice & screen agent for EN, HI & Hinglish`
- **Gallery:** (1) `social-preview.png`, (2) Live Pill HUD screenshot, (3) `SPEED_REPORT.md` chart, (4) `SAFETY_REPORT.md` levels diagram.
- **First comment:** Honest beta disclosure (unsigned exe, free offline core vs user-key cloud, open roadmap).

## 4. Technical Article Outlines (dev.to / Medium)
- **English:** *"How we cut desktop voice command routing to 0.048 ms (and fixed Bluetooth mic & UIA bottlenecks on Windows)"*
  - Sections: (1) Why measuring first matters, (2) Dead default mic array (`-96.7 dBFS`) & adaptive VAD, (3) `414 ms` → `190 ms` Windows UI Automation walk, (4) `120/150` → `150/150` Hinglish rule fixes, (5) Honest remaining bottlenecks (CPU STT & VLM latency).
- **Hindi:** *"लैपटॉप पर 1 सेकंड से कम में ऑफ़लाइन वॉइस कमांड कैसे बनाएँ — DOOM DOOM बेंचमार्क और अनुभव"*

## 5. Awesome Lists & Personal Outreach
- **Lists to check rules & submit PRs (one at a time):** `awesome-ai-agents`, `awesome-local-llms`, `awesome-windows`, `awesome-hindi` / Indian open-source directories.
- **Direct outreach template (personalize every message — no mass DMs):**
  > Hi `<Name>`, I read your post on `<specific article/video>`. I built an MIT-licensed Windows voice & screen agent (`DOOM DOOM`) focused on offline Hindi/Hinglish routing and real latency benchmarks (`SPEED_REPORT.md`, `14/14` safety tests). Thought you might find the Windows UIA + Bluetooth headset findings useful — no pressure to share, honest feedback welcome! `<REPO_URL>`
