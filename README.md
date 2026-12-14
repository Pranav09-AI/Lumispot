<p align="center">
  <img src="assets/logo.png" width="120" alt="Lumispot logo">
</p>

# Lumispot

A Spotlight-style launcher and instant file search for Windows.

Press **Alt+Space** anywhere, type a name, and instantly find files, folders
and installed apps on your whole drive - without waiting for Windows search.

## Why

Windows search is slow: it either walks your folders one by one or depends on
a half-broken background indexer. Lumispot keeps its own index in SQLite and
answers queries in milliseconds.

## Features

- **Alt+Space** global hotkey - a floating search bar appears anywhere
- Instant search across **files, folders and apps** on all fixed drives
- **Fuzzy matching** - typos and initials still find results (`spotlgiht`, `telgram`, `sp`)
- **Enter** opens the result, **arrow keys** navigate, **Esc** closes
- Excludes system clutter (`C:\Windows`, `AppData`, `$Recycle.Bin`, hidden/system files, ...)
- Real app icons (including Microsoft Store / UWP apps) and language badges for code files
- Lives in the **system tray** - always warm, opens instantly
- Fully local: nothing ever leaves your PC

## Install (from source)

```powershell
git clone https://github.com/Pranav09-AI/Lumispot.git
cd Lumispot
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

## Build the .exe

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\pyinstaller.exe --noconsole --name Lumispot --icon assets\logo.ico main.py
```

The app lands in `dist\Lumispot\Lumispot.exe`.

## How it works

```
main.py                 tray icon, hotkey, wiring
lumispot/
├── config.py           paths, exclusions, settings
├── ui/spotlight.py     the floating search window
└── core/
    ├── db.py           SQLite + FTS5 index and ranking
    ├── indexer.py      background drive scanner
    └── launcher.py     opens files / launches apps
```

- On first launch the indexer walks every fixed drive (skipping system
  folders) and inserts each path into SQLite with an FTS5 full-text index.
- The UI queries the index as you type: exact matches first, then fuzzy
  candidates ranked by similarity (typos, initials, subsequences).
- The index is rebuilt automatically when it is older than a few hours, or
  from the tray menu.

## Roadmap - upcoming features

- [x] Fuzzy matching (typos, initials)
- [ ] Settings window (custom excludes, theme)
- [ ] Real-time index updates via the NTFS USN journal
- [ ] Rust rewrite for the indexer
- [ ] Finding the files in larger size
- [ ] Now can directly search the internet 

See [CHANGELOG.md](CHANGELOG.md) for release history.

## License

MIT
