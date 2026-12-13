"""Background indexer: walks every fixed drive and feeds the SQLite index."""

import ctypes
import os
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from winspot.config import EXCLUDED_DIR_NAMES
from winspot.core.db import IndexDB

FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4
FILE_ATTRIBUTE_REPARSE_POINT = 0x400

DRIVE_FIXED = 3
BATCH_SIZE = 2000
PROGRESS_EVERY = 5000


def fixed_drives() -> list[str]:
    """Return roots of all fixed drives, e.g. ['C:\\\\', 'D:\\\\']."""
    drives = []
    try:
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
    except AttributeError:  # not on Windows - index the home dir instead
        return [str(Path.home())]
    for i in range(26):
        if bitmask & (1 << i):
            root = f"{chr(65 + i)}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(root) == DRIVE_FIXED:
                drives.append(root)
    return drives


def _walk(root: str, stop_event: threading.Event):
    """Yield (path, name, kind, mtime) for every non-system entry under root."""
    stack = [root]
    while stack and not stop_event.is_set():
        current = stack.pop()
        try:
            entries = os.scandir(current)
        except OSError:
            continue
        with entries:
            for entry in entries:
                try:
                    st = entry.stat(follow_symlinks=False)
                    if st.st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT:
                        continue  # junctions/symlinks would cause loops
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.lower() in EXCLUDED_DIR_NAMES:
                            continue
                        stack.append(entry.path)
                        yield entry.path, entry.name, "folder", None
                    elif entry.is_file(follow_symlinks=False):
                        if st.st_file_attributes & (
                            FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM
                        ):
                            continue
                        yield entry.path, entry.name, "file", st.st_mtime
                except OSError:
                    continue


def _start_menu_apps():
    """Yield (path, name, kind, mtime) for every app shortcut in the Start Menu."""
    roots = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData"))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs",
        Path(os.environ.get("APPDATA", ""))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs",
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for lnk in root.rglob("*.lnk"):
            try:
                yield str(lnk), lnk.stem, "app", lnk.stat().st_mtime
            except OSError:
                continue


class IndexWorker(QThread):
    """Runs one full scan of all drives in the background."""

    progress = Signal(int)
    finished_scan = Signal(int)

    def __init__(self, db: IndexDB, roots: list[str] | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.roots = roots if roots is not None else fixed_drives()
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D401 - QThread entry point
        scan_id = self.db.next_scan_id()
        count = 0
        batch: list[tuple[str, str, str, float | None, int]] = []

        def flush() -> None:
            if batch:
                self.db.add_many(batch)
                batch.clear()

        for root in self.roots:
            for path, name, kind, mtime in _walk(root, self._stop):
                batch.append((path, name, kind, mtime, scan_id))
                count += 1
                if len(batch) >= BATCH_SIZE:
                    flush()
                    self.progress.emit(count)
                if self._stop.is_set():
                    break
            if self._stop.is_set():
                break

        if not self._stop.is_set():
            for path, name, kind, mtime in _start_menu_apps():
                batch.append((path, name, kind, mtime, scan_id))
                count += 1
            flush()
            self.db.purge_stale(scan_id)
            self.db.set_last_scan()

        self.finished_scan.emit(count)
