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
  <img src="https://img.shields.io/badge/version-2.0.0-blue" alt="Version">
  <img src="https://img.shields.io/github/downloads/Pranav09-AI/Lumispot/total" alt="Downloads">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
</p>

<p align="center">
  <a href="#install">Download</a> · <a href="#features">Features</a> · <a href="#usage">Usage</a> · <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <img src="docs/screenshots/hero.png" alt="Lumispot search bar" width="760">
</p>

<p align="center">
  <img src="docs/screenshots/results.png" alt="Lumispot results" width="460">
  <br>
  <sub>Grouped results as you type — hover to select, click or hit the round button to open, <kbd>Ctrl</kbd>+<kbd>C</kbd> to copy the path</sub>
</p>

---

## Why Lumispot?

Windows search is slow - it walks folders one by one or leans on a half-broken
background indexer. Lumispot keeps **its own index** in SQLite and answers
queries in **milliseconds**, entirely on your machine.

- 🔎 **Instant** - sub-millisecond exact hits, fuzzy fallback in milliseconds
- 🪶 **Lightweight** - working set trims to a few MB when idle in the tray
- 🔒 **Private** - fully local: no telemetry, no analytics, nothing leaves your PC

## Features

| Feature | What you get |
|---|---|
| **Global hotkey** | <kbd>Alt</kbd>+<kbd>Space</kbd> opens Lumispot anywhere |
| **Whole-drive search** | files, folders and apps across every fixed drive |
| **Fuzzy matching** | typos and initials still find results (`spotlgiht`, `telgram`, `sp`) |
| **Calculator** | type `2+2*3`, press Enter to copy the result |
| **URL quick-open** | type `youtube.com` or `localhost:3000`, Enter opens it in your browser |
| **App aliases** | `chrome`, `vs code` find the apps you actually mean |
| **Mouse-friendly** | hover to select, click to open, <kbd>Ctrl</kbd>+<kbd>C</kbd> copies the path |
| **Size filters** | `>10gb`, `<1mb`, `video >100mb` - file sizes shown in results |
| **Grouped results** | Applications · Settings · Media · Documents · Folders |
| **Settings pages** | type `display`, `bluetooth`, `wifi`… and jump straight there |
| **Store apps** | Microsoft Store / UWP apps with real icons, plus code language badges |
| **Live index** | new and deleted files appear in real time (file watcher) |
| **Tray app** | starts with Windows, single instance, always warm |
| **Update check** | notified when a new release is out (can be turned off) |
| **Clutter excluded** | `C:\Windows`, `AppData` and hidden/system files are skipped |

---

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
| <kbd>Alt</kbd>+<kbd>Space</kbd> | Open or close Lumispot |
| Type | Search - results update instantly |
| <kbd>↑</kbd> / <kbd>↓</kbd> | Move through results (skips section headers) |
| <kbd>Enter</kbd> | Open the selected file / app / settings page |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> | Copy the selected result's path (or calculator result) |
| <kbd>Esc</kbd> | Close the bar |

Right-click the tray icon for **Start with Windows**, **Show all file types** and **Check for updates**.

> [!TIP]
> The round button at the right end of the bar opens the selected result - same as Enter.

---

## Build the .exe

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\pyinstaller.exe --clean --noconsole --name Lumispot --icon assets\logo.ico --add-data "assets\fonts;assets\fonts" main.py
```

The app lands in `dist\Lumispot\Lumispot.exe` (keep the whole folder together).
For a single portable file, add `--onefile`. Use `--clean` for release builds -
an incremental build can drop the SSL libraries the update check needs.

---

## How it works

```
main.py                        tray icon, hotkey, wiring
lumispot/
├── config.py                  paths, exclusions, font, settings
├── core/
│   ├── db.py                  SQLite + FTS5 index, two-stage search, size filters
│   ├── indexer.py             background drive scanner (files, apps)
│   ├── watcher.py             live index updates from file system events
│   ├── filetypes.py           extension → category (media, code, …)
│   ├── calculator.py          safe arithmetic evaluated in the search bar
│   ├── weburl.py              domain/URL detection for quick-open
│   ├── settings_catalog.py    Windows Settings pages (ms-settings: URIs)
│   ├── launcher.py            opens files, apps and URIs
│   ├── updates.py             GitHub release check (the only network access)
│   └── autostart.py           "Start with Windows" registry entry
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
   ranked by similarity (rapidfuzz), grouped by type. `>10gb`-style tokens
   become size filters.
3. A file system watcher keeps the index fresh; a full rescan runs every few
   hours as a safety net.

## Security

Lumispot runs locally: no telemetry, metadata-only indexing, standard user
privileges. The only network access is the optional update check against the
public GitHub API (can be disabled in the tray). Details in
[SECURITY.md](SECURITY.md).

## Roadmap

- [x] Fuzzy matching (typos, initials)
- [x] Live index updates (file system watcher)
- [x] Searchable Windows Settings pages
- [x] Mac-style grouped results
- [x] Size filters - `>10gb`, `video >100mb`
- [x] In-app update notifications
- [x] URL quick-open - type `youtube.com` and press Enter

See [CHANGELOG.md](CHANGELOG.md) for release history.

## Contributing

Issues and pull requests are welcome. Ideas, bug reports and "it didn't find
my file" cases are all valuable - open an issue!

## License

[MIT](LICENSE) - do what you want, keep the notice.
