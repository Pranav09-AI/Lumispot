"""Lumispot entry point: tray icon, global hotkey, search window, indexer."""

import ctypes
import sys
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtGui import QAction, QFont, QFontDatabase, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from lumispot.config import DB_PATH, FONT_FAMILY, FONT_FILES, RESCAN_AFTER_HOURS
from lumispot.core import autostart
from lumispot.core.db import IndexDB
from lumispot.ui.branding import draw_logo
from lumispot.ui.spotlight import SpotlightWindow

_STARTED = time.perf_counter()

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 1
_SINGLE_INSTANCE_MUTEX = None


def already_running() -> bool:
    """True if another Lumispot instance owns the single-instance mutex."""
    global _SINGLE_INSTANCE_MUTEX
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _SINGLE_INSTANCE_MUTEX = kernel32.CreateMutexW(None, False, "LumispotSingleInstance")
    return kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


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
    """The app logo, rendered at tray size."""
    return QIcon(QPixmap.fromImage(draw_logo(64)))


def asset_path(*parts: str) -> "Path":
    """Locate a bundled asset, also inside the PyInstaller exe."""
    from pathlib import Path

    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath("assets", *parts)


def load_fonts() -> QFont:
    """Register the bundled Inter font and return the app font."""
    for name in FONT_FILES:
        path = asset_path("fonts", name)
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))
    return QFont(FONT_FAMILY, 10)


def setup_logging() -> None:
    """Log to a file - a windowed app has no console for tracebacks."""
    import logging

    from lumispot.config import DATA_DIR

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(DATA_DIR / "lumispot.log", encoding="utf-8")
        ],
    )

    def log_uncaught(exc_type, exc_value, exc_tb) -> None:
        logging.getLogger("lumispot").error(
            "Uncaught exception", exc_info=(exc_type, exc_value, exc_tb)
        )

    sys.excepthook = log_uncaught


def main() -> int:
    if already_running():
        return 0  # autostart + manual launch: keep just one tray icon
    setup_logging()
    app = QApplication(sys.argv)
    app.setApplicationName("Lumispot")
    app.setFont(load_fonts())
    app.setQuitOnLastWindowClosed(False)

    db = IndexDB(DB_PATH)
    window = SpotlightWindow(db)

    tray = QSystemTrayIcon(make_icon(), app)
    tray.setToolTip("Lumispot - Alt+Space to search")
    menu = QMenu()
    show_action: QAction = menu.addAction("Show Lumispot (Alt+Space)")
    rebuild_action: QAction = menu.addAction("Rebuild index")
    autostart_action: QAction = menu.addAction("Start with Windows")
    autostart_action.setCheckable(True)
    types_action: QAction = menu.addAction("Show all file types")
    types_action.setCheckable(True)
    types_action.toggled.connect(window.set_show_all_types)
    update_action: QAction = menu.addAction("Update available")
    update_action.setVisible(False)
    check_updates_action: QAction = menu.addAction("Check for updates")
    check_updates_action.setCheckable(True)
    menu.addSeparator()
    quit_action: QAction = menu.addAction("Quit")
    tray.setContextMenu(menu)
    tray.show()

    # Start-with-Windows (registry Run key) --------------------------------
    preference = db.get_meta("autostart")
    if preference is None:
        autostart.enable()  # on by default: keeps running after a restart
        db.set_meta("autostart", "1")
        preference = "1"
    if preference == "1":
        autostart.enable()  # refresh the path in case the exe moved
    else:
        autostart.disable()
    autostart_action.setChecked(autostart.is_enabled())

    def toggle_autostart(checked: bool) -> None:
        if checked:
            autostart.enable()
        else:
            autostart.disable()
        db.set_meta("autostart", "1" if checked else "0")

    autostart_action.toggled.connect(toggle_autostart)

    # Update checker (the only network access - can be turned off here) ---
    checkers: dict = {}
    pending_update = {"url": ""}

    def on_update_found(tag: str, url: str) -> None:
        pending_update["url"] = url
        update_action.setText(f"Download update {tag}")
        update_action.setVisible(True)
        tray.showMessage("Lumispot", f"New update available: {tag}")

    def run_update_check() -> None:
        from lumispot.core.updates import UpdateCheck  # heavy urllib stack: defer

        current = checkers.get("current")
        if current is not None and current.isRunning():
            return
        checker = UpdateCheck()
        checker.found.connect(on_update_found)
        checker.start()
        checkers["current"] = checker

    update_preference = db.get_meta("update_check")
    check_updates_action.setChecked(update_preference != "0")

    def toggle_update_check(checked: bool) -> None:
        db.set_meta("update_check", "1" if checked else "0")
        if checked:
            run_update_check()

    def open_update() -> None:
        if pending_update["url"]:
            from lumispot.core.launcher import open_path

            open_path(pending_update["url"])

    check_updates_action.toggled.connect(toggle_update_check)
    update_action.triggered.connect(open_update)
    if check_updates_action.isChecked():
        QTimer.singleShot(10_000, run_update_check)  # first check after startup
    update_timer = QTimer()
    update_timer.setInterval(24 * 3600 * 1000)
    update_timer.timeout.connect(
        lambda: run_update_check() if check_updates_action.isChecked() else None
    )
    update_timer.start()

    # Global hotkey: Alt+Space ---------------------------------------------
    hotkey_filter = HotkeyFilter(window.toggle)
    app.installNativeEventFilter(hotkey_filter)
    registered = ctypes.windll.user32.RegisterHotKey(
        None, HOTKEY_ID, MOD_ALT | MOD_NOREPEAT, VK_SPACE
    )
    if not registered:
        tray.showMessage(
            "Lumispot",
            "Alt+Space is already used by another app - open Lumispot from the tray instead.",
        )

    # Indexing ------------------------------------------------------------
    workers: dict = {}

    def start_scan() -> None:
        from lumispot.core.indexer import IndexWorker, fixed_drives

        running = workers.get("current")
        if running is not None and running.isRunning():
            return
        worker = IndexWorker(db, fixed_drives())
        worker.progress.connect(
            lambda n: tray.setToolTip(
                f"Lumispot - indexing\u2026 {n:,} items (search still works)"
            )
        )
        worker.finished_scan.connect(
            lambda n: tray.setToolTip(f"Lumispot - {n:,} items indexed")
        )
        worker.failed.connect(
            lambda message: tray.showMessage(
                "Lumispot", f"Indexing failed: {message}"
            )
        )
        worker.start()
        workers["current"] = worker

    show_action.triggered.connect(window.toggle)
    rebuild_action.triggered.connect(start_scan)
    quit_action.triggered.connect(app.quit)

    if db.needs_scan(RESCAN_AFTER_HOURS):
        start_scan()

    # Live updates: new/deleted files show up without waiting for a rescan.
    from lumispot.core.indexer import fixed_drives
    from lumispot.core.watcher import LiveIndexer

    live = LiveIndexer(db, fixed_drives())
    live.start()

    def cleanup() -> None:
        if registered:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
        live.stop()
        checker = checkers.get("current")
        if checker is not None and checker.isRunning():
            checker.wait(12_000)
        worker = workers.get("current")
        if worker is not None and worker.isRunning():
            worker.stop()
            worker.wait(5000)

    app.aboutToQuit.connect(cleanup)
    import logging

    logging.getLogger("lumispot").info(
        "ready in %.0f ms (hotkey registered)", (time.perf_counter() - _STARTED) * 1000
    )
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
