//! Catalog of Windows Settings pages, searchable from Lumispot.

use crate::search::fuzzy_score;

pub const SETTINGS_PAGES: &[(&str, &str)] = &[
    // System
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
    // Network
    ("Wi-Fi", "ms-settings:network-wifi"),
    ("Ethernet", "ms-settings:network-ethernet"),
    ("VPN", "ms-settings:network-vpn"),
    ("Proxy", "ms-settings:network-proxy"),
    ("Mobile Hotspot", "ms-settings:network-mobilehotspot"),
    ("Airplane Mode", "ms-settings:network-airplanemode"),
    // Bluetooth & devices
    ("Bluetooth", "ms-settings:bluetooth"),
    ("Printers & Scanners", "ms-settings:printers"),
    ("Mouse", "ms-settings:mousetouchpad"),
    ("Touchpad", "ms-settings:devices-touchpad"),
    ("Keyboard", "ms-settings:keyboard"),
    ("Pen & Windows Ink", "ms-settings:pen"),
    ("Cameras", "ms-settings:camera"),
    ("Phone Link", "ms-settings:mobile-devices"),
    // Personalization
    ("Background", "ms-settings:personalization-background"),
    ("Colors", "ms-settings:personalization-colors"),
    ("Lock Screen", "ms-settings:lockscreen"),
    ("Themes", "ms-settings:themes"),
    ("Taskbar", "ms-settings:taskbar"),
    ("Fonts", "ms-settings:fonts"),
    // Apps
    ("Apps & Features", "ms-settings:appsfeatures"),
    ("Default Apps", "ms-settings:defaultapps"),
    ("Startup Apps", "ms-settings:startupapps"),
    ("Installed Apps", "ms-settings:installed-apps"),
    // Accounts
    ("Your Account", "ms-settings:yourinfo"),
    ("Sign-in Options", "ms-settings:signinoptions"),
    ("Family", "ms-settings:family-group"),
    // Time & language
    ("Date & Time", "ms-settings:dateandtime"),
    ("Language", "ms-settings:regionlanguage"),
    // Gaming
    ("Game Bar", "ms-settings:gaming-gamebar"),
    ("Game Mode", "ms-settings:gaming-gamemode"),
    // Accessibility
    ("Accessibility", "ms-settings:easeofaccess"),
    ("Magnifier", "ms-settings:easeofaccess-magnifier"),
    ("Narrator", "ms-settings:easeofaccess-narrator"),
    // Privacy & security
    ("Privacy", "ms-settings:privacy"),
    ("Location", "ms-settings:privacy-location"),
    ("Microphone", "ms-settings:privacy-microphone"),
    ("Camera Privacy", "ms-settings:privacy-webcam"),
    ("Windows Security", "windowsdefender:"),
    // Updates
    ("Windows Update", "ms-settings:windowsupdate"),
    ("Update History", "ms-settings:windowsupdate-history"),
    ("Recovery", "ms-settings:recovery"),
    ("Developer Settings", "ms-settings:developers"),
    ("Night Light", "ms-settings:nightlight"),
];

const SETTINGS_THRESHOLD: f64 = 72.0;

/// (target, name, "setting") rows for the query, best first.
pub fn search_pages(text: &str, limit: usize) -> Vec<(String, String, String)> {
    let query = text.trim().to_lowercase();
    if query.is_empty() {
        return Vec::new();
    }
    let mut scored: Vec<(f64, &str, &str)> = SETTINGS_PAGES
        .iter()
        .filter_map(|(name, uri)| {
            fuzzy_score(&query, &name.to_lowercase())
                .filter(|score| *score >= SETTINGS_THRESHOLD)
                .map(|score| (score, *name, *uri))
        })
        .collect();
    scored.sort_by(|a, b| {
        b.0.partial_cmp(&a.0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.1.len().cmp(&b.1.len()))
    });
    scored
        .into_iter()
        .take(limit)
        .map(|(_score, name, uri)| (uri.to_string(), name.to_string(), "setting".to_string()))
        .collect()
}
