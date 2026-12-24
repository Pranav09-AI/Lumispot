"""SQLite index storage with a full-text search table (FTS5)."""

import re
import sqlite3
import threading
import time
from pathlib import Path

# rapidfuzz costs ~150 ms to import and only fuzzy fallbacks need it, so it
# is pulled in on first use instead of at startup.
_fuzz = None

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id       INTEGER PRIMARY KEY,
    path     TEXT NOT NULL UNIQUE,
    name     TEXT NOT NULL,
    kind     TEXT NOT NULL,          -- 'file' | 'folder' | 'app' | 'setting'
    mtime    REAL,
    size     INTEGER,               -- bytes, NULL for folders/apps
    scan_id  INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_files_scan ON files(scan_id);

CREATE TABLE IF NOT EXISTS app_aliases (
    alias  TEXT NOT NULL,   -- 'chrome', 'vsc', 'vs code'...
    target TEXT NOT NULL,   -- path of the shortcut to launch
    PRIMARY KEY (alias, target)
);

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
INSERT INTO files(path, name, kind, mtime, size, scan_id)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(path) DO UPDATE SET
    name    = excluded.name,
    kind    = excluded.kind,
    mtime   = excluded.mtime,
    size    = excluded.size,
    scan_id = excluded.scan_id
"""

_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS files_ai AFTER INSERT ON files BEGIN
    INSERT INTO files_fts(rowid, name) VALUES (new.id, new.name);
END;

CREATE TRIGGER IF NOT EXISTS files_au AFTER UPDATE ON files BEGIN
    INSERT INTO files_fts(files_fts, rowid, name) VALUES ('delete', old.id, old.name);
    INSERT INTO files_fts(rowid, name) VALUES (new.id, new.name);
END;
"""

# Short queries ('a', 'Sp', 'img') match tens of thousands of rows. Sorting
# all of them means joining every match to `files` just to read the name -
# 100-200 ms on the first keystroke of every search. This caps the candidate
# set instead, and unions the app list back in (only ~150 rows, always cheap)
# so a launcher never loses its applications.
_SHORT_QUERY_SQL = """
    WITH matches AS (
        SELECT rowid AS id FROM files_fts WHERE files_fts MATCH ?1 LIMIT ?3
    ),
    apps AS (
        SELECT id FROM files
        WHERE kind = 'app'
          AND (name LIKE ?5 || '%' ESCAPE '\\' OR name LIKE '% ' || ?5 || '%' ESCAPE '\\')
    )
    SELECT f.path, f.name, f.kind, f.size
    FROM files f
    JOIN (SELECT id FROM matches UNION SELECT id FROM apps) t ON t.id = f.id
    ORDER BY
        CASE
            WHEN f.name = ?2 COLLATE NOCASE THEN 0
            WHEN f.name LIKE ?2 || '%' THEN 1
            ELSE 2
        END,
        CASE f.kind WHEN 'app' THEN 0 WHEN 'folder' THEN 1 ELSE 2 END,
        length(f.name),
        f.name
    LIMIT ?4
"""

_SIZE_PATTERN = re.compile(
    r"(?:size:)?(>=|<=|>|<)\s*(\d+(?:\.\d+)?)\s*(kb|mb|gb|tb|b)\b", re.IGNORECASE
)
_SIZE_UNITS = {"b": 1, "kb": 1024, "mb": 1024**2, "gb": 1024**3, "tb": 1024**4}
_SQL_OPERATORS = {">": ">", ">=": ">=", "<": "<", "<=": "<="}


def parse_size_filter(text: str) -> tuple[str, tuple[str, int] | None]:
    """Split 'video >10gb' into ('video', ('>', 10737418240))."""
    match = _SIZE_PATTERN.search(text)
    if not match:
        return text.strip(), None
    operator = _SQL_OPERATORS[match.group(1)]
    threshold = int(float(match.group(2)) * _SIZE_UNITS[match.group(3).lower()])
    remaining = (text[: match.start()] + " " + text[match.end():]).strip()
    return remaining, (operator, threshold)


