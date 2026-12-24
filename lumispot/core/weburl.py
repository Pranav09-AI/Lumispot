"""Recognising text that should open in the browser instead of the index.

Deliberately conservative: Lumispot never fetches anything itself. A match
here only means "hand this string to the default browser", so a typo must
never turn a file search into a web request. The TLD whitelist is what keeps
`notes.txt`, `report.pdf` and `Lumispot.spec` behaving like files.
"""

import re
from urllib.parse import urlparse

# Generic TLDs people actually type, plus the country codes that show up in
# day-to-day links. Anything else (.txt, .py, .md, .spec ...) stays a file.
_TLDS = {
    # generic
    "com", "org", "net", "info", "biz", "io", "dev", "app", "ai", "co",
    "tv", "me", "xyz", "site", "online", "tech", "store", "blog", "cloud",
    "sh", "fm", "gg", "is", "ly", "to", "wtf", "fun", "page", "news",
    "wiki", "edu", "gov", "mil", "int", "eu",
    # countries
    "us", "uk", "ca", "au", "in", "de", "fr", "nl", "it", "es", "pt",
    "jp", "cn", "ru", "br", "mx", "ch", "se", "no", "fi", "dk", "pl",
    "tr", "za", "nz", "ie", "sg", "hk", "kr", "ua", "ro", "gr", "cz",
    "hu", "at", "be", "il", "ar", "cl",
}

_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
_HOST_RE = re.compile(rf"^(?:{_LABEL}\.)*{_LABEL}$", re.IGNORECASE)

_PATH_START = "/?#"
_TRAILING = ".,;:'\"\u201d\u2019"


def _host_ok(host: str) -> bool:
    host = host.strip("[]").lower()
    if host == "localhost":
        return True
    labels = host.split(".")
    if len(labels) < 2:
        return False
    if len(labels) == 4 and all(part.isdigit() for part in labels):
        # IPv4 - e.g. http://192.168.1.5:8080 on the local network
        return all(0 <= int(part) <= 255 for part in labels)
    if not _HOST_RE.match(host):
        return False
    return labels[-1] in _TLDS


def detect_url(text: str) -> str | None:
    """Return a browser-ready URL when the text looks like one, else None."""
    raw = text.strip().rstrip(_TRAILING)
    if not raw or any(ch.isspace() for ch in raw):
        return None  # sentences and multi-word searches are not URLs

    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return None
        host = parsed.netloc.rsplit("@", 1)[-1].split(":", 1)[0]
        return raw if _host_ok(host) else None

    # split "host:port/path?query#frag" into the host part and the tail
    head = raw
    tail = ""
    for i, ch in enumerate(raw):
        if ch in _PATH_START:
            head, tail = raw[:i], raw[i:]
            break

    if head.lower().startswith("www."):
        head = head[4:]

    host, port = head, ""
    if ":" in head:
        possible_host, possible_port = head.rsplit(":", 1)
        if possible_port.isdigit():
            host, port = possible_host, ":" + possible_port

    if host.lower() == "localhost" and not port:
        return None  # bare 'localhost' is more likely a folder than a site
    if not _host_ok(host):
        return None
    return f"https://{host.lower()}{port}{tail}"


def display_url(url: str) -> str:
    """`https://youtube.com/watch?v=x` -> `youtube.com/watch?v=x`."""
    for scheme in ("https://", "http://"):
        if url.startswith(scheme):
            return url[len(scheme):]
    return url
