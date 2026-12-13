"""SQLite index storage with a full-text search table (FTS5)."""

import re
import sqlite3
import threading
import time
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id       INTEGER PRIMARY KEY,
    path     TEXT NOT NULL UNIQUE,
    name     TEXT NOT NULL,
    kind     TEXT NOT NULL,          -- 'file' | 'folder' | 'app'
    mtime    REAL,
    scan_id  INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_files_scan ON files(scan_id);

CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5(
    name,
    content='files',
    content_rowid='id',
    tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS files_ai AFTER INSERT ON files BEGIN
    INSERT INTO files_fts(rowid, name) VALUES (new.id, new.name);
END;

CREATE TRIGGER IF NOT EXISTS files_ad AFTER DELETE ON files BEGIN
    INSERT INTO files_fts(files_fts, rowid, name) VALUES ('delete', old.id, old.name);
END;

CREATE TRIGGER IF NOT EXISTS files_au AFTER UPDATE ON files BEGIN
    INSERT INTO files_fts(files_fts, rowid, name) VALUES ('delete', old.id, old.name);
    INSERT INTO files_fts(rowid, name) VALUES (new.id, new.name);
END;
"""

_UPSERT = """
INSERT INTO files(path, name, kind, mtime, scan_id)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(path) DO UPDATE SET
    name    = excluded.name,
    kind    = excluded.kind,
    mtime   = excluded.mtime,
    scan_id = excluded.scan_id
"""


class IndexDB:
    """Thread-safe wrapper: one SQLite connection per thread."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_schema()

    # -- connection handling ------------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(str(self.path), timeout=30)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    def _init_schema(self) -> None:
        conn = self._conn()
        with conn:
            conn.executescript(_SCHEMA)

    # -- indexing -----------------------------------------------------------
    def next_scan_id(self) -> int:
        conn = self._conn()
        with conn:
            row = conn.execute("SELECT value FROM meta WHERE key='scan_id'").fetchone()
            scan_id = int(row[0]) + 1 if row else 1
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('scan_id', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(scan_id),),
            )
        return scan_id

    def set_last_scan(self, when: float | None = None) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('last_scan', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(when or time.time()),),
            )

    def last_scan(self) -> float:
        row = self._conn().execute(
            "SELECT value FROM meta WHERE key='last_scan'"
        ).fetchone()
        return float(row[0]) if row else 0.0

    def needs_scan(self, max_age_hours: float) -> bool:
        if self.count() == 0:
            return True
        return (time.time() - self.last_scan()) > max_age_hours * 3600

    def add_many(self, rows: list[tuple[str, str, str, float | None, int]]) -> None:
        conn = self._conn()
        with conn:
            conn.executemany(_UPSERT, rows)

    def purge_stale(self, scan_id: int) -> None:
        conn = self._conn()
        with conn:
            conn.execute("DELETE FROM files WHERE scan_id < ?", (scan_id,))

    def count(self) -> int:
        return self._conn().execute("SELECT COUNT(*) FROM files").fetchone()[0]

    # -- searching ----------------------------------------------------------
    def search(self, text: str, limit: int = 50) -> list[tuple[str, str, str]]:
        tokens = re.findall(r"\w+", text, re.UNICODE)
        if not tokens:
            return []
        match = " ".join(f'"{t}"*' for t in tokens)
        query = text.strip()
        sql = """
            SELECT f.path, f.name, f.kind
            FROM files_fts
            JOIN files f ON f.id = files_fts.rowid
            WHERE files_fts MATCH ?
            ORDER BY
                CASE
                    WHEN f.name = ? COLLATE NOCASE THEN 0
                    WHEN f.name LIKE ? || '%' THEN 1
                    ELSE 2
                END,
                CASE f.kind WHEN 'app' THEN 0 WHEN 'folder' THEN 1 ELSE 2 END,
                length(f.name),
                f.name
            LIMIT ?
        """
        return self._conn().execute(sql, (match, query, query, limit)).fetchall()
