# Third-Party Notices and Credits (`THIRD_PARTY_NOTICES.md`)

**DOOM DOOM is owned and maintained by Priya Ranjan.**  
Licensed under the **MIT License** (`LICENSE`) — retains `Copyright (c) 2026 Priya Ranjan` and upstream notice `Based on Freefall — Copyright (c) 2026 Freefall contributors`.

---

## 1. Upstream Project Attribution

| Component | Source | License | Redistribution | Commercial Use |
|---|---|---|---|---|
| **Freefall** (base codebase & protocol) | MIT open-source repository | MIT (`Copyright (c) 2026 Freefall contributors`) | Yes | Yes |

---

## 2. Python Runtime, Audio & ML Dependencies (`pyproject.toml` + `.venv`)

| Package | Pinned Version | License | Source URL | Redistribution | Commercial Use | Flag |
|---|---|---|---|---|---|---|
| `mcp` | `1.30.0` | MIT | https://pypi.org/project/mcp/ | Yes | Yes | OK |
| `pywin32` | `312` | PSF | https://pypi.org/project/pywin32/ | Yes | Yes | OK |
| `annotated-types` | `0.8.0` | MIT | https://pypi.org/project/annotated-types/ | Yes | Yes | OK |
| `attrs` | `26.1.0` | MIT | https://pypi.org/project/attrs/ | Yes | Yes | OK |
| `cffi` | `2.1.1` | MIT-0 | https://pypi.org/project/cffi/ | Yes | Yes | OK |
| `pycparser` | `3.12` | BSD-3-Clause | https://pypi.org/project/pycparser/ | Yes | Yes | OK |
| `click` | `8.5.1` | BSD-3-Clause | https://pypi.org/project/click/ | Yes | Yes | OK |
| `cryptography` | `51.0.1` | Apache-2.0 OR BSD-3-Clause | https://pypi.org/project/cryptography/ | Yes | Yes | OK |
| `httpx` | `0.29.0` | BSD-3-Clause | https://pypi.org/project/httpx/ | Yes | Yes | OK |
| `httpx-sse` | `0.4.3` | MIT | https://pypi.org/project/httpx-sse/ | Yes | Yes | OK |
| `httpcore` | `1.0.9` | BSD-3-Clause | https://pypi.org/project/httpcore/ | Yes | Yes | OK |
| `h11` | `0.16.0` | MIT | https://pypi.org/project/h11/ | Yes | Yes | OK |
| `anyio` | `4.16.0` | MIT | https://pypi.org/project/anyio/ | Yes | Yes | OK |
| `certifi` | `2026.11.20` | MPL-2.0 | https://pypi.org/project/certifi/ | Yes (keep MPL notice; file-level copyleft only if modified) | Yes | **Notice** |
| `idna` | `3.20` | BSD-3-Clause | https://pypi.org/project/idna/ | Yes | Yes | OK |
| `jsonschema` | `4.26.0` | MIT | https://pypi.org/project/jsonschema/ | Yes | Yes | OK |
| `jsonschema-specifications` | `2025.9.1` | MIT | https://pypi.org/project/jsonschema-specifications/ | Yes | Yes | OK |
| `pydantic` | `2.14.4` | MIT | https://pypi.org/project/pydantic/ | Yes | Yes | OK |
| `pydantic-core` | `2.50.5` | MIT | https://pypi.org/project/pydantic-core/ | Yes | Yes | OK |
| `pydantic-settings` | `2.16.4` | MIT | https://pypi.org/project/pydantic-settings/ | Yes | Yes | OK |
| `pyjwt` | `2.15.1` | MIT | https://pypi.org/project/pyjwt/ | Yes | Yes | OK |
| `python-dotenv` | `1.2.4` | BSD-3-Clause | https://pypi.org/project/python-dotenv/ | Yes | Yes | OK |
| `python-multipart` | `0.0.34` | Apache-2.0 | https://pypi.org/project/python-multipart/ | Yes | Yes | OK |
| `python-socks` | `3.2.2` | Apache-2.0 | https://pypi.org/project/python-socks/ | Yes | Yes | OK |
| `referencing` | `0.37.0` | MIT | https://pypi.org/project/referencing/ | Yes | Yes | OK |
| `rpds-py` | `2026.9.1` | MIT | https://pypi.org/project/rpds-py/ | Yes | Yes | OK |
| `sse-starlette` | `3.8.0` | BSD-3-Clause | https://pypi.org/project/sse-starlette/ | Yes | Yes | OK |
| `starlette` | `1.10.0` | BSD-3-Clause | https://pypi.org/project/starlette/ | Yes | Yes | OK |
| `uvicorn` | `0.57.0` | BSD-3-Clause | https://pypi.org/project/uvicorn/ | Yes | Yes | OK |
| `typing-extensions` | `4.16.0` | PSF-2.0 | https://pypi.org/project/typing-extensions/ | Yes | Yes | OK |
| `typing-inspection` | `0.4.5` | MIT | https://pypi.org/project/typing-inspection/ | Yes | Yes | OK |
| `websockets` | `15.0.1` | BSD-3-Clause | https://pypi.org/project/websockets/ | Yes | Yes | OK |
| `msgpack` | `1.2.4` | Apache-2.0 | https://pypi.org/project/msgpack/ | Yes | Yes | OK |
| `pillow` | `13.0.0` | MIT-CMU | https://pypi.org/project/pillow/ | Yes | Yes | OK |
| `mss` | `10.2.0` | MIT | https://pypi.org/project/mss/ | Yes | Yes | OK |
| `sounddevice` | `0.5.6` | MIT | https://pypi.org/project/sounddevice/ | Yes | Yes | OK |
| `onnx-asr` | `0.13.0` | MIT | https://pypi.org/project/onnx-asr/ | Yes | Yes | OK |
| `onnxruntime` | `1.23.2` | MIT | https://pypi.org/project/onnxruntime/ | Yes | Yes | OK |
| `numpy` | `2.5.5` | BSD-3-Clause | https://pypi.org/project/numpy/ | Yes | Yes | OK |
| `faster-whisper` | `1.2.1` | MIT | https://pypi.org/project/faster-whisper/ | Yes | Yes | OK |
| `ctranslate2` | `4.9.3` | MIT | https://pypi.org/project/ctranslate2/ | Yes | Yes | OK |

