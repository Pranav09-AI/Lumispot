"""Check GitHub for a newer release.

This is the only network access in Lumispot: it asks the public GitHub
API for the latest release tag, sends no personal data, and can be
turned off from the tray menu.
"""

import json
import re
import urllib.request

from PySide6.QtCore import QThread, Signal

from lumispot import __version__

RELEASES_API = "https://api.github.com/repos/Pranav09-AI/Lumispot/releases/latest"


def _version_tuple(text: str) -> tuple[int, ...]:
    numbers = [int(n) for n in re.findall(r"\d+", text)[:3]]
    return tuple(numbers) if numbers else (0,)


def check_for_update(timeout: float = 10.0) -> tuple[str, str] | None:
    """Return (tag, url) if a newer release exists than this build."""
    request = urllib.request.Request(
        RELEASES_API, headers={"User-Agent": "Lumispot"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    tag = data.get("tag_name") or ""
    url = data.get("html_url") or ""
    if tag and _version_tuple(tag) > _version_tuple(__version__):
        return tag, url
    return None


class UpdateCheck(QThread):
    """Runs the check off the UI thread and reports a newer release."""

    found = Signal(str, str)  # tag, url

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            result = check_for_update()
        except (OSError, ValueError):
            return  # offline or API hiccup - stay quiet
        if result is not None:
            tag, url = result
            self.found.emit(tag, url)