def format_size(num_bytes: int | None) -> str:
    """Human-readable size, e.g. 10737418240 -> '10.0 GB'."""
    if num_bytes is None:
        return ""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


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
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(files)").fetchall()
            }
            if "size" not in columns:
                # Upgrade an index from before size support: the cached sizes
                # are unknown, so force one rescan.
                conn.execute("ALTER TABLE files ADD COLUMN size INTEGER")
                conn.execute("DELETE FROM meta WHERE key = 'last_scan'")
            # Created after the migration above, so old indexes work too.
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_files_size ON files(size)"
            )
            # The short-query plan unions the app list back in; without this
            # the LIKE falls back to a full table scan (~190 ms per keystroke).
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_files_kind ON files(kind)"
            )

    # -- indexing -----------------------------------------------------------
    def begin_scan(self) -> int:
        """Start (or resume) a scan. An interrupted scan keeps its id, so a
        restart continues where the last one left off instead of starting over."""
        conn = self._conn()
        with conn:
            row = conn.execute("SELECT value FROM meta WHERE key='scan_id'").fetchone()
            current = int(row[0]) if row else 0
            progress = conn.execute(
                "SELECT value FROM meta WHERE key='scan_in_progress'"
            ).fetchone()
            if progress and progress[0] == "1" and current > 0:
                return current  # resume
            scan_id = current + 1
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('scan_id', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(scan_id),),
            )
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('scan_in_progress', '1') "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            )
            return scan_id

    def finish_scan(self, scan_id: int) -> None:
        conn = self._conn()
        with conn:
            conn.execute("DELETE FROM files WHERE scan_id < ?", (scan_id,))
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('last_scan', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(time.time()),),
            )
            conn.execute(
                "INSERT INTO meta(key, value) VALUES('scan_in_progress', '0') "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            )
            # let SQLite re-run the query planner now that the data changed
            conn.execute("PRAGMA optimize")

    def bulk_mode(self, enable: bool) -> None:
        """Skip per-row FTS triggers while bulk inserting, then rebuild once.

        A full-drive scan inserts hundreds of thousands of rows; keeping the
        FTS index in sync row by row is by far the slowest part. Rebuilding
        the index once at the end is much faster.
        """
        conn = self._conn()
        with conn:
            if enable:
                conn.execute("DROP TRIGGER IF EXISTS files_ai")
                conn.execute("DROP TRIGGER IF EXISTS files_au")
            else:
                conn.executescript(_TRIGGERS)
                conn.execute("INSERT INTO files_fts(files_fts) VALUES('rebuild')")

    def last_scan(self) -> float:
        row = self._conn().execute(
            "SELECT value FROM meta WHERE key='last_scan'"
        ).fetchone()
        return float(row[0]) if row else 0.0

    def needs_scan(self, max_age_hours: float) -> bool:
        if self.count() == 0:
            return True
        return (time.time() - self.last_scan()) > max_age_hours * 3600

    def add_many(
        self, rows: list[tuple[str, str, str, float | None, int | None, int]]
    ) -> None:
        conn = self._conn()
        with conn:
            conn.executemany(_UPSERT, rows)

    def delete_paths(self, paths: list[str]) -> None:
        """Remove paths and everything under them (deleted files/folders)."""
        conn = self._conn()
        with conn:
            for path in paths:
                conn.execute(
                    "DELETE FROM files WHERE path = ? OR path LIKE ? ESCAPE '\\'",
                    (path, _like_escape(path) + "\\\\%"),
                )

    def add_aliases(self, rows: list[tuple[str, str]]) -> None:
        """Remember alternative names for apps ('chrome' -> Google Chrome)."""
        conn = self._conn()
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO app_aliases(alias, target) VALUES (?, ?)",
                rows,
            )

    def count(self) -> int:
        return self._conn().execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def shrink_memory(self) -> None:
        """Give SQLite's caches back to the OS after heavy work."""
        self._conn().execute("PRAGMA shrink_memory")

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
    def search(
        self, text: str, limit: int = 50
    ) -> list[tuple[str, str, str, int | None]]:
        """Exact FTS matches first; if too few, add fuzzy-ranked candidates.

        Supports size filters: '>10gb', 'video >100mb', 'size:<1mb'.
        Returns (path, name, kind, size) rows.
        """
        remaining, size_filter = parse_size_filter(text)
        tokens = re.findall(r"\w+", remaining, re.UNICODE)
        if not tokens:
            if size_filter is None:
                return []
            return self._size_search(*size_filter, limit)

        exact = self._fts_search(tokens, limit, size_filter)
        if len(exact) >= limit:
            return self._with_aliases(text, exact, limit)

        seen = {row[0] for row in exact}
        query = remaining.strip().lower()
        ranked: list[tuple[float, str, str, str, int | None]] = []
        for path, name, kind, size in self._fuzzy_candidates(tokens):
            if path in seen:
                continue
            if size_filter is not None and not _size_matches(size, *size_filter):
                continue
            score = _fuzzy_score(query, name.lower())
            if score >= FUZZY_THRESHOLD:
                ranked.append((score, path, name, kind, size))
        ranked.sort(
            key=lambda row: (-row[0], _KIND_RANK.get(row[3], 9), len(row[2]), row[2])
        )
        merged = exact + [
            (path, name, kind, size) for _s, path, name, kind, size in ranked
        ]
        return self._with_aliases(text, merged[:limit], limit)

    def _with_aliases(
        self, text: str, rows: list[tuple[str, str, str, int | None]], limit: int
    ) -> list[tuple[str, str, str, int | None]]:
        """Put app alias hits ('chrome', 'vs code') above regular results."""
        aliases = self._alias_targets(text)
        if not aliases:
            return rows
        alias_paths = {row[0] for row in aliases}
        merged = aliases + [row for row in rows if row[0] not in alias_paths]
        return merged[:limit]

    def _alias_targets(self, text: str) -> list[tuple[str, str, str, int | None]]:
        query = text.strip().lower()
        if not query:
            return []
        conn = self._conn()
        targets = conn.execute(
            "SELECT DISTINCT target FROM app_aliases "
            "WHERE alias LIKE ? || '%' ORDER BY length(alias) LIMIT 5",
            (query,),
        ).fetchall()
        rows = []
        for (target,) in targets:
            row = conn.execute(
                "SELECT path, name, kind, size FROM files WHERE path = ?", (target,)
            ).fetchone()
            if row:
                rows.append(row)
        return rows

    def _size_search(
        self, operator: str, threshold: int, limit: int
    ) -> list[tuple[str, str, str, int | None]]:
        sql = f"""
            SELECT path, name, kind, size
            FROM files
            WHERE size IS NOT NULL AND size {operator} ?
            ORDER BY size DESC
            LIMIT ?
        """
        return self._conn().execute(sql, (threshold, limit)).fetchall()

    def _fts_search(
        self,
        tokens: list[str],
        limit: int,
        size_filter: tuple[str, int] | None = None,
    ) -> list[tuple[str, str, str, int | None]]:
        match = " ".join(f'"{token}"*' for token in tokens)
        query = " ".join(tokens)
        if (
            size_filter is None
            and len(tokens) == 1
            and len(tokens[0]) <= SHORT_QUERY_MAX_LEN
        ):
            return self._short_query(tokens[0], limit)
        size_sql = ""
        params: list = [match, query, query]
        if size_filter is not None:
            size_sql = f"AND f.size IS NOT NULL AND f.size {size_filter[0]} ?"
            params.append(size_filter[1])
        params.append(limit)
        sql = f"""
            SELECT f.path, f.name, f.kind, f.size
            FROM files_fts
            JOIN files f ON f.id = files_fts.rowid
            WHERE files_fts MATCH ?
            {size_sql}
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
        return self._conn().execute(sql, params).fetchall()

    def _short_query(self, token: str, limit: int) -> list[tuple[str, str, str, int | None]]:
        """Answer a 1-3 character search without sorting every match.

        The candidate set is capped (past a few thousand rows the ordering of
        the tail is arbitrary anyway), while apps are unioned back in
        explicitly - there are only ~150 and they are what a launcher must
        never drop.
        """
        return self._conn().execute(
            _SHORT_QUERY_SQL,
            (f'"{token}"*', token, SHORT_QUERY_BOUND, limit, _like_escape(token)),
        ).fetchall()

    def _fuzzy_candidates(
        self, tokens: list[str]
    ) -> list[tuple[str, str, str, int | None]]:
        """Broaden the FTS query by shortening tokens until it hits something."""
        conn = self._conn()
        for cut in (4, 3, 2, 1):
            prefixes = [token[:cut] for token in tokens]
            match = " ".join(f'"{prefix}"*' for prefix in prefixes)
            try:
                rows = conn.execute(
                    """
                    SELECT f.path, f.name, f.kind, f.size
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
# Single tokens this short match tens of thousands of rows; sorting all of
# them (join + sort) costs 100-200 ms per keystroke. See _short_query_sql.
SHORT_QUERY_MAX_LEN = 3
SHORT_QUERY_BOUND = 5000  # rows of a huge match set worth sorting properly


