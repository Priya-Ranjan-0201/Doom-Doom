"""Pluggable speech-to-text. Specs:

  openai:<model>          OpenAI /v1/audio/transcriptions (e.g. gpt-4o-mini-transcribe)
  groq:<model>            any OpenAI-compatible transcription endpoint via base_urls
  gemini:<model>          Google Gemini generateContent with inline WAV audio
  whisper-local[:<model>] a Whisper server on this Mac (whisper.cpp or faster-whisper),
                          loopback only: the audio never leaves the machine (README: Voice that stays on your Mac)
  openai-compatible:<model> a local or self-hosted server; the key is optional
  deepseek:asr            DeepSeek /v1/tools/asr (one model, up to 120 s per request;
                          only when DeepSeek is the model, see cli.serve_notes)
  parakeet:v3, canary:180m-flash, whisper:small, whisper:turbo
                          a speech model on this computer, no key (audio/local_speech.py)
  fake:<text>             returns fixed text (tests)

`stt_language` (config, `--stt-language`) is an ISO 639-1 code such as "es"
sent as the transcription `language` (Gemini: named in its prompt); empty
means the service detects it.
"""

from __future__ import annotations

import base64
import io
import ipaddress
import math
import re
import time
import wave
from typing import Protocol

import httpx

from ..config import Config, split_spec
from ..providers._http import _safe_error_text, client
from .local_speech import LocalTranscription, is_local

LOCAL_VENDOR = "whisper-local"
LOCAL_RATE = 16000  # what Whisper models take; resampling here keeps the server simple
LOCAL_DEFAULT_MODEL = "whisper-1"  # whisper.cpp ignores the name; faster-whisper servers want a real one

# Codes for the languages the docs and the app offer. Any ISO 639-1 code works.
LANGUAGES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "ar": "Arabic",
    "hi": "Hindi",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "ru": "Russian",
    "it": "Italian",
    "nl": "Dutch",
    "pl": "Polish",
    "tr": "Turkish",
    "uk": "Ukrainian",
}
_CODE = re.compile(r"^[a-z]{2,3}$")


def normalize_language(code: str | None) -> str:
    """ "es", "ES", "pt-BR", "pt_BR" -> "es", "es", "pt", "pt". "" or "auto" -> "".

    Whisper takes the bare ISO 639-1 code; the region only matters to the
    planner, which reads the same language either way."""
    raw = (code or "").strip().lower().replace("_", "-")
    if raw in {"", "auto", "detect"}:
        return ""
    base = raw.split("-", 1)[0]
    if not _CODE.match(base):
        raise ValueError(f"unknown language {code!r}: use an ISO 639-1 code such as es, fr or pt-BR, or auto")
    return base


def language_name(code: str | None) -> str:
    base = normalize_language(code)
    return LANGUAGES.get(base, base)


VENDOR_LABELS = {"openai": "OpenAI", "groq": "Groq", "deepseek": "DeepSeek", "gemini": "Gemini"}


class MissingSTTKey(RuntimeError):
    """The configured speech-to-text vendor has no key."""

    def __init__(self, name: str):
        super().__init__(f"no API key for STT {name}")
        vendor = split_spec(name)[0]
        self.vendor_label = VENDOR_LABELS.get(vendor, vendor)


def missing_key(stt: object) -> bool:
    """True when `stt` would refuse every utterance for want of a key, so a
    caller can say so before recording instead of after each utterance.
    Local, scripted and keyless backends have no key to miss. The backends'
    own transcribe() checks the same `key_missing`, so the two never disagree."""
    return getattr(stt, "key_missing", False) is True


class STT(Protocol):
    name: str

    async def transcribe(self, pcm: bytes, rate: int) -> str: ...


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


# Local OpenAI-compatible servers (LiteLLM, vLLM, faster-whisper-server, ...)
# often run without a key, like the openai-compatible planner provider.
KEYLESS_VENDORS = {"openai-compatible"}


