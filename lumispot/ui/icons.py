"""Per-result icons: native system icons + colored badges for code files."""

import os

from PySide6.QtCore import QFileInfo, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFileIconProvider

# extension -> (background, text)
BADGE_COLORS = {
    "py": ("#3776AB", "#FFD43B"),
    "ipynb": ("#F37626", "#FFFFFF"),
    "java": ("#E76F00", "#FFFFFF"),
    "jar": ("#E76F00", "#FFFFFF"),
    "js": ("#F7DF1E", "#323330"),
    "mjs": ("#F7DF1E", "#323330"),
    "cjs": ("#F7DF1E", "#323330"),
    "jsx": ("#61DAFB", "#232323"),
    "ts": ("#3178C6", "#FFFFFF"),
    "tsx": ("#3178C6", "#FFFFFF"),
    "rs": ("#CE422B", "#FFFFFF"),
    "go": ("#00ADD8", "#FFFFFF"),
    "c": ("#659AD2", "#FFFFFF"),
    "h": ("#659AD2", "#FFFFFF"),
    "cpp": ("#00599C", "#FFFFFF"),
    "cc": ("#00599C", "#FFFFFF"),
    "hpp": ("#00599C", "#FFFFFF"),
    "cs": ("#512BD4", "#FFFFFF"),
    "html": ("#E34F26", "#FFFFFF"),
    "htm": ("#E34F26", "#FFFFFF"),
    "css": ("#1572B6", "#FFFFFF"),
    "scss": ("#CC6699", "#FFFFFF"),
    "json": ("#292929", "#F7DF1E"),
    "md": ("#1F2328", "#FFFFFF"),
    "sql": ("#E48E00", "#FFFFFF"),
    "sh": ("#4EAA25", "#FFFFFF"),
    "ps1": ("#012456", "#FFFFFF"),
    "bat": ("#C1F12E", "#000000"),
    "cmd": ("#C1F12E", "#000000"),
    "yml": ("#CB171E", "#FFFFFF"),
    "yaml": ("#CB171E", "#FFFFFF"),
    "toml": ("#9C4221", "#FFFFFF"),
    "xml": ("#8CB743", "#000000"),
    "rb": ("#CC342D", "#FFFFFF"),
    "php": ("#777BB4", "#FFFFFF"),
    "swift": ("#F05138", "#FFFFFF"),
    "kt": ("#7F52FF", "#FFFFFF"),
    "lua": ("#2C2D72", "#FFFFFF"),
    "r": ("#276DC3", "#FFFFFF"),
    "dart": ("#0175C2", "#FFFFFF"),
    "vue": ("#41B883", "#FFFFFF"),
    "svelte": ("#FF3E00", "#FFFFFF"),
    "txt": ("#6E7681", "#FFFFFF"),
    "log": ("#6E7681", "#FFFFFF"),
    "ini": ("#6E7681", "#FFFFFF"),
    "cfg": ("#6E7681", "#FFFFFF"),
    "env": ("#ECD53F", "#232323"),
}

from lumispot.ui.shell_icons import uwp_icon

ICON_SIZE = 32

# Stable palette for fallback letter tiles.
_TILE_COLORS = ["#0A84FF", "#30D158", "#FF9F0A", "#FF375F", "#BF5AF2", "#64D2FF", "#FFD60A"]