def _size_matches(
    size: int | None, operator: str, threshold: int
) -> bool:
    if size is None:
        return False
    return {
        ">": size > threshold,
        ">=": size >= threshold,
        "<": size < threshold,
        "<=": size <= threshold,
    }[operator]


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_subsequence(needle: str, haystack: str) -> bool:
    iterator = iter(haystack)
    return all(char in iterator for char in needle)


def _fuzzy_score(query: str, name: str) -> float:
    """0-100 similarity between what was typed and a file/app name.

    The guards below never change the result: each branch is only skipped
    when its best possible score can no longer beat what we already have.
    That keeps rapidfuzz off the hot path for the 3000 candidates a single
    query can pull in.
    """
    global _fuzz
    if _fuzz is None:
        from rapidfuzz import fuzz as _fuzz_module

        _fuzz = _fuzz_module
    if name == query:
        return 100.0
    score = float(_fuzz.WRatio(query, name))
    if score < 82.0:
        if name.startswith(query):
            score = 82.0
        elif len(query) >= 2 and score < 75.0 and _is_subsequence(query, name):
            gap_penalty = min(len(name) - len(query), 20) * 0.5
            score = max(score, 75.0 - gap_penalty)
    if score < 85.0:  # partial_ratio can never contribute more than 85
        score = max(score, _fuzz.partial_ratio(query, name) * 0.85)
    return score
