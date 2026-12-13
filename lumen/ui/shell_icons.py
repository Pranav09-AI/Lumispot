"""Extract real icons for UWP/Store apps from the Windows shell.

Store apps have no .lnk file - the shell exposes them as items in the
virtual "AppsFolder". We ask the shell for an image of such an item with
IShellItemImageFactory, then convert the HBITMAP it returns into a QImage.
"""

import ctypes
from ctypes import POINTER, Structure, byref, c_int, c_ulong, c_void_p, c_wchar_p
from ctypes.wintypes import BYTE, DWORD, HBITMAP, LONG, WORD

from PySide6.QtGui import QImage, QIcon, QPixmap

_ole32 = ctypes.windll.ole32
_shell32 = ctypes.windll.shell32
_gdi32 = ctypes.windll.gdi32
_user32 = ctypes.windll.user32


class GUID(Structure):
    _fields_ = [
        ("Data1", DWORD),
        ("Data2", WORD),
        ("Data3", WORD),
        ("Data4", BYTE * 8),
    ]


class SIZE(Structure):
    _fields_ = [("cx", LONG), ("cy", LONG)]


class BITMAP(Structure):
    _fields_ = [
        ("bmType", LONG),
        ("bmWidth", LONG),
        ("bmHeight", LONG),
        ("bmWidthBytes", LONG),
        ("bmPlanes", WORD),
        ("bmBitsPixel", WORD),
        ("bmBits", c_void_p),
    ]


class BITMAPINFOHEADER(Structure):
    _fields_ = [
        ("biSize", DWORD),
        ("biWidth", LONG),
        ("biHeight", LONG),
        ("biPlanes", WORD),
        ("biBitCount", WORD),
        ("biCompression", DWORD),
        ("biSizeImage", DWORD),
        ("biXPelsPerMeter", LONG),
        ("biYPelsPerMeter", LONG),
        ("biClrUsed", DWORD),
        ("biClrImportant", DWORD),
    ]


_shell32.SHCreateItemFromParsingName.argtypes = [
    c_wchar_p,
    c_void_p,
    POINTER(GUID),
    POINTER(c_void_p),
]
_shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
_ole32.CLSIDFromString.argtypes = [c_wchar_p, POINTER(GUID)]
_ole32.CLSIDFromString.restype = ctypes.c_long

_IID_ISHELL_ITEM_IMAGE_FACTORY = "{bcc18b79-ba16-442f-80c4-8a59c30c463b}"
_SIIGBF_ICONONLY = 0x4
_ICON_PX = 64
_DIB_RGB_COLORS = 0
_COINIT_APARTMENTTHREADED = 0x2


def _guid(text: str) -> GUID:
    guid = GUID()
    _ole32.CLSIDFromString(c_wchar_p(text), byref(guid))
    return guid


def _call(ptr: c_void_p, index: int, restype, argtypes: list, *args):
    """Invoke a COM vtable method."""
    vtable = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
    func = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)(vtable[index])
    return func(ptr, *args)


def _hbitmap_to_qimage(hbm: HBITMAP) -> QImage:
    bmp = BITMAP()
    if not _gdi32.GetObjectW(hbm, ctypes.sizeof(BITMAP), byref(bmp)):
        return QImage()
    width, height = bmp.bmWidth, bmp.bmHeight
    if width <= 0 or height <= 0:
        return QImage()

    hdc = _user32.GetDC(None)
    memdc = _gdi32.CreateCompatibleDC(hdc)
    old = _gdi32.SelectObject(memdc, hbm)
    try:
        buffer = ctypes.create_string_buffer(width * height * 4)
        header = BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        header.biWidth = width
        header.biHeight = -height  # top-down
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = 0  # BI_RGB
        _gdi32.GetDIBits(
            memdc, hbm, 0, height, buffer, byref(header), _DIB_RGB_COLORS
        )
    finally:
        _gdi32.SelectObject(memdc, old)
        _gdi32.DeleteDC(memdc)
        _user32.ReleaseDC(None, hdc)

    image = QImage(
        buffer, width, height, width * 4, QImage.Format_ARGB32_Premultiplied
    )
    return image.copy()  # detach from the temporary buffer


def uwp_icon(app_id: str) -> QIcon | None:
    """Return the shell icon of a UWP app (by AppUserModelID), or None."""
    _ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    item = c_void_p()
    iid = _guid(_IID_ISHELL_ITEM_IMAGE_FACTORY)
    hr = _shell32.SHCreateItemFromParsingName(
        c_wchar_p(f"shell:AppsFolder\\{app_id}"), None, byref(iid), byref(item)
    )
    if hr != 0 or not item:
        return None

    hbm = HBITMAP()
    try:
        hr = _call(
            item,
            3,  # IShellItemImageFactory::GetImage
            ctypes.c_long,
            [SIZE, c_int, POINTER(HBITMAP)],
            SIZE(_ICON_PX, _ICON_PX),
            _SIIGBF_ICONONLY,
            byref(hbm),
        )
        if hr != 0 or not hbm:
            return None
        image = _hbitmap_to_qimage(hbm)
        if image.isNull():
            return None
        return QIcon(QPixmap.fromImage(image))
    finally:
        _call(item, 2, c_ulong, [])  # Release
        if hbm:
            _gdi32.DeleteObject(hbm)
