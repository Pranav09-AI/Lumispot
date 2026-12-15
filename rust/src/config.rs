//! App-wide constants.

pub const APP_NAME: &str = "Lumispot";

/// Directory names that are never indexed (matched case-insensitively).
pub const EXCLUDED_DIR_NAMES: &[&str] = &[
    // Windows system clutter
    "windows",
    "appdata",
    "$recycle.bin",
    "system volume information",
    "$winreagent",
    "$windows.~bt",
    "recovery",
    "perflogs",
    // Dev / build clutter
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
];

pub const MAX_RESULTS: usize = 50;

pub const RESCAN_AFTER_HOURS: f64 = 6.0;

pub const FILE_ATTRIBUTE_HIDDEN: u32 = 0x2;
pub const FILE_ATTRIBUTE_SYSTEM: u32 = 0x4;
pub const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