class IconProvider:
    """Creates and caches the icon shown next to each search result."""

    def __init__(self) -> None:
        self._system = QFileIconProvider()
        self._cache: dict[str, QIcon] = {}

    def for_result(self, path: str, kind: str, name: str = "") -> QIcon:
        if kind == "app":
            return self._app_icon(path, name)
        if kind == "folder":
            return self._folder_icon()
        if kind == "setting":
            return self._gear_icon()
        if kind == "calc":
            return self._calc_icon()
        if kind == "url":
            return self._globe_icon()
        return self._file_icon(path)

    def _calc_icon(self) -> QIcon:
        key = "calc:equals"
        if key not in self._cache:
            self._cache_icon(key, self._badge("=", "#30D158", "#FFFFFF"))
        return self._cache[key]

    def _globe_icon(self) -> QIcon:
        key = "url:globe"
        if key not in self._cache:
            pm = QPixmap(ICON_SIZE, ICON_SIZE)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(ICON_SIZE / 2.0, ICON_SIZE / 2.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#0A84FF"))
            p.drawEllipse(QPointF(0, 0), 13, 13)
            pen = QPen(QColor("#FFFFFF"))
            pen.setWidthF(1.5)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawLine(QPointF(-13, 0), QPointF(13, 0))  # equator
            p.drawEllipse(QRectF(-6, -13, 12, 26))  # meridian
            p.drawEllipse(QRectF(-12.4, -7.5, 24.8, 15))  # tropics
            p.end()
            self._cache[key] = QIcon(pm)
        return self._cache[key]

    def _gear_icon(self) -> QIcon:
        key = "setting:gear"
        if key not in self._cache:
            pm = QPixmap(ICON_SIZE, ICON_SIZE)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(ICON_SIZE / 2.0, ICON_SIZE / 2.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#98989F"))
            for i in range(8):
                p.save()
                p.rotate(i * 45)
                p.drawRoundedRect(QRectF(-2.6, -14.5, 5.2, 8.0), 1.6, 1.6)
                p.restore()
            p.drawEllipse(QPointF(0, 0), 10.2, 10.2)
            p.setBrush(QColor("#1C1C1E"))
            p.drawEllipse(QPointF(0, 0), 4.6, 4.6)
            p.end()
            self._cache[key] = QIcon(pm)
        return self._cache[key]

    # -- apps ---------------------------------------------------------------
    def _app_icon(self, path: str, name: str) -> QIcon:
        if path.startswith("shell:AppsFolder\\"):
            app_id = path.split("\\", 1)[1]
            key = f"app:uwp:{app_id}"
            if key not in self._cache:
                icon = None
                try:
                    icon = uwp_icon(app_id)
                except Exception:  # shell quirks should never break search
                    icon = None
                self._cache[key] = icon or self._letter_badge(name)
            return self._cache[key]
        key = f"app:{path}"
        if key not in self._cache:
            icon = self._system.icon(QFileInfo(path))
            self._cache[key] = icon if not icon.isNull() else self._letter_badge(name)
        return self._cache[key]

    def _letter_badge(self, name: str) -> QIcon:
        letter = (name.strip()[:1] or "?").upper()
        color = _TILE_COLORS[sum(map(ord, name)) % len(_TILE_COLORS)]
        pm = QPixmap(ICON_SIZE, ICON_SIZE)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(1, 1, ICON_SIZE - 2, ICON_SIZE - 2), 7, 7)
        font = QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(17)
        p.setFont(font)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(pm.rect(), Qt.AlignCenter, letter)
        p.end()
        return QIcon(pm)

    # -- folders ------------------------------------------------------------
    def _cache_icon(self, key: str, icon: QIcon) -> QIcon:
        if len(self._cache) >= 500:  # simple bound so it can't grow forever
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = icon
        return icon

    def _folder_icon(self) -> QIcon:
        key = "folder"
        if key not in self._cache:
            probe = os.environ.get("USERPROFILE", "C:\\")
            self._cache_icon(key, self._system.icon(QFileInfo(probe)))
        return self._cache[key]

    # -- files --------------------------------------------------------------
    def _file_icon(self, path: str) -> QIcon:
        name = path.rsplit("\\", 1)[-1]
        parts = name.rsplit(".", 1)
        ext = parts[1].lower() if len(parts) == 2 else ""

        if ext in BADGE_COLORS:
            key = f"badge:{ext}"
            if key not in self._cache:
                bg, fg = BADGE_COLORS[ext]
                self._cache[key] = self._badge(ext, bg, fg)
            return self._cache[key]

        key = f"sys:{ext}"
        if key not in self._cache:
            self._cache[key] = self._system.icon(QFileInfo(path))
        return self._cache[key]

    def _badge(self, text: str, bg: str, fg: str) -> QIcon:
        pm = QPixmap(ICON_SIZE, ICON_SIZE)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(QRectF(1, 1, ICON_SIZE - 2, ICON_SIZE - 2), 7, 7)
        font = QFont("Inter")
        font.setBold(True)
        font.setPixelSize(15 if len(text) <= 2 else 10)
        p.setFont(font)
        p.setPen(QColor(fg))
        p.drawText(pm.rect(), Qt.AlignCenter, text)
        p.end()
        return QIcon(pm)
