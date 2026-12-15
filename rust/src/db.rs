//! SQLite index storage with a full-text search table (FTS5).

use std::path::Path;

use rusqlite::{params, Connection, Result};

const SCHEMA: &str = r#"
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id       INTEGER PRIMARY KEY,
    path     TEXT NOT NULL UNIQUE,
    name     TEXT NOT NULL,
    kind     TEXT NOT NULL,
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
"#;

const UPSERT: &str = "
INSERT INTO files(path, name, kind, mtime, scan_id)
VALUES (?1, ?2, ?3, ?4, ?5)
ON CONFLICT(path) DO UPDATE SET
    name    = excluded.name,
    kind    = excluded.kind,
    mtime   = excluded.mtime,
    scan_id = excluded.scan_id
";

pub type Row = (String, String, String, Option<f64>, i64);

pub struct IndexDb {
    conn: Connection,
}

impl IndexDb {
    pub fn open(path: &Path) -> Result<Self> {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent).ok();
        }
        let conn = Connection::open(path)?;
        conn.execute_batch("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;")?;
        conn.execute_batch(SCHEMA)?;
        Ok(Self { conn })
    }

    pub fn next_scan_id(&mut self) -> Result<i64> {
        let current: Option<String> = self
            .conn
            .query_row("SELECT value FROM meta WHERE key='scan_id'", [], |row| {
                row.get(0)
            })
            .ok();
        let scan_id = current.and_then(|v| v.parse::<i64>().ok()).unwrap_or(0) + 1;
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES('scan_id', ?1)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            params![scan_id.to_string()],
        )?;
        Ok(scan_id)
    }

    pub fn set_last_scan(&mut self, when: Option<f64>) -> Result<()> {
        let now = when.unwrap_or_else(|| {
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_secs_f64())
                .unwrap_or(0.0)
        });
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES('last_scan', ?1)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            params![now.to_string()],
        )?;
        Ok(())
    }

    pub fn add_many(&mut self, rows: &[Row]) -> Result<()> {
        let tx = self.conn.transaction()?;
        {
            let mut stmt = tx.prepare(UPSERT)?;
            for (path, name, kind, mtime, scan_id) in rows {
                stmt.execute(params![path, name, kind, mtime, scan_id])?;
            }
        }
        tx.commit()
    }

    pub fn purge_stale(&mut self, scan_id: i64) -> Result<usize> {
        self.conn
            .execute("DELETE FROM files WHERE scan_id < ?1", params![scan_id])
    }

    pub fn count(&self) -> Result<i64> {
        self.conn
            .query_row("SELECT COUNT(*) FROM files", [], |row| row.get(0))
    }

    pub fn delete_paths(&mut self, paths: &[String]) -> Result<usize> {
        let tx = self.conn.transaction()?;
        let mut removed = 0;
        for path in paths {
            let escaped = path
                .replace('\\', "\\\\")
                .replace('%', "\\%")
                .replace('_', "\\_");
            let pattern = format!("{}\\\\%", escaped);
            removed += tx.execute(
                "DELETE FROM files WHERE path = ?1 OR path LIKE ?2 ESCAPE '\\'",
                params![path, pattern],
            )?;
        }
        tx.commit()?;
        Ok(removed)
    }

    // -- small key/value settings -------------------------------------------
    pub fn get_meta(&self, key: &str) -> Option<String> {
        self.conn
            .query_row("SELECT value FROM meta WHERE key = ?1", params![key], |row| {
                row.get(0)
            })
            .ok()
    }

    pub fn set_meta(&mut self, key: &str, value: &str) -> Result<()> {
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?1, ?2)
             ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            params![key, value],
        )?;
        Ok(())
    }

    pub fn last_scan(&self) -> f64 {
        self.get_meta("last_scan")
            .and_then(|value| value.parse::<f64>().ok())
            .unwrap_or(0.0)
    }

    pub fn needs_scan(&self, max_age_hours: f64) -> bool {
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs_f64())
            .unwrap_or(0.0);
        self.count().unwrap_or(0) == 0 || (now - self.last_scan()) > max_age_hours * 3600.0
    }

    // -- searching ----------------------------------------------------------
    pub fn search(&self, text: &str, limit: usize) -> Result<Vec<(String, String, String)>> {
        let tokens = crate::search::tokens(text);
        if tokens.is_empty() {
            return Ok(Vec::new());
        }
        let exact = self.fts_search(&tokens, limit)?;
        if exact.len() >= limit {
            return Ok(exact);
        }

        let seen: std::collections::HashSet<String> =
            exact.iter().map(|row| row.0.clone()).collect();
        let query = text.trim().to_lowercase();
        let mut ranked: Vec<(f64, String, String, String)> = Vec::new();
        for (path, name, kind) in self.fuzzy_candidates(&tokens)? {
            if seen.contains(path.as_str()) {
                continue;
            }
            if let Some(score) = crate::search::fuzzy_score(&query, &name.to_lowercase()) {
                ranked.push((score, path, name, kind));
            }
        }
        ranked.sort_by(|a, b| {
            b.0.partial_cmp(&a.0)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| crate::search::kind_rank(&a.3).cmp(&crate::search::kind_rank(&b.3)))
                .then_with(|| a.2.len().cmp(&b.2.len()))
                .then_with(|| a.2.cmp(&b.2))
        });

        let mut merged = exact;
        merged.extend(ranked.into_iter().take(limit).map(|r| (r.1, r.2, r.3)));
        merged.truncate(limit);
        Ok(merged)
    }

    fn fts_search(&self, tokens: &[String], limit: usize) -> Result<Vec<(String, String, String)>> {
        let match_query = tokens
            .iter()
            .map(|token| format!("\"{}\"*", token))
            .collect::<Vec<_>>()
            .join(" ");
        let joined = tokens.join(" ");
        let mut stmt = self.conn.prepare(
            "SELECT f.path, f.name, f.kind
             FROM files_fts
             JOIN files f ON f.id = files_fts.rowid
             WHERE files_fts MATCH ?1
             ORDER BY
                CASE
                    WHEN f.name = ?2 COLLATE NOCASE THEN 0
                    WHEN f.name LIKE ?2 || '%' THEN 1
                    ELSE 2
                END,
                CASE f.kind WHEN 'app' THEN 0 WHEN 'folder' THEN 1 ELSE 2 END,
                length(f.name),
                f.name
             LIMIT ?3",
        )?;
        let rows = stmt
            .query_map(params![match_query, joined, limit as i64], |row| {
                Ok((row.get(0)?, row.get(1)?, row.get(2)?))
            })?
            .collect::<Result<Vec<_>>>()?;
        Ok(rows)
    }

    fn fuzzy_candidates(&self, tokens: &[String]) -> Result<Vec<(String, String, String)>> {
        for cut in [4usize, 3, 2, 1] {
            let match_query = tokens
                .iter()
                .map(|token| {
                    let prefix: String = token.chars().take(cut).collect();
                    format!("\"{}\"*", prefix)
                })
                .collect::<Vec<_>>()
                .join(" ");
            let mut stmt = match self.conn.prepare(
                "SELECT f.path, f.name, f.kind
                 FROM files_fts
                 JOIN files f ON f.id = files_fts.rowid
                 WHERE files_fts MATCH ?1
                 ORDER BY length(f.name)
                 LIMIT ?2",
            ) {
                Ok(stmt) => stmt,
                Err(_) => continue,
            };
            let rows = stmt
                .query_map(params![match_query, 3000i64], |row| {
                    Ok((row.get(0)?, row.get(1)?, row.get(2)?))
                })?
                .collect::<Result<Vec<_>>>()?;
            if !rows.is_empty() {
                return Ok(rows);
            }
        }
        Ok(Vec::new())
    }
}
