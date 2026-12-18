"""Pure-ctypes Win32 window & UI element inspector (MIT-clean, zero external deps).

Uses OS window APIs first before resorting to screenshots or vision clicks.
All functions fail soft on non-Windows hosts or permission errors.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

from .ax import AXElement


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    rect: tuple[int, int, int, int]
    is_foreground: bool = False


def list_windows() -> list[WindowInfo]:
    """Enumerate visible titled top-level windows on Windows."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    fg = user32.GetForegroundWindow()
    results: list[WindowInfo] = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title in {"Program Manager", "Default IME", "MSCTFIME UI"}:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        results.append(
            WindowInfo(
                hwnd=int(hwnd),
                title=title,
                rect=(rect.left, rect.top, rect.right, rect.bottom),
                is_foreground=(int(hwnd) == int(fg)),
            )
        )
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return results


def focus_window(query: str, *, windows: list[WindowInfo] | None = None) -> WindowInfo | None:
    """Find an open window matching `query` and bring it to focus."""
    q = (query or "").strip().lower()
    if not q:
        return None
    wins = windows if windows is not None else list_windows()
    match: WindowInfo | None = None
    for w in wins:
        if q in w.title.lower():
            match = w
            break
    if match is None:
        return None
    if sys.platform == "win32" and windows is None:
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        if user32.IsIconic(match.hwnd):
            user32.ShowWindow(match.hwnd, SW_RESTORE)
        user32.SetForegroundWindow(match.hwnd)
    return match


