"""Background indexer: walks every fixed drive and feeds the SQLite index."""

import ctypes
import logging
import os
import re
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from lumispot.config import EXCLUDED_DIR_NAMES
from lumispot.core.db import IndexDB

logger = logging.getLogger("lumispot.indexer")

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
                        yield entry.path, entry.name, "folder", None, None
                    elif entry.is_file(follow_symlinks=False):
                        if st.st_file_attributes & (
                            FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM
                        ):
                            continue
                        yield entry.path, entry.name, "file", st.st_mtime, st.st_size
                except OSError:
                    continue


def _start_menu_apps():
    """Yield (path, name, kind, mtime) for every app shortcut we can launch."""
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
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for lnk in root.rglob("*.lnk"):
            try:
                yield str(lnk), lnk.stem, "app", lnk.stat().st_mtime, None
            except OSError:
                continue


def _uwp_apps():
    """Yield (path, name, kind, mtime, size) for Microsoft Store / UWP apps.

    Store apps have no .lnk shortcut we can walk - the shell enumerates them
    in the virtual "AppsFolder". We ask PowerShell for their AppUserModelIDs
    and later launch them with `explorer.exe shell:AppsFolder\\<AppID>`.
    """
    import json
    import subprocess

    script = (
        "Get-StartApps | Where-Object { $_.AppID -like '*!*' } | "
        "Select-Object Name, AppID | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=90,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        data = json.loads(proc.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return
    if isinstance(data, dict):
        data = [data]
    for item in data:
        name = item.get("Name")
        app_id = item.get("AppID")
        if name and app_id:
            yield f"shell:AppsFolder\\{app_id}", name, "app", None, None


_APP_ALIASES = {
    "visual studio code": ["vs code", "vscode", "code"],
    "google chrome": ["chrome"],
    "microsoft edge": ["edge"],
    "microsoft word": ["word"],
    "microsoft excel": ["excel"],
    "microsoft powerpoint": ["powerpoint"],
    "microsoft outlook": ["outlook", "mail"],
    "microsoft teams": ["teams"],
    "windows terminal": ["terminal"],
    "microsoft store": ["store"],
    "snipping tool": ["snip"],
}


def _aliases_for(name: str) -> set[str]:
    """Alternative names people actually type for an app."""
    lowered = name.lower().strip()
    aliases: set[str] = set()
    words = [word for word in re.split(r"[\s\-_]+", lowered) if word]
    if len(words) > 1:
        acronym = "".join(word[0] for word in words)
        if len(acronym) >= 2:
            aliases.add(acronym)
        aliases.add(words[-1])  # 'Google Chrome' -> 'chrome'
    aliases.update(_APP_ALIASES.get(lowered, []))
    aliases.discard(lowered)
    return {alias for alias in aliases if len(alias) >= 2}


class IndexWorker(QThread):
    """Runs one full scan of all drives in the background."""

    progress = Signal(int)
    finished_scan = Signal(int)
    failed = Signal(str)

    def __init__(self, db: IndexDB, roots: list[str] | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.roots = roots if roots is not None else fixed_drives()
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            self._scan()
        except Exception as error:  # noqa: BLE001 - never die silently
            logger.exception("indexing failed")
            self.failed.emit(f"{type(error).__name__}: {error}")

    def _scan(self) -> None:
        scan_id = self.db.begin_scan()  # resumes an interrupted scan
        count = 0
        completed = False
        batch: list[tuple[str, str, str, float | None, int | None, int]] = []

        def flush() -> None:
            if batch:
                self.db.add_many(batch)
                batch.clear()

        self.db.bulk_mode(True)
        try:
            for root in self.roots:
                for path, name, kind, mtime, size in _walk(root, self._stop):
                    batch.append((path, name, kind, mtime, size, scan_id))
                    count += 1
                    if len(batch) >= BATCH_SIZE:
                        flush()
                        self.progress.emit(count)
                    if self._stop.is_set():
                        break
                if self._stop.is_set():
                    break

            if not self._stop.is_set():
                apps = list(_start_menu_apps()) + list(_uwp_apps())
                for path, name, kind, mtime, size in apps:
                    batch.append((path, name, kind, mtime, size, scan_id))
                    count += 1
                flush()
                alias_rows = [
                    (alias, path)
                    for path, name, _kind, _mtime, _size in apps
                    for alias in _aliases_for(name)
                ]
                self.db.add_aliases(alias_rows)
                completed = True
        finally:
            self.db.bulk_mode(False)  # restore triggers + rebuild the FTS index

        if completed:
            self.db.finish_scan(scan_id)
            self.db.shrink_memory()
            logger.info("scan %s finished: %s entries", scan_id, count)
            self.finished_scan.emit(count)
        else:
            logger.info("scan %s interrupted after %s entries - will resume", scan_id, count)
