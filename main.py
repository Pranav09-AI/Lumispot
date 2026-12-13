"""Winspot entry point: tray icon, global hotkey, search window, indexer."""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from winspot.config import DB_PATH, RESCAN_AFTER_HOURS
from winspot.core.db import IndexDB
from winspot.core.indexer import IndexWorker, fixed_drives
from winspot.ui.spotlight import SpotlightWindow

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 1


class HotkeyFilter(QAbstractNativeEventFilter):
    """Catches the global Alt+Space hotkey registered with RegisterHotKey."""

    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt naming
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._callback()
                return True, 0
        return False, 0


def make_icon() -> QIcon:
    """Draw a simple magnifier icon so the app needs no image assets."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor("#ffffff"), 6)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawEllipse(10, 10, 30, 30)
    painter.drawLine(37, 37, 54, 54)
    painter.end()
    return QIcon(pm)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Winspot")
    app.setQuitOnLastWindowClosed(False)

    db = IndexDB(DB_PATH)
    window = SpotlightWindow(db)

    tray = QSystemTrayIcon(make_icon(), app)
    tray.setToolTip("Winspot - Alt+Space to search")
    menu = QMenu()
    show_action: QAction = menu.addAction("Show Winspot (Alt+Space)")
    rebuild_action: QAction = menu.addAction("Rebuild index")
    menu.addSeparator()
    quit_action: QAction = menu.addAction("Quit")
    tray.setContextMenu(menu)
    tray.show()

    # Global hotkey -------------------------------------------------------
    hotkey_filter = HotkeyFilter(window.toggle)
    app.installNativeEventFilter(hotkey_filter)
    registered = ctypes.windll.user32.RegisterHotKey(
        None, HOTKEY_ID, MOD_ALT | MOD_NOREPEAT, VK_SPACE
    )
    if not registered:
        tray.showMessage(
            "Winspot",
            "Alt+Space is already used by another app - open Winspot from the tray instead.",
        )

    # Indexing ------------------------------------------------------------
    workers: dict[str, IndexWorker] = {}

    def start_scan() -> None:
        running = workers.get("current")
        if running is not None and running.isRunning():
            return
        worker = IndexWorker(db, fixed_drives())
        worker.progress.connect(
            lambda n: tray.setToolTip(f"Winspot - indexing\u2026 {n:,} items")
        )
        worker.finished_scan.connect(
            lambda n: tray.setToolTip(f"Winspot - {n:,} items indexed")
        )
        worker.start()
        workers["current"] = worker

    show_action.triggered.connect(window.toggle)
    rebuild_action.triggered.connect(start_scan)
    quit_action.triggered.connect(app.quit)

    if db.needs_scan(RESCAN_AFTER_HOURS):
        start_scan()

    def cleanup() -> None:
        if registered:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
        worker = workers.get("current")
        if worker is not None and worker.isRunning():
            worker.stop()
            worker.wait(5000)

    app.aboutToQuit.connect(cleanup)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
