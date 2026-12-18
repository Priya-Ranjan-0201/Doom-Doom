"""3-Tier Speed Router for DOOM:

Tier 1 (`tier1_instant`): Deterministic rules + cached apps/folders + open window focus (< 5 ms).
Tier 2 (`tier2_small_model`): Small local intent/slot extractor (optional Ollama JSON or fast regex slots).
Tier 3 (`tier3_planner`): Multimodal screen planner when a task requires visual reasoning.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus

from . import instant
from .cache import GLOBAL_APP_CACHE, AppCache
from .safety.gate import SafetyGate


@dataclass(frozen=True)
class RouteResult:
    tier: str  # "tier1_instant" | "tier1_cache" | "tier2_small_model" | "tier3_planner"
    lines: list[str]
    latency_ms: float
    intent: str
    slots: dict[str, str] = field(default_factory=dict)
    speculative_safe: bool = False


_SAFE_PARTIAL_KINDS = frozenset({"scroll", "time", "status", "open", "open_site", "say", "stop"})

_SEARCH_PATTERNS = (
    re.compile(r"^(?:search|google|find|look\s+up)\s+(?:for\s+)?(.+)$", re.I),
    re.compile(r"^(.+?)\s+(?:search\s+karo|khojo|dhundo|batao)$", re.I),
)
_SYS_RULES: tuple[tuple[re.Pattern[str], str, list[str]], ...] = (
    (re.compile(r"^(?:volume\s+up|increase\s+volume|louder|awaz\s+badhao|volume\s+badhao)$", re.I), "sys_vol_up", ["press volumeup", "press volumeup", "press volumeup", 'say "Volume increased."']),
    (re.compile(r"^(?:volume\s+down|decrease\s+volume|quieter|awaz\s+kam\s+karo|volume\s+kam\s+karo)$", re.I), "sys_vol_down", ["press volumedown", "press volumedown", "press volumedown", 'say "Volume decreased."']),
    (re.compile(r"^(?:mute|unmute|mute\s+audio|awaz\s+band\s+karo)$", re.I), "sys_mute", ["press mute", 'say "Audio mute toggled."']),
    (re.compile(r"^(?:play|pause|play\s+music|pause\s+music|gaana\s+bajao|gaana\s+roko)$", re.I), "sys_media_toggle", ["press mediaplaypause", 'say "Toggled playback."']),
    (re.compile(r"^(?:next\s+(?:song|track)|agla\s+gaana)$", re.I), "sys_media_next", ["press medianext", 'say "Next track."']),
    (re.compile(r"^(?:previous\s+(?:song|track)|pichla\s+gaana)$", re.I), "sys_media_prev", ["press mediaprev", 'say "Previous track."']),
    (re.compile(r"^(?:(?:open\s+)?(?:wifi|bluetooth|quick)\s+settings|wifi\s+kholo|bluetooth\s+kholo)$", re.I), "sys_quick_settings", ["press win+a", 'say "Opened quick settings."']),
    (re.compile(r"^(?:open\s+settings|windows\s+settings|settings\s+kholo)$", re.I), "sys_settings", ["press win+i", 'say "Opened settings."']),
    (re.compile(r"^(?:minimize\s+window|window\s+chhota\s+karo)$", re.I), "sys_win_min", ["press win+down", 'say "Minimized window."']),
    (re.compile(r"^(?:maximize\s+window|window\s+bada\s+karo)$", re.I), "sys_win_max", ["press win+up", 'say "Maximized window."']),
    (re.compile(r"^(?:(?:open\s+)?(?:a\s+)?new\s+tab|new\s+tab\s+(?:open\s+karo|kholo)|naya\s+tab\s+kholo|naya\s+tab)$", re.I), "browser_new_tab", ["press ctrl+t", 'say "New tab."']),
    (re.compile(r"^(?:next\s+tab|agla\s+tab(?:\s+kholo)?)$", re.I), "browser_next_tab", ["press ctrl+tab", 'say "Next tab."']),
    (re.compile(r"^(?:(?:prev|previous)\s+tab|pichh?la\s+tab(?:\s+kholo)?)$", re.I), "browser_prev_tab", ["press ctrl+shift+tab", 'say "Previous tab."']),
    (re.compile(r"^(?:refresh(?:\s+(?:the\s+)?page)?|reload(?:\s+(?:the\s+)?page)?|page\s+(?:refresh|reload)\s+karo)$", re.I), "browser_reload", ["press ctrl+r", 'say "Refreshed."']),
    (re.compile(r"^(?:go\s+back|wapas\s+jao|peeche\s+jao)$", re.I), "browser_back", ["press alt+left", 'say "Back."']),
    (re.compile(r"^(?:go\s+forward|aage\s+jao)$", re.I), "browser_forward", ["press alt+right", 'say "Forward."']),
    (re.compile(r"^(?:reset\s+zoom|zoom\s+reset(?:\s+karo)?)$", re.I), "browser_reset_zoom", ["press ctrl+0", 'say "Zoom reset."']),
    (re.compile(r"^(?:scroll\s+to\s+(?:the\s+)?top|go\s+to\s+(?:the\s+)?top|upar\s+jao\s+top)$", re.I), "scroll_top", ["press home", 'say "Top."']),
    (re.compile(r"^(?:scroll\s+to\s+(?:the\s+)?bottom|go\s+to\s+(?:the\s+)?bottom|neeche\s+jao\s+bottom)$", re.I), "scroll_bottom", ["press end", 'say "Bottom."']),
    (re.compile(r"^(?:desktop\s+show\s+karo|show\s+desktop)$", re.I), "sys_desktop", ["press win+d", 'say "Desktop."']),
    (re.compile(r"^(?:screenshot\s+le\s+lo|take\s+(?:a\s+)?screenshot)$", re.I), "sys_screenshot", ["press win+shift+s", 'say "Screenshot tool opened."']),
)
_EXTRA_FILLER = re.compile(r"^(?:bro|yaar|bhai|please|plz|zara|thoda|ek\s+bar)\s+", re.I)
_HINGLISH_SCROLL_DOWN = re.compile(r"^(?:(?:niche|neeche)\s+(?:jao|scroll\s+karo|aao)|scroll\s+down\s+karo)$", re.I)
_HINGLISH_SCROLL_UP = re.compile(r"^(?:(?:upar|oopar)\s+(?:jao|scroll\s+karo)|scroll\s+up\s+karo)$", re.I)
_HINGLISH_TIME = re.compile(r"^(?:(?:abhi\s+)?kitne\s+baje\s+hain?|time\s+(?:kya\s+hua(?:\s+hai)?|batao))$", re.I)
_HINGLISH_DAY = re.compile(r"^(?:aaj\s+kya\s+(?:day|din)\s+hai|tarikh\s+batao|तारीख\s+(?:बताओ|batao))$", re.I)
_HINGLISH_STATUS = re.compile(r"^(?:system|battery)\s+status(?:\s+batao)?$", re.I)
_SWITCH_WINDOW = re.compile(r"^(?:switch\s+to|focus|go\s+to|bring\s+up)\s+(.+)$", re.I)
_OPEN_NAMED = re.compile(r"^(?:open|launch|start)\s+(.+)$", re.I)
_HINDI_OPEN_NAMED = re.compile(r"^(.+?)\s+(?:kholo|khol\s+do|chalao|shuru\s+karo)$", re.I)


def _clean_text(text: str) -> str:
    s = " ".join(instant.normalize_hindi_commands(text).strip().split())
    s = instant._POLITE.sub("", s)
    while True:
        s2 = _EXTRA_FILLER.sub("", s)
        if s2 == s:
            break
        s = s2
    s = instant._PLEASE_SUFFIX.sub("", s)
    return s.strip(" ,.?!।")


def extract_intent_slots(text: str) -> tuple[str, dict[str, str]] | None:
    """Deterministic Tier-2 bilingual slot extractor (fallback or pre-filter for small LLM)."""
    cleaned = _clean_text(text)
    if not cleaned:
        return None
    for pat in _SEARCH_PATTERNS:
        if m := pat.match(cleaned):
            q = m[1].strip(" .!?")
            if q and len(q.split()) <= 10:
                return ("web_search", {"query": q})
    if m := _SWITCH_WINDOW.match(cleaned):
        return ("focus_window", {"target": m[1].strip(" .!?")})
    if m := _OPEN_NAMED.match(cleaned):
        return ("open_target", {"target": m[1].strip(" .!?")})
    if m := _HINDI_OPEN_NAMED.match(cleaned):
        return ("open_target", {"target": m[1].strip(" .!?")})
    return None


def _slots_to_lines(intent: str, slots: dict[str, str], cache: AppCache) -> list[str] | None:
    if intent == "web_search":
        q = slots.get("query", "").strip()
        if not q:
            return None
        url = f"https://www.google.com/search?q={quote_plus(q)}"
        safe_q = q.replace('"', "'")
        return [
            f'open "{url}"',
            f'say "Searching for {safe_q}."',
            f'done "searched {safe_q}"',
        ]
    if intent == "open_target":
        target = slots.get("target", "").strip()
        if not target:
            return None
        cached = cache.resolve(target)
        if cached is not None:
            safe_name = cached.name.replace('"', "'")
            return [
                f'open "{safe_name}"',
                f'say "Opening {safe_name}."',
                f'done "opened {safe_name}"',
            ]
    if intent == "focus_window":
        target = slots.get("target", "").strip()
        cached = cache.resolve(target)
        if cached is not None:
            safe_name = cached.name.replace('"', "'")
            return [
                f'open "{safe_name}"',
                f'say "Switching to {safe_name}."',
                f'done "focused {safe_name}"',
            ]
    return None


def _try_small_local_llm(text: str, small_model_url: str, model: str, timeout_s: float = 1.2) -> dict[str, Any] | None:
    """Optional fast loopback small-model JSON slot filler (<= 1.2 s budget)."""
    if not small_model_url or not small_model_url.startswith(("http://127.0.0.1", "http://localhost")):
        return None
    import urllib.request

    payload = json.dumps(
        {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Extract desktop intent as JSON only: "
                        '{"intent":"web_search|open_target|focus_window|complex","target":"...","query":"..."}. '
                        "No markdown."
                    ),
                },
                {"role": "user", "content": text},
            ],
            "temperature": 0,
            "max_tokens": 80,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{small_model_url.rstrip('/')}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"].strip()
        return json.loads(content)
    except Exception:
        return None


def route_command(
    text: str,
    width: int = 1280,
    height: int = 720,
    *,
    cache: AppCache | None = None,
    small_model: str = "",
    small_model_url: str = "",
    pointer: tuple[int, int] | None = None,
) -> RouteResult:
    """Route a command through Tier 1 -> Tier 2 -> Tier 3 fallback."""
    t0 = time.perf_counter()
    active_cache = cache or GLOBAL_APP_CACHE

    # Tier 1a: Instant deterministic intent rules & allowlisted OS media/volume/window rules
    cleaned_raw = _clean_text(text)
    if _HINGLISH_TIME.match(cleaned_raw):
        import datetime as _dt

        now_s = _dt.datetime.now().strftime("%I:%M %p").lstrip("0")
        return RouteResult(
            tier="tier1_instant",
            lines=[f'say "It is {now_s}."', 'done "time"'],
            latency_ms=(time.perf_counter() - t0) * 1000,
            intent="time",
            speculative_safe=True,
        )
    if _HINGLISH_DAY.match(cleaned_raw):
        import datetime as _dt

        day_s = _dt.datetime.now().strftime("%A, %B %d")
        return RouteResult(
            tier="tier1_instant",
            lines=[f'say "Today is {day_s}."', 'done "date"'],
            latency_ms=(time.perf_counter() - t0) * 1000,
            intent="date",
            speculative_safe=True,
        )
    if _HINGLISH_STATUS.match(cleaned_raw):
        summary = instant._system_status_summary().replace('"', "'")
        return RouteResult(
            tier="tier1_instant",
            lines=[f'say "{summary}"', 'done "status"'],
            latency_ms=(time.perf_counter() - t0) * 1000,
            intent="status",
            speculative_safe=True,
        )
    if _HINGLISH_SCROLL_DOWN.match(cleaned_raw):
        cx, cy = width // 2, height // 2
        return RouteResult(
            tier="tier1_instant",
            lines=[f"scroll {cx} {cy} 0 360", 'done "scroll"'],
            latency_ms=(time.perf_counter() - t0) * 1000,
            intent="scroll",
            speculative_safe=True,
        )
    if _HINGLISH_SCROLL_UP.match(cleaned_raw):
        cx, cy = width // 2, height // 2
        return RouteResult(
            tier="tier1_instant",
            lines=[f"scroll {cx} {cy} 0 -360", 'done "scroll"'],
            latency_ms=(time.perf_counter() - t0) * 1000,
            intent="scroll",
            speculative_safe=True,
        )
    for pat, kind, cmd_lines in _SYS_RULES:
        if pat.match(cleaned_raw):
            return RouteResult(
                tier="tier1_instant",
                lines=list(cmd_lines) + [f'done "{kind}"'],
                latency_ms=(time.perf_counter() - t0) * 1000,
                intent=kind,
                speculative_safe=True,
            )
    intent = instant.match(cleaned_raw) or instant.match(text)
    extracted = extract_intent_slots(cleaned_raw) or extract_intent_slots(text)

    # Check AppCache before generic `open <app>` so exact .exe / .lnk / folder paths win
    if (
        extracted is not None
        and extracted[0] == "open_target"
        and extracted[1]["target"].lower() not in instant._SITE_ALIASES
    ):
        cached = active_cache.resolve(extracted[1]["target"])
        if cached is not None:
            safe_name = cached.name.replace('"', "'")
            lines = [
                f'open "{safe_name}"',
                f'say "Opening {safe_name}."',
                f'done "opened {safe_name} from cache"',
            ]
            return RouteResult(
                tier="tier1_cache",
                lines=lines,
                latency_ms=(time.perf_counter() - t0) * 1000,
                intent="open_cached",
                slots={"name": cached.name, "path": cached.path},
                speculative_safe=True,
            )

    if intent is not None:
        try:
            lines = instant.plan(intent, width, height, pointer=pointer)
            if not any(ln.startswith(("say ", "done ", "answer ")) for ln in lines):
                lines.append(f'done "instant {intent.kind}"')
            spec_safe = intent.kind in _SAFE_PARTIAL_KINDS
            return RouteResult(
                tier="tier1_instant",
                lines=lines,
                latency_ms=(time.perf_counter() - t0) * 1000,
                intent=intent.kind,
                speculative_safe=spec_safe,
            )
        except instant.InstantError:
            pass

    # Tier 2: Small local intent & slot model (optional local LLM + fast deterministic slot fallback)
    if small_model and small_model_url:
        llm_json = _try_small_local_llm(text, small_model_url, small_model)
        if isinstance(llm_json, dict) and llm_json.get("intent") != "complex":
            iname = str(llm_json.get("intent", ""))
            slots = {k: str(v) for k, v in llm_json.items() if k != "intent" and isinstance(v, str)}
            if lines := _slots_to_lines(iname, slots, active_cache):
                return RouteResult(
                    tier="tier2_small_model",
                    lines=lines,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    intent=iname,
                    slots=slots,
                    speculative_safe=(iname in {"open_target", "focus_window"}),
                )

    if extracted is not None:
        iname, slots = extracted
        if lines := _slots_to_lines(iname, slots, active_cache):
            return RouteResult(
                tier="tier2_small_model",
                lines=lines,
                latency_ms=(time.perf_counter() - t0) * 1000,
                intent=iname,
                slots=slots,
                speculative_safe=(iname == "web_search"),
            )

    # Tier 3: Escalate to multimodal vision planner
    return RouteResult(
        tier="tier3_planner",
        lines=[],
        latency_ms=(time.perf_counter() - t0) * 1000,
        intent="complex",
        speculative_safe=False,
    )


def allow_speculative_partial(partial_text: str, gate: SafetyGate | None = None) -> bool:
    """Permit partial-speech execution ONLY for harmless Safe reversible commands."""
    routed = route_command(partial_text)
    if not routed.speculative_safe or not routed.lines:
        return False
    from .commands import parse_line

    for line in routed.lines:
        try:
            cmd = parse_line(line)
        except Exception:
            return False
        if gate is not None:
            if gate.action_level(cmd, partial_text) != "safe":
                return False
            if gate.rule_check(cmd) is not None and gate.rule_check(cmd).action != "allow":
                return False
        else:
            if cmd.verb not in {"open", "scroll", "say", "done", "ask"}:
                return False
            if re.search(r"\b(pay|payment|delete|remove|send|post|install|uninstall|password|otp|firewall|defender)\b", line, re.I):
                return False
    return True
