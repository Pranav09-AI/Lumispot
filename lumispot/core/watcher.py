"""Live index updates from Windows file system notifications."""

import os
import threading
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from lumispot.config import EXCLUDED_DIR_NAMES
from lumispot.core.db import IndexDB
from lumispot.core.indexer import _walk

FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4
FILE_ATTRIBUTE_REPARSE_POINT = 0x400

FLUSH_INTERVAL = 0.5


def is_excluded(path: str) -> bool:
    """True if any part of the path is a folder we never index."""
    parts = Path(path).parts
    return any(part.lower() in EXCLUDED_DIR_NAMES for part in parts[1:])


def _rows_for(path: str, scan_id: int = 0) -> list[tuple]:
    """Index rows for a freshly created/changed path (and its children)."""
    rows: list[tuple] = []
    try:
        st = os.stat(path)
    except OSError:
        return rows
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
        return rows
    name = os.path.basename(path)
    if os.path.isdir(path):
        rows.append((path, name, "folder", None, None, scan_id))
        for child_path, child_name, kind, mtime, size in _walk(path, threading.Event()):
            rows.append((child_path, child_name, kind, mtime, size, scan_id))
    else:
        if attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM):
            return rows
        rows.append((path, name, "file", st.st_mtime, st.st_size, scan_id))
    return rows


class _Handler(FileSystemEventHandler):
    """Collects events and applies them to the index in small batches."""

    def __init__(self, db: IndexDB):
        super().__init__()
        self._db = db
        self._lock = threading.Lock()
        self._pending: dict[str, str] = {}  # path -> 'up' | 'del'
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._flush_loop, daemon=True)
        self._thread.start()

    # -- batching -----------------------------------------------------------
    def _queue(self, path: str, op: str) -> None:
        if is_excluded(path):
            return
        with self._lock:
            self._pending[path] = op

    def _flush_loop(self) -> None:
        while not self._stop.wait(FLUSH_INTERVAL):
            self._flush()

    def _flush(self) -> None:
        with self._lock:
            pending = dict(self._pending)
            self._pending.clear()
        if not pending:
            return
        deletes = [path for path, op in pending.items() if op == "del"]
        upserts = [path for path, op in pending.items() if op == "up"]
        if deletes:
            self._db.delete_paths(deletes)
        rows: list[tuple] = []
        for path in upserts:
            rows.extend(_rows_for(path))
        if rows:
            self._db.add_many(rows)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._flush()

    # -- watchdog callbacks -------------------------------------------------
    def on_created(self, event) -> None:
        self._queue(event.src_path, "up")

    def on_modified(self, event) -> None:
        self._queue(event.src_path, "up")

    def on_deleted(self, event) -> None:
        self._queue(event.src_path, "del")

    def on_moved(self, event) -> None:
        self._queue(event.src_path, "del")
        self._queue(event.dest_path, "up")


class LiveIndexer:
    """Watches the given roots and keeps the index in sync in real time."""

    def __init__(self, db: IndexDB, roots: list[str]):
        self._observer = Observer()
        self._handler = _Handler(db)
        self._started = False
        for root in roots:
            self._observer.schedule(self._handler, root, recursive=True)

    def start(self) -> None:
        self._observer.start()
        self._started = True

    def stop(self) -> None:
        if self._started:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._handler.stop()
            self._started = False
