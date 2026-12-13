"""Windows acrylic (blur-behind) for the search window."""

import ctypes
from ctypes import POINTER, Structure, c_int, c_size_t, c_uint32, c_void_p

from ctypes.wintypes import HWND

_WCA_ACCENT_POLICY = 19
_ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_ROUND = 2


class _AccentPolicy(Structure):
    _fields_ = [
        ("AccentState", c_int),
        ("AccentFlags", c_int),
        ("GradientColor", c_uint32),  # 0xAABBGGRR
        ("AnimationId", c_int),
    ]


class _WindowCompositionAttributeData(Structure):
    _fields_ = [
        ("Attribute", c_int),
        ("Data", c_void_p),
        ("SizeOfData", c_size_t),
    ]


def set_rounded_region(hwnd: int, width: int, height: int, radius: int) -> bool:
    """Clip the window (and thus the acrylic) to a rounded rectangle."""
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32
        region = gdi32.CreateRoundRectRgn(
            0, 0, width + 1, height + 1, radius * 2, radius * 2
        )
        if not region:
            return False
        # SetWindowRgn takes ownership of the region handle.
        return bool(user32.SetWindowRgn(HWND(hwnd), region, True))
    except (AttributeError, OSError):
        return False


def enable_acrylic(
    hwnd: int,
    alpha: int = 0x99,
    red: int = 20,
    green: int = 20,
    blue: int = 26,
) -> bool:
    """Blur whatever is behind the window (Win10/11). False if unsupported."""
    try:
        user32 = ctypes.windll.user32
        set_attribute = user32.SetWindowCompositionAttribute
    except (AttributeError, OSError):
        return False

    set_attribute.argtypes = [HWND, POINTER(_WindowCompositionAttributeData)]
    set_attribute.restype = c_int

    color = (alpha << 24) | (blue << 16) | (green << 8) | red
    accent = _AccentPolicy(_ACCENT_ENABLE_ACRYLICBLURBEHIND, 2, color, 0)
    data = _WindowCompositionAttributeData(
        _WCA_ACCENT_POLICY,
        ctypes.cast(ctypes.byref(accent), c_void_p),
        ctypes.sizeof(accent),
    )
    ok = bool(set_attribute(HWND(hwnd), ctypes.byref(data)))

    # Round the real window corners too, so the blur follows the card shape
    # (Windows 11 only - harmless elsewhere).
    try:
        preference = c_int(_DWMWCP_ROUND)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            HWND(hwnd),
            _DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
    except (AttributeError, OSError):
        pass
    return ok
