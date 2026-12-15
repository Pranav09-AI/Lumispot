"""SQLite index storage with a full-text search table (FTS5)."""

import re
import sqlite3
import threading
import time
from pathlib import Path

from rapidfuzz import fuzz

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

    def delete_paths(self, paths: list[str]) -> None:
        """Remove paths and everything under them (deleted files/folders)."""
        conn = self._conn()
        with conn:
            for path in paths:
                conn.execute(
                    "DELETE FROM files WHERE path = ? OR path LIKE ? ESCAPE '\\'",
                    (path, _like_escape(path) + "\\\\%"),
                )

    def count(self) -> int:
        return self._conn().execute("SELECT COUNT(*) FROM files").fetchone()[0]

    # -- small key/value settings -------------------------------------------
    def get_meta(self, key: str) -> str | None:
        row = self._conn().execute(
            "SELECT value FROM meta WHERE key = ?", (key,)
        ).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # -- searching ----------------------------------------------------------
    def search(self, text: str, limit: int = 50) -> list[tuple[str, str, str]]:
        """Exact FTS matches first; if too few, add fuzzy-ranked candidates."""
        tokens = re.findall(r"\w+", text, re.UNICODE)
        if not tokens:
            return []
        exact = self._fts_search(tokens, limit)
        if len(exact) >= limit:
            return exact

        seen = {row[0] for row in exact}
        query = text.strip().lower()
        ranked: list[tuple[float, str, str, str]] = []
        for path, name, kind in self._fuzzy_candidates(tokens):
            if path in seen:
                continue
            score = _fuzzy_score(query, name.lower())
            if score >= FUZZY_THRESHOLD:
                ranked.append((score, path, name, kind))
        ranked.sort(
            key=lambda row: (-row[0], _KIND_RANK.get(row[3], 9), len(row[2]), row[2])
        )
        merged = exact + [(path, name, kind) for _s, path, name, kind in ranked]
        return merged[:limit]

    def _fts_search(self, tokens: list[str], limit: int) -> list[tuple[str, str, str]]:
        match = " ".join(f'"{token}"*' for token in tokens)
        query = " ".join(tokens)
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

    def _fuzzy_candidates(self, tokens: list[str]) -> list[tuple[str, str, str]]:
        """Broaden the FTS query by shortening tokens until it hits something."""
        conn = self._conn()
        for cut in (4, 3, 2, 1):
            prefixes = [token[:cut] for token in tokens]
            match = " ".join(f'"{prefix}"*' for prefix in prefixes)
            try:
                rows = conn.execute(
                    """
                    SELECT f.path, f.name, f.kind
                    FROM files_fts
                    JOIN files f ON f.id = files_fts.rowid
                    WHERE files_fts MATCH ?
                    ORDER BY length(f.name)
                    LIMIT ?
                    """,
                    (match, FUZZY_CANDIDATE_CAP),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if rows:
                return rows
        return []


_KIND_RANK = {"app": 0, "folder": 1, "file": 2}
FUZZY_THRESHOLD = 62.0
FUZZY_CANDIDATE_CAP = 3000


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_subsequence(needle: str, haystack: str) -> bool:
    iterator = iter(haystack)
    return all(char in iterator for char in needle)


def _fuzzy_score(query: str, name: str) -> float:
    """0-100 similarity between what was typed and a file/app name."""
    if name == query:
        return 100.0
    score = float(fuzz.WRatio(query, name))
    if name.startswith(query):
        score = max(score, 82.0)
    elif len(query) >= 2 and _is_subsequence(query, name):
        gap_penalty = min(len(name) - len(query), 20) * 0.5
        score = max(score, 75.0 - gap_penalty)
    score = max(score, fuzz.partial_ratio(query, name) * 0.85)
    return score
