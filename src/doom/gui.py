"""Cross-platform Desktop GUI for DOOM DOOM (Windows, macOS, and Linux).

Local-first voice and screen agent for English, Hindi, and Hinglish:
- Global Summon Hotkey (Alt+D on Windows) to pop DOOM DOOM to front & start listening
- Live System Telemetry HUD (RAM & Battery status)
- Persistent Encrypted Memory (~/.doom/memory.enc) with 1-click replay
- Animated 7-state DOOM DOOM companion orb
- Continuous Voice Loop (English, Hindi, Hinglish) + Spoken Replies
- Free (₹0) & Paid model presets, Live & Dry-run modes, Esc×2 & "DOOM DOOM stop" kill switch
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import aclosing
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ModuleNotFoundError:  # headless Linux environments without python3-tk
    tk = None  # type: ignore[assignment]
    messagebox = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

from .act.uia_win import list_windows
from .assistant import AuditActionLog, BackgroundTaskManager, PatternLearner, ProactiveMonitor
from .audio.cache_phrases import ensure_phrase_cache, play_cached_phrase
from .audio.echo import GLOBAL_ECHO_GUARD
from .audio.sources import list_input_devices, mic_chunks, probe_mic_level
from .audio.speak import close_tts, speak_async, stop_speaking, warm_tts
from .audio.stt import make_stt, missing_key
from .audio.voice import VoicePipeline
from .audio.wake import WakeWordListener
from .autostart import is_autostart_enabled, set_autostart
from .cache import GLOBAL_APP_CACHE
from .clock import SessionClock
from .commands import parse_line
from .config import load_config
from .crashlog import install_excepthook
from .decide.local import LocalDecider
from .instant import _system_status_summary, clarify_if_ambiguous, is_stop_command
from .live.win_runner import WindowsLiveSession
from .memory import EncryptedMemoryStore, MemoryEntry
from .overlay import GLOBAL_ANNOTATION_OVERLAY
from .permissions import CAPABILITIES, PermissionStore
from .route import allow_speculative_partial, route_command
from .routines import RoutineStore, TeachRecorder, TimerManager
from .safety.gate import SafetyGate
from .safety.killswitch import KillSwitch
from .sysctrl import detect_auth_prompt
from .tray import WindowsTrayIcon
from .types import DisplayGeometry, Frame
from .workflows import (
    apply_folder_organization,
    build_cafe_website,
    build_platformer_game,
    plan_folder_organization,
    tradingview_chart_url,
)

PRESETS: list[tuple[str, str]] = [
    ("FREE · Ollama Local (100% Offline)", "ollama:qwen2.5vl:7b"),
    ("FREE · Live Stream Ollama (100% Offline Continuous)", "local:qwen2.5vl:7b"),
    ("FREE · Ollama Fast 3B Local (100% Offline)", "ollama:qwen2.5vl:3b"),
    ("FREE · Google Gemini Free Tier (Fastest Free Cloud)", "gemini:gemini-3.1-flash-lite"),
    ("LIVE · Gemini Live Audio+Video (Continuous Cloud)", "gemini-live:gemini-3.8-live"),
    ("FREE · LM Studio Local (100% Offline GUI)", "lmstudio:qwen2.5-vl-7b"),
    ("FREE · llama.cpp / Jan Local (100% Offline)", "openai-compatible:local"),
    ("FREE · OpenRouter :free Tier", "openrouter:qwen/qwen2.5-vl-72b-instruct:free"),
    ("FREE · Offline Demo (No AI / No Network)", "fake:demo"),
    ("PAID · OpenAI (Responses API)", "openai:gpt-6-luna"),
    ("PAID · Anthropic Claude", "anthropic:claude-haiku-5.5"),
    ("PAID · DeepSeek", "deepseek:deepseek-flash"),
    ("PAID · Existing ChatGPT Plan (Codex CLI)", "chatgpt:"),
]

STT_OPTIONS: list[str] = [
    "faster-whisper:base",
    "faster-whisper:tiny",
    "faster-whisper:small",
    "whisper:small",
    "gemini:gemini-3.1-flash-lite",
    "windows",
    "whisper-local",
    "parakeet:v3",
    "openai:gpt-4o-mini-transcribe",
    "deepseek:asr",
]

# Freefall Warm Paper, Deep Navy & Coral-Orange Palette
BG = "#FCFBF8"
SURFACE = "#FFFFFF"
SURFACE_2 = "#F5F3EE"
BORDER = "#D9D6CE"
TEXT = "#071A31"
MUTED = "#5F6D77"
NAVY = "#071A31"
ACCENT = "#FF6233"
ACCENT_HI = "#FF8F61"
ACCENT_BRIGHT = "#B83E12"
ACCENT_DIM = "#FFF0E9"
AMBER = "#F2A600"
OK = "#1FA971"
DANGER = "#E3365A"

MEMORY_PATH = Path.home() / ".doom" / "memory.json"


class DoomDesktopApp:
    """Voice-first DOOM DOOM desktop companion for Windows, macOS, and Linux."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("DOOM DOOM — Talk. It clicks.")
        self.root.configure(bg=BG)
        self.root.geometry("830x640")
        self.root.minsize(580, 128)

        self._proc: subprocess.Popen[str] | None = None
        self._closing = False
        self._voice_stop_event = threading.Event()
        self._compact = False
        self._voice_active = False
        self._mic_muted = False
        self._wake_listener: WakeWordListener | None = None
        self._tray: WindowsTrayIcon | None = None
        self._live_session: WindowsLiveSession | None = None
        self._live_pill: tk.Toplevel | None = None
        self._pill_state_var = tk.StringVar(value="Idle")
        self._pill_steps_var = tk.StringVar(value="Capture · Think · Click · Type · Verify")
        self._pill_transcript_var = tk.StringVar(value="Speak or type anytime...")
        self._pill_debug_var = tk.StringVar(value="Tier: - · Route: - ms")
        self._undo_moves: list[dict[str, str]] = []
        self._pill_confirm_frame: tk.Frame | None = None
        self._pill_confirm_text = tk.StringVar(value="")
        self._pill_confirm_reply = threading.Event()
        self._pill_confirm_allowed = False
        self._control_mode = tk.StringVar(value="drive")
        self._target_window = tk.StringVar(value="Full Screen")
        self._window_map: dict[str, int | None] = {"Full Screen": None}
        self._orb_state = "idle"
        self._orb_phase = 0
        self._cfg = load_config()
        self._hotkey_spec = (getattr(self._cfg, "hotkey", "") or "alt+d").strip().lower()
        self._always_on_top = tk.BooleanVar(value=True)
        self._speak_replies = tk.BooleanVar(value=True)
        self._continuous_voice = tk.BooleanVar(value=True)
        self._wake_enabled = tk.BooleanVar(value=bool(getattr(self._cfg, "wake_word", False)))
        self._autostart_enabled = tk.BooleanVar(value=is_autostart_enabled())
        self._mode = tk.StringVar(value="live")
        cfg_provider = getattr(self._cfg, "provider", "") or PRESETS[0][1]
        matched_label = next((lbl for lbl, spec in PRESETS if spec == cfg_provider), PRESETS[0][0])
        self._preset = tk.StringVar(value=matched_label)
        self._provider = tk.StringVar(value=cfg_provider)
        self._decider = tk.StringVar(value=getattr(self._cfg, "decider", "local") or "local")
        self._stt = tk.StringVar(value=getattr(self._cfg, "stt", STT_OPTIONS[0]) or STT_OPTIONS[0])
        self._mic_options = list_input_devices()
        self._mic_device = tk.StringVar(value=self._mic_options[0] if self._mic_options else "auto (Windows Default Mic)")
        self._status = tk.StringVar(value=f"Idle · Press {self._hotkey_spec.title()} or 🎤 Talk")
        self._telemetry = tk.StringVar(value=_system_status_summary())
        self._privacy = tk.StringVar(value="")
        self._mem_store = EncryptedMemoryStore()
        self._routine_store = RoutineStore()
        self._timers = TimerManager()
        self._teach = TeachRecorder()
        self._perms = PermissionStore()
        self._audit = AuditActionLog()
        self._bg_jobs = BackgroundTaskManager(self._audit)
        self._patterns = PatternLearner()
        self._proactive = ProactiveMonitor()
        self._seen_offers: set[str] = set()
        self._memory: list[str] = self._load_memory()

        self.root.attributes("-topmost", True)
        self._load_icon()
        self._build_ui()
        self._update_privacy_banner()
        self._provider.trace_add("write", lambda *_: self._update_privacy_banner())
        self._stt.trace_add("write", lambda *_: self._update_privacy_banner())
        self._animate_orb()
        self._refresh_telemetry()
        self._start_global_hotkey()
        self._start_tray()
        if self._wake_enabled.get():
            self._toggle_wake_word()
        self._warm_background()
        self.root.after(450, self._maybe_first_run)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _warm_background(self) -> None:
        """Pre-warm TTS daemon, AppCache, and local Whisper model in background threads."""
        warm_tts()
        GLOBAL_APP_CACHE.refresh_async()

        def _warm_stt() -> None:
            try:
                spec = self._stt.get().strip() or "faster-whisper:base"
                if spec.startswith(("faster-whisper:", "fw:")):
                    stt_obj = make_stt(spec, self._cfg)
                    if hasattr(stt_obj, "_get_model"):
                        stt_obj._get_model()
            except Exception:
                pass

        threading.Thread(target=_warm_stt, daemon=True).start()

    async def _gui_confirm(self, cmd, verdict) -> bool:
        """Ask the user via modal Yes/No on the Tk main thread for dangerous actions."""
        if messagebox is None:
            return False
        done = threading.Event()
        answer = {"ok": False}
        reason = getattr(verdict, "reason", "requires confirmation")

        def _ask() -> None:
            try:
                answer["ok"] = bool(
                    messagebox.askyesno(
                        "DOOM DOOM Safety Approval",
                        f"Approve action?\n\n{cmd.as_written}\n\nReason: {reason}",
                        parent=self.root,
                    )
                )
            finally:
                done.set()

        self.root.after(0, _ask)
        await asyncio.to_thread(done.wait)
        return answer["ok"]

    def _set_pill_step(self, active: str) -> None:
        steps = ("Capture", "Think", "Click", "Type", "Verify")
        rendered = "  ›  ".join(f"[{s.upper()}]" if s.lower() == active.lower() else s for s in steps)
        self.root.after(0, lambda r=rendered: self._pill_steps_var.set(r))

    def _open_path_preview(self, path: Path) -> None:
        try:
            if sys.platform == "win32" and hasattr(os, "startfile"):
                os.startfile(str(path))
            else:
                webbrowser.open(path.as_uri())
        except Exception as exc:
            self._append_log(f"  preview open warning: {exc}\n")

    def _handle_video_parity_workflow(self, text: str, mode: str, *, stt_ms: float = 0.0) -> bool:
        """Handle safe multi-app creation/organization/chart workflows in-process."""
        t0 = time.perf_counter()
        low = re.sub(r"\s+", " ", (text or "").strip().lower())
        live = mode == "live"

        # Undo last folder organization
        if re.search(r"\bundo\s+(?:the\s+)?(?:folder\s+)?(?:organize|organization|sort(?:ing)?|moves?)\b", low):
            if not self._undo_moves:
                self._append_log("\n> workflow: no folder organization moves to undo.\n")
                self._set_running(False, "Nothing to undo", orb="done")
                return True
            restored = 0
            for rec in reversed(self._undo_moves):
                src, dst = Path(rec["src"]), Path(rec["dst"])
                if src.exists() and not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))
                    restored += 1
            self._undo_moves.clear()
            msg = f"Restored {restored} file(s)."
            self._append_log(f'\n> workflow ({mode}): undo organize -> {msg}\n')
            if self._speak_replies.get():
                speak_async(msg)
            self._set_running(False, f"Done · {msg}", orb="done")
            return True

        # 1-page cafe / coffee website builder
        if re.search(r"\b(?:build|create|make)\b.*\b(?:cafe|coffee(?:\s+shop)?)\b.*\b(?:site|website|page|webpage)\b", low):
            self._set_pill_step("Think")
            self._set_running(True, "Building cafe site...", orb="acting")
            if not live:
                target = Path.home() / "Documents" / "DOOM_Workspace" / "cafe-site" / "index.html"
                self._append_log(f'\n> workflow (dry-run): would create cafe website at {target}\n')
                self._set_running(False, "Done · Dry-run cafe site", orb="done")
                return True
            out = build_cafe_website()
            self._set_pill_step("Verify")
            self._open_path_preview(out)
            total_ms = stt_ms + (time.perf_counter() - t0) * 1000
            self._append_log(f'\n> workflow (live): created cafe website -> {out} ({total_ms:.1f} ms)\n')
            self._audit.record("workflow", text, level="careful", status="done", detail=str(out))
            if self._speak_replies.get():
                speak_async("Cafe website created and opened.")
            self._set_running(False, f"Done · Cafe site ({total_ms:.0f} ms)", orb="done")
            return True

        # Playable HTML5 platformer / runner mini-game
        if re.search(r"\b(?:build|create|make)\b.*\b(?:mario|platformer|runner)\b.*\bgame\b", low):
            self._set_pill_step("Think")
            self._set_running(True, "Building platformer game...", orb="acting")
            if not live:
                target = Path.home() / "Documents" / "DOOM_Workspace" / "platformer-game" / "index.html"
                self._append_log(f'\n> workflow (dry-run): would create platformer game at {target}\n')
                self._set_running(False, "Done · Dry-run game", orb="done")
                return True
            out = build_platformer_game()
            self._set_pill_step("Verify")
            self._open_path_preview(out)
            total_ms = stt_ms + (time.perf_counter() - t0) * 1000
            self._append_log(f'\n> workflow (live): created platformer game -> {out} ({total_ms:.1f} ms)\n')
            self._audit.record("workflow", text, level="careful", status="done", detail=str(out))
            if self._speak_replies.get():
                speak_async("Platformer game created and opened.")
            self._set_running(False, f"Done · Game ({total_ms:.0f} ms)", orb="done")
            return True

        # TradingView chart navigation
        tv = re.search(r"\btrading\s*view\b(?:\s+(?:for|chart|open|show))?\s*([a-z0-9:_-]{2,20})?", low)
        if tv and any(k in low for k in ("open", "show", "chart", "go to")):
            sym = (tv.group(1) or "BTCUSD").upper()
            if sym in {"CHART", "OPEN", "SHOW", "THE", "ON", "IN"}:
                m2 = re.search(r"\b(btcusd|ethusd|solusd|nifty|banknifty|aapl|tsla|nvda|msft|spy)\b", low)
                sym = m2.group(1).upper() if m2 else "BTCUSD"
            url = tradingview_chart_url(sym)
            self._set_pill_step("Click")
            if live:
                webbrowser.open(url)
            self._set_pill_step("Verify")
            self._append_log(f'\n> workflow ({mode}): TradingView {sym} -> {url}\n')
            if self._speak_replies.get():
                speak_async(f"Opening {sym} on TradingView.")
            self._set_running(False, f"Done · TradingView {sym}", orb="done")
            return True

        # Careful folder organization (with dry-run preview & approval before moving files)
        org = re.search(r"\b(?:organize|sort|clean\s+up)\b.*\b(downloads|desktop|documents)\b", low)
        if org:
            folder_name = org.group(1).capitalize()
            target_dir = Path.home() / folder_name
            try:
                moves = plan_folder_organization(target_dir)
            except ValueError as exc:
                self._append_log(f"\n> workflow refused: {exc}\n")
                self._set_running(False, "Refused unsafe path", orb="error")
                return True
            if not moves:
                self._append_log(f"\n> workflow ({mode}): no top-level sortable files in {target_dir}\n")
                self._set_running(False, "Nothing to sort", orb="done")
                return True
            preview = "\n".join(f"• {s.name} → {d.parent.name}/" for s, d in moves[:8])
            if len(moves) > 8:
                preview += f"\n...and {len(moves) - 8} more file(s)"
            if not live:
                self._append_log(f"\n> workflow (dry-run): would sort {len(moves)} file(s) in {target_dir}:\n{preview}\n")
                self._set_running(False, f"Dry-run · {len(moves)} move(s)", orb="done")
                return True
            approved = bool(
                messagebox
                and messagebox.askyesno(
                    "DOOM DOOM Careful Action",
                    f"Sort {len(moves)} file(s) in {target_dir} into category subfolders?\n\n{preview}\n\n(You can say 'undo organize' afterward.)",
                    parent=self.root,
                )
            )
            if not approved:
                self._append_log(f"\n> workflow: user cancelled organizing {target_dir}\n")
                self._set_running(False, "Cancelled", orb="done")
                return True
            self._set_pill_step("Click")
            undo = apply_folder_organization(target_dir)
            self._undo_moves = undo
            self._set_pill_step("Verify")
            self._append_log(f"\n> workflow (live): sorted {len(undo)} file(s) in {target_dir} (undo ready)\n")
            self._audit.record("workflow", text, level="careful", status="done", detail=f"sorted {len(undo)} files")
            if self._speak_replies.get():
                speak_async(f"Sorted {len(undo)} files. Say undo organize to revert.")
            self._set_running(False, f"Done · Sorted {len(undo)} files", orb="done")
            return True

        return False

    def _execute_fast_inprocess(self, text: str, mode: str, *, stt_ms: float = 0.0) -> bool:
        """Run Tier-1/Tier-2/stop/clarify commands in-process with zero cold spawn.

        Returns True when handled (no visual planner needed), False when Tier 3 is needed.
        """
        t0 = time.perf_counter()
        if is_stop_command(text):
            stop_speaking()
            self._append_log(f'\n> fast: "{text}"\ninstant: stop (0 ms AI)\nsay: "Stopped."\n')
            if self._speak_replies.get():
                speak_async("Stopped.")
            self._set_running(False, "Done · Stopped", orb="done")
            return True

        if self._handle_video_parity_workflow(text, mode, stt_ms=stt_ms):
            return True

        if (clarify := clarify_if_ambiguous(text)) is not None:
            self._append_log(f'\n> fast: "{text}"\ninstant: clarify\nsay: "{clarify}"\n')
            if self._speak_replies.get():
                speak_async(clarify)
            self._set_running(False, "Done · Clarify", orb="done")
            return True

        small_url = self._cfg.base_url_unchecked("ollama") if self._cfg.small_model else ""
        w, h = max(640, self.root.winfo_screenwidth()), max(480, self.root.winfo_screenheight())
        routed = route_command(
            text,
            w,
            h,
            cache=GLOBAL_APP_CACHE,
            small_model=self._cfg.small_model,
            small_model_url=small_url,
        )
        if not routed.lines:
            return False

        self._set_running(True, f"Acting ({mode})...", orb="acting")
        self._append_log(
            f'\n> fast ({mode}): "{text}"\n'
            f"instant: {routed.intent} [{routed.tier}] ({routed.latency_ms:.2f} ms)\n"
        )

        def _worker() -> None:
            from .act.backend import make_input_backend
            from .act.executor import Executor

            live = mode == "live"
            ks = KillSwitch()
            exec_backend = make_input_backend(live)
            executor = Executor(exec_backend, SessionClock(), ks, live=live)
            executor.allow_cli_open = live
            fast_frame = Frame(
                jpeg=b"",
                width=w,
                height=h,
                t=0.0,
                display=DisplayGeometry(1, 0.0, 0.0, float(w), float(h), 1.0),
            )
            gate = SafetyGate(LocalDecider(), live=live, confirmations=True, confirm=self._gui_confirm)
            ran_cmds = 0
            try:
                async def _run_lines() -> int:
                    nonlocal ran_cmds
                    for raw_line in routed.lines:
                        cmd = parse_line(raw_line)
                        if hasattr(cmd, "reason"):
                            self._append_log(f"  refused line: {cmd.reason}\n")
                            continue
                        if cmd.verb == "say":
                            msg = cmd.args.get("text", "")
                            self._append_log(f'say: "{msg}"\n')
                            if self._speak_replies.get():
                                speak_async(msg)
                        elif cmd.verb == "done":
                            self._append_log(f'done: "{cmd.args.get("text", "")}"\n')
                        else:
                            verdict = await gate.check(cmd, context=text)
                            if verdict.action == "deny":
                                self._append_log(f"  DENIED {cmd.raw}: {verdict.reason}\n")
                                return 1
                            res = await executor.execute(cmd, fast_frame)
                            ran_cmds += 1
                            if res.error:
                                self._append_log(f"  error: {res.error}\n")
                                return 1
                            self._append_log(f"  ran: {cmd.raw} ({'live' if live else 'dry-run'})\n")
                    return 0

                rc = asyncio.run(_run_lines())
                total_ms = stt_ms + (time.perf_counter() - t0) * 1000
                self._append_log(
                    f"stages (ms): stt={stt_ms:.1f} route={routed.latency_ms:.2f} total={total_ms:.1f} [{routed.tier}]\n"
                )
                self._audit.record(
                    "gui_fast",
                    text,
                    level="careful" if live else "safe",
                    status="done" if rc == 0 else "error",
                    detail=f"{routed.tier} ({ran_cmds} cmds, {total_ms:.1f}ms)",
                )
                self._set_running(False, f"Done · {total_ms:.0f} ms" if rc == 0 else "Error", orb="done" if rc == 0 else "error")
                if self._voice_active and self._continuous_voice.get() and rc == 0:
                    self.root.after(220, self._run_voice)
                else:
                    self._voice_active = False
            except Exception as exc:
                self._append_log(f"fast execution error: {exc}\n")
                self._set_running(False, "Error", orb="error")
                self._voice_active = False
            finally:
                executor.release_all()

        threading.Thread(target=_worker, daemon=True).start()
        return True

    def _spawn_visual_task(self, text: str, mode: str) -> None:
        args = [
            sys.executable,
            "-m",
            "doom",
            "run",
            "--live" if mode == "live" else "--dry-run",
            "--provider",
            self._provider.get().strip() or "ollama:qwen2.5vl:7b",
            "--decider",
            self._decider.get().strip() or "local",
            "--text",
            text,
        ]
        if mode == "live":
            args.append("--yes-live")
        self._spawn(args, f"Working ({mode})...", orb="working", force=True)

    def _load_memory(self) -> list[str]:
        return [e.text for e in self._mem_store.list_entries()[:5]]

    def _save_memory(self, text: str) -> None:
        try:
            self._mem_store.add(text, category="command")
            self._memory = [e.text for e in self._mem_store.list_entries()[:5]]
            self.root.after(0, self._render_memory_chips)
        except ValueError:
            pass

    @staticmethod
    def _is_cloud_spec(spec: str) -> bool:
        v = (spec or "").split(":", 1)[0].strip().lower()
        return v in {"gemini", "gemini-live", "gemini-computer-use", "openai", "anthropic", "openrouter", "deepseek", "vercel", "groq", "chatgpt"}

    def _update_privacy_banner(self) -> None:
        prov = self._provider.get().strip()
        stt = self._stt.get().strip()
        cloud_p = self._is_cloud_spec(prov)
        cloud_s = self._is_cloud_spec(stt)
        if not cloud_p and not cloud_s:
            self._privacy.set("🔒 Privacy: 100% Local / Offline (no audio or screenshots leave your PC)")
        else:
            parts = []
            if cloud_s:
                parts.append(f"audio -> {stt}")
            if cloud_p:
                parts.append(f"screen -> {prov}")
            self._privacy.set(f"☁ Cloud active ({', '.join(parts)}) — switch to Ollama/LM Studio + faster-whisper for offline mode")

    def _load_icon(self) -> None:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
        logo_png = base / "docs" / "assets" / "doom-logo.png"
        if logo_png.exists():
            try:
                self._icon_img = tk.PhotoImage(file=str(logo_png))
                self.root.iconphoto(True, self._icon_img)
            except Exception:
                pass

    @staticmethod
    def _parse_hotkey(spec: str) -> tuple[int, int]:
        mods = 0
        vk = ord("D")
        for part in [p.strip().lower() for p in spec.split("+") if p.strip()]:
            if part in {"alt", "option"}:
                mods |= 0x0001
            elif part in {"ctrl", "control"}:
                mods |= 0x0002
            elif part == "shift":
                mods |= 0x0004
            elif part in {"win", "super", "cmd"}:
                mods |= 0x0008
            elif len(part) == 1 and part.isalnum():
                vk = ord(part.upper())
        if mods == 0:
            mods = 0x0001
        return mods, vk

    def _start_global_hotkey(self) -> None:
        if sys.platform != "win32":
            return
        mods, vk = self._parse_hotkey(self._hotkey_spec)

        def _hotkey_loop() -> None:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            WM_HOTKEY = 0x0312
            if not user32.RegisterHotKey(None, 1, mods, vk):
                return
            msg = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == WM_HOTKEY and msg.wParam == 1:
                        self.root.after(0, self._summon_and_talk)
            finally:
                user32.UnregisterHotKey(None, 1)

        threading.Thread(target=_hotkey_loop, daemon=True).start()

    def _start_tray(self) -> None:
        if sys.platform != "win32":
            return
        self._tray = WindowsTrayIcon(
            f"DOOM DOOM ({self._hotkey_spec.title()}) — Voice & Screen Agent",
            on_open=lambda: self.root.after(0, self._summon_window),
            on_toggle_mic=lambda: self.root.after(0, self._toggle_mic_mute),
            on_stop=lambda: self.root.after(0, self._stop_task),
            on_exit=lambda: self.root.after(0, self._on_close),
        ).start()

    def _summon_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _toggle_mic_mute(self) -> None:
        self._mic_muted = not self._mic_muted
        if self._wake_listener is not None:
            self._wake_listener.set_muted(self._mic_muted)
        if self._mic_muted:
            stop_speaking()
            self.mic_btn.configure(text="🔇 Mic Off", bg=DANGER, fg="#FFFFFF")
            self._status.set("Mic Muted · Local wake & voice paused")
        else:
            self.mic_btn.configure(text="🎙 Mic On", bg=ACCENT_DIM, fg=ACCENT_BRIGHT)
            self._status.set(f"Idle · Press {self._hotkey_spec.title()} or 🎤 Talk")

    def _toggle_wake_word(self) -> None:
        if self._wake_enabled.get():
            try:
                from .audio.stt import make_stt

                stt_obj = make_stt(self._stt.get().strip() or "faster-whisper:base", self._cfg)
                self._wake_listener = WakeWordListener(
                    stt_obj,
                    on_wake=lambda txt: self.root.after(0, lambda: self._on_wake_triggered(txt)),
                    on_stop=lambda: self.root.after(0, self._stop_task),
                )
                self._wake_listener.set_muted(self._mic_muted)
                self._wake_listener.start()
                self._append_log("👂 Wake word active: say 'DOOM DOOM' or 'Open DOOM DOOM', or 'DOOM DOOM stop'/'DOOM DOOM ruko'.\n")
            except Exception as exc:
                self._append_log(f"Wake word unavailable: {exc}\n")
                self._wake_enabled.set(False)
        else:
            if self._wake_listener is not None:
                self._wake_listener.stop()
                self._wake_listener = None
            self._append_log("Wake word turned off.\n")

    def _on_wake_triggered(self, transcript: str) -> None:
        self._summon_window()
        cleaned = re.sub(r"\b(?:hey\s+doom\s+doom|ok(?:ay)?\s+doom\s+doom|open\s+doom\s+doom|doom\s+doom\s+kholo|doom\s+doom)\b", "", transcript, flags=re.I).strip(" ,.!?")
        if cleaned:
            self.cmd_entry.delete(0, tk.END)
            self.cmd_entry.insert(0, cleaned)
            self._run_task()
        elif not (self._proc and self._proc.poll() is None):
            self._run_voice()

    def _toggle_autostart(self) -> None:
        try:
            state = set_autostart(self._autostart_enabled.get())
            self._autostart_enabled.set(state)
            self._append_log(f"Autostart on Windows login: {'ON' if state else 'OFF'}\n")
        except Exception as exc:
            self._append_log(f"Autostart error: {exc}\n")

    def _summon_and_talk(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if self._proc is None or self._proc.poll() is not None:
            self._run_voice()

    def _refresh_telemetry(self) -> None:
        self._telemetry.set(_system_status_summary().replace("System status: ", ""))
        for offer in self._proactive.check():
            if offer.message not in self._seen_offers:
                self._seen_offers.add(offer.message)
                self._append_log(f"\n💡 Offer: {offer.message}\n")
        self.root.after(15000, self._refresh_telemetry)

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TCombobox", fieldbackground=SURFACE_2, background=SURFACE_2, foreground=TEXT)

        top = tk.Frame(self.root, bg=SURFACE, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill=tk.X, padx=10, pady=(10, 6))

        title_row = tk.Frame(top, bg=SURFACE)
        title_row.pack(fill=tk.X)

        self.orb_canvas = tk.Canvas(title_row, width=28, height=28, bg=SURFACE, highlightthickness=0)
        self.orb_canvas.pack(side=tk.LEFT, padx=(0, 8))

        tk.Label(title_row, text="DOOM DOOM", bg=SURFACE, fg=NAVY, font=("Segoe UI", 12, "bold")).pack(
            side=tk.LEFT
        )
        tk.Label(title_row, textvariable=self._status, bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=(10, 0)
        )

        tk.Button(
            title_row,
            text="Compact",
            command=self._toggle_compact,
            bg=SURFACE_2,
            fg=TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(4, 0))

        tk.Button(
            title_row,
            text="Pill HUD",
            command=self._toggle_live_pill,
            bg=SURFACE_2,
            fg=NAVY,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT, padx=(4, 0))

        tk.Checkbutton(
            title_row,
            text="Always on Top",
            variable=self._always_on_top,
            command=self._toggle_topmost,
            bg=SURFACE,
            fg=MUTED,
            selectcolor=SURFACE_2,
            activebackground=SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Checkbutton(
            title_row,
            text="🔊 Speak",
            variable=self._speak_replies,
            bg=SURFACE,
            fg=MUTED,
            selectcolor=SURFACE_2,
            activebackground=SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Checkbutton(
            title_row,
            text="🎙 Continuous",
            variable=self._continuous_voice,
            bg=SURFACE,
            fg=MUTED,
            selectcolor=SURFACE_2,
            activebackground=SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Checkbutton(
            title_row,
            text="👂 Wake",
            variable=self._wake_enabled,
            command=self._toggle_wake_word,
            bg=SURFACE,
            fg=MUTED,
            selectcolor=SURFACE_2,
            activebackground=SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Checkbutton(
            title_row,
            text="🚀 Autostart",
            variable=self._autostart_enabled,
            command=self._toggle_autostart,
            bg=SURFACE,
            fg=MUTED,
            selectcolor=SURFACE_2,
            activebackground=SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        self.mic_btn = tk.Button(
            title_row,
            text="🎙 Mic On",
            command=self._toggle_mic_mute,
            bg=ACCENT_DIM,
            fg=ACCENT_BRIGHT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            font=("Segoe UI", 8, "bold"),
        )
        self.mic_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # Voice-first + optional text command row
        cmd_row = tk.Frame(top, bg=SURFACE, pady=8)
        cmd_row.pack(fill=tk.X)

        self.talk_btn = tk.Button(
            cmd_row,
            text=f"🎤 Talk ({self._hotkey_spec.title()})",
            command=self._run_voice,
            bg=ACCENT,
            fg="#FCFBF8",
            activebackground=ACCENT_HI,
            activeforeground="#FCFBF8",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=6,
        )
        self.talk_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.live_btn = tk.Button(
            cmd_row,
            text="Live Stream",
            command=self._toggle_live_stream,
            bg="#0E396A",
            fg="#FCFBF8",
            activebackground=NAVY,
            activeforeground="#FCFBF8",
            relief=tk.FLAT,
            font=("Segoe UI", 9, "bold"),
            padx=11,
            pady=6,
        )
        self.live_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.cmd_entry = tk.Entry(
            cmd_row,
            bg=SURFACE_2,
            fg=TEXT,
            insertbackground=NAVY,
            relief=tk.FLAT,
            font=("Segoe UI", 11),
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        self.cmd_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=7, padx=(0, 8))
        self.cmd_entry.bind("<Return>", lambda _e: self._run_task())

        self.run_btn = tk.Button(
            cmd_row,
            text="Send",
            command=self._run_task,
            bg=NAVY,
            fg="#FCFBF8",
            activebackground="#0E396A",
            activeforeground="#FCFBF8",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=6,
        )
        self.run_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.stop_btn = tk.Button(
            cmd_row,
            text="Stop",
            command=self._stop_task,
            bg=DANGER,
            fg="#FFFFFF",
            activebackground="#DC2626",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=6,
            state=tk.DISABLED,
        )
        self.stop_btn.pack(side=tk.LEFT)

        # Collapsible body
        self.body = tk.Frame(self.root, bg=BG)
        self.body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        # Telemetry + Settings card
        cfg_card = tk.Frame(
            self.body, bg=SURFACE, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1
        )
        cfg_card.pack(fill=tk.X, pady=(0, 8))

        row1 = tk.Frame(cfg_card, bg=SURFACE)
        row1.pack(fill=tk.X, pady=(0, 6))
        tk.Label(row1, text="Model Preset:", bg=SURFACE, fg=MUTED, width=13, anchor="w", font=("Segoe UI", 9)).pack(
            side=tk.LEFT
        )
        preset_box = ttk.Combobox(
            row1,
            textvariable=self._preset,
            values=[label for label, _ in PRESETS],
            state="readonly",
            width=44,
        )
        preset_box.pack(side=tk.LEFT, fill=tk.X, expand=True)
        preset_box.bind("<<ComboboxSelected>>", self._on_preset)
        tk.Label(row1, textvariable=self._telemetry, bg=SURFACE, fg=ACCENT_BRIGHT, font=("Consolas", 8)).pack(
            side=tk.RIGHT, padx=(10, 0)
        )

        row2 = tk.Frame(cfg_card, bg=SURFACE)
        row2.pack(fill=tk.X, pady=(0, 6))
        tk.Label(row2, text="Provider Spec:", bg=SURFACE, fg=MUTED, width=13, anchor="w", font=("Segoe UI", 9)).pack(
            side=tk.LEFT
        )
        tk.Entry(
            row2,
            textvariable=self._provider,
            bg=SURFACE_2,
            fg=ACCENT_BRIGHT,
            insertbackground=TEXT,
            relief=tk.FLAT,
            font=("Consolas", 9),
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4, padx=(0, 8))

        tk.Label(row2, text="Voice STT:", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Combobox(row2, textvariable=self._stt, values=STT_OPTIONS, width=24).pack(side=tk.LEFT)

        row3 = tk.Frame(cfg_card, bg=SURFACE)
        row3.pack(fill=tk.X)
        tk.Label(row3, text="Mode:", bg=SURFACE, fg=MUTED, width=13, anchor="w", font=("Segoe UI", 9)).pack(side=tk.LEFT)
        for label, val in [("Live (Real Mouse & Keys)", "live"), ("Dry-run (Safe Preview)", "dry-run")]:
            tk.Radiobutton(
                row3,
                text=label,
                variable=self._mode,
                value=val,
                bg=SURFACE,
                fg=TEXT,
                selectcolor=SURFACE_2,
                activebackground=SURFACE,
                activeforeground=ACCENT_BRIGHT,
                font=("Segoe UI", 9),
            ).pack(side=tk.LEFT, padx=(0, 14))

        tk.Label(row3, text="Decider:", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 4))
        ttk.Combobox(
            row3,
            textvariable=self._decider,
            values=["local", "openai:gpt-6-luna", "structured:gemini:gemini-3.1-flash-lite"],
            width=14,
        ).pack(side=tk.LEFT)

        tk.Button(
            row3,
            text="Run Doctor",
            command=self._run_doctor,
            bg=SURFACE_2,
            fg=ACCENT_BRIGHT,
            relief=tk.FLAT,
            padx=10,
            pady=3,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT)

        tk.Button(
            row3,
            text="Setup Wizard",
            command=self._open_setup_wizard,
            bg=SURFACE_2,
            fg=TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=3,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Button(
            row3,
            text="Memory & Routines",
            command=self._open_smart_dialog,
            bg=SURFACE_2,
            fg=ACCENT_BRIGHT,
            relief=tk.FLAT,
            padx=8,
            pady=3,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Button(
            row3,
            text="🛡 Permissions",
            command=self._open_permissions_dialog,
            bg=SURFACE_2,
            fg=TEXT,
            relief=tk.FLAT,
            padx=8,
            pady=3,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(0, 6))

        tk.Label(cfg_card, textvariable=self._privacy, bg=SURFACE, fg=MUTED, anchor="w", font=("Segoe UI", 8)).pack(
            fill=tk.X, pady=(6, 0)
        )

        mic_row = tk.Frame(cfg_card, bg=SURFACE)
        mic_row.pack(fill=tk.X, pady=(6, 0))
        tk.Label(mic_row, text="Mic Input:", bg=SURFACE, fg=MUTED, width=13, anchor="w", font=("Segoe UI", 9)).pack(
            side=tk.LEFT
        )
        self.mic_combo = ttk.Combobox(mic_row, textvariable=self._mic_device, values=self._mic_options, width=42, state="readonly")
        self.mic_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        tk.Button(
            mic_row,
            text="🎚 Test Mic",
            command=self._test_mic_level,
            bg=SURFACE_2,
            fg=ACCENT_BRIGHT,
            relief=tk.FLAT,
            padx=8,
            pady=2,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT)

        target_row = tk.Frame(cfg_card, bg=SURFACE)
        target_row.pack(fill=tk.X, pady=(6, 0))
        tk.Label(target_row, text="Screen Scope:", bg=SURFACE, fg=MUTED, width=13, anchor="w", font=("Segoe UI", 9)).pack(
            side=tk.LEFT
        )
        self.target_combo = ttk.Combobox(
            target_row, textvariable=self._target_window, values=["Full Screen"], width=28, state="readonly"
        )
        self.target_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        tk.Button(
            target_row,
            text="↻",
            command=self._refresh_target_windows,
            bg=SURFACE_2,
            fg=TEXT,
            relief=tk.FLAT,
            padx=6,
            pady=2,
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Label(target_row, text="Live Action:", bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Combobox(
            target_row,
            textvariable=self._control_mode,
            values=["drive", "background", "guide"],
            width=11,
            state="readonly",
        ).pack(side=tk.LEFT)
        self._refresh_target_windows()

        # Quick zero-cost instant chips (~0.15 ms)
        chips = tk.Frame(self.body, bg=BG)
        chips.pack(fill=tk.X, pady=(0, 4))
        tk.Label(chips, text="Light-Speed (~0.15ms):", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        for text in ["open YouTube", "system status", "what time is it", "scroll down", "show desktop"]:
            tk.Button(
                chips,
                text=text,
                command=lambda t=text: self._quick_run(t),
                bg=SURFACE_2,
                fg=TEXT,
                relief=tk.FLAT,
                padx=8,
                pady=2,
                font=("Segoe UI", 8),
            ).pack(side=tk.LEFT, padx=3)

        # Persistent Memory strip
        self.mem_frame = tk.Frame(self.body, bg=BG)
        self.mem_frame.pack(fill=tk.X, pady=(0, 6))
        self._render_memory_chips()

        # Output log
        log_frame = tk.Frame(self.body, bg=NAVY, highlightbackground=BORDER, highlightthickness=1)
        log_frame.pack(fill=tk.BOTH, expand=True)

        self.log_box = tk.Text(
            log_frame,
            bg=NAVY,
            fg="#FCFBF8",
            insertbackground=ACCENT,
            font=("Consolas", 9),
            relief=tk.FLAT,
            wrap=tk.WORD,
            padx=10,
            pady=8,
            state=tk.DISABLED,
        )
        scroll = ttk.Scrollbar(log_frame, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._append_log(
            "DOOM DOOM ready · Talk. It clicks. (Owned and maintained by Priya Ranjan).\n"
            "Press Alt+D anytime or click '🎤 Talk' and speak in English, Hindi, or Hinglish.\n"
            "Safety: Press Esc twice within 1s or say 'DOOM DOOM stop' to stop everything in Live mode.\n"
        )

    def _render_memory_chips(self) -> None:
        for w in self.mem_frame.winfo_children():
            w.destroy()
        if not self._memory:
            return
        tk.Label(self.mem_frame, text="Memory:", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(0, 6))
        for item in self._memory[:4]:
            label = item if len(item) <= 26 else item[:23] + "..."
            tk.Button(
                self.mem_frame,
                text=label,
                command=lambda t=item: self._quick_run(t),
                bg=SURFACE,
                fg=ACCENT_BRIGHT,
                relief=tk.FLAT,
                padx=7,
                pady=1,
                font=("Segoe UI", 8),
            ).pack(side=tk.LEFT, padx=2)

    def _animate_orb(self) -> None:
        c = self.orb_canvas
        c.delete("all")
        self._orb_phase = (self._orb_phase + 1) % 24
        state = self._orb_state
        color = {
            "idle": ACCENT,
            "listening": ACCENT_HI,
            "thinking": "#8DB3EC",
            "acting": "#E34A1C",
            "working": "#E34A1C",
            "waiting_for_approval": AMBER,
            "paused": AMBER,
            "error": DANGER,
            "done": OK,
        }.get(state, ACCENT)

        if state in ("listening", "acting", "working"):
            r_ring = 6 + (self._orb_phase % 8)
            c.create_oval(14 - r_ring, 14 - r_ring, 14 + r_ring, 14 + r_ring, outline=color, width=1.5)
        elif state in ("thinking", "waiting_for_approval"):
            r_ring = 9 + (2 if self._orb_phase % 12 < 6 else 0)
            c.create_oval(14 - r_ring, 14 - r_ring, 14 + r_ring, 14 + r_ring, outline=AMBER if state == "waiting_for_approval" else ACCENT_DIM, width=2)

        c.create_oval(7, 7, 21, 21, fill=color, outline="")
        self.root.after(90, self._animate_orb)

    def _toggle_topmost(self) -> None:
        self.root.attributes("-topmost", self._always_on_top.get())

    def _toggle_compact(self) -> None:
        self._compact = not self._compact
        if self._compact:
            self.body.pack_forget()
            self.root.geometry("720x120")
        else:
            self.body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
            self.root.geometry("830x640")

    def _save_user_config(self) -> None:
        cfg_file = Path.home() / ".config" / "doom" / "config.toml"
        try:
            cfg_file.parent.mkdir(parents=True, exist_ok=True)
            cfg_file.write_text(
                f'provider = "{self._provider.get().strip()}"\n'
                f'decider = "{self._decider.get().strip() or "local"}"\n'
                f'stt = "{self._stt.get().strip() or "faster-whisper:base"}"\n'
                f'hotkey = "{self._hotkey_spec}"\n',
                encoding="utf-8",
            )
        except Exception:
            pass

    def _on_preset(self, _event=None) -> None:
        selected = self._preset.get()
        for label, spec in PRESETS:
            if label == selected:
                self._provider.set(spec)
                self._save_user_config()
                break

    def _quick_run(self, text: str) -> None:
        self.cmd_entry.delete(0, tk.END)
        self.cmd_entry.insert(0, text)
        self._run_task()

    def _safe_ui(self, fn) -> None:
        if getattr(self, "_closing", False):
            return
        try:
            self.root.after(0, fn)
        except Exception:
            pass

    def _append_log(self, msg: str) -> None:
        def _write() -> None:
            if getattr(self, "_closing", False):
                return
            self.log_box.configure(state=tk.NORMAL)
            self.log_box.insert(tk.END, msg)
            self.log_box.see(tk.END)
            self.log_box.configure(state=tk.DISABLED)

        self._safe_ui(_write)

    def _maybe_speak_line(self, line: str) -> None:
        if not self._speak_replies.get():
            return
        if m := re.search(r'^\[\s*[\d.]+\]\s+say:\s*"(.+)"$', line.strip()):
            speak_async(m[1])
        elif m := re.search(r'^\[\s*[\d.]+\]\s+cmd\s+\S+\s+answer\s+"(.+)"$', line.strip()):
            speak_async(m[1])

    def _set_running(self, running: bool, label: str, orb: str = "idle") -> None:
        def _apply() -> None:
            if getattr(self, "_closing", False):
                return
            self._orb_state = orb
            self._status.set(label)
            self.talk_btn.configure(state=tk.DISABLED if running else tk.NORMAL)
            self.run_btn.configure(state=tk.DISABLED if running else tk.NORMAL)
            self.stop_btn.configure(state=tk.NORMAL if running else tk.DISABLED)

        self._safe_ui(_apply)

    def _run_doctor(self) -> None:
        self._spawn([sys.executable, "-m", "doom", "doctor"], "Running doom doctor...", orb="thinking")

    def _run_voice(self) -> None:
        if self._mic_muted:
            messagebox.showinfo("Mic Muted", "Microphone is muted. Click '🔇 Mic Off' to unmute.")
            return
        stop_speaking()  # barge-in: stop DOOM's own speech immediately when listening starts
        if self._proc is not None and self._proc.poll() is None:
            messagebox.showinfo("DOOM DOOM Busy", "A task is already running. Click Stop first.")
            return
        self._voice_active = True
        self._voice_stop_event.clear()
        mode = self._mode.get()
        stt_spec = self._stt.get().strip() or "faster-whisper:base"
        if stt_spec in {"windows", "system"} and sys.platform == "win32":
            self._set_running(True, f"Listening ({mode})... Speak now!", orb="listening")
            self._append_log("\n🎤 Listening on Windows microphone (speak now)...\n")

            def _listen_then_run() -> None:
                try:
                    from .audio.stt import listen_windows_mic

                    t_stt = time.perf_counter()
                    heard = listen_windows_mic(timeout_s=6.0)
                    stt_ms = (time.perf_counter() - t_stt) * 1000
                except Exception as exc:
                    self._append_log(f"Voice error: {exc}\n")
                    self._set_running(False, "Error", orb="error")
                    return
                if not heard or self._voice_stop_event.is_set():
                    self._append_log("No speech detected. Click 🎤 Talk or press Alt+D.\n")
                    self._set_running(False, "Idle · No speech detected", orb="idle")
                    self._voice_active = False
                    return
                self._append_log(f'🎤 Heard: "{heard}" ({stt_ms:.0f} ms)\n')
                self._save_memory(heard)
                if not self._execute_fast_inprocess(heard, mode, stt_ms=stt_ms):
                    self.root.after(0, lambda: self._spawn_visual_task(heard, mode))

            threading.Thread(target=_listen_then_run, daemon=True).start()
            return

        # Hot in-process voice pipeline for faster-whisper / cloud STT (no cold spawn!)
        try:
            stt_obj = make_stt(stt_spec, self._cfg)
        except Exception as exc:
            self._append_log(f"STT error: {exc}\n")
            self._set_running(False, "Error", orb="error")
            self._voice_active = False
            return
        if missing_key(stt_obj):
            self._append_log(f"Missing API key for STT '{stt_spec}'. Switch Voice STT to faster-whisper:base for free offline speech!\n")
            self._set_running(False, "Missing STT Key", orb="error")
            self._voice_active = False
            return

        self._set_running(True, f"Listening ({mode})... Speak in English or Hindi!", orb="listening")
        self._append_log(f"\n🎤 Listening ({stt_spec}) — warm in-process mic active...\n")

        def _voice_worker() -> None:
            mic_sel = self._mic_device.get().strip()
            dev = None if not mic_sel or mic_sel.startswith("auto") else mic_sel
            heard_box: dict[str, object] = {"text": None, "stt_ms": 0.0}

            async def _listen_once() -> None:
                decider = LocalDecider()
                is_local_cpu_stt = stt_spec.startswith(("faster-whisper:", "fw:", "whisper:", "parakeet:", "canary:"))
                pipe = VoicePipeline(
                    stt_obj,
                    decider,
                    partial_every_s=60.0 if is_local_cpu_stt else self._cfg.partial_every_s,
                    early=True,
                    early_pause_ms=260,
                    echo_guard=GLOBAL_ECHO_GUARD,
                    vad_kwargs={"hangover_ms": 380, "min_db": -58.0, "margin_db": 9.0, "noise_escape_ms": 500},
                )
                stop_triggered = False

                def _on_intent(partial_text: str) -> None:
                    nonlocal stop_triggered
                    if is_stop_command(partial_text):
                        stop_triggered = True
                        heard_box["text"] = partial_text
                        self._voice_stop_event.set()
                        return
                    if allow_speculative_partial(partial_text):
                        self._append_log(f"voice intent: '{partial_text}'\n")
                        heard_box["text"] = partial_text
                        self._voice_stop_event.set()

                def _on_final(final_text: str) -> None:
                    nonlocal stop_triggered
                    self._append_log(f"voice final: '{final_text}'\n")
                    heard_box["text"] = final_text
                    if pipe.events:
                        for ev in reversed(pipe.events):
                            if ev.kind == "final":
                                heard_box["stt_ms"] = ev.stt_ms
                                break
                    if is_stop_command(final_text):
                        stop_triggered = True
                    self._voice_stop_event.set()

                pipe.on_intent = _on_intent
                pipe.on_final = _on_final

                async def _mic_stream():
                    src = mic_chunks(
                        device=dev,
                        on_silent_mic=lambda db: self._append_log(
                            f"⚠ Mic silent ({db:.1f} dBFS) — unmute mic or change Mic Input!\n"
                        ),
                        on_device_selected=lambda dlabel: self._append_log(f"voice: mic -> {dlabel}\n"),
                    )
                    async with aclosing(src):
                        async for chunk in src:
                            if self._voice_stop_event.is_set() or stop_triggered:
                                break
                            yield chunk

                await pipe.run(_mic_stream())
                if not heard_box["text"] and pipe.stt_failures:
                    self._append_log(f"speech-to-text failed ({pipe.stt_failures[-1]}).\n")

            try:
                asyncio.run(_listen_once())
            except Exception as exc:
                self._append_log(f"Voice pipeline error: {exc}\n")
                self._set_running(False, "Error", orb="error")
                self._voice_active = False
                return

            heard = str(heard_box["text"] or "").strip()
            stt_ms = float(heard_box["stt_ms"] or 0.0)
            if not heard:
                self._set_running(False, "Idle · Stopped" if self._voice_stop_event.is_set() else "Idle · No speech", orb="idle")
                self._voice_active = False
                return
            self._save_memory(heard)
            if not self._execute_fast_inprocess(heard, mode, stt_ms=stt_ms):
                self.root.after(0, lambda: self._spawn_visual_task(heard, mode))

        threading.Thread(target=_voice_worker, daemon=True).start()

    def _run_task(self) -> None:
        text = self.cmd_entry.get().strip()
        if not text:
            self._run_voice()
            return
        self._save_memory(text)
        mode = self._mode.get()
        if not self._execute_fast_inprocess(text, mode):
            self._spawn_visual_task(text, mode)

    @staticmethod
    def _ensure_ollama_running() -> bool:
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=0.25):
                return True
        except OSError:
            pass
        candidates = [
            shutil.which("ollama"),
            r"D:\Ollama\ollama.exe",
            str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"),
        ]
        exe = next((p for p in candidates if p and Path(p).exists()), None)
        if not exe:
            return False
        try:
            env = os.environ.copy()
            if not env.get("OLLAMA_MODELS") and Path(r"D:\OllamaModels").exists():
                env["OLLAMA_MODELS"] = r"D:\OllamaModels"
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                [exe, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                creationflags=creationflags,
            )
            return True
        except Exception:
            return False

    def _spawn(self, args: list[str], status_label: str, *, orb: str = "working", force: bool = False) -> None:
        if not force and self._proc is not None and self._proc.poll() is None:
            messagebox.showinfo("DOOM DOOM Busy", "A task is already running. Click Stop first.")
            return
        if any(str(a).startswith("ollama:") for a in args):
            self._ensure_ollama_running()
        self._set_running(True, status_label, orb=orb)
        self._append_log(f"\n> {' '.join(args[2:])}\n")

        def _worker() -> None:
            try:
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if len(args) >= 4 and args[3] == "run":
                    self._audit.record("gui_run", " ".join(args[3:]), level="careful" if "--live" in args else "safe")
                env = os.environ.copy()
                env["PYTHONUNBUFFERED"] = "1"
                env["PYTHONIOENCODING"] = "utf-8"
                env["PYTHONUTF8"] = "1"
                mic_sel = self._mic_device.get().strip()
                if mic_sel and not mic_sel.startswith("auto"):
                    env["DOOM_MIC_DEVICE"] = mic_sel
                else:
                    env.pop("DOOM_MIC_DEVICE", None)
                self._proc = subprocess.Popen(
                    args,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    creationflags=creationflags,
                )
                assert self._proc.stdout is not None
                for line in self._proc.stdout:
                    self._append_log(line)
                    self._maybe_speak_line(line)
                    if m := re.search(r"voice final:\s*'(.+)'", line):
                        self._save_memory(m[1])
                    if "voice intent:" in line or "turn 1:" in line:
                        self.root.after(0, lambda: self._set_state("thinking", "Thinking..."))
                    elif "confirm " in line or "waiting_for_approval" in line:
                        self.root.after(0, lambda: self._set_state("waiting_for_approval", "Waiting for Approval"))
                    elif "cmd 1.1" in line:
                        self.root.after(0, lambda: self._set_state("acting", "Acting..."))
                rc = self._proc.wait()
                self._set_running(
                    False,
                    f"Done · Exit {rc}" if rc == 0 else f"Error · Exit {rc}",
                    orb="done" if rc == 0 else "error",
                )
                if self._voice_active and self._continuous_voice.get() and rc == 0:
                    self.root.after(350, self._run_voice)
                else:
                    self._voice_active = False
            except Exception as exc:
                self._append_log(f"error: {exc}\n")
                self._set_running(False, "Error", orb="error")

        threading.Thread(target=_worker, daemon=True).start()

    def _stop_task(self) -> None:
        self._voice_active = False
        self._voice_stop_event.set()
        stop_speaking()
        play_cached_phrase("stopped")
        GLOBAL_ANNOTATION_OVERLAY.clear()
        if self._live_session is not None:
            try:
                self._live_session.stop(timeout=2.0)
            except Exception:
                pass
            self._live_session = None
            try:
                self.live_btn.configure(text="Live Stream", bg="#0E396A")
            except Exception:
                pass
        self._bg_jobs.stop_all()
        if self._proc is not None and self._proc.poll() is None:
            if sys.platform == "win32":
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(self._proc.pid)],
                        capture_output=True,
                        timeout=3,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except Exception:
                    pass
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._append_log("\n[Stopped by user]\n")
        self._set_running(False, "Paused · Stopped by user", orb="paused")

    def _test_mic_level(self) -> None:
        sel = self._mic_device.get().strip()
        dev = None if not sel or sel.startswith("auto") else sel
        self._append_log(f"\n🎚 Testing microphone ({sel})...\n")

        def _probe() -> None:
            try:
                dbfs, peak, name = probe_mic_level(dev, duration_s=0.7)
                if peak <= 5 or dbfs <= -88.0:
                    self._append_log(
                        f"⚠ {name}: SILENT ({dbfs:.1f} dBFS, peak={peak}). "
                        "Unmute your laptop mic (Fn mic key / Windows Sound Settings) or select another Mic Input above!\n"
                    )
                    self.root.after(0, lambda: self._set_state("error", f"Mic Silent ({dbfs:.0f} dBFS)"))
                else:
                    self._append_log(f"✔ {name}: Active ({dbfs:.1f} dBFS, peak={peak}). Speak clearly!\n")
                    self.root.after(0, lambda: self._set_state("idle", f"Mic Ready ({dbfs:.0f} dBFS)"))
            except Exception as exc:
                self._append_log(f"Mic test error ({sel}): {exc}\n")

        threading.Thread(target=_probe, daemon=True).start()

    def _set_state(self, orb: str, label: str) -> None:
        self._orb_state = orb
        self._status.set(label)

    def _maybe_first_run(self) -> None:
        marker = Path.home() / ".doom" / ".setup_done"
        if not marker.exists():
            self._open_setup_wizard()

    def _open_setup_wizard(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("DOOM DOOM First-Run Setup Wizard")
        win.configure(bg=BG)
        win.geometry("560x400")
        win.attributes("-topmost", True)

        out = tk.Text(win, bg=NAVY, fg="#FCFBF8", font=("Consolas", 9), relief=tk.FLAT, height=14, padx=10, pady=8)
        out.pack(fill=tk.BOTH, expand=True, padx=12, pady=(12, 8))

        def _run_checks() -> None:
            lines = ["Checking DOOM DOOM environment...\n"]
            try:
                import sounddevice as sd

                dev = sd.query_devices(kind="input")
                lines.append(f"[OK] Microphone: {dev.get('name', 'default')}\n")
            except Exception as exc:
                lines.append(f"[WARN] Microphone check: {exc}\n")
            try:
                import faster_whisper  # noqa: F401

                lines.append("[OK] Offline Multilingual STT: faster-whisper ready (English/Hindi/Hinglish, ₹0)\n")
            except Exception as exc:
                lines.append(f"[WARN] faster-whisper unavailable: {exc}\n")
            has_gem = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
            lines.append(f"[{'OK' if has_gem else 'INFO'}] GEMINI_API_KEY in environment: {'present' if has_gem else 'not set (Local Ollama / Offline Demo available)'}\n")
            ollama_up = self._ensure_ollama_running()
            lines.append(f"[{'OK' if ollama_up else 'INFO'}] Local Ollama Vision (127.0.0.1:11434): {'running (100% Offline)' if ollama_up else 'not installed yet'}\n")
            try:
                from .capture.backends import MSSBackend
                from .capture.displays import pick_display

                shot = MSSBackend().grab(pick_display(1), 320)
                lines.append(f"[OK] Screen Capture: active ({shot.width}x{shot.height} test frame)\n")
            except Exception as exc:
                lines.append(f"[WARN] Screen Capture check: {exc}\n")
            try:
                from .act.uia_win import list_windows

                wc = len(list_windows())
                lines.append(f"[OK] Windows UI Automation / Win32: {wc} visible window(s) detected\n")
            except Exception as exc:
                lines.append(f"[WARN] UIA check: {exc}\n")
            try:
                from .hw_tier import detect_hardware_tier

                ht = detect_hardware_tier()
                lines.append(f"[OK] Hardware Tier: {ht.tier.upper()} ({ht.cpu_count} CPUs, {ht.ram_gb} GB RAM, GPU={ht.has_gpu}) -> {ht.recommended_stt}\n")
            except Exception:
                pass
            if sys.platform == "win32":
                lines.append("[OK] Win32 Global Hotkey (Alt+D), Tray Icon & SendInput ready\n")
            marker = Path.home() / ".doom" / ".setup_done"
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("ok", encoding="utf-8")
            out.delete("1.0", tk.END)
            out.insert("1.0", "".join(lines))

        btn_row = tk.Frame(win, bg=BG)
        btn_row.pack(fill=tk.X, padx=12, pady=(0, 12))
        tk.Button(btn_row, text="Use 100% Offline Mode", command=lambda: (self._preset.set(PRESETS[0][0]), self._provider.set("ollama:qwen2.5vl:7b"), self._stt.set("faster-whisper:base"), self._save_user_config()), bg=SURFACE_2, fg=ACCENT_BRIGHT, relief=tk.FLAT, padx=10, pady=4).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(btn_row, text="Grant All & Ready", command=lambda: (self._perms.grant_defaults(caller="user"), self._append_log("✔ All DOOM DOOM capabilities granted (revocable anytime in 🛡 Permissions).\n"), win.destroy()), bg=ACCENT, fg="#FCFBF8", relief=tk.FLAT, padx=10, pady=4, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(btn_row, text="Re-run Checks", command=_run_checks, bg=SURFACE_2, fg=TEXT, relief=tk.FLAT, padx=10, pady=4).pack(side=tk.LEFT)
        tk.Button(btn_row, text="Done", command=win.destroy, bg=SURFACE_2, fg=TEXT, relief=tk.FLAT, padx=12, pady=4).pack(side=tk.RIGHT)
        _run_checks()

    def _open_permissions_dialog(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("DOOM DOOM Capabilities & Permissions (Revocable Anytime)")
        win.configure(bg=BG)
        win.geometry("500x360")
        win.attributes("-topmost", True)
        tk.Label(win, text="One DOOM DOOM · Toggle permissions anytime (DOOM DOOM never grants itself permissions):", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(10, 6))
        vars_map: dict[str, tk.BooleanVar] = {}
        for key, desc in CAPABILITIES:
            var = tk.BooleanVar(value=self._perms.is_granted(key))
            vars_map[key] = var

            def _toggle(k=key, v=var) -> None:
                if v.get():
                    self._perms.grant(k, caller="user")
                else:
                    self._perms.revoke(k)
                self._audit.record("permission_change", f"{k}={'granted' if v.get() else 'revoked'}", level="careful")

            tk.Checkbutton(
                win,
                text=f"{key}: {desc}",
                variable=var,
                command=_toggle,
                bg=BG,
                fg=TEXT,
                selectcolor=SURFACE_2,
                activebackground=BG,
                activeforeground=ACCENT_BRIGHT,
                font=("Segoe UI", 9),
                anchor="w",
            ).pack(fill=tk.X, padx=16, pady=2)
        tk.Button(win, text="Close", command=win.destroy, bg=NAVY, fg="#FCFBF8", relief=tk.FLAT, padx=14, pady=4, font=("Segoe UI", 9, "bold")).pack(pady=10)

    def _open_smart_dialog(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("DOOM DOOM Encrypted Memory, Routines & Timers")
        win.configure(bg=BG)
        win.geometry("620x460")
        win.attributes("-topmost", True)

        tk.Label(win, text="Encrypted Memory (~/.doom/memory.enc — passwords/OTPs/cards automatically blocked):", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(10, 4))
        lb = tk.Listbox(win, bg=SURFACE, fg=TEXT, font=("Consolas", 9), selectbackground=ACCENT_DIM, selectforeground=NAVY, height=8)
        lb.pack(fill=tk.X, padx=12)

        def _reload() -> None:
            lb.delete(0, tk.END)
            for e in self._mem_store.list_entries():
                lb.insert(tk.END, f"{e.id} | [{e.category}] {e.text}")
            self._memory = [e.text for e in self._mem_store.list_entries()[:5]]
            self._render_memory_chips()

        entry_var = tk.StringVar()
        row = tk.Frame(win, bg=BG)
        row.pack(fill=tk.X, padx=12, pady=6)
        tk.Entry(row, textvariable=entry_var, bg=SURFACE_2, fg=TEXT, relief=tk.FLAT, font=("Segoe UI", 9)).pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4, padx=(0, 6))

        def _add_mem() -> None:
            try:
                self._mem_store.add(entry_var.get(), category="note")
                entry_var.set("")
                _reload()
            except ValueError as exc:
                messagebox.showwarning("Blocked by Memory Guard", str(exc), parent=win)

        def _del_mem() -> None:
            sel = lb.curselection()
            if not sel:
                return
            eid = lb.get(sel[0]).split("|", 1)[0].strip()
            self._mem_store.delete(eid)
            _reload()

        tk.Button(row, text="Add Note", command=_add_mem, bg=ACCENT, fg="#FCFBF8", relief=tk.FLAT, padx=10).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(row, text="Delete Selected", command=_del_mem, bg=DANGER, fg="#FFFFFF", relief=tk.FLAT, padx=10).pack(side=tk.LEFT)

        tk.Label(win, text="Saved Routines & Quick Timers:", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(10, 4))
        r_row = tk.Frame(win, bg=BG)
        r_row.pack(fill=tk.X, padx=12, pady=4)
        tk.Button(r_row, text="⏱ 1-min Timer", command=lambda: (self._timers.set_timer(60.0, "DOOM DOOM Timer", on_fire=lambda t: (self._append_log(f"\n🔔 Timer finished: {t.label}\n"), speak_async(f"Timer finished: {t.label}"))), self._append_log("\n⏱ Started 1-minute timer.\n")), bg=SURFACE_2, fg=ACCENT_BRIGHT, relief=tk.FLAT, padx=10, pady=4).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(r_row, text="⏱ 5-min Timer", command=lambda: (self._timers.set_timer(300.0, "5-min Reminder", on_fire=lambda t: (self._append_log(f"\n🔔 Timer finished: {t.label}\n"), speak_async(f"Timer finished: {t.label}"))), self._append_log("\n⏱ Started 5-minute timer.\n")), bg=SURFACE_2, fg=ACCENT_BRIGHT, relief=tk.FLAT, padx=10, pady=4).pack(side=tk.LEFT)

        _reload()

    def _refresh_target_windows(self) -> None:
        wmap: dict[str, int | None] = {"Full Screen": None}
        if sys.platform == "win32":
            try:
                for w in list_windows():
                    if "DOOM DOOM" in w.title:
                        continue
                    label = f"Window: {w.title[:44]}"
                    if label not in wmap:
                        wmap[label] = w.hwnd
            except Exception:
                pass
        self._window_map = wmap
        vals = list(wmap.keys())
        if hasattr(self, "target_combo"):
            self.target_combo["values"] = vals
        if self._target_window.get() not in wmap:
            self._target_window.set("Full Screen")

    def _toggle_live_pill(self) -> None:
        if self._live_pill is not None and self._live_pill.winfo_exists():
            try:
                self._live_pill.destroy()
            except Exception:
                pass
            self._live_pill = None
            return
        self._open_live_pill()

    def _open_live_pill(self) -> None:
        if tk is None:
            return
        if self._live_pill is not None and self._live_pill.winfo_exists():
            self._live_pill.deiconify()
            self._live_pill.lift()
            return
        pill = tk.Toplevel(self.root)
        pill.title("DOOM DOOM Live")
        pill.overrideredirect(True)
        pill.attributes("-topmost", True)
        pill.configure(bg=NAVY)
        sw = pill.winfo_screenwidth() or 1280
        pw = 500
        px = max(12, (sw - pw) // 2)
        pill.geometry(f"{pw}x126+{px}+10")

        card = tk.Frame(pill, bg=BG, highlightbackground=NAVY, highlightthickness=2, padx=10, pady=8)
        card.pack(fill=tk.BOTH, expand=True)

        header = tk.Frame(card, bg=BG)
        header.pack(fill=tk.X)

        drag_state = {"x": 0, "y": 0}

        def _start_drag(ev):
            drag_state["x"], drag_state["y"] = ev.x, ev.y

        def _on_drag(ev):
            x = pill.winfo_x() + ev.x - drag_state["x"]
            y = pill.winfo_y() + ev.y - drag_state["y"]
            pill.geometry(f"+{x}+{y}")

        dot = tk.Label(header, text="●", bg=BG, fg=ACCENT, font=("Segoe UI", 12, "bold"))
        dot.pack(side=tk.LEFT, padx=(0, 6))
        title_lbl = tk.Label(header, text="DOOM DOOM Live", bg=BG, fg=NAVY, font=("Segoe UI", 9, "bold"), cursor="fleur")
        title_lbl.pack(side=tk.LEFT)
        title_lbl.bind("<ButtonPress-1>", _start_drag)
        title_lbl.bind("<B1-Motion>", _on_drag)

        tk.Label(header, textvariable=self._pill_state_var, bg=ACCENT_DIM, fg=ACCENT_BRIGHT, font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=(8, 4))
        tk.Label(header, textvariable=self._target_window, bg=SURFACE_2, fg=MUTED, font=("Segoe UI", 8), padx=6, pady=1).pack(side=tk.LEFT, padx=(0, 4))

        tk.Button(
            header,
            text="Close Pill",
            command=self._toggle_live_pill,
            bg=SURFACE_2,
            fg=MUTED,
            relief=tk.FLAT,
            padx=6,
            pady=1,
            font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT, padx=(4, 0))
        tk.Button(
            header,
            text="Stop (Esc×2)",
            command=self._stop_task,
            bg=DANGER,
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=7,
            pady=1,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT)

        tk.Label(
            card,
            textvariable=self._pill_steps_var,
            bg=SURFACE_2,
            fg=NAVY,
            anchor="w",
            padx=6,
            pady=2,
            font=("Consolas", 7, "bold"),
        ).pack(fill=tk.X, pady=(4, 0))

        tk.Label(
            card,
            textvariable=self._pill_transcript_var,
            bg=BG,
            fg=TEXT,
            anchor="w",
            justify=tk.LEFT,
            font=("Segoe UI", 9),
        ).pack(fill=tk.X, pady=(4, 4))

        tk.Label(
            card,
            textvariable=self._pill_debug_var,
            bg=BG,
            fg=MUTED,
            anchor="w",
            font=("Consolas", 7),
        ).pack(fill=tk.X, pady=(0, 3))

        input_row = tk.Frame(card, bg=BG)
        input_row.pack(fill=tk.X)
        pill_entry = tk.Entry(
            input_row,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=NAVY,
            relief=tk.FLAT,
            highlightbackground=BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9),
        )
        pill_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=3, padx=(0, 6))

        def _send_pill_text(_ev=None) -> None:
            txt = pill_entry.get().strip()
            if not txt:
                return
            pill_entry.delete(0, tk.END)
            if self._live_session and self._live_session.is_running:
                self._live_session.send_text(txt)
                self._pill_transcript_var.set(f"You: {txt}")
            else:
                self.cmd_entry.delete(0, tk.END)
                self.cmd_entry.insert(0, txt)
                self._run_task()

        pill_entry.bind("<Return>", _send_pill_text)
        tk.Button(
            input_row,
            text="Send",
            command=_send_pill_text,
            bg=NAVY,
            fg="#FCFBF8",
            relief=tk.FLAT,
            padx=10,
            pady=2,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT)

        confirm_row = tk.Frame(card, bg=ACCENT_DIM, padx=6, pady=4)
        tk.Label(confirm_row, textvariable=self._pill_confirm_text, bg=ACCENT_DIM, fg=NAVY, font=("Segoe UI", 8, "bold")).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        tk.Button(
            confirm_row,
            text="Allow",
            command=lambda: self._pill_confirm_decision(True),
            bg=OK,
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=8,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT, padx=(4, 0))
        tk.Button(
            confirm_row,
            text="Deny",
            command=lambda: self._pill_confirm_decision(False),
            bg=DANGER,
            fg="#FFFFFF",
            relief=tk.FLAT,
            padx=8,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT)
        self._pill_confirm_frame = confirm_row
        self._live_pill = pill

    def _pill_confirm_decision(self, allow: bool) -> None:
        self._pill_confirm_allowed = allow
        if self._pill_confirm_frame is not None:
            try:
                self._pill_confirm_frame.pack_forget()
            except Exception:
                pass
        if self._live_pill is not None and self._live_pill.winfo_exists():
            self._live_pill.geometry(f"500x126+{self._live_pill.winfo_x()}+{self._live_pill.winfo_y()}")
        self._pill_confirm_reply.set()

    def _confirm_from_live_worker(self, cmd_raw: str, reason: str) -> bool:
        self._pill_confirm_reply.clear()
        self._pill_confirm_allowed = False

        def _show() -> None:
            self._open_live_pill()
            self._pill_confirm_text.set(f"Approve? {cmd_raw[:42]} ({reason[:32]})")
            if self._pill_confirm_frame is not None:
                self._pill_confirm_frame.pack(fill=tk.X, pady=(4, 0))
            if self._live_pill is not None and self._live_pill.winfo_exists():
                self._live_pill.geometry(f"500x162+{self._live_pill.winfo_x()}+{self._live_pill.winfo_y()}")

        self.root.after(0, _show)
        self._pill_confirm_reply.wait(timeout=30.0)
        return self._pill_confirm_allowed

    def _toggle_live_stream(self) -> None:
        if self._live_session is not None and self._live_session.is_running:
            self._stop_task()
            return
        self._stop_task()
        self._refresh_target_windows()
        target_label = self._target_window.get()
        target_hwnd = self._window_map.get(target_label)
        control_mode = (self._control_mode.get() or "drive").strip().lower()

        prov_spec = (self._provider.get() or "").strip()
        if prov_spec.startswith(("gemini:", "gemini-live:")):
            # Keep user's live model choice or map gemini -> gemini-live only if preset is gemini-live.
            live_spec = prov_spec if prov_spec.startswith("gemini-live:") else f"local:{prov_spec}"
        elif prov_spec.startswith(("ollama:", "lmstudio:", "openai-compatible:", "local:", "fake:")):
            live_spec = prov_spec
        else:
            live_spec = f"local:{prov_spec}"

        if live_spec.startswith("ollama:") or live_spec.startswith("local:ollama:"):
            self._ensure_ollama_running()

        self._cfg.provider = prov_spec
        self._cfg.decider = self._decider.get().strip() or "local"
        self._cfg.stt = self._stt.get().strip() or STT_OPTIONS[0]

        mic_sel = self._mic_device.get().strip()
        mic_idx = None
        if mic_sel and not mic_sel.startswith("auto") and mic_sel.startswith("["):
            try:
                mic_idx = int(mic_sel[1:].split("]", 1)[0])
            except Exception:
                mic_idx = None

        self._open_live_pill()
        self._pill_state_var.set("Starting...")
        self._pill_transcript_var.set("Continuous Live audio + screen active...")

        def _on_state(st: str) -> None:
            step_map = {
                "Connecting": "Capture",
                "Listening": "Capture",
                "Thinking": "Think",
                "Acting": "Click",
                "Speaking": "Verify",
            }
            if st in step_map:
                self._set_pill_step(step_map[st])
            self.root.after(0, lambda s=st: (
                self._pill_state_var.set(s),
                self._set_state("listening" if s in {"Listening", "Connecting"} else "acting" if s == "Acting" else "idle", f"Live ({control_mode}) · {s}"),
            ))

        def _on_tx(role: str, text: str, final: bool) -> None:
            prefix = "You" if role == "user" else "DOOM DOOM"
            self.root.after(0, lambda p=prefix, t=text: self._pill_transcript_var.set(f"{p}: {t}"[:92]))
            if final and text:
                self._append_log(f"[{prefix} Live] {text}\n")
                if role != "user":
                    if handoff := detect_auth_prompt(text):
                        self._append_log(f"  [manual handoff] {handoff}\n")
                        self.root.after(0, lambda h=handoff: self._pill_transcript_var.set(h[:92]))

        def _on_act(msg: str) -> None:
            low_m = msg.lower()
            if "type" in low_m:
                self._set_pill_step("Type")
            elif "click" in low_m or "scroll" in low_m or "key" in low_m:
                self._set_pill_step("Click")
            elif "done" in low_m or "verify" in low_m:
                self._set_pill_step("Verify")
            self._append_log(f"  live -> {msg}\n")

        def _on_err(msg: str) -> None:
            self._append_log(f"Live error: {msg}\n")
            if handoff := detect_auth_prompt(msg):
                self._append_log(f"  [manual handoff] {handoff}\n")
                self.root.after(0, lambda h=handoff: self._pill_transcript_var.set(h[:92]))
                return
            self.root.after(0, lambda m=msg: self._pill_transcript_var.set(f"Error: {m[:72]}"))

        def _on_step(stage: str, detail: str) -> None:
            self._set_pill_step(stage)
            if detail:
                self.root.after(0, lambda d=detail, s=stage: self._pill_debug_var.set(f"{s} · {d}"))

        sess = WindowsLiveSession(
            self._cfg,
            live_spec=live_spec,
            control_mode=control_mode,
            target_hwnd=target_hwnd,
            target_title=target_label,
            mic_index=mic_idx,
            speak=bool(self._speak_replies.get()),
            on_state=_on_state,
            on_transcript=_on_tx,
            on_action=_on_act,
            on_confirm=self._confirm_from_live_worker,
            on_error=_on_err,
            on_step=_on_step,
        )
        self._live_session = sess
        play_cached_phrase("ack")
        self.live_btn.configure(text="Stop Live", bg=DANGER)
        self.stop_btn.configure(state=tk.NORMAL)
        self._append_log(f"\n🔴 Live Stream started: {live_spec} | scope={target_label} | mode={control_mode}\n")
        sess.start()

    def _on_close(self) -> None:
        self._closing = True
        self._stop_task()
        if self._live_pill is not None:
            try:
                self._live_pill.destroy()
            except Exception:
                pass
            self._live_pill = None
        close_tts()
        if self._wake_listener is not None:
            self._wake_listener.stop()
        if self._tray is not None:
            self._tray.stop()
        self.root.destroy()


def launch_app() -> int:
    """Launch the DOOM Desktop GUI."""
    if tk is None:
        print("tkinter is not installed (on Ubuntu/Debian run: sudo apt install python3-tk)", file=sys.stderr)
        return 2
    install_excepthook()
    root = tk.Tk()
    DoomDesktopApp(root)
    root.mainloop()
    return 0