class OpenAITranscription:
    def __init__(self, model: str, api_key: str | None, base_url: str, vendor: str = "openai", language: str = ""):
        self.model = model
        self.vendor = vendor
        self.name = f"{vendor}:{model}"
        self._key = api_key
        self.base_url = base_url
        self.language = normalize_language(language)
        self.last_ms = 0.0
        self.active_device = "unloaded"
        self.last_request: dict[str, str] = {}  # form fields of the last call (tests, logs); never the key

    def form(self) -> dict[str, str]:
        data = {"model": self.model, "response_format": "json"}
        if self.language:
            data["language"] = self.language
        return data

    @property
    def key_missing(self) -> bool:
        return not self._key and self.vendor not in KEYLESS_VENDORS

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        if self.key_missing:
            raise MissingSTTKey(self.name)
        t0 = time.perf_counter()
        data = self.form()
        self.last_request = data
        resp = await client(self.base_url).post(
            f"{self.base_url}/audio/transcriptions",
            headers={"authorization": f"Bearer {self._key}"} if self._key else {},
            data=data,
            files={"file": ("audio.wav", pcm_to_wav(pcm, rate), "audio/wav")},
            timeout=httpx.Timeout(30.0),
        )
        self.last_ms = (time.perf_counter() - t0) * 1000
        if resp.status_code >= 400:
            raise RuntimeError(f"STT HTTP {resp.status_code}: {_safe_error_text(resp.content, 200)}")
        return (resp.json().get("text") or "").strip()


class GeminiTranscription:
    _PROMPT = "Transcribe this audio verbatim. Return only the spoken words, or an empty string if there is no speech."

    def __init__(self, model: str, api_key: str | None, base_url: str, language: str = ""):
        self.model = (model or "gemini-3.5-flash-lite").removeprefix("models/")
        self.name = f"gemini:{self.model}"
        self._key = api_key
        self.base_url = base_url
        self.language = normalize_language(language)
        self.last_ms = 0.0
        self.active_device = "unloaded"

    @property
    def prompt(self) -> str:
        if not self.language:
            return self._PROMPT
        return f"The speaker uses {language_name(self.language)}. " + self._PROMPT

    @property
    def key_missing(self) -> bool:
        return not self._key

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        if self.key_missing:
            raise MissingSTTKey(self.name)
        audio_b64 = base64.b64encode(pcm_to_wav(pcm, rate)).decode("ascii")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inline_data": {"mime_type": "audio/wav", "data": audio_b64}},
                        {"text": self.prompt},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 256},
        }
        t0 = time.perf_counter()
        resp = None
        for attempt in range(2):
            resp = await client(self.base_url).post(
                f"{self.base_url}/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self._key, "content-type": "application/json"},
                json=payload,
                timeout=httpx.Timeout(30.0),
            )
            if resp.status_code not in {429, 500, 502, 503, 504} or attempt == 1:
                break
            import asyncio

            await asyncio.sleep(0.35)
        assert resp is not None
        self.last_ms = (time.perf_counter() - t0) * 1000
        if resp.status_code >= 400:
            raise RuntimeError(f"STT HTTP {resp.status_code}: {_safe_error_text(resp.content, 200)}")
        parts = [
            part.get("text", "")
            for cand in resp.json().get("candidates", [])
            for part in cand.get("content", {}).get("parts", [])
            if part.get("text") and not part.get("thought")
        ]
        return "".join(parts).strip()


class LocalURLError(ValueError):
    """The local speech-to-text URL is not a loopback address."""


def loopback_url(url: str) -> str:
    """The base URL if it points at this Mac's loopback interface, else raise.

    Only literal 127.0.0.0/8 or ::1 pass: a name such as "localhost" could be
    pointed elsewhere in /etc/hosts, and anything else would send the audio
    off the Mac."""
    try:
        u = httpx.URL(url)
    except Exception as exc:
        raise LocalURLError(f"bad local speech-to-text URL {url!r}") from exc
    if u.scheme not in {"http", "https"} or not u.host:
        raise LocalURLError(f"local speech-to-text URL must be http://127.0.0.1:PORT/v1, got {url!r}")
    try:
        ok = ipaddress.ip_address(u.host).is_loopback
    except ValueError:
        ok = False
    if not ok:
        raise LocalURLError(f"local speech-to-text must listen on 127.0.0.1 (this Mac only), got host {u.host!r}")
    if u.userinfo:
        raise LocalURLError("local speech-to-text URL must not carry a user name or password")
    return str(u).rstrip("/")


