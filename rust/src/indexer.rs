//! Drive scanner and app discovery for the Rust port.

use std::ffi::OsStr;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

use walkdir::os::windows::MetadataExt;
use walkdir::WalkDir;
use windows_sys::Win32::Storage::FileSystem::{GetDriveTypeW, GetLogicalDrives};

use crate::config::{
    EXCLUDED_DIR_NAMES, FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_REPARSE_POINT,
    FILE_ATTRIBUTE_SYSTEM,
};
use crate::settings_catalog::SETTINGS_PAGES;

const DRIVE_FIXED: u32 = 3;
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub struct Entry {
    pub path: String,
    pub name: String,
    pub kind: &'static str,
    pub mtime: Option<f64>,
}

fn mtime_of(md: &std::fs::Metadata) -> Option<f64> {
    md.modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs_f64())
}

/// Roots of all fixed drives, e.g. ["C:\\", "D:\\"].
pub fn fixed_drives() -> Vec<String> {
    let mut drives = Vec::new();
    let mask = unsafe { GetLogicalDrives() };
    for i in 0..26u32 {
        if mask & (1 << i) == 0 {
            continue;
        }
        let root = format!("{}:\\", (b'A' + i as u8) as char);
        let wide: Vec<u16> = root.encode_utf16().chain(std::iter::once(0)).collect();
        if unsafe { GetDriveTypeW(wide.as_ptr()) } == DRIVE_FIXED {
            drives.push(root);
        }
    }
    drives
}

fn is_excluded_dir(name: &OsStr) -> bool {
    let name = name.to_string_lossy().to_lowercase();
    EXCLUDED_DIR_NAMES.contains(&name.as_str())
}

/// Walk one root, yielding indexable entries (system clutter filtered out).
pub fn walk_root(root: &str) -> impl Iterator<Item = Entry> {
    WalkDir::new(root)
        .into_iter()
        .filter_entry(|entry| {
            if !entry.file_type().is_dir() {
                return true;
            }
            if is_excluded_dir(entry.file_name()) {
                return false;
            }
            match entry.metadata() {
                Ok(md) => md.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT == 0,
                Err(_) => false,
            }
        })
        .filter_map(|entry| {
            let entry = entry.ok()?;
            if entry.depth() == 0 {
                return None; // skip the root itself
            }
            let md = entry.metadata().ok()?;
            let attrs = md.file_attributes();
            if attrs & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
                return None;
            }
            let path = entry.path().to_string_lossy().to_string();
            let name = entry.file_name().to_string_lossy().to_string();
            if entry.file_type().is_dir() {
                Some(Entry {
                    path,
                    name,
                    kind: "folder",
                    mtime: None,
                })
            } else if entry.file_type().is_file() {
                if attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM) != 0 {
                    return None;
                }
                let mtime = std::fs::metadata(entry.path())
                    .ok()
                    .and_then(|m| mtime_of(&m));
                Some(Entry {
                    path,
                    name,
                    kind: "file",
                    mtime,
                })
            } else {
                None
            }
        })
}

/// Index rows for a freshly created/changed path (and its children).
pub fn rows_for(path: &str, scan_id: i64) -> Vec<crate::db::Row> {
    use std::os::windows::fs::MetadataExt as StdMetadataExt;

    let mut rows = Vec::new();
    let Ok(md) = std::fs::metadata(path) else {
        return rows;
    };
    let attrs = md.file_attributes();
    if attrs & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
        return rows;
    }
    let name = Path::new(path)
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_default();
    if md.is_dir() {
        rows.push((path.to_string(), name, "folder".to_string(), None, scan_id));
        for entry in walk_root(path) {
            rows.push((
                entry.path,
                entry.name,
                entry.kind.to_string(),
                entry.mtime,
                scan_id,
            ));
        }
    } else if attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM) == 0 {
        rows.push((
            path.to_string(),
            name,
            "file".to_string(),
            mtime_of(&md),
            scan_id,
        ));
    }
    rows
}

/// Start Menu + desktop shortcuts (launchable apps).
pub fn start_menu_apps() -> Vec<Entry> {
    let mut roots: Vec<PathBuf> = Vec::new();
    if let Ok(dir) = std::env::var("ProgramData") {
        roots.push(Path::new(&dir).join(r"Microsoft\Windows\Start Menu\Programs"));
    }
    if let Ok(dir) = std::env::var("APPDATA") {
        roots.push(Path::new(&dir).join(r"Microsoft\Windows\Start Menu\Programs"));
    }
    if let Ok(dir) = std::env::var("USERPROFILE") {
        roots.push(Path::new(&dir).join("Desktop"));
    }
    roots.push(PathBuf::from(r"C:\Users\Public\Desktop"));

    let mut apps = Vec::new();
    for root in roots {
        for entry in WalkDir::new(root).into_iter().filter_map(|e| e.ok()) {
            if !entry.file_type().is_file() {
                continue;
            }
            let is_lnk = entry
                .path()
                .extension()
                .map(|e| e.eq_ignore_ascii_case("lnk"))
                .unwrap_or(false);
            if !is_lnk {
                continue;
            }
            let name = entry
                .path()
                .file_stem()
                .map(|s| s.to_string_lossy().to_string())
                .unwrap_or_default();
            let mtime = std::fs::metadata(entry.path())
                .ok()
                .and_then(|m| mtime_of(&m));
            apps.push(Entry {
                path: entry.path().to_string_lossy().to_string(),
                name,
                kind: "app",
                mtime,
            });
        }
    }
    apps
}

/// Microsoft Store / UWP apps (no shortcut files exist for these).
pub fn uwp_apps() -> Vec<Entry> {
    let script = "Get-StartApps | Where-Object { $_.AppID -like '*!*' } | \
                  ForEach-Object { \"$($_.Name)|$($_.AppID)\" }";
    let output = std::process::Command::new("powershell")
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
    let Ok(output) = output else {
        return Vec::new();
    };
    String::from_utf8_lossy(&output.stdout)
        .lines()
        .filter_map(|line| {
            let (name, app_id) = line.rsplit_once('|')?;
            if name.is_empty() || app_id.is_empty() {
                return None;
            }
            Some(Entry {
                path: format!("shell:AppsFolder\\{app_id}"),
                name: name.to_string(),
                kind: "app",
                mtime: None,
            })
        })
        .collect()
}

/// Windows Settings pages from the catalog.
pub fn settings_entries() -> Vec<Entry> {
    SETTINGS_PAGES
        .iter()
        .map(|(name, uri)| Entry {
            path: uri.to_string(),
            name: name.to_string(),
            kind: "setting",
            mtime: None,
        })
        .collect()
}
