//! Drive scanner for the Rust port.

use std::ffi::OsStr;
use std::time::UNIX_EPOCH;

use walkdir::os::windows::MetadataExt;
use walkdir::WalkDir;
use windows_sys::Win32::Storage::FileSystem::{GetDriveTypeW, GetLogicalDrives};

use crate::config::{
    EXCLUDED_DIR_NAMES, FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_REPARSE_POINT,
    FILE_ATTRIBUTE_SYSTEM,
};

const DRIVE_FIXED: u32 = 3;

pub struct Entry {
    pub path: String,
    pub name: String,
    pub kind: &'static str,
    pub mtime: Option<f64>,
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
                let mtime = md
                    .modified()
                    .ok()
                    .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
                    .map(|d| d.as_secs_f64());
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