---

## 3. Build & Bundling Tooling

| Tool | Version | License | Source URL | Redistribution | Commercial Use | Flag |
|---|---|---|---|---|---|---|
| `PyInstaller` | `6.22.3` | GPLv2-or-later **with Bootloader Exception** | https://pypi.org/project/pyinstaller/ | Yes (special exception allows MIT executables) | Yes | **Notice (exception allows bundling)** — alternative if strict non-GPL toolchain desired: `Nuitka` (Apache-2.0) or `cx_Freeze` (PSF) |

---

## 4. Models (Downloaded Separately by User — Not Bundled in Repo)

| Model | License | Source URL | Redistribution | Commercial Use | Flag |
|---|---|---|---|---|---|
| OpenAI Whisper (`tiny` / `base` / `small`) | MIT | https://github.com/openai/whisper | Yes | Yes | OK |
| Qwen2.5-VL-7B (`ollama:qwen2.5vl:7b`) | Apache-2.0 | https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct | Yes | Yes | OK |
| Gemini API / Gemini Live (optional cloud) | Google API Terms | https://ai.google.dev/gemini-api/terms | n/a (hosted API) | Subject to Google Terms & quota | **Hosted API** |

---

## 5. Voices, Icons, Sounds & Web Fonts

| Asset | Source | License | Redistribution | Commercial Use | Flag |
|---|---|---|---|---|---|
| Host OS TTS voices (`System.Speech` SAPI5 on Windows, `say` on macOS, `espeak-ng` on Linux) | OS-provided | Host OS license (not redistributed) | n/a | Yes (standard OS use) | OK |
| Synthesized wake chime (`ack_tone.wav`) | Generated in-process (`src/doom/audio/cache_phrases.py`) | MIT (`Copyright (c) 2026 Priya Ranjan`) | Yes | Yes | OK |
| DOOM DOOM icons & logos (`doom-logo.svg`, `doom-logo.png`, `favicon.svg`, `doom.ico`) | Created for DOOM DOOM | MIT (`Copyright (c) 2026 Priya Ranjan`) | Yes | Yes | OK |
| Web fonts (`Geist`, `Newsreader`, `Geist Mono`) | Google Fonts | SIL Open Font License 1.1 | Yes (keep OFL notice) | Yes | OK |

---

## 6. Clean-Room & Non-Commercial Flag Summary
- **Non-commercial / research-only / no-redistribution dependencies:** **`0` found** in `pyproject.toml` or bundled runtime assets.
- **Copyleft / share-alike flags:**
  - `certifi` (`MPL-2.0`): file-level weak copyleft only if you modify `certifi` itself (we do not).
  - `PyInstaller` (`GPLv2-or-later` with explicit bundling exception): permitted for MIT executables.
- **Clean-room check:** Zero code, prompts, images, icons, sounds, or marketing text were copied from any proprietary closed-source assistant.
