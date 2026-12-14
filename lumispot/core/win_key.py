"""Detect a lone tap of the Windows key via a low-level keyboard hook."""

import ctypes
from ctypes import wintypes

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
VK_LWIN = 0x5B
VK_RWIN = 0x5C
WH_KEYBOARD_LL = 13
TAP_TIMEOUT_MS = 500
_DOWN_EVENTS = (WM_KEYDOWN, WM_SYSKEYDOWN)
_KEY_EVENTS = (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class WinTapDetector:
    """Pure state machine: decides when a Win press is a clean, lone tap."""

    def __init__(self, timeout_ms: int = TAP_TIMEOUT_MS):
        self._timeout = timeout_ms
        self._win_down_at: int | None = None
        self._clean = False

    def feed(self, vk: int, is_down: bool, now_ms: int) -> tuple[bool, bool]:
        """Process one key event. Returns (toggle, swallow)."""
        is_win = vk in (VK_LWIN, VK_RWIN)
        if is_win and is_down:
            if self._win_down_at is None:  # ignore auto-repeat
                self._win_down_at = now_ms
                self._clean = True
            return False, False
        if is_win and not is_down:
            was_tap = (
                self._win_down_at is not None
                and self._clean
                and now_ms - self._win_down_at <= self._timeout
            )
            self._win_down_at = None
            self._clean = False
            # Swallow the release so the Start menu does not open on a tap.
            return was_tap, was_tap
        if self._win_down_at is not None:
            self._clean = False  # another key joined: it's a chord, not a tap
        return False, False


class WinKeyTapWatcher:
    """Installs a WH_KEYBOARD_LL hook and calls `on_tap` on a lone Win tap."""

    def __init__(self, on_tap):
        self._on_tap = on_tap
        self._detector = WinTapDetector()
        self._hook = None
        self._proc = None

    def start(self) -> bool:
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
        except (AttributeError, OSError):
            return False

        proc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
        )
        self._proc = proc_type(self._callback)

        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            proc_type,
            wintypes.HINSTANCE,
            wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]

        self._hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL,
            self._proc,
            kernel32.GetModuleHandleW(None),
            0,
        )
        return bool(self._hook)

    def stop(self) -> None:
        if self._hook:
            ctypes.windll.user32.UnhookWindowsHookEx(self._hook)
            self._hook = None

    def _callback(self, n_code, w_param, l_param):
        if n_code == 0 and w_param in _KEY_EVENTS:
            info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            is_down = w_param in _DOWN_EVENTS
            toggle, swallow = self._detector.feed(info.vkCode, is_down, info.time)
            if toggle:
                self._on_tap()
            if swallow:
                return 1
        return ctypes.windll.user32.CallNextHookEx(self._hook, n_code, w_param, l_param)
