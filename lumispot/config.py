"""App-wide constants and paths."""

import os
from pathlib import Path

APP_NAME = "Lumispot"

# Where the search index lives (kept out of the repo on purpose).
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
DB_PATH = DATA_DIR / "index.db"

# UI font (bundled in assets/fonts so it works on any PC).
FONT_FAMILY = "Inter"
FONT_FILES = ("Inter-Regular.ttf", "Inter-Medium.ttf", "Inter-SemiBold.ttf")

# Directory names that are never indexed (matched case-insensitively).
EXCLUDED_DIR_NAMES = {
    # Windows system clutter
    "windows",
    "appdata",  # Local / LocalLow / Roaming - app data, not user files
    "$recycle.bin",
    "system volume information",
    "$winreagent",
    "$windows.~bt",
    "recovery",
    "perflogs",
    # Dev / build clutter
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
}

# Max number of search results shown in the UI.
MAX_RESULTS = 50

# Re-scan the drives automatically if the index is older than this.
RESCAN_AFTER_HOURS = 6

# Global hotkey: Alt+Space
HOTKEY_MODIFIERS_ALT = True