class LocalWhisper(OpenAITranscription):
    """OpenAI-compatible transcription on a Whisper server bound to loopback.

    Audio stays on this Mac: the URL must be 127.0.0.1 or ::1, redirects are
    refused (never followed), proxy settings from the environment are ignored
    (a proxy would carry the audio off the Mac), and no key is sent."""

    def __init__(self, model: str, base_url: str, language: str = "", timeout_s: float = 60.0):
        super().__init__(model or LOCAL_DEFAULT_MODEL, None, loopback_url(base_url), LOCAL_VENDOR, language)
        self.timeout_s = timeout_s

    @property
    def key_missing(self) -> bool:
        return False  # a Whisper server on this Mac takes no key

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            trust_env=False, follow_redirects=False, timeout=httpx.Timeout(self.timeout_s, connect=2.0)
        )

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        from .sources import resample

        t0 = time.perf_counter()
        data = self.form()
        self.last_request = data
        wav = pcm_to_wav(resample(pcm, rate, LOCAL_RATE), LOCAL_RATE)
        url = f"{self.base_url}/audio/transcriptions"
        try:
            async with self._client() as c:
                resp = await c.post(url, data=data, files={"file": ("audio.wav", wav, "audio/wav")})
        except httpx.TransportError as exc:
            raise RuntimeError(
                f"no local speech-to-text server answers at {self.base_url} ({type(exc).__name__}). "
                "Start it as in the README section Voice that stays on your Mac, or run: doom doctor"
            ) from exc
        self.last_ms = (time.perf_counter() - t0) * 1000
        if resp.is_redirect or 300 <= resp.status_code < 400:
            raise RuntimeError(f"local speech-to-text answered with a redirect (HTTP {resp.status_code}); refused")
        if resp.status_code >= 400:
            raise RuntimeError(f"local STT HTTP {resp.status_code}: {_safe_error_text(resp.content, 200)}")
        return (resp.json().get("text") or "").strip()


async def probe_local(base_url: str, timeout_s: float = 1.0) -> str:
    """Does a local Whisper server answer? Plain words, never raises.

    Asks for a tiny GET (the model list when the server has one, else its
    front page); sends no audio. Same loopback, no-redirect, no-proxy rules."""
    try:
        base = loopback_url(base_url)
    except LocalURLError as exc:
        return f"REFUSED: {exc}"
    origin = str(httpx.URL(base).copy_with(path="/", query=None, fragment=None))
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=timeout_s) as c:
        for url in (f"{base}/models", origin):
            try:
                r = await c.get(url)
            except httpx.TransportError:
                return f"not running ({base})"
            if r.is_redirect:
                return f"REFUSED: {url} redirects elsewhere"
            if r.status_code < 400:
                return f"answers at {base}"
    return f"answers at {base} (HTTP {r.status_code} on GET; transcription not checked)"


class AudioTooLong(RuntimeError):
    """The speech service takes shorter audio than this. Nothing was sent."""

    def __init__(self, vendor_label: str, seconds: float, limit_s: float):
        super().__init__(
            f"{vendor_label} speech-to-text takes at most {limit_s:.0f} s at a time; "
            f"this was {math.ceil(seconds)} s, so nothing was sent"
        )
        self.vendor_label, self.seconds, self.limit_s = vendor_label, seconds, limit_s


def pcm_seconds(pcm: bytes, rate: int) -> float:
    """Length of 16-bit mono PCM."""
    return len(pcm) / (2 * rate) if rate > 0 else 0.0


