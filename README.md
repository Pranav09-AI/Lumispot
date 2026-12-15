<p align="center">
  <img src="assets/logo.png" width="110" alt="Lumispot logo">
</p>

<h1 align="center">Lumispot</h1>

<p align="center">
  <em>Your Spotlight for Windows.</em><br>
  Press <kbd>Alt</kbd>+<kbd>Space</kbd> anywhere and instantly find files, folders, apps and settings.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20(64--bit)-0078D4?logo=windows&logoColor=white" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/version-0.2.0-blue" alt="Version">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
</p>

---

## Why Lumispot?

Windows search is slow - it walks folders one by one or leans on a half-broken
background indexer. Lumispot keeps **its own index** in SQLite and answers
queries in **milliseconds**, entirely on your machine.

- 🔎 **Instant** - sub-millisecond exact hits, fuzzy fallback in milliseconds
- 🪶 **Lightweight** - ~25 MB idle, 0% CPU when parked in the tray
- 🔒 **Private** - zero network code: no telemetry, no analytics, nothing leaves your PC

## Features

- **Global hotkey** - <kbd>Alt</kbd>+<kbd>Space</kbd>, or a lone tap of the <kbd>Win</kbd> key (like <kbd>⌘</kbd> on Mac)
- **Whole-drive search** across files, folders and apps
- **Fuzzy matching** - typos and initials still find results (`spotlgiht`, `telgram`, `sp`)
- **Mac-style grouped results** - Applications, Settings, Media, Documents, Folders
- **Windows Settings pages** - type `display`, `bluetooth`, `wifi`… and jump straight there
- **Microsoft Store / UWP apps** with their real icons, plus language badges for code files
- **Live index** - new and deleted files update in real time (file system watcher)
- **System tray app** - starts with Windows, single instance, always warm
- **System clutter excluded** - `C:\Windows`, `AppData`, hidden/system files

## Install

### Option A - prebuilt release (easiest)

1. Grab the latest build from the [Releases page](../../releases)
   - `Lumispot-x.y.z-win64.zip` - fastest startup (recommended), or
   - `Lumispot.exe` - a single portable file
2. Extract the zip (or keep the exe)
3. Run `Lumispot.exe` - SmartScreen may warn because the binary is unsigned
   (*More info* → *Run anyway*)
4. Press <kbd>Alt</kbd>+<kbd>Space</kbd>

### Option B - from source

```powershell
git clone https://github.com/Pranav09-AI/Lumispot.git
cd Lumispot
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

## Usage

| Key | Action |
|---|---|
| <kbd>Alt</kbd>+<kbd>Space</kbd> / tap <kbd>Win</kbd> | Open or close Lumispot |
| Type | Search - results update instantly |
| <kbd>↑</kbd> / <kbd>↓</kbd> | Move through results (skips section headers) |
| <kbd>Enter</kbd> | Open the selected file / app / settings page |
| <kbd>Esc</kbd> | Close the bar |

Right-click the tray icon for **Start with Windows** and **Show all file types**.

## Build the .exe

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\pyinstaller.exe --noconsole --name Lumispot --icon assets\logo.ico --add-data "assets\fonts;assets\fonts" main.py
```

The app lands in `dist\Lumispot\Lumispot.exe` (keep the whole folder together).
For a single portable file, add `--onefile`.

## How it works

```
main.py                        tray icon, hotkeys, wiring
lumispot/
├── config.py                  paths, exclusions, font, settings
├── core/
│   ├── db.py                  SQLite + FTS5 index, two-stage search
│   ├── indexer.py             background drive scanner (files, apps, settings)
│   ├── watcher.py             live index updates from file system events
│   ├── filetypes.py           extension → category (media, code, …)
│   ├── settings_catalog.py    Windows Settings pages (ms-settings: URIs)
│   ├── launcher.py            opens files, apps and URIs
│   ├── autostart.py           "Start with Windows" registry entry
│   └── win_key.py             lone Win-key tap detection (keyboard hook)
└── ui/
    ├── spotlight.py           the floating search window
    ├── icons.py               icon badges and caching
    ├── shell_icons.py         real icons for files and Store apps
    ├── branding.py            the logo, drawn in code
    └── win_focus.py           reliable keyboard focus on show
```

1. On first launch the indexer walks every fixed drive (system folders
   excluded) and stores each path in SQLite with an FTS5 full-text index.
2. Typing queries that index: exact matches first, then fuzzy candidates
   ranked by similarity (rapidfuzz), grouped by type.
3. A file system watcher keeps the index fresh; a full rescan runs every few
   hours as a safety net.

## Security

Lumispot runs fully offline: no network access, no telemetry, metadata-only
indexing, standard user privileges. Details in [SECURITY.md](SECURITY.md).

## Roadmap

- [x] Fuzzy matching (typos, initials)
- [x] Live index updates (file system watcher)
- [x] Searchable Windows Settings pages
- [x] Mac-style grouped results
- [ ] URL quick-open - type `youtube.com` and press Enter
- [ ] Size filters - `>10gb`, `video >100mb`
- [ ] Settings window (custom excludes, theme)
- [ ] Path navigation - open `C:\some\path` directly

See [CHANGELOG.md](CHANGELOG.md) for release history.

## Contributing

Issues and pull requests are welcome. Ideas, bug reports and "it didn't find
my file" cases are all valuable - open an issue!

## License

[MIT](LICENSE) - do what you want, keep the notice.
