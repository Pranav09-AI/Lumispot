"""Detect a lone tap of the Windows key via a low-level keyboard hook.

How it works:
- The Win keydown is swallowed while we wait to see what the user does.
- Released quickly with no other key -> it was a tap: open Lumispot
  (the shell never saw the key, so the Start menu stays closed).
- Another key pressed meanwhile -> it was a chord (Win+E, Win+L...):
  we hand the shell its Win keydown and let the chord proceed normally.
- Held longer than TAP_TIMEOUT_MS -> we hand the shell the Win keydown
  so the Start menu opens as usual on release.

This design never leaves the shell thinking Win is stuck down, which
would otherwise turn later keystrokes into Win chords (e.g. Win+C
opening Copilot).
"""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer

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

LLKHF_INJECTED = 0x10
INPUT_KEYBOARD = 1


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", _INPUTUNION),
    ]


def _send_win_keydown(vk: int) -> None:
    """Inject a Win keydown so the shell can process a chord or the menu."""
    event = INPUT()
    event.type = INPUT_KEYBOARD
    event.ki = KEYBDINPUT(vk, 0, 0, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))


class WinKeyTapWatcher(QObject):
    """Installs a WH_KEYBOARD_LL hook and calls `on_tap` on a lone Win tap."""

    def __init__(self, on_tap, parent=None):
        super().__init__(parent)
        self._on_tap = on_tap
        self._hook = None
        self._proc = None
        self._pending: tuple[int, bool] = (0, False)  # (vk, handed to shell)
        self._inject = _send_win_keydown  # replaceable in tests
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(TAP_TIMEOUT_MS)
        self._timer.timeout.connect(self._on_timeout)

    # -- hook lifecycle -----------------------------------------------------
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
        self._timer.stop()
        if self._hook:
            ctypes.windll.user32.UnhookWindowsHookEx(self._hook)
            self._hook = None

    # -- state machine ------------------------------------------------------
    def _on_timeout(self) -> None:
        vk, chorded = self._pending
        if vk and not chorded:
            # Held long enough to mean the Start menu - hand it to the shell.
            self._pending = (vk, True)
            self._inject(vk)

    def _process(self, vk: int, is_down: bool) -> int | None:
        """Decide what to do with a physical key event.

        Returns 1 to swallow it, None to pass it to the next hook.
        """
        is_win = vk in (VK_LWIN, VK_RWIN)
        pending_vk, chorded = self._pending

        if is_win and is_down:
            if not pending_vk:
                self._pending = (vk, False)
                self._timer.start()
            return 1  # swallow the press (and auto-repeats)

        if pending_vk and not chorded and not is_win:
            # It's a chord (Win+E, Win+L...): give the shell its Win keydown
            # and let this key proceed normally.
            self._timer.stop()
            self._pending = (pending_vk, True)
            self._inject(pending_vk)
            return None

        if is_win and not is_down and pending_vk:
            self._pending = (0, False)
            self._timer.stop()
            if chorded:
                return None  # pass the keyup so the shell state clears
            self._on_tap()
            return 1  # swallow the release: no Start menu on a tap

        return None

    # -- hook callback ------------------------------------------------------
    def _callback(self, n_code, w_param, l_param):
        if n_code == 0 and w_param in _KEY_EVENTS:
            info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if not info.flags & LLKHF_INJECTED:
                is_down = w_param in _DOWN_EVENTS
                if self._process(info.vkCode, is_down) == 1:
                    return 1
        return ctypes.windll.user32.CallNextHookEx(
            self._hook, n_code, w_param, l_param
        )
