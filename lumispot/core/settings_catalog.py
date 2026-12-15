"""Catalog of Windows Settings pages, searchable from Lumispot."""

from lumispot.core.db import _fuzzy_score

# (name shown in results, ms-settings URI)
SETTINGS_PAGES = [
    # System
    ("Display", "ms-settings:display"),
    ("Sound", "ms-settings:sound"),
    ("Notifications", "ms-settings:notifications"),
    ("Focus Assist", "ms-settings:quiethours"),
    ("Power & Battery", "ms-settings:powersleep"),
    ("Storage", "ms-settings:storagesense"),
    ("Nearby Sharing", "ms-settings:nearbysharing"),
    ("Multi-tasking", "ms-settings:multitasking"),
    ("Clipboard", "ms-settings:clipboard"),
    ("About", "ms-settings:about"),
    # Network
    ("Wi-Fi", "ms-settings:network-wifi"),
    ("Ethernet", "ms-settings:network-ethernet"),
    ("VPN", "ms-settings:network-vpn"),
    ("Proxy", "ms-settings:network-proxy"),
    ("Mobile Hotspot", "ms-settings:network-mobilehotspot"),
    ("Airplane Mode", "ms-settings:network-airplanemode"),
    # Bluetooth & devices
    ("Bluetooth", "ms-settings:bluetooth"),
    ("Printers & Scanners", "ms-settings:printers"),
    ("Mouse", "ms-settings:mousetouchpad"),
    ("Touchpad", "ms-settings:devices-touchpad"),
    ("Keyboard", "ms-settings:keyboard"),
    ("Pen & Windows Ink", "ms-settings:pen"),
    ("Cameras", "ms-settings:camera"),
    ("Phone Link", "ms-settings:mobile-devices"),
    # Personalization
    ("Background", "ms-settings:personalization-background"),
    ("Colors", "ms-settings:personalization-colors"),
    ("Lock Screen", "ms-settings:lockscreen"),
    ("Themes", "ms-settings:themes"),
    ("Taskbar", "ms-settings:taskbar"),
    ("Fonts", "ms-settings:fonts"),
    # Apps
    ("Apps & Features", "ms-settings:appsfeatures"),
    ("Default Apps", "ms-settings:defaultapps"),
    ("Startup Apps", "ms-settings:startupapps"),
    ("Installed Apps", "ms-settings:installed-apps"),
    # Accounts
    ("Your Account", "ms-settings:yourinfo"),
    ("Sign-in Options", "ms-settings:signinoptions"),
    ("Family", "ms-settings:family-group"),
    # Time & language
    ("Date & Time", "ms-settings:dateandtime"),
    ("Language", "ms-settings:regionlanguage"),
    # Gaming
    ("Game Bar", "ms-settings:gaming-gamebar"),
    ("Game Mode", "ms-settings:gaming-gamemode"),
    # Accessibility
    ("Accessibility", "ms-settings:easeofaccess"),
    ("Magnifier", "ms-settings:easeofaccess-magnifier"),
    ("Narrator", "ms-settings:easeofaccess-narrator"),
    # Privacy & security
    ("Privacy", "ms-settings:privacy"),
    ("Location", "ms-settings:privacy-location"),
    ("Microphone", "ms-settings:privacy-microphone"),
    ("Camera Privacy", "ms-settings:privacy-webcam"),
    ("Windows Security", "windowsdefender:"),
    # Updates
    ("Windows Update", "ms-settings:windowsupdate"),
    ("Update History", "ms-settings:windowsupdate-history"),
    ("Recovery", "ms-settings:recovery"),
    ("Developer Settings", "ms-settings:developers"),
    ("Night Light", "ms-settings:nightlight"),
]


def search_pages(text: str, limit: int = 4) -> list[tuple[str, str, str]]:
    """Return (target, name, 'setting') rows for the query, best first."""
    query = text.strip().lower()
    if not query:
        return []
    scored = []
    for name, uri in SETTINGS_PAGES:
        score = _fuzzy_score(query, name.lower())
        if score >= 72:  # short names -> be strict, or "wifi" matches "magnifier"
            scored.append((score, name, uri))
    scored.sort(key=lambda row: (-row[0], len(row[1]), row[1]))
    return [(uri, name, "setting") for _score, name, uri in scored[:limit]]
