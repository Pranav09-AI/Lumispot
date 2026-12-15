//! Extension-based categories for search results.

pub const MEDIA_EXTENSIONS: &[&str] = &[
    // video
    "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
    // audio
    "mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus", "aiff",
    // images
    "jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "ico", "tif", "tiff", "heic",
];

pub const DOCUMENT_EXTENSIONS: &[&str] = &[
    "pdf", "doc", "docx", "txt", "md", "rtf", "xls", "xlsx", "ppt", "pptx", "csv", "odt", "ods",
    "epub",
];

pub const CODE_EXTENSIONS: &[&str] = &[
    "py", "pyi", "pyc", "js", "mjs", "cjs", "jsx", "ts", "tsx", "json", "xml", "yaml", "yml",
    "toml", "ini", "cfg", "conf", "h", "hpp", "c", "cc", "cpp", "cxx", "cs", "java", "class",
    "jar", "dll", "pyd", "lib", "obj", "so", "a", "o", "lock", "lua", "rb", "php", "sql", "sh",
    "ps1", "bat", "cmd", "vue", "svelte", "go", "rs", "swift", "kt", "dart", "r", "pl",
];

pub fn extension(path: &str) -> String {
    let name = path.rsplit('\\').next().unwrap_or(path);
    match name.rsplit_once('.') {
        Some((_stem, ext)) => ext.to_lowercase(),
        None => String::new(),
    }
}

/// One of: app, folder, setting, media, document, code, other.
pub fn category(path: &str, kind: &str) -> &'static str {
    match kind {
        "app" => return "app",
        "folder" => return "folder",
        "setting" => return "setting",
        _ => {}
    }
    let ext = extension(path);
    let ext = ext.as_str();
    if MEDIA_EXTENSIONS.contains(&ext) {
        "media"
    } else if DOCUMENT_EXTENSIONS.contains(&ext) {
        "document"
    } else if CODE_EXTENSIONS.contains(&ext) {
        "code"
    } else {
        "other"
    }
}
