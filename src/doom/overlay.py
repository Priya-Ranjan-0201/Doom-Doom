"""Click-through transparent Windows overlay for pointer rings and `draw.py` annotations."""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Any

_DRAW_COLOR_HEX: dict[str, str] = {
    "red": "#DC2626",
    "orange": "#FF6233",
    "coral": "#FF6233",
    "yellow": "#EAB308",
    "green": "#16A34A",
    "mint": "#10B981",
    "teal": "#0D9488",
    "cyan": "#06B6D4",
    "blue": "#2563EB",
    "indigo": "#4F46E5",
    "purple": "#7C3AED",
    "pink": "#DB2777",
    "white": "#FCFBF8",
    "black": "#071A31",
    "navy": "#071A31",
    "gray": "#64748B",
}


def resolve_draw_color(name: str | None, default: str = "#FF6233") -> str:
    if not name:
        return default
    raw = str(name).strip().lower()
    if raw in _DRAW_COLOR_HEX:
        return _DRAW_COLOR_HEX[raw]
    if raw.startswith("#") and len(raw) in (7, 9):
        return raw[:7]
    return default


class PointerOverlay:
    """Briefly displays a non-blocking target ring at (x, y)."""

    def __init__(self, duration_ms: int = 650) -> None:
        self.duration_ms = duration_ms
        self._lock = threading.Lock()

    def show_target(self, x: float, y: float, label: str = "DOOM") -> None:
        if sys.platform != "win32" or os.environ.get("DOOM_NO_OVERLAY_WINDOW") == "1":
            return
        threading.Thread(target=self._draw_once, args=(int(x), int(y), label), daemon=True).start()

    def _draw_once(self, x: int, y: int, label: str) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            import ctypes
            import tkinter as tk

            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            transparent = "#010203"
            root.configure(bg=transparent)
            try:
                root.attributes("-transparentcolor", transparent)
            except Exception:
                pass
            size = 64
            left = max(0, x - size // 2)
            top = max(0, y - size // 2)
            root.geometry(f"{size}x{size}+{left}+{top}")

            # Click-through WS_EX_LAYERED | WS_EX_TRANSPARENT so DOOM DOOM clicks pass cleanly
            try:
                hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
                GWL_EXSTYLE = -20
                WS_EX_LAYERED = 0x00080000
                WS_EX_TRANSPARENT = 0x00000020
                cur = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, cur | WS_EX_LAYERED | WS_EX_TRANSPARENT)
            except Exception:
                pass

            canvas = tk.Canvas(root, width=size, height=size, bg=transparent, highlightthickness=0)
            canvas.pack()
            outer = canvas.create_oval(6, 6, size - 6, size - 6, outline="#FF6233", width=3)
            mid = canvas.create_oval(16, 16, size - 16, size - 16, outline="#FF8F61", width=2)
            canvas.create_oval(size // 2 - 4, size // 2 - 4, size // 2 + 4, size // 2 + 4, fill="#FF6233", outline="")

            step = {"i": 0}

            def _pulse() -> None:
                step["i"] += 1
                pad = (step["i"] % 4) * 2
                canvas.coords(outer, 4 + pad, 4 + pad, size - 4 - pad, size - 4 - pad)
                canvas.coords(mid, 14 + pad // 2, 14 + pad // 2, size - 14 - pad // 2, size - 14 - pad // 2)
                root.after(95, _pulse)

            root.after(60, _pulse)
            root.after(self.duration_ms, root.destroy)
            root.mainloop()
        except Exception:
            time.sleep(0.01)
        finally:
            self._lock.release()


class ScreenAnnotationOverlay:
    """Click-through transparent annotation layer rendering `draw.py` shapes on Windows.

    Supports: box, highlight, circle, ellipse, line, arrow, stroke, pen, marker,
    step badges, label tags, callout cards, answer cards, erase @id, and clear.
    State is tracked deterministically in `active_shapes()` for fast verification.
    """

    def __init__(self, default_ttl_ms: int = 4500) -> None:
        self.default_ttl_ms = default_ttl_ms
        self._lock = threading.Lock()
        self._shapes: list[dict[str, Any]] = []
        self._dirty = False
        self._thread: threading.Thread | None = None
        self._stop = False

    def _prune_locked(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        kept = [s for s in self._shapes if s.get("expires_at") is None or s["expires_at"] > ts]
        if len(kept) != len(self._shapes):
            self._shapes = kept
            self._dirty = True

    def active_shapes(self) -> list[dict[str, Any]]:
        with self._lock:
            self._prune_locked()
            return [dict(s) for s in self._shapes]

    def clear(self) -> None:
        with self._lock:
            self._shapes.clear()
            self._dirty = True

    def erase(self, shape_id: str | None = None, rect: tuple[int, int, int, int] | None = None) -> None:
        with self._lock:
            if shape_id:
                self._shapes = [s for s in self._shapes if s.get("id") != shape_id]
            elif rect:
                rx, ry, rw, rh = rect
                rx1, ry1 = rx + rw, ry + rh
                kept = []
                for s in self._shapes:
                    sx = float(s.get("x", s.get("x1", -1e6)))
                    sy = float(s.get("y", s.get("y1", -1e6)))
                    if rx <= sx <= rx1 and ry <= sy <= ry1:
                        continue
                    kept.append(s)
                self._shapes = kept
            self._dirty = True

    def add_shape(self, verb: str, args: dict[str, Any], *, ttl_ms: int | None = None) -> None:
        from .draw import base_verb

        v = base_verb(verb)
        if v == "clear":
            self.clear()
            return
        if v == "erase":
            if "id" in args:
                self.erase(shape_id=str(args["id"]))
            elif all(k in args for k in ("x", "y", "w", "h")):
                self.erase(rect=(int(args["x"]), int(args["y"]), int(args["w"]), int(args["h"])))
            return

        now = time.monotonic()
        keep = bool(args.get("keep"))
        ttl = self.default_ttl_ms if ttl_ms is None else ttl_ms
        if v == "answer" and ttl_ms is None:
            ttl = 8500
        entry = dict(args)
        entry["verb"] = v
        entry["color"] = resolve_draw_color(args.get("color"))
        entry["expires_at"] = None if keep else (now + max(250, ttl) / 1000.0)
        with self._lock:
            self._prune_locked(now)
            if "id" in entry and entry["id"]:
                self._shapes = [s for s in self._shapes if s.get("id") != entry["id"]]
            self._shapes.append(entry)
            if len(self._shapes) > 24:
                self._shapes = self._shapes[-24:]
            self._dirty = True
        self._ensure_window()

    def apply_line(
        self,
        raw_line: str,
        *,
        frame_width: int | None = None,
        frame_height: int | None = None,
        screen_origin: tuple[int, int] = (0, 0),
        scale_xy: tuple[float, float] = (1.0, 1.0),
        ttl_ms: int | None = None,
    ) -> bool:
        from .commands import Command, parse_line
        from .draw import ALL_DRAW_VERBS

        cmd = parse_line(raw_line, width=frame_width, height=frame_height)
        if not isinstance(cmd, Command) or cmd.verb not in ALL_DRAW_VERBS:
            return False
        args = dict(cmd.args)
        ox, oy = screen_origin
        sx, sy = scale_xy
        if sx != 1.0 or sy != 1.0 or ox != 0 or oy != 0:
            for kx, ky in (("x", "y"), ("x1", "y1"), ("x2", "y2")):
                if kx in args:
                    args[kx] = round(ox + args[kx] * sx)
                    args[ky] = round(oy + args[ky] * sy)
            if "w" in args:
                args["w"] = max(2, round(args["w"] * sx))
                args["h"] = max(2, round(args["h"] * sy))
            if "r" in args:
                args["r"] = max(4, round(args["r"] * ((sx + sy) / 2.0)))
            if "pts" in args:
                args["pts"] = [[round(ox + px * sx), round(oy + py * sy)] for px, py in args["pts"]]
            if "moves" in args:
                args["moves"] = [[round(dx * sx), round(dy * sy)] for dx, dy in args["moves"]]
        self.add_shape(cmd.verb, args, ttl_ms=ttl_ms)
        return True

    def _ensure_window(self) -> None:
        if sys.platform != "win32" or os.environ.get("DOOM_NO_OVERLAY_WINDOW") == "1":
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop = False
            self._thread = threading.Thread(target=self._run_loop, name="doom-annotation-overlay", daemon=True)
            self._thread.start()

    def _run_loop(self) -> None:
        try:
            import ctypes
            import tkinter as tk

            user32 = ctypes.windll.user32
            sw = int(user32.GetSystemMetrics(0) or 1920)
            sh = int(user32.GetSystemMetrics(1) or 1080)
            transparent = "#010203"

            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.configure(bg=transparent)
            try:
                root.attributes("-transparentcolor", transparent)
            except Exception:
                pass
            root.geometry(f"{sw}x{sh}+0+0")
            try:
                hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
                GWL_EXSTYLE = -20
                WS_EX_LAYERED = 0x00080000
                WS_EX_TRANSPARENT = 0x00000020
                WS_EX_TOOLWINDOW = 0x00000080
                WS_EX_NOACTIVATE = 0x08000000
                cur = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                user32.SetWindowLongW(
                    hwnd,
                    GWL_EXSTYLE,
                    cur | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                )
            except Exception:
                pass

            canvas = tk.Canvas(root, width=sw, height=sh, bg=transparent, highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            visible = False

            def tick() -> None:
                nonlocal visible
                if self._stop:
                    root.destroy()
                    return
                with self._lock:
                    self._prune_locked()
                    dirty = self._dirty
                    self._dirty = False
                    shapes = list(self._shapes)
                if not shapes:
                    if visible:
                        canvas.delete("all")
                        root.withdraw()
                        visible = False
                    root.after(90, tick)
                    return
                if not visible:
                    root.deiconify()
                    root.attributes("-topmost", True)
                    visible = True
                    dirty = True
                if dirty:
                    self._paint(canvas, shapes, sw, sh)
                root.after(50, tick)

            root.after(20, tick)
            root.mainloop()
        except Exception:
            pass

    def _paint(self, canvas, shapes: list[dict[str, Any]], sw: int, sh: int) -> None:
        canvas.delete("all")
        for s in shapes:
            v = s["verb"]
            col = s.get("color", "#FF6233")
            lw = int(s.get("width") or 3)
            lbl = s.get("label") or ""
            txt = s.get("text") or ""
            if v in {"box", "highlight"}:
                x, y, w, h = int(s["x"]), int(s["y"]), int(s["w"]), int(s["h"])
                canvas.create_rectangle(x, y, x + w, y + h, outline=col, width=lw)
                if lbl:
                    self._draw_pill(canvas, x, max(4, y - 24), lbl, "#071A31", "#FCFBF8", col)
            elif v == "circle":
                x, y, r = int(s["x"]), int(s["y"]), int(s["r"])
                canvas.create_oval(x - r, y - r, x + r, y + r, outline=col, width=lw)
                if lbl:
                    self._draw_pill(canvas, x - r, max(4, y - r - 24), lbl, "#071A31", "#FCFBF8", col)
            elif v == "ellipse":
                x, y, w, h = int(s["x"]), int(s["y"]), int(s["w"]), int(s["h"])
                canvas.create_oval(x, y, x + w, y + h, outline=col, width=lw)
                if lbl:
                    self._draw_pill(canvas, x, max(4, y - 24), lbl, "#071A31", "#FCFBF8", col)
            elif v in {"line", "arrow"}:
                x1, y1, x2, y2 = int(s["x1"]), int(s["y1"]), int(s["x2"]), int(s["y2"])
                arrow_opt = "last" if v == "arrow" else None
                canvas.create_line(x1, y1, x2, y2, fill=col, width=max(2, lw), arrow=arrow_opt, arrowshape=(14, 18, 6))
                if lbl:
                    self._draw_pill(canvas, (x1 + x2) // 2, (y1 + y2) // 2 - 22, lbl, "#071A31", "#FCFBF8", col)
            elif v == "stroke":
                pts = s.get("pts") or []
                flat = [coord for p in pts for coord in p]
                if len(flat) >= 4:
                    canvas.create_line(*flat, fill=col, width=max(2, lw), smooth=True, capstyle="round")
            elif v in {"pen", "marker"}:
                x, y = int(s["x"]), int(s["y"])
                coords = [x, y]
                for dx, dy in s.get("moves") or []:
                    x += int(dx)
                    y += int(dy)
                    coords.extend([x, y])
                width_eff = max(8, lw * 3) if v == "marker" else max(2, lw)
                if len(coords) >= 4:
                    canvas.create_line(*coords, fill=col, width=width_eff, capstyle="round")
            elif v == "step":
                x, y, n = int(s["x"]), int(s["y"]), int(s["n"])
                r = 14
                canvas.create_oval(x - r, y - r, x + r, y + r, fill=col, outline="#FCFBF8", width=2)
                canvas.create_text(x, y, text=str(n), fill="#FCFBF8", font=("Segoe UI", 10, "bold"))
                if lbl:
                    self._draw_pill(canvas, x + r + 8, y - 12, lbl, "#071A31", "#FCFBF8", col)
            elif v in {"label", "text"}:
                x, y = int(s["x"]), int(s["y"])
                self._draw_pill(canvas, x, y, txt or lbl, "#071A31", "#FCFBF8", col)
            elif v in {"card", "answer"}:
                body = txt or lbl
                x = int(s.get("x", max(40, sw // 2 - 230)))
                y = int(s.get("y", 96))
                self._draw_card(canvas, min(sw - 480, max(20, x)), min(sh - 200, max(20, y)), body, col)

    def _draw_pill(self, canvas, x: int, y: int, text: str, bg: str, fg: str, border: str) -> None:
        w = max(60, min(360, len(text) * 8 + 20))
        h = 26
        canvas.create_rectangle(x, y, x + w, y + h, fill=bg, outline=border, width=2)
        canvas.create_text(x + 10, y + h // 2, text=text[:48], anchor="w", fill=fg, font=("Segoe UI Semibold", 9))

    def _draw_card(self, canvas, x: int, y: int, text: str, accent: str) -> None:
        lines = (text or "").replace("\\n", "\n").splitlines()[:8]
        w = max(240, min(460, max((len(l) for l in lines), default=16) * 8 + 28))
        h = max(48, len(lines) * 20 + 24)
        canvas.create_rectangle(x, y, x + w, y + h, fill="#FCFBF8", outline="#071A31", width=2)
        canvas.create_rectangle(x, y, x + 5, y + h, fill=accent, outline="")
        canvas.create_text(
            x + 16,
            y + 12,
            text="\n".join(lines),
            anchor="nw",
            width=w - 28,
            fill="#071A31",
            font=("Segoe UI", 10),
        )


GLOBAL_POINTER_OVERLAY = PointerOverlay()
GLOBAL_ANNOTATION_OVERLAY = ScreenAnnotationOverlay()
