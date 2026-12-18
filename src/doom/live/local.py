"""Local / Ollama / LM Studio streaming LiveBackend for offline-first voice+screen control."""

from __future__ import annotations

import asyncio
import collections
import inspect
import json
import re
import time
from typing import Any, AsyncIterator, Callable, Sequence

from ..audio.vad import rms_dbfs
from ..audio.utterance import clean_transcript, is_stop
from ..brain.prompt import DOOM_RUNTIME_PROMPT
from ..config import Config, split_spec
from ..route import route_command
from ..providers import get_provider
from ..providers.base import Message
from ..sysctrl import detect_auth_prompt
from ..types import Frame, ToolSpec
from .base import LiveEvent, resample_pcm16

_JSON_BLOCK = re.compile(r"\{.*\}", re.S)


def _pcm_to_wav_bytes(pcm16: bytes, sample_rate: int = 16_000) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16)
    return buf.getvalue()


class LocalLiveBackend:
    """Offline/hybrid live streaming adapter compatible with LiveAgent.

    Combines continuous mic PCM VAD + local STT (faster-whisper) + sub-5ms
    Tier-1 instant/cache routing + vision/chat model fallback (Ollama / LM Studio
    / Gemini REST) so Live mode runs continuously even at zero cost.
    """

    max_fps = 1.0
    audio_rate = 16_000
    prefers_crops = False

    def __init__(
        self,
        spec: str = "ollama:qwen2.5vl:7b",
        *,
        config: Config | None = None,
        stt_spec: str | None = None,
        silence_ms: int = 260,
        max_steps: int = 8,
    ) -> None:
        self.cfg = config or Config()
        vendor, model = split_spec(spec)
        if vendor == "local":
            vendor = "ollama"
        self.vendor = vendor or "ollama"
        self.model = model or getattr(self.cfg, "provider", "qwen2.5vl:7b").split(":", 1)[-1]
        self.provider_spec = f"{self.vendor}:{self.model}"
        self.name = f"local-live:{self.provider_spec}"
        self.stt_spec = stt_spec or getattr(self.cfg, "stt", "faster-whisper:base") or "faster-whisper:base"
        self.silence_ms = max(200, int(silence_ms or 260))
        self.max_steps = max(1, min(16, int(max_steps or 8)))
        self.system = ""
        self.tools: Sequence[ToolSpec] = ()
        self._ev_q: asyncio.Queue[LiveEvent] = asyncio.Queue()
        self._latest_frame: Frame | None = None
        self._closed = False
        self._speaking = False
        self._speech_buf = bytearray()
        self._preroll: collections.deque[bytes] = collections.deque()
        self._preroll_bytes = 0
        self._preroll_max_bytes = int(self.audio_rate * 2 * 0.24)  # 240 ms rolling pre-roll
        self._last_voice_t = 0.0
        # Adaptive noise-floor VAD so quiet Bluetooth/laptop mics (-45 to -60 dBFS) trigger reliably.
        self._noise_db = -68.0
        self._min_speech_db = -58.0
        self._margin_db = 9.0
        self._vad_threshold_db = self._min_speech_db
        self._call_seq = 0
        self._provider = None
        self._stt = None
        self._stt_lock = asyncio.Lock()
        self._infer_task: asyncio.Task | None = None
        self._vad_task: asyncio.Task | None = None
        self._pending_results: dict[str, asyncio.Future[dict]] = {}
        self._ui_context_fn: Callable[[], Any] | None = None
        self._step_cb: Callable[[str, str], None] | None = None

    def set_context_provider(self, fn: Callable[[], Any] | None) -> None:
        """Attach an optional callback returning active window title + visible UIA elements."""
        self._ui_context_fn = fn

    def set_step_callback(self, fn: Callable[[str, str], None] | None) -> None:
        """Attach an optional live progress callback: `fn(stage, detail)`."""
        self._step_cb = fn

    def _emit_step(self, stage: str, detail: str = "") -> None:
        if self._step_cb is not None:
            try:
                self._step_cb(stage, detail)
            except Exception:
                pass

    async def _get_ui_context(self) -> str:
        if self._ui_context_fn is None:
            return ""
        try:
            res = self._ui_context_fn()
            if inspect.isawaitable(res):
                res = await asyncio.wait_for(res, timeout=0.6)
            return str(res or "").strip()
        except Exception:
            return ""

    async def connect(self, system: str, tools: Sequence[ToolSpec]) -> None:
        self.system = system
        self.tools = tools
        self._closed = False
        self._vad_task = asyncio.create_task(self._vad_watchdog())
        # Pre-warm local STT in a background thread so the first spoken command doesn't stall ~8 s.
        if self.stt_spec.startswith(("faster-whisper:", "fw:")):
            import threading

            def _warm() -> None:
                try:
                    from ..audio.stt import make_stt

                    if self._stt is None:
                        self._stt = make_stt(self.stt_spec, self.cfg)
                    if hasattr(self._stt, "_get_model"):
                        self._stt._get_model()
                except Exception:
                    pass

            threading.Thread(target=_warm, daemon=True).start()

    def _get_provider(self):
        if self._provider is None:
            self._provider = get_provider(self.provider_spec, self.cfg)
        return self._provider

    async def _transcribe_pcm(self, pcm: bytes, rate: int) -> str:
        from ..audio.stt import make_stt

        if self._stt is None:
            self._stt = make_stt(self.stt_spec, self.cfg)
        return await self._stt.transcribe(pcm, rate)

    async def send_audio(self, pcm: bytes, rate: int) -> None:
        if self._closed or not pcm:
            return
        chunk = resample_pcm16(pcm, rate, self.audio_rate)
        level_db = rms_dbfs(chunk)
        now = time.monotonic()
        threshold = max(self._min_speech_db, self._noise_db + self._margin_db)
        self._vad_threshold_db = threshold
        if level_db >= threshold:
            if not self._speaking:
                self._speaking = True
                self._speech_buf.clear()
                for prev in self._preroll:
                    self._speech_buf.extend(prev)
                self._preroll.clear()
                self._preroll_bytes = 0
                if self._infer_task and not self._infer_task.done():
                    self._infer_task.cancel()
                    await self._ev_q.put(LiveEvent("interrupted"))
                await self._ev_q.put(LiveEvent("activity", active=True))
            self._last_voice_t = now
            self._speech_buf.extend(chunk)
        elif self._speaking:
            self._speech_buf.extend(chunk)
        else:
            # Slowly adapt noise floor downward/upward during quiet periods only.
            if level_db > -110.0:
                clamped = min(level_db, -45.0)
                self._noise_db = 0.96 * self._noise_db + 0.04 * clamped
            self._preroll.append(chunk)
            self._preroll_bytes += len(chunk)
            while self._preroll_bytes > self._preroll_max_bytes and self._preroll:
                old = self._preroll.popleft()
                self._preroll_bytes -= len(old)

    async def _vad_watchdog(self) -> None:
        try:
            while not self._closed:
                await asyncio.sleep(0.02)
                if not self._speaking:
                    continue
                gap_ms = (time.monotonic() - self._last_voice_t) * 1000.0
                if gap_ms >= self.silence_ms or len(self._speech_buf) >= self.audio_rate * 2 * 10:
                    pcm = bytes(self._speech_buf)
                    self._speech_buf.clear()
                    self._speaking = False
                    await self._ev_q.put(LiveEvent("activity", active=False))
                    # Ignore ultra-short pops (< 180 ms).
                    if len(pcm) >= int(self.audio_rate * 2 * 0.18):
                        self._schedule_turn(pcm=pcm)
        except asyncio.CancelledError:
            return

    def _schedule_turn(self, *, pcm: bytes | None = None, text: str | None = None) -> None:
        if self._infer_task and not self._infer_task.done():
            self._infer_task.cancel()
        self._infer_task = asyncio.create_task(self._process_turn(pcm=pcm, text=text))

    async def _process_turn(self, *, pcm: bytes | None = None, text: str | None = None) -> None:
        try:
            utterance = (text or "").strip()
            if pcm is not None:
                async with self._stt_lock:
                    raw_tx = await self._transcribe_pcm(pcm, self.audio_rate)
                utterance = clean_transcript(raw_tx)
                if not utterance:
                    return
                await self._ev_q.put(LiveEvent("transcript_in", text=utterance, final=True))
            else:
                await self._ev_q.put(LiveEvent("transcript_in", text=utterance, final=True))

            if is_stop(utterance):
                self._call_seq += 1
                cid = f"local_{self._call_seq}"
                await self._ev_q.put(LiveEvent("tool_call", call_id=cid, name="task", args={"op": "stop"}))
                await self._ev_q.put(LiveEvent("transcript_out", text="Stopped.", final=True))
                await self._ev_q.put(LiveEvent("turn_complete"))
                return

            # Tier-1 instant/cache/slot routing (< 2ms, zero vision-model round-trip).
            fw = self._latest_frame.width if self._latest_frame else 1280
            fh = self._latest_frame.height if self._latest_frame else 720
            route = route_command(utterance, width=fw, height=fh)
            if route.tier != "tier3_planner" and route.lines:
                act_lines: list[str] = []
                replies: list[str] = []
                for ln in route.lines:
                    low = ln.strip().lower()
                    if low.startswith("say "):
                        txt = ln.strip()[4:].strip().strip('"').strip("'")
                        if txt:
                            replies.append(txt)
                    elif low.startswith("done "):
                        continue
                    else:
                        act_lines.append(ln.strip())
                if act_lines:
                    self._call_seq += 1
                    cid = f"local_{self._call_seq}"
                    fut: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
                    self._pending_results[cid] = fut
                    await self._ev_q.put(LiveEvent("tool_call", call_id=cid, name="act", args={"lines": act_lines}))
                    try:
                        await asyncio.wait_for(fut, timeout=8.0)
                    except asyncio.TimeoutError:
                        pass
                    finally:
                        self._pending_results.pop(cid, None)
                reply = " ".join(replies).strip() or "Done."
                await self._ev_q.put(LiveEvent("transcript_out", text=reply, final=True))
                await self._ev_q.put(LiveEvent("turn_complete"))
                return

            # Multi-step / screen-grounded turn via configured vision/chat model.
            await self._run_model_turn(utterance)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            await self._ev_q.put(LiveEvent("error", text=f"{type(exc).__name__}: {exc}"[:200]))
            await self._ev_q.put(LiveEvent("turn_complete"))

    async def _run_model_turn(self, utterance: str) -> None:
        prov = self._get_provider()
        system_msg = (
            f"{DOOM_RUNTIME_PROMPT}\n\n"
            "You are controlling a Windows desktop step-by-step via JSON tool calls.\n"
            "Return valid JSON ONLY in one of these shapes:\n"
            '{"tool": "act", "args": {"lines": ["click @\\"Search\\"", "type \\"hello\\""]}, "done": false, "reply": "Short status."}\n'
            '{"tool": "draw", "args": {"lines": ["circle @\\"Save\\" 26", "label @\\"Save\\" \\"Click here\\""]}, "done": true, "reply": "Here it is."}\n'
            '{"tool": "say", "args": {"text": "Answer card or short message"}, "done": true, "reply": "Short reply."}\n'
            '{"tool": "none", "done": true, "reply": "Short direct spoken answer."}\n'
            "Rules:\n"
            '- Prefer @"element description" targets matching the UI Automation list instead of guessing pixels.\n'
            '- Set "done": false when more steps are needed after seeing the updated screen.\n'
            '- Set "done": true only when the user goal is actually complete or blocked on login/QR/permission.\n'
            "- Keep each batch small (1-4 related actions) so you can verify the screen after acting."
        )
        history: list[str] = []
        final_reply = ""
        for step in range(1, self.max_steps + 1):
            if self._closed:
                return
            t_step = time.perf_counter()
            self._emit_step("Capture", f"Step {step}/{self.max_steps}")
            ui_ctx = await self._get_ui_context()
            if ui_ctx and (handoff := detect_auth_prompt(ui_ctx)):
                await self._ev_q.put(LiveEvent("transcript_out", text=handoff, final=True))
                await self._ev_q.put(LiveEvent("turn_complete"))
                return

            imgs = [self._latest_frame] if self._latest_frame is not None else []
            prompt_parts = [f"Goal: {utterance}", f"Step: {step}/{self.max_steps}"]
            if ui_ctx:
                prompt_parts.append(f"Current screen UI context:\n{ui_ctx[:1800]}")
            if history:
                prompt_parts.append("Previous step outcomes:\n" + "\n".join(history[-6:]))
            prompt_parts.append("Decide the next JSON action now.")

            self._emit_step("Think", f"Step {step}/{self.max_steps}")
            msgs = [
                Message("system", system_msg),
                Message("user", "\n\n".join(prompt_parts)),
            ]
            out = ""
            async for chunk in prov.stream(msgs, images=imgs, max_tokens=280):
                out += chunk

            parsed = None
            m = _JSON_BLOCK.search(out)
            if m:
                try:
                    parsed = json.loads(m.group(0))
                except Exception:
                    parsed = None
            if not isinstance(parsed, dict):
                final_reply = " ".join(out.split())[:220] or "Okay."
                break

            tool = str(parsed.get("tool") or "none").strip()
            args = parsed.get("args") if isinstance(parsed.get("args"), dict) else {}
            reply = str(parsed.get("reply") or "").strip()
            done_flag = bool(parsed.get("done")) if "done" in parsed else (tool != "act")
            if reply:
                final_reply = reply

            if tool in {"act", "find", "check", "say", "draw", "task"}:
                lines_preview = " ".join(str(x) for x in (args.get("lines") or [])).lower()
                if tool == "act":
                    self._emit_step("Type" if "type " in lines_preview else "Click", f"Step {step}/{self.max_steps}")
                self._call_seq += 1
                cid = f"local_{self._call_seq}"
                fut: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
                self._pending_results[cid] = fut
                await self._ev_q.put(LiveEvent("tool_call", call_id=cid, name=tool, args=args))
                try:
                    res = await asyncio.wait_for(fut, timeout=14.0)
                except asyncio.TimeoutError:
                    res = {"ok": False, "error": "timeout"}
                finally:
                    self._pending_results.pop(cid, None)

                outcome_txt = json.dumps(res, ensure_ascii=False)[:220]
                history.append(f"step {step} ({tool}): {outcome_txt}")
                low_out = outcome_txt.lower()
                step_ms = (time.perf_counter() - t_step) * 1000.0
                self._emit_step("Verify", f"Step {step}/{self.max_steps} · {step_ms:.0f} ms")

                if "denied: stopped" in low_out or "confirmation declined" in low_out:
                    final_reply = reply or "Stopped."
                    break
                if (handoff := detect_auth_prompt(outcome_txt)):
                    final_reply = handoff
                    break
                if not res.get("ok", True) and res.get("error"):
                    final_reply = f"Could not finish that: {res['error']}"
                    break
                if done_flag or tool != "act":
                    break
                await asyncio.sleep(0.08)
                continue

            break

        if final_reply:
            await self._ev_q.put(LiveEvent("transcript_out", text=final_reply, final=True))
        await self._ev_q.put(LiveEvent("turn_complete"))

    async def send_frame(self, frame: Frame, note: str = "") -> bool:
        self._latest_frame = frame
        return True

    async def send_text(self, text: str) -> None:
        if not self._closed and text.strip():
            self._schedule_turn(text=text.strip())

    async def send_tool_result(self, call_id: str, name: str, result: dict) -> None:
        fut = self._pending_results.get(call_id)
        if fut is not None and not fut.done():
            fut.set_result(result)

    async def events(self) -> AsyncIterator[LiveEvent]:
        while not self._closed:
            ev = await self._ev_q.get()
            yield ev
            if ev.kind == "closed":
                return

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._vad_task and not self._vad_task.done():
            self._vad_task.cancel()
        if self._infer_task and not self._infer_task.done():
            self._infer_task.cancel()
        for fut in self._pending_results.values():
            if not fut.done():
                fut.cancel()
        self._pending_results.clear()
        await self._ev_q.put(LiveEvent("closed"))


_KNOWN_LIVE_LOCAL_VENDORS = {
    "local",
    "ollama",
    "lmstudio",
    "openai-compatible",
    "vllm",
    "gemini",
    "openai",
    "anthropic",
    "openrouter",
    "deepseek",
    "fake",
}


def create(model: str, config, **kw) -> LocalLiveBackend:
    raw_vendor = kw.pop("vendor", None)
    vendor = "ollama" if not raw_vendor or raw_vendor == "local" else str(raw_vendor)
    prefix, sep, _ = (model or "").partition(":")
    if sep and prefix in _KNOWN_LIVE_LOCAL_VENDORS:
        spec = model
    else:
        spec = f"{vendor}:{model}"
    return LocalLiveBackend(spec=spec, config=config, **kw)
