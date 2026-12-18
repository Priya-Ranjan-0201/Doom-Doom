"""Unit and safety tests for clean-room multi-app workflows and auth handoff detection."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from doom.sysctrl import detect_auth_prompt
from doom.workflows import (
    apply_folder_organization,
    build_cafe_website,
    build_platformer_game,
    plan_folder_organization,
    tradingview_chart_url,
    write_csv_report,
)


def test_build_cafe_website_safe_and_escaped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("doom.workflows.is_safe_user_path", lambda p: Path(p).resolve().is_relative_to(tmp_path.resolve()))
    site = build_cafe_website(tmp_path / "cafe-site", brand="Roast <script> & Co")
    assert site.exists()
    html = site.read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "DOOM DOOM" in html
    assert "skydive" not in html.lower()
    # Second write creates backup
    site2 = build_cafe_website(tmp_path / "cafe-site", brand="Roast & Co")
    assert site2 == site
    assert "Roast & Co" in site2.read_text(encoding="utf-8")


def test_build_platformer_game(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("doom.workflows.is_safe_user_path", lambda p: Path(p).resolve().is_relative_to(tmp_path.resolve()))
    game = build_platformer_game(tmp_path / "game")
    assert game.exists()
    html = game.read_text(encoding="utf-8")
    assert "<canvas" in html
    assert "requestAnimationFrame" in html
    assert "DOOM DOOM" in html


def test_write_csv_report_utf8_bom(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("doom.workflows.is_safe_user_path", lambda p: Path(p).resolve().is_relative_to(tmp_path.resolve()))
    out = tmp_path / "reports" / "laptops.csv"
    write_csv_report(
        [{"model": "Zenbook", "price_inr": 74990}, {"model": "IdeaPad", "price_inr": 62990}],
        out,
    )
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8-SIG for Excel
    text = out.read_text(encoding="utf-8-sig")
    assert "Zenbook,74990" in text

    empty = tmp_path / "reports" / "empty.csv"
    write_csv_report([], empty)
    assert "item,notes" in empty.read_text(encoding="utf-8-sig")


def test_folder_organization_plan_apply_and_undo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("doom.workflows.is_safe_user_path", lambda p: Path(p).resolve().is_relative_to(tmp_path.resolve()))
    (tmp_path / "photo.png").write_bytes(b"img")
    (tmp_path / "invoice.pdf").write_bytes(b"pdf")
    (tmp_path / "notes.unknown").write_text("keep", encoding="utf-8")

    moves = plan_folder_organization(tmp_path)
    names = sorted((s.name, d.parent.name) for s, d in moves)
    assert names == [("invoice.pdf", "Documents"), ("photo.png", "Images")]

    undo = apply_folder_organization(tmp_path)
    assert len(undo) == 2
    assert (tmp_path / "Images" / "photo.png").exists()
    assert (tmp_path / "Documents" / "invoice.pdf").exists()
    assert (tmp_path / "notes.unknown").exists()

    # Roll back via undo records
    for rec in reversed(undo):
        shutil.move(rec["src"], rec["dst"])
    assert (tmp_path / "photo.png").exists()
    assert (tmp_path / "invoice.pdf").exists()


def test_workflows_refuse_unsafe_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("doom.workflows.is_safe_user_path", lambda _p: False)
    with pytest.raises(ValueError, match="refused unsafe"):
        build_cafe_website(Path("C:/Windows/System32/cafe"))
    with pytest.raises(ValueError, match="refused unsafe"):
        build_platformer_game(Path("C:/Windows/System32/game"))
    with pytest.raises(ValueError, match="refused unsafe"):
        write_csv_report([{"a": 1}], Path("C:/Windows/System32/out.csv"))
    with pytest.raises(ValueError, match="refused unsafe"):
        plan_folder_organization(Path("C:/Windows/System32"))


def test_tradingview_chart_url_sanitizes_symbol() -> None:
    assert tradingview_chart_url("btcusd") == "https://www.tradingview.com/chart/?symbol=BTCUSD"
    assert tradingview_chart_url("nse:nifty") == "https://www.tradingview.com/chart/?symbol=NSE%3ANIFTY"
    assert "script" not in tradingview_chart_url("<script>").lower()
    assert tradingview_chart_url("!!!") == "https://www.tradingview.com/chart/?symbol=BTCUSD"


@pytest.mark.parametrize(
    "text",
    [
        "Please scan the QR code to link WhatsApp Web.",
        "Sign in to continue to TradingView.",
        "Enter your 2FA verification code.",
        "Click Allow access to grant permission.",
    ],
)
def test_detect_auth_prompt_matches(text: str) -> None:
    msg = detect_auth_prompt(text)
    assert msg is not None
    assert "Manual action needed" in msg


def test_detect_auth_prompt_ignores_normal_text() -> None:
    assert detect_auth_prompt("Opened Notepad and saved your note.") is None
    assert detect_auth_prompt("") is None


def test_gui_exposes_video_parity_hooks() -> None:
    from doom.gui import DoomDesktopApp

    assert hasattr(DoomDesktopApp, "_set_pill_step")
    assert hasattr(DoomDesktopApp, "_handle_video_parity_workflow")
    assert hasattr(DoomDesktopApp, "_open_path_preview")