class DeepSeekTranscription:
    """The endpoint has no model field and detects the language itself."""

    MAX_SECONDS = 120.0  # DeepSeek's per-request audio cap

    def __init__(self, api_key: str | None, base_url: str):
        self.name = "deepseek:asr"
        self._key = api_key
        self.base_url = base_url
        self.last_ms = 0.0
        self.active_device = "unloaded"

    @property
    def key_missing(self) -> bool:
        return not self._key

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        if self.key_missing:
            raise MissingSTTKey(self.name)
        # Checked before upload: a longer recording would only come back as an
        # error after leaving the Mac. (Push to talk can run past 2 minutes.)
        if (seconds := pcm_seconds(pcm, rate)) > self.MAX_SECONDS:
            raise AudioTooLong("DeepSeek", seconds, self.MAX_SECONDS)
        t0 = time.perf_counter()
        resp = await client(self.base_url).post(
            f"{self.base_url}/v1/tools/asr",
            headers={"authorization": f"Bearer {self._key}"},
            files={"file": ("audio.wav", pcm_to_wav(pcm, rate), "audio/wav")},
            timeout=httpx.Timeout(30.0),
        )
        self.last_ms = (time.perf_counter() - t0) * 1000
        if resp.status_code >= 400:
            raise RuntimeError(f"STT HTTP {resp.status_code}: {_safe_error_text(resp.content, 200)}")
        return (resp.json().get("text") or "").strip()


class WindowsSpeechSTT:
    """Built-in Windows System.Speech offline recognizer (₹0, warm worker)."""

    def __init__(self, language: str = ""):
        self.name = "windows"
        self.language = language
        self._proc = None
        self._lock = None

    def _ensure_worker(self):
        import subprocess
        import threading

        if self._lock is None:
            self._lock = threading.Lock()
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
            "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
            "Write-Output 'READY'; [Console]::Out.Flush(); "
            "while ($line = [Console]::In.ReadLine()) { "
            "  if ($line -eq 'QUIT') { break }; "
            "  try { "
            "    $r.SetInputToWaveFile($line); "
            "    $res = $r.Recognize(); "
            "    if ($res) { Write-Output $res.Text } else { Write-Output '' } "
            "  } catch { Write-Output '' }; "
            "  [Console]::Out.Flush() "
            "}"
        )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
        assert proc.stdout is not None
        ready = proc.stdout.readline().strip()
        if ready != "READY":
            proc.kill()
            raise RuntimeError("Windows Speech worker failed to start")
        self._proc = proc
        return proc

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        import asyncio
        import os
        import sys
        import tempfile

        if sys.platform != "win32":
            raise RuntimeError("windows STT is only available on Windows")
        wav_bytes = pcm_to_wav(pcm, rate)

        def _run() -> str:
            fd, path = tempfile.mkstemp(suffix=".wav")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(wav_bytes)
                proc = self._ensure_worker()
                with self._lock:
                    assert proc.stdin is not None and proc.stdout is not None
                    proc.stdin.write(path + "\n")
                    proc.stdin.flush()
                    return proc.stdout.readline().strip()
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass

        return await asyncio.to_thread(_run)


def listen_windows_mic(timeout_s: float = 6.0) -> str:
    """Listen directly on the Windows default microphone via System.Speech (₹0, 350ms end-silence).

    Loads a weighted command grammar alongside DictationGrammar so common
    DOOM DOOM commands are recognized accurately in ~100 ms.
    """
    import subprocess
    import sys

    if sys.platform != "win32":
        raise RuntimeError("Windows microphone recognition is only available on Windows")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
        "$cmds = New-Object System.Speech.Recognition.Choices ("
        "'open doom','open YouTube','open Google','open Gmail','open ChatGPT','open GitHub',"
        "'open WhatsApp','open Spotify','open Notepad','open Calculator','open Chrome','open Settings',"
        "'system status','battery status','what time is it','what is the time','what is the date',"
        "'scroll down','scroll up','next tab','previous tab','zoom in','zoom out','show desktop',"
        "'minimize all','take a screenshot','click','double click','right click','go back','reload'"
        "); "
        "$gb = New-Object System.Speech.Recognition.GrammarBuilder $cmds; "
        "$cmdGrammar = New-Object System.Speech.Recognition.Grammar $gb; "
        "$r.LoadGrammar($cmdGrammar); "
        "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
        "$r.SetInputToDefaultAudioDevice(); "
        f"$r.InitialSilenceTimeout = [TimeSpan]::FromSeconds({timeout_s}); "
        "$r.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(350); "
        "$res = $r.Recognize(); "
        "if ($res) { Write-Output $res.Text }"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    out = subprocess.check_output(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
        stderr=subprocess.DEVNULL,
        text=True,
        timeout=timeout_s + 5.0,
        creationflags=flags,
    )
    return out.strip()


