"""Extension-based categories for search results."""

MEDIA_EXTENSIONS = frozenset(
    {
        # video
        "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
        # audio
        "mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus", "aiff",
        # images
        "jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "ico", "tif",
        "tiff", "heic",
    }
)

DOCUMENT_EXTENSIONS = frozenset(
    {
        "pdf", "doc", "docx", "txt", "md", "rtf", "xls", "xlsx", "ppt", "pptx",
        "csv", "odt", "ods", "epub",
    }
)

CODE_EXTENSIONS = frozenset(
    {
        "py", "pyi", "pyc", "js", "mjs", "cjs", "jsx", "ts", "tsx", "json",
        "xml", "yaml", "yml", "toml", "ini", "cfg", "conf", "h", "hpp", "c",
        "cc", "cpp", "cxx", "cs", "java", "class", "jar", "dll", "pyd", "lib",
        "obj", "so", "a", "o", "lock", "lua", "rb", "php", "sql", "sh", "ps1",
        "bat", "cmd", "vue", "svelte", "go", "rs", "swift", "kt", "dart", "r",
        "pl",
    }
)


def extension(path: str) -> str:
    name = path.rsplit("\\", 1)[-1]
    parts = name.rsplit(".", 1)
    return parts[1].lower() if len(parts) == 2 else ""


def category(path: str, kind: str) -> str:
    """Return one of: app, folder, media, document, code, other."""
    if kind == "app":
        return "app"
    if kind == "folder":
        return "folder"
    ext = extension(path)
    if ext in MEDIA_EXTENSIONS:
        return "media"
    if ext in DOCUMENT_EXTENSIONS:
        return "document"
    if ext in CODE_EXTENSIONS:
        return "code"
    return "other"
