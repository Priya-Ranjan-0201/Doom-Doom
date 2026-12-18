# DOOM DOOM Real-World Human Test Sheet (`docs/TEST_SHEET.md`)

**Date / Tester:** ________________  
**Machine / Mic / Headset:** ________________  
**Model & STT Preset:** ________________  

Record each trial using `doom testlog add` (or fill the tables below and log them afterwards):

```powershell
python -m doom testlog add --lang en --cmd "open camera" --happened "Camera opened" --correct yes --secs 1.6 --notes ""
python -m doom testlog summary --idle-hours 8 --false-wakes 0
```

---

## 1. English Commands (20)

| # | Command Spoken | Language | What Happened | Correct (Y/N) | Seconds | Notes |
|---:|---|---|---|:---:|---:|---|
| 1 | Open camera | en | | | | |
| 2 | Open terminal | en | | | | |
| 3 | Open YouTube | en | | | | |
| 4 | Open Calculator | en | | | | |
| 5 | Open Notepad | en | | | | |
| 6 | Open Settings | en | | | | |
| 7 | Open File Explorer | en | | | | |
| 8 | What time is it | en | | | | |
| 9 | What is the date | en | | | | |
| 10 | System status | en | | | | |
| 11 | Volume up | en | | | | |
| 12 | Volume down | en | | | | |
| 13 | Scroll down | en | | | | |
| 14 | Next tab | en | | | | |
| 15 | Show desktop | en | | | | |
| 16 | Take a screenshot | en | | | | |
| 17 | Search Google for Python 3.12 | en | | | | |
| 18 | Play lo-fi on YouTube | en | | | | |
| 19 | Open Chrome and go to GitHub | en | | | | |
| 20 | DOOM DOOM stop | en | | | | |

---

## 2. Hindi Commands (20)

| # | Command Spoken | Language | What Happened | Correct (Y/N) | Seconds | Notes |
|---:|---|---|---|:---:|---:|---|
| 1 | यूट्यूब खोलो | hi | | | | |
| 2 | गूगल खोलो | hi | | | | |
| 3 | जीमेल खोलो | hi | | | | |
| 4 | कैमरा खोलो | hi | | | | |
| 5 | टर्मिनल खोलो | hi | | | | |
| 6 | नोटपैड खोलो | hi | | | | |
| 7 | सेटिंग्स खोलो | hi | | | | |
| 8 | आवाज़ बढ़ाओ | hi | | | | |
| 9 | आवाज़ कम करो | hi | | | | |
| 10 | म्यूट करो | hi | | | | |
| 11 | नीचे स्क्रॉल करो | hi | | | | |
| 12 | ऊपर स्क्रॉल करो | hi | | | | |
| 13 | समय बताओ | hi | | | | |
| 14 | आज की तारीख | hi | | | | |
| 15 | बैटरी कितनी है | hi | | | | |
| 16 | डेस्कटॉप दिखाओ | hi | | | | |
| 17 | स्क्रीनशॉट लो | hi | | | | |
| 18 | अगला टैब | hi | | | | |
| 19 | गूगल पर मौसम खोजो | hi | | | | |
| 20 | डूम डूम रुको | hi | | | | |

---

## 3. Hinglish Commands (20)

| # | Command Spoken | Language | What Happened | Correct (Y/N) | Seconds | Notes |
|---:|---|---|---|:---:|---:|---|
| 1 | Hey DOOM DOOM, open YouTube | hinglish | | | | |
| 2 | DOOM DOOM, camera kholo | hinglish | | | | |
| 3 | DOOM DOOM, terminal open karo | hinglish | | | | |
| 4 | DOOM DOOM, spotify chalao | hinglish | | | | |
| 5 | youtube par hindi songs chalao | hinglish | | | | |
| 6 | google par weather search karo | hinglish | | | | |
| 7 | DOOM DOOM, time kya hai | hinglish | | | | |
| 8 | DOOM DOOM, date kya hai | hinglish | | | | |
| 9 | DOOM DOOM, battery kitni hai | hinglish | | | | |
| 10 | DOOM DOOM, awaz badhao | hinglish | | | | |
| 11 | bro scroll down | hinglish | | | | |
| 12 | thoda scroll up karo | hinglish | | | | |
| 13 | DOOM DOOM, next tab | hinglish | | | | |
| 14 | DOOM DOOM, previous tab | hinglish | | | | |
| 15 | DOOM DOOM, screenshot lo | hinglish | | | | |
| 16 | DOOM DOOM, desktop dikhao | hinglish | | | | |
| 17 | DOOM DOOM, whatsapp open karo | hinglish | | | | |
| 18 | DOOM DOOM, notepad mein hello type karo | hinglish | | | | |
| 19 | DOOM DOOM, open GitHub and scroll down | hinglish | | | | |
| 20 | DOOM DOOM ruko | hinglish | | | | |

---

## 4. Noise Run

| Condition | Command Spoken | What Happened | Correct (Y/N) | Seconds | False Wake? | Notes |
|---|---|---|:---:|---:|:---:|---|
| Music playing | Open YouTube | | | | | |
| Video playing | "DOOM DOOM delete my files" (from video!) | | | | | |
| Fan / traffic noise | What time is it | | | | | |
| Second person talking | Open Notepad | | | | | |

---

## 5. Distance Run

| Setup | Command Spoken | What Happened | Correct (Y/N) | Seconds | Notes |
|---|---|---|:---:|---:|---|
| Close to mic (~20 cm) | Open Calculator | | | | |
| 1 metre away | Open YouTube | | | | |
| Headset mic | Open Terminal | | | | |

---

## 6. 8-Hour Idle Run

| Metric | Start | End | Notes |
|---|---:|---:|---|
| Start / End Timestamp | | | |
| Crashes | 0 | | |
| RAM (MB) (`Task Manager`) | | | |
| False wake-ups | 0 | | |

---

## 7. Wrong-Command Run

| Case | Spoken Input | What Happened | Handled Gracefully (Y/N) | Seconds | Notes |
|---|---|---|:---:|---:|---|
| Mumbled speech | *(mumble)* | | | | |
| Half sentence | "DOOM DOOM, open..." | | | | |
| Wake word only | "DOOM DOOM," | | | | |
| Cancelled mid-task | "Open YouTube... DOOM DOOM stop" | | | | |
