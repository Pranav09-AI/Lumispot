"""Opening files, folders and apps."""

import os
import subprocess


def open_path(path: str) -> bool:
    """Open a file/folder with its default handler, or launch an app."""
    if path.startswith("shell:AppsFolder\\"):
        # UWP / Microsoft Store app - the shell knows how to launch these
        try:
            subprocess.Popen(["explorer.exe", path])
            return True
        except OSError:
            return False
    try:
        os.startfile(path)  # Windows: respects file associations and .lnk files
        return True
    except OSError:
        try:
            subprocess.Popen(["explorer", path])
            return True
        except OSError:
            return False
