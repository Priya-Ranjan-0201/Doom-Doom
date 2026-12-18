<p align="center">
  <img src="docs/assets/doom-logo.png" alt="DOOM DOOM" width="144">
</p>

<h1 align="center">DOOM DOOM (हिन्दी गाइड)</h1>

<p align="center">
  <b>Windows के लिए मुफ़्त, ओपन-सोर्स (MIT) वॉइस और स्क्रीन असिस्टेंट। अंग्रेज़ी, हिन्दी या हिंग्लिश बोलें — DOOM DOOM आपकी स्क्रीन देखकर काम करता है।</b><br>
  <a href="README.md">Read in English (README.md)</a> · <a href="GUIDE.md">Full Guide</a> · <a href="SECURITY.md">सुरक्षा (Security)</a>
</p>

---

## DOOM DOOM क्यों?

- **पूरी तरह मुफ़्त और ओपन-सोर्स (MIT):** कोई अकाउंट नहीं, कोई सब्सक्रिप्शन नहीं। आम कमांड **100% ऑफ़लाइन** (`₹0`) चलते हैं। *(वैकल्पिक क्लाउड मॉडल आपकी अपनी API की से चलते हैं और उनका चार्ज लग सकता है।)*
- **कोई भी मॉडल चुनें:** लोकल (`Ollama`, `LM Studio`) या अपना क्लाउड मॉडल (`Gemini`, `OpenAI`, `Anthropic` आदि)।
- **English, Hindi और Hinglish:** टाइप किए गए नियमों पर dev सेट **`150/150`** और अनदेखा (held-out) सेट **`22/110` (`20.0%`)** ([`BENCHMARKS.md`](docs/reports/BENCHMARKS.md)) — असली रिकॉर्ड की गई आवाज़ का बेंचमार्क अभी बाक़ी है।
- **सुरक्षा गेट मॉडल के बाहर:** `safe`, `careful`, `dangerous`, `blocked` स्तर; नई वेबसाइट का पहला विज़िट `careful`; पेमेंट/सुरक्षा के लिए असली क्लिक या की-प्रेस ज़रूरी। **`14/14`** सुरक्षा टेस्ट पास ([`SAFETY_REPORT.md`](docs/reports/SAFETY_REPORT.md))।
- **तुरंत रोकें (Emergency Stop):** **`Esc` दो बार** दबाएँ या बोलें **`"DOOM DOOM stop"` / `"DOOM DOOM ruko"`**। *(Admin विंडो पर `Esc×2` काम नहीं करता — तब `"DOOM DOOM stop"` बोलें।)*

---

## मापी गई स्पीड ([`SPEED_REPORT.md`](docs/reports/SPEED_REPORT.md))

*Windows 11 (`10.0.26300`), Python `3.12.10`, `12` CPU, `15.2 GB` RAM पर मापी गई (CPU `int8`):*

| माप | नतीजा |
| --- | --- |
| EN / HI / Hinglish रूटिंग (टाइप किए गए वाक्य) | dev `150/150` · held-out **`22/110` (`20.0%`)** (असली आवाज़: बाक़ी) |
| नियम रूटिंग (`route_ms`) | **`p50 = 0.0483 ms`**, `p95 = 0.1336 ms` |
| सुरक्षा गेट (`gate_ms`) | **`p50 = 0.0173 ms`**, `p95 = 0.0440 ms` |
| UIA स्क्रीन कॉन्टेक्स्ट | **`189.9 ms` नया** (पहले `413.9 ms`), **`< 1 ms` कैश्ड** |
| `faster-whisper:tiny` (CPU `int8`, English तेज़) | `756.8 ms` warm p50 |
| `faster-whisper:base` (CPU `int8`, Hindi डिफ़ॉल्ट) | `1602.3 ms` warm p50 |
| `gemini:gemini-3.1-flash-lite` (क्लाउड विज़न) | `3074.3 ms` पहला टोकन |
| `ollama:qwen2.5vl:7b` (ऑफ़लाइन विज़न) | `5515.2 ms` पहला टोकन |

---

## 2 मिनट में इंस्टॉल करें (Windows 11)

> बीटा `Doom.exe` अभी **unsigned** है, इसलिए Windows SmartScreen चेतावनी दिखा सकता है। चलाने से पहले [`SHA256SUMS.txt`](SHA256SUMS.txt) से हैश जाँच लें।

1. `%LOCALAPPDATA%\Programs\Doom\Doom.exe` चलाएँ।
2. Setup Wizard में माइक (सुझाव: `auto (Best Active Mic)` या अपना हेडसेट चुनें) टेस्ट करें।
3. **`Alt+D`** दबाएँ या **`🎤 Talk`** / **`Live Stream`** पर क्लिक करें।
4. बोलें: **`"youtube kholo"`**, **`"naya tab kholo"`**, **`"abhi kitne baje hain"`**, **`"open camera"`**, या **`"DOOM DOOM stop"`**।

## प्लेटफ़ॉर्म स्थिति (ईमानदार जानकारी)
- **Windows 11:** टेस्ट और वेरिफ़ाइड (`0.1.0-beta`)।
- **Windows 10:** साफ़ VM पर टेस्ट अभी बाक़ी है।
- **macOS:** **Experimental, untested** (Mac पर अभी बिल्ड/टेस्ट नहीं हुआ)।
- **Linux:** अभी सपोर्ट नहीं है।

---

## स्वामित्व व लाइसेंस

**DOOM DOOM is owned and maintained by Priya Ranjan.**  
MIT लाइसेंस ([`LICENSE`](LICENSE))। Base project credit: Freefall (`Copyright (c) 2026 Freefall contributors`)।