_FW_CACHE: dict[tuple[str, str], object] = {}


def _register_nvidia_dll_dirs() -> None:
    """Expose pip-installed `nvidia-cublas-cu12` / `nvidia-cudnn-cu12` DLLs on Windows."""
    import os
    import site
    import sys

    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return
    roots = list(site.getsitepackages()) if hasattr(site, "getsitepackages") else []
    for root in roots:
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "nvidia/cuda_runtime/bin"):
            cand = os.path.join(root, *sub.split("/"))
            if os.path.isdir(cand):
                try:
                    os.add_dll_directory(cand)
                except OSError:
                    pass


def detect_stt_device() -> str:
    """Return 'cuda' when ctranslate2 sees an NVIDIA GPU and cuBLAS 12 is loadable, else 'cpu'."""
    import ctypes
    import os
    import sys

    forced = os.environ.get("DOOM_STT_DEVICE", "").strip().lower()
    if forced in {"cpu", "cuda"}:
        return forced
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() <= 0:
            return "cpu"
        _register_nvidia_dll_dirs()
        if sys.platform == "win32":
            ctypes.WinDLL("cublas64_12.dll")
        return "cuda"
    except Exception:
        return "cpu"


def stt_backend_status() -> dict[str, str]:
    """Human-readable GPU/CPU STT readiness check for first-run setup & doctor."""
    import ctypes
    import sys

    try:
        import ctranslate2

        gpu_count = int(ctranslate2.get_cuda_device_count())
    except Exception:
        return {"device": "cpu", "status": "ok", "message": "Using CPU (int8) speech recognition."}
    if gpu_count <= 0:
        return {"device": "cpu", "status": "ok", "message": "No NVIDIA CUDA GPU detected; using CPU (int8)."}
    _register_nvidia_dll_dirs()
    if sys.platform == "win32":
        missing = []
        for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
            try:
                ctypes.WinDLL(dll)
            except OSError:
                missing.append(dll)
        if missing:
            return {
                "device": "cpu",
                "status": "fallback",
                "message": (
                    f"NVIDIA GPU detected, but missing {', '.join(missing)}. "
                    "Falling back to CPU (int8). For GPU speed on Windows, run: "
                    "pip install nvidia-cublas-cu12 nvidia-cudnn-cu12"
                ),
            }
    return {"device": "cuda", "status": "ok", "message": f"CUDA GPU ready ({gpu_count} device(s))."}

DEFAULT_STT_PROMPT = (
    "DOOM DOOM, Open DOOM DOOM, Hello DOOM DOOM, open YouTube, Chrome, Antigravity, "
    "Settings, scroll down, next tab, volume up, DOOM DOOM stop."
)
DEFAULT_STT_PROMPT_HI = (
    "DOOM DOOM, यूट्यूब खोलो, नीचे स्क्रॉल करो, डूम डूम रुको, समय बताओ, आवाज बढ़ाओ, गाना बजाओ."
)


def _prepare_whisper_pcm(pcm: bytes, rate: int):
    """Convert raw PCM16 mono bytes to conditioned 16 kHz float32 audio for Whisper."""
    import numpy as np

    audio = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    if len(audio) == 0:
        return audio
    if rate != 16000:
        n_out = max(1, int(len(audio) * 16000 / rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n_out), np.arange(len(audio)), audio).astype(np.float32)
    # Remove mic DC offset and gently boost soft laptop speech without amplifying silence.
    audio = audio - float(np.mean(audio))
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(audio * audio)))
    if 0.003 < peak < 0.55 and rms > 0.0004:
        gain = min(18.0, 0.70 / peak)
        audio = np.clip(audio * gain, -1.0, 1.0).astype(np.float32)
    return audio


