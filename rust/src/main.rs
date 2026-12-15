//! Lumispot core engine (Rust port) - CLI for now.
//!
//!   lumispot scan [root]      index all fixed drives (or one root)
//!   lumispot search <text>    query the index
//!
//! The index lives in %LOCALAPPDATA%\Lumispot\index.db (override: LUMISPOT_DB).

mod config;
mod db;
mod indexer;
mod search;

use std::path::PathBuf;
use std::time::Instant;

fn db_path() -> PathBuf {
    if let Ok(custom) = std::env::var("LUMISPOT_DB") {
        return PathBuf::from(custom);
    }
    let base = std::env::var("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("."));
    base.join(config::APP_NAME).join("index.db")
}

fn scan(root: Option<String>) -> Result<(), Box<dyn std::error::Error>> {
    let roots = match root {
        Some(root) => vec![root],
        None => indexer::fixed_drives(),
    };
    let mut db = db::IndexDb::open(&db_path())?;
    let scan_id = db.next_scan_id()?;
    let started = Instant::now();
    let mut count: u64 = 0;
    let mut batch: Vec<db::Row> = Vec::with_capacity(2000);

    for root in &roots {
        println!("scanning {root}");
        for entry in indexer::walk_root(root) {
            batch.push((
                entry.path,
                entry.name,
                entry.kind.to_string(),
                entry.mtime,
                scan_id,
            ));
            count += 1;
            if batch.len() >= 2000 {
                db.add_many(&batch)?;
                batch.clear();
                if count % 20000 == 0 {
                    println!("  {count} entries...");
                }
            }
        }
    }
    db.add_many(&batch)?;
    db.purge_stale(scan_id)?;
    db.set_last_scan(None)?;
    println!(
        "indexed {count} entries in {:.1}s ({} rows total)",
        started.elapsed().as_secs_f64(),
        db.count()?
    );
    Ok(())
}

fn search_cmd(args: &[String]) -> Result<(), Box<dyn std::error::Error>> {
    let query = args.join(" ");
    if query.trim().is_empty() {
        eprintln!("usage: lumispot search <text>");
        return Ok(());
    }
    let db = db::IndexDb::open(&db_path())?;
    let started = Instant::now();
    let results = db.search(&query, config::MAX_RESULTS)?;
    let ms = started.elapsed().as_secs_f64() * 1000.0;
    println!("{} results in {ms:.1} ms", results.len());
    for (path, _name, kind) in results.iter().take(15) {
        println!("  [{kind}] {path}");
    }
    Ok(())
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("scan") => scan(args.get(1).cloned()),
        Some("search") => search_cmd(&args[1..]),
        _ => {
            println!("Lumispot core engine\n");
            println!("  lumispot scan [root]     index all fixed drives (or one root)");
            println!("  lumispot search <text>   query the index");
            Ok(())
        }
    }
}