def foreground_summary() -> str:
    """Short label of the active foreground window (for verification & context)."""
    if sys.platform != "win32":
        return ""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def win_element_chain(gx: float, gy: float) -> list[AXElement]:
    """Return a Win32 window/control hierarchy under global pixel (gx, gy)."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    pt = wintypes.POINT(int(gx), int(gy))
    hwnd = user32.WindowFromPoint(pt)
    if not hwnd:
        return []
    chain: list[AXElement] = []
    seen: set[int] = set()
    cur = hwnd
    for _ in range(3):
        if not cur or int(cur) in seen:
            break
        seen.add(int(cur))
        cls_buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(cur, cls_buf, 128)
        tlen = user32.GetWindowTextLengthW(cur)
        title = ""
        if tlen > 0:
            tbuf = ctypes.create_unicode_buffer(min(tlen + 1, 256))
            user32.GetWindowTextW(cur, tbuf, len(tbuf))
            title = tbuf.value.strip()
        rect = wintypes.RECT()
        user32.GetWindowRect(cur, ctypes.byref(rect))
        chain.append(
            AXElement(
                role=cls_buf.value or "Window",
                title=title,
                x=float(rect.left),
                y=float(rect.top),
                w=float(max(0, rect.right - rect.left)),
                h=float(max(0, rect.bottom - rect.top)),
            )
        )
        parent = user32.GetParent(cur)
        if not parent:
            break
        cur = parent
    return chain


_UIA_CONTROL_TO_AX: dict[int, str] = {
    50000: "AXButton",
    50002: "AXCheckBox",
    50003: "AXComboBox",
    50004: "AXTextField",
    50005: "AXLink",
    50006: "AXImage",
    50007: "AXRow",
    50011: "AXMenuItem",
    50013: "AXRadioButton",
    50015: "AXSlider",
    50016: "AXSlider",
    50019: "AXTab",
    50020: "AXStaticText",
    50024: "AXRow",
    50029: "AXCell",
    50030: "AXTextArea",
    50031: "AXMenuButton",
    50032: "AXWindow",
}

_UIA_INTERACTIVE_TYPES = frozenset({50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50015, 50016, 50019, 50024, 50029, 50031})


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> "_GUID":
        import uuid

        g = cls()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(s).bytes_le, 16)
        return g


class _VARUNION(ctypes.Union):
    _fields_ = [
        ("bstrVal", ctypes.c_void_p),
        ("boolVal", ctypes.c_short),
        ("lVal", ctypes.c_long),
        ("llVal", ctypes.c_longlong),
    ]


class _VARIANT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("wReserved1", ctypes.c_ushort),
        ("wReserved2", ctypes.c_ushort),
        ("wReserved3", ctypes.c_ushort),
        ("u", _VARUNION),
    ]


def _vcall(obj_ptr: ctypes.c_void_p, idx: int, restype, *argtypes):
    vt = ctypes.cast(ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vt[idx])
    return lambda *args: fn(obj_ptr, *args)


def _com_release(ptr: ctypes.c_void_p | None) -> None:
    if ptr and getattr(ptr, "value", None):
        try:
            _vcall(ptr, 2, ctypes.c_ulong)()
        except Exception:
            pass


def _map_rect_to_frame(
    x: int,
    y: int,
    w: int,
    h: int,
    frame_rect: tuple[int, int, int, int] | None,
    frame_size: tuple[int, int] | None,
) -> tuple[int, int, int, int]:
    if not frame_rect or not frame_size:
        return x, y, w, h
    rx0, ry0, rx1, ry1 = frame_rect
    rw = max(1, rx1 - rx0)
    rh = max(1, ry1 - ry0)
    fw, fh = max(1, frame_size[0]), max(1, frame_size[1])
    fx = round((x - rx0) * fw / rw)
    fy = round((y - ry0) * fh / rh)
    fww = max(1, round(w * fw / rw))
    fhh = max(1, round(h * fh / rh))
    return fx, fy, fww, fhh


class WinUIA:
    """Thread-safe on-demand pure-ctypes Microsoft UI Automation client."""

    CLSID_CUIAutomation = "{FF48DBA4-60EF-4201-AA87-54103EEF594E}"
    IID_IUIAutomation = "{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}"

    def _connect(self) -> tuple[ctypes.c_void_p, ctypes.c_void_p]:
        from ctypes import wintypes

        ole32 = ctypes.oledll.ole32
        try:
            ole32.CoInitializeEx(None, 0)  # MTA (ok if RPC_E_CHANGED_MODE)
        except OSError:
            pass
        clsid = _GUID.from_str(self.CLSID_CUIAutomation)
        iid = _GUID.from_str(self.IID_IUIAutomation)
        uia = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(uia))
        if hr != 0 or not uia:
            raise OSError(f"CUIAutomation init failed: {hr:#x}")
        walker = ctypes.c_void_p()
        hr_w = _vcall(uia, 14, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(walker))
        if hr_w != 0 or not walker:
            _com_release(uia)
            raise OSError(f"ControlViewWalker failed: {hr_w:#x}")
        return uia, walker

    def _read_prop_bool(self, elem: ctypes.c_void_p, prop_id: int, default: bool) -> bool:
        oleaut32 = ctypes.windll.oleaut32
        v = _VARIANT()
        try:
            hr = _vcall(elem, 10, ctypes.c_long, ctypes.c_int, ctypes.POINTER(_VARIANT))(prop_id, ctypes.byref(v))
            if hr == 0 and v.vt == 11:  # VT_BOOL
                return bool(v.boolVal != 0)
            return default
        finally:
            oleaut32.VariantClear(ctypes.byref(v))

    def _read_prop_bstr(self, elem: ctypes.c_void_p, prop_id: int) -> str:
        oleaut32 = ctypes.windll.oleaut32
        v = _VARIANT()
        try:
            hr = _vcall(elem, 10, ctypes.c_long, ctypes.c_int, ctypes.POINTER(_VARIANT))(prop_id, ctypes.byref(v))
            if hr == 0 and v.vt == 8 and v.bstrVal:  # VT_BSTR
                return " ".join(ctypes.wstring_at(v.bstrVal).split())[:180]
            return ""
        finally:
            oleaut32.VariantClear(ctypes.byref(v))

    def _read_element(self, elem: ctypes.c_void_p, under_password: bool) -> tuple[dict, bool]:
        from ctypes import wintypes

        oleaut32 = ctypes.windll.oleaut32
        ct = ctypes.c_int(0)
        _vcall(elem, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(ct))
        en = ctypes.c_int(0)
        _vcall(elem, 28, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctypes.byref(en))

        def _bstr(slot: int) -> str:
            p = ctypes.c_void_p()
            _vcall(elem, slot, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(p))
            if not p:
                return ""
            try:
                return " ".join(ctypes.wstring_at(p).split())[:180]
            finally:
                oleaut32.SysFreeString(p)

        name = _bstr(23)
        auto_id = _bstr(29)
        is_pw = self._read_prop_bool(elem, 30019, True)  # UIA_IsPasswordPropertyId
        is_off = self._read_prop_bool(elem, 30022, False)  # UIA_IsOffscreenPropertyId
        rect = wintypes.RECT()
        _vcall(elem, 43, ctypes.c_long, ctypes.POINTER(wintypes.RECT))(ctypes.byref(rect))
        w = max(0, int(rect.right - rect.left))
        h = max(0, int(rect.bottom - rect.top))
        secret = bool(under_password or is_pw)
        value = ""
        # Read plain text field values only when NOT password-related.
        if not secret and ct.value in {50003, 50004} and not is_off and w > 0 and h > 0:
            value = self._read_prop_bstr(elem, 30045)  # UIA_ValueValuePropertyId
        ax_role = _UIA_CONTROL_TO_AX.get(ct.value, "AXGroup")
        if secret and ct.value in {50004, 50030}:
            ax_role = "AXPasswordField"
        node = {
            "role": ax_role,
            "control_type": ct.value,
            "title": name,
            "label": name,
            "id": auto_id,
            "value": value,
            "enabled": bool(en.value != 0),
            "offscreen": is_off,
            "is_password": secret,
            "x": int(rect.left),
            "y": int(rect.top),
            "w": w,
            "h": h,
        }
        return node, secret

    def enumerate_elements(
        self,
        hwnd: int | None = None,
        *,
        max_nodes: int = 150,
        max_depth: int = 9,
        frame_rect: tuple[int, int, int, int] | None = None,
        frame_size: tuple[int, int] | None = None,
    ) -> list[dict]:
        """Collect visible UIA controls for `hwnd` (or the foreground window)."""
        if sys.platform != "win32":
            return []
        from ctypes import wintypes

        target_hwnd = int(hwnd or ctypes.windll.user32.GetForegroundWindow() or 0)
        if not target_hwnd:
            return []
        uia = walker = root = None
        results: list[dict] = []
        visited = 0
        try:
            uia, walker = self._connect()
            root = ctypes.c_void_p()
            hr = _vcall(uia, 6, ctypes.c_long, wintypes.HWND, ctypes.POINTER(ctypes.c_void_p))(
                target_hwnd, ctypes.byref(root)
            )
            if hr != 0 or not root:
                return []

            def walk(node_ptr: ctypes.c_void_p, depth: int, under_pw: bool) -> None:
                nonlocal visited
                if visited >= 600 or len(results) >= max_nodes:
                    return
                visited += 1
                info, secret = self._read_element(node_ptr, under_pw)
                useful = (
                    not info["offscreen"]
                    and not info["is_password"]
                    and info["w"] > 1
                    and info["h"] > 1
                    and (info["control_type"] in _UIA_INTERACTIVE_TYPES or bool(info["title"] or info["id"]))
                )
                if useful and depth > 0:
                    fx, fy, fw, fh = _map_rect_to_frame(
                        info["x"], info["y"], info["w"], info["h"], frame_rect, frame_size
                    )
                    if fw > 0 and fh > 0:
                        row = {
                            "num": len(results) + 1,
                            "role": info["role"],
                            "title": info["title"],
                            "label": info["label"],
                            "id": info["id"],
                            "value": info["value"],
                            "enabled": info["enabled"],
                            "x": fx,
                            "y": fy,
                            "w": fw,
                            "h": fh,
                            "screen_x": info["x"],
                            "screen_y": info["y"],
                            "screen_w": info["w"],
                            "screen_h": info["h"],
                            "hwnd": target_hwnd,
                        }
                        results.append(row)
                if depth >= max_depth:
                    return
                child = ctypes.c_void_p()
                hr_c = _vcall(walker, 4, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                    node_ptr, ctypes.byref(child)
                )
                cur = child if hr_c == 0 and child else None
                while cur:
                    walk(cur, depth + 1, secret)
                    nxt = ctypes.c_void_p()
                    hr_n = _vcall(walker, 6, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                        cur, ctypes.byref(nxt)
                    )
                    _com_release(cur)
                    if visited >= 600 or len(results) >= max_nodes:
                        if hr_n == 0 and nxt:
                            _com_release(nxt)
                        break
                    cur = nxt if hr_n == 0 and nxt else None

            walk(root, 0, False)
            return results
        except Exception:
            return results
        finally:
            _com_release(root)
            _com_release(walker)
            _com_release(uia)

    def invoke_at_point(self, gx: int, gy: int) -> tuple[bool, str]:
        """Try UIA Invoke/Toggle/SelectionItem/ExpandCollapse at global pixel (gx, gy)."""
        if sys.platform != "win32":
            return False, "windows_only"
        from ctypes import wintypes

        uia = elem = None
        try:
            uia, walker = self._connect()
            _com_release(walker)
            elem = ctypes.c_void_p()
            pt = wintypes.POINT(int(gx), int(gy))
            hr = _vcall(uia, 7, ctypes.c_long, wintypes.POINT, ctypes.POINTER(ctypes.c_void_p))(pt, ctypes.byref(elem))
            if hr != 0 or not elem:
                return False, "no_element"
            if self._read_prop_bool(elem, 30019, True):
                return False, "refused_password_field"
            # Pattern IDs: Invoke=10000, SelectionItem=10010, ExpandCollapse=10005, Toggle=10015
            for pid_val, slot, label in (
                (10000, 3, "invoke"),
                (10015, 3, "toggle"),
                (10010, 3, "select"),
                (10005, 3, "expand"),
            ):
                pat = ctypes.c_void_p()
                hr_p = _vcall(elem, 16, ctypes.c_long, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
                    pid_val, ctypes.byref(pat)
                )
                if hr_p == 0 and pat:
                    try:
                        hr_act = _vcall(pat, slot, ctypes.c_long)()
                        if hr_act == 0:
                            return True, f"uia:{label}"
                    finally:
                        _com_release(pat)
            return False, "no_invoke_pattern"
        except Exception as exc:
            return False, f"uia_error:{exc}"
        finally:
            _com_release(elem)
            _com_release(uia)


GLOBAL_WIN_UIA = WinUIA()


def enumerate_elements(
    hwnd: int | None = None,
    *,
    max_nodes: int = 150,
    max_depth: int = 9,
    frame_rect: tuple[int, int, int, int] | None = None,
    frame_size: tuple[int, int] | None = None,
) -> list[dict]:
    """Enumerate visible non-password UIA controls on Windows."""
    return GLOBAL_WIN_UIA.enumerate_elements(
        hwnd,
        max_nodes=max_nodes,
        max_depth=max_depth,
        frame_rect=frame_rect,
        frame_size=frame_size,
    )


def post_window_click(hwnd: int, gx: int, gy: int, *, button: str = "left", double: bool = False) -> tuple[bool, str]:
    """Background click on `hwnd` at global screen (gx, gy) without moving physical cursor."""
    if sys.platform != "win32":
        return False, "windows_only"
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    if not hwnd or not user32.IsWindow(int(hwnd)):
        return False, "invalid_window"
    pt = wintypes.POINT(int(gx), int(gy))
    target = user32.WindowFromPoint(pt)
    if target and user32.IsWindow(target):
        # Use child control under point only if owned by target hwnd's root or pid.
        pid_a, pid_b = wintypes.DWORD(), wintypes.DWORD()
        user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid_a))
        user32.GetWindowThreadProcessId(int(target), ctypes.byref(pid_b))
        if pid_a.value != pid_b.value:
            target = int(hwnd)
    else:
        target = int(hwnd)
    if not user32.ScreenToClient(target, ctypes.byref(pt)):
        return False, "screen_to_client_failed"
    lparam = (int(pt.y) << 16) | (int(pt.x) & 0xFFFF)
    msgs = {
        "left": (0x0201, 0x0202, 0x0001, 0x0203),
        "right": (0x0204, 0x0205, 0x0002, 0x0206),
        "middle": (0x0207, 0x0208, 0x0010, 0x0209),
    }.get(button, (0x0201, 0x0202, 0x0001, 0x0203))
    down_msg, up_msg, wparam, dbl_msg = msgs
    user32.PostMessageW(target, 0x0200, 0, lparam)  # WM_MOUSEMOVE
    user32.PostMessageW(target, down_msg, wparam, lparam)
    user32.PostMessageW(target, up_msg, 0, lparam)
    if double:
        user32.PostMessageW(target, dbl_msg, wparam, lparam)
        user32.PostMessageW(target, up_msg, 0, lparam)
    return True, "postmessage"


def post_window_text(hwnd: int, text: str) -> tuple[bool, str]:
    """Post UTF-16 WM_CHAR messages to `hwnd` without stealing OS focus."""
    if sys.platform != "win32":
        return False, "windows_only"
    user32 = ctypes.windll.user32
    if not hwnd or not user32.IsWindow(int(hwnd)):
        return False, "invalid_window"
    for ch in text or "":
        if ch in ("\n", "\r"):
            user32.PostMessageW(int(hwnd), 0x0100, 0x0D, 0)  # WM_KEYDOWN VK_RETURN
            user32.PostMessageW(int(hwnd), 0x0101, 0x0D, 0)
            continue
        units = ch.encode("utf-16-le")
        for i in range(0, len(units), 2):
            code_unit = units[i] | (units[i + 1] << 8)
            user32.PostMessageW(int(hwnd), 0x0102, code_unit, 1)  # WM_CHAR
    return True, "postmessage"


def post_window_scroll(hwnd: int, gx: int, gy: int, *, dx: int = 0, dy: int = 0) -> tuple[bool, str]:
    """Post WM_MOUSEWHEEL / WM_MOUSEHWHEEL to `hwnd` at global pixel (gx, gy)."""
    if sys.platform != "win32":
        return False, "windows_only"
    user32 = ctypes.windll.user32
    if not hwnd or not user32.IsWindow(int(hwnd)):
        return False, "invalid_window"
    lparam = (int(gy) << 16) | (int(gx) & 0xFFFF)
    if dy:
        delta = int(dy) * 120
        user32.PostMessageW(int(hwnd), 0x020A, (delta & 0xFFFF) << 16, lparam)
    if dx:
        delta = -int(dx) * 120
        user32.PostMessageW(int(hwnd), 0x020E, (delta & 0xFFFF) << 16, lparam)
    return True, "postmessage"