class FasterWhisperSTT:
    """Offline multilingual Whisper via faster-whisper / CTranslate2 (MIT, cached in RAM)."""

    def __init__(self, model: str = "base", language: str = "", initial_prompt: str | None = None):
        import os

        self.model = model or "base"
        self.name = f"faster-whisper:{self.model}"
        self.language = normalize_language(language)
        default_prompt = DEFAULT_STT_PROMPT_HI if self.language == "hi" else DEFAULT_STT_PROMPT
        self.initial_prompt = (
            os.environ.get("DOOM_STT_PROMPT", default_prompt) if initial_prompt is None else initial_prompt
        )
        self.last_ms = 0.0
        self.active_device = "unloaded"

    def _get_model(self):
        import os

        pref = detect_stt_device()
        candidates = [("cuda", "float16"), ("cpu", "int8")] if pref == "cuda" else [("cpu", "int8")]
        last_err: Exception | None = None
        for dev, ctype in candidates:
            key = (self.model, f"{dev}:{ctype}")
            m = _FW_CACHE.get(key)
            if m is not None:
                self.active_device = f"{dev}:{ctype}"
                return m
            try:
                from faster_whisper import WhisperModel

                threads = min(4, os.cpu_count() or 4)
                m = WhisperModel(self.model, device=dev, compute_type=ctype, cpu_threads=threads)
                _FW_CACHE[key] = m
                self.active_device = f"{dev}:{ctype}"
                return m
            except Exception as exc:
                last_err = exc
                continue
        raise RuntimeError(f"failed to load faster-whisper:{self.model}: {last_err}")

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        import asyncio

        audio = _prepare_whisper_pcm(pcm, rate)
        if len(audio) == 0:
            return ""

        def _run() -> str:
            t0 = time.perf_counter()
            model = self._get_model()
            lang = self.language or None
            kwargs = {
                "language": lang,
                "beam_size": 1,
                "best_of": 1,
                "vad_filter": False,
                "condition_on_previous_text": False,
                "no_speech_threshold": 0.6,
            }
            if self.initial_prompt:
                kwargs["initial_prompt"] = self.initial_prompt
            segs, _ = model.transcribe(audio, **kwargs)
            text = " ".join(s.text.strip() for s in segs).strip()
            self.last_ms = (time.perf_counter() - t0) * 1000
            return text

        return await asyncio.to_thread(_run)


class FakeSTT:
    def __init__(self, text: str = ""):
        self.text = text
        self.name = "fake"
        self.calls = 0

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        self.calls += 1
        # Partial transcripts grow with audio length, like a real recognizer.
        words = self.text.split()
        secs = len(pcm) / 2 / rate
        n = max(1, min(len(words), int(secs * 3)))
        return " ".join(words[:n])


def voice_stays_local(config: Config) -> bool:
    """True when speech-to-text is the loopback Whisper server, Windows SAPI,
    faster-whisper, or a speech model the brain runs itself ("Voice stays local").
    Live mode, which streams the mic to its model, is refused then."""
    vendor, _ = split_spec(config.stt)
    return vendor in {LOCAL_VENDOR, "faster-whisper", "fw", "windows", "system"} or is_local(config.stt)


def make_stt(spec: str, config: Config) -> STT:
    vendor, model = split_spec(spec)
    language = getattr(config, "stt_language", "")
    if vendor == "fake":
        return FakeSTT(model)
    if vendor in {"faster-whisper", "fw"}:
        return FasterWhisperSTT(model or "base", language)
    if vendor in {"windows", "system"}:
        return WindowsSpeechSTT(language)
    if vendor == LOCAL_VENDOR:
        return LocalWhisper(model, config.base_url_unchecked(LOCAL_VENDOR), language)
    if vendor in {"openai", "groq", "openai-compatible"}:
        return OpenAITranscription(model, config.api_key(vendor), config.base_url(vendor), vendor, language)
    if vendor == "deepseek":
        return DeepSeekTranscription(config.api_key("deepseek"), config.base_url("deepseek"))
    if is_local(spec):
        return LocalTranscription(spec, normalize_language(language))
    if vendor == "gemini":
        return GeminiTranscription(model, config.api_key("gemini"), config.base_url("gemini"), language)
    raise ValueError(f"unknown STT {spec!r}")
