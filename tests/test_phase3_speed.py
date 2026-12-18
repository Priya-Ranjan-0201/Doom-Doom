"""Phase 3 Speed tests: AppCache, Win32 UIA window list/focus, 3-tier router, speculative partials."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from doom.act.uia_win import WindowInfo, focus_window, win_element_chain
from doom.cache import AppCache, CachedTarget
from doom.route import allow_speculative_partial, extract_intent_slots, route_command


def test_app_cache_seed_save_and_resolve(tmp_path):
    cache_file = tmp_path / "app_cache.json"
    c = AppCache(cache_path=cache_file)
    c.seed(
        [
            CachedTarget(name="Visual Studio Code", kind="app", path=r"C:\Apps\Code.exe"),
            CachedTarget(name="downloads", kind="folder", path=str(tmp_path)),
        ]
    )
    hit = c.resolve("visual studio")
    assert hit is not None and hit.path.endswith("Code.exe")
    dl = c.resolve("Downloads")
    assert dl is not None and dl.kind == "folder"

    c._save_disk(c._entries)
    reloaded = AppCache(cache_path=cache_file)
    assert reloaded.count() == 2
    assert reloaded.resolve("code") is not None


def test_route_tier1_instant_and_cache(tmp_path):
    from doom.commands import parse_line

    c = AppCache(cache_path=tmp_path / "c.json")
    c.seed(
        [
            CachedTarget(name="Notepad Plus", kind="app", path=r"C:\Apps\notepad++.exe"),
            CachedTarget(name="Antigravity", kind="app", path=r"C:\Apps\Antigravity.exe"),
        ]
    )

    r1 = route_command("open YouTube", cache=c)
    assert r1.tier == "tier1_instant"
    assert r1.speculative_safe is True
    assert r1.latency_ms < 50.0

    r_cache = route_command("open notepad plus", cache=c)
    assert r_cache.tier == "tier1_cache"
    assert r_cache.speculative_safe is True
    assert r_cache.slots["path"].endswith("notepad++.exe")
    assert any("Notepad Plus" in ln for ln in r_cache.lines)
    # Every generated line MUST pass parse_line without open_scheme_refused
    for ln in r_cache.lines:
        assert not hasattr(parse_line(ln), "reason"), f"line refused: {ln}"

    # Fuzzy & spaceless matching for misheard STT names ("sntigravity" / "anti-gravity")
    r_fuzzy = route_command("open sntigravity", cache=c)
    assert r_fuzzy.tier == "tier1_cache"
    assert r_fuzzy.slots["path"].endswith("Antigravity.exe")

    r_hinglish = route_command("notepad plus kholo", cache=c)
    assert r_hinglish.tier == "tier1_cache"
    assert any("Notepad Plus" in ln for ln in r_hinglish.lines)

    r_hello = route_command("Hello DOOM DOOM.", cache=c)
    assert r_hello.tier == "tier1_instant" and r_hello.intent == "say"


def test_route_tier2_slots_and_tier3_escalation(tmp_path):
    c = AppCache(cache_path=tmp_path / "c.json")
    slots = extract_intent_slots("python asyncio tutorial search karo")
    assert slots == ("web_search", {"query": "python asyncio tutorial"})

    r2 = route_command("search for python asyncio tutorial", cache=c)
    assert r2.tier == "tier2_small_model"
    assert r2.intent == "web_search"
    assert any("google.com/search?q=python+asyncio+tutorial" in ln for ln in r2.lines)

    r3 = route_command("read the highlighted table cell and email the manager", cache=c)
    assert r3.tier == "tier3_planner"
    assert r3.lines == []
    assert r3.speculative_safe is False


def test_speculative_partial_blocks_mutating_or_dangerous():
    assert allow_speculative_partial("scroll down") is True
    assert allow_speculative_partial("open YouTube") is True
    assert allow_speculative_partial("what time is it") is True
    assert allow_speculative_partial("delete all files on desktop") is False
    assert allow_speculative_partial("pay 500 rupees now") is False
    assert allow_speculative_partial("send email to boss") is False


def test_uia_win_focus_and_chain_safe():
    wins = [
        WindowInfo(hwnd=101, title="DOOM DOOM — Talk. It Clicks", rect=(0, 0, 800, 600), is_foreground=False),
        WindowInfo(hwnd=202, title="YouTube - Google Chrome", rect=(10, 10, 1280, 720), is_foreground=True),
    ]
    matched = focus_window("chrome", windows=wins)
    assert matched is not None and matched.hwnd == 202
    assert focus_window("nonexistent-app", windows=wins) is None
    if sys.platform == "win32":
        chain = win_element_chain(100.0, 100.0)
        assert isinstance(chain, list)
    else:
        assert win_element_chain(100.0, 100.0) == []


def test_devanagari_hindi_routes_at_tier1_while_preserving_literal_typing(tmp_path):
    from doom import instant

    c = AppCache(cache_path=tmp_path / "c.json")
    r_yt = route_command("यूट्यूब खोलो", cache=c)
    assert r_yt.tier == "tier1_instant"
    assert any("youtube.com" in ln for ln in r_yt.lines)

    r_scroll = route_command("नीचे स्क्रॉल करो", cache=c)
    assert r_scroll.tier == "tier1_instant"
    assert any(ln.startswith("scroll ") for ln in r_scroll.lines)

    r_vol = route_command("आवाज बढ़ाओ", cache=c)
    assert r_vol.tier == "tier1_instant"
    assert any("volumeup" in ln for ln in r_vol.lines)

    # Literal quoted typing must never rewrite Devanagari characters
    lit = instant.match('type "नमस्ते दुनिया"')
    assert lit is not None and lit.kind == "type" and lit.text == "नमस्ते दुनिया"
