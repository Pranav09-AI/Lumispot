//! Lumispot - Spotlight-style launcher and instant file search for Windows.
//!
//! GUI:        lumispot.exe
//! Dev tools:  lumispot.exe scan [root] / lumispot.exe search <text>

mod autostart;
mod config;
mod db;
mod filetypes;
mod hotkey;
mod indexer;
mod launcher;
mod search;
mod settings_catalog;
mod ui;
mod watcher;

use std::path::PathBuf;
use std::time::Instant;

use eframe::egui;

pub fn db_path() -> PathBuf {
    if let Ok(custom) = std::env::var("LUMISPOT_DB") {
        return PathBuf::from(custom);
    }
    let base = std::env::var("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("."));
    base.join(config::APP_NAME).join("index.db")
}

/// False if another Lumispot instance is already running.
fn single_instance() -> bool {
    use windows_sys::Win32::Foundation::{GetLastError, ERROR_ALREADY_EXISTS};
    use windows_sys::Win32::System::Threading::CreateMutexW;

    let name: Vec<u16> = "LumispotSingleInstance"
        .encode_utf16()
        .chain(std::iter::once(0))
        .collect();
    // The handle is intentionally leaked so the mutex lives as long as us.
    unsafe {
        CreateMutexW(std::ptr::null(), 0, name.as_ptr());
        GetLastError() != ERROR_ALREADY_EXISTS
    }
}

fn screen_size() -> (i32, i32) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GetSystemMetrics, SM_CXSCREEN, SM_CYSCREEN,
    };
    unsafe { (GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN)) }
}

fn run_gui() -> eframe::Result {
    if !single_instance() {
        return Ok(());
    }
    let (screen_width, screen_height) = screen_size();
    let x = (screen_width as f32 - ui::WINDOW_WIDTH) / 2.0;
    let y = screen_height as f32 * 0.22;

    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([ui::WINDOW_WIDTH, ui::COLLAPSED_HEIGHT])
            .with_position([x, y])
            .with_decorations(false)
            .with_transparent(true)
            .with_always_on_top()
            .with_resizable(false)
            .with_taskbar(false),
        ..Default::default()
    };
    eframe::run_native(
        "Lumispot",
        options,
        Box::new(|_cc| Ok(Box::new(ui::LumispotApp::new()))),
    )
}

// -- dev CLI (parity testing against the Python engine) ---------------------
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

    let mut push = |db: &mut db::IndexDb, batch: &mut Vec<db::Row>| -> rusqlite::Result<()> {
        db.add_many(batch)?;
        batch.clear();
        Ok(())
    };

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
                push(&mut db, &mut batch)?;
            }
        }
    }
    for entry in indexer::start_menu_apps()
        .into_iter()
        .chain(indexer::uwp_apps())
        .chain(indexer::settings_entries())
    {
        batch.push((
            entry.path,
            entry.name,
            entry.kind.to_string(),
            entry.mtime,
            scan_id,
        ));
        count += 1;
    }
    push(&mut db, &mut batch)?;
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

fn main() -> eframe::Result {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("scan") => {
            if let Err(error) = scan(args.get(1).cloned()) {
                eprintln!("scan failed: {error}");
            }
            Ok(())
        }
        Some("search") => {
            if let Err(error) = search_cmd(&args[1..]) {
                eprintln!("search failed: {error}");
            }
            Ok(())
        }
        _ => run_gui(),
    }
}
