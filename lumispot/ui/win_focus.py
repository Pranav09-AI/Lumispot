"""Bring a window to the foreground even when Windows' foreground lock says no."""

import ctypes
from ctypes import wintypes


def force_foreground(hwnd: int) -> bool:
    """Make `hwnd` the foreground window (best effort, never raises)."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
    except (AttributeError, OSError):
        return False

    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL

    target = wintypes.HWND(hwnd)
    current_foreground = user32.GetForegroundWindow()
    if current_foreground == target:
        return True

    current_thread = kernel32.GetCurrentThreadId()
    foreground_thread = (
        user32.GetWindowThreadProcessId(current_foreground, None)
        if current_foreground
        else 0
    )

    attached = False
    if foreground_thread and foreground_thread != current_thread:
        attached = bool(
            user32.AttachThreadInput(foreground_thread, current_thread, True)
        )
    try:
        ok = bool(user32.SetForegroundWindow(target))
    finally:
        if attached:
            user32.AttachThreadInput(foreground_thread, current_thread, False)
    return ok
