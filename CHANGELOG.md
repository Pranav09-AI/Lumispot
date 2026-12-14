# Changelog

## v0.2.0 - 2026-12-14

### Added

- **Fuzzy matching**: typos and initials now find results
  (`spotlgiht` → spotlight.py, `telgram` → Telegram Desktop, `sp` → spotlight.py)
- Two-stage search: exact FTS matches first, then rapidfuzz-ranked candidates
- **Windows key tap** opens Lumispot (a low-level hook detects a lone tap;
  chords like Win+E still work)

### Changed

- Search bar restyled: rounded pill shape, inline Lumispot logo,
  "Lumispot search…" placeholder
- Results panel animates open/closed (slide + fade)
- Acrylic blur dropped in favour of a clean solid pill

## v0.1.0 - 2026-12-13

- First release: whole-drive instant search with SQLite FTS5,
  Alt+Space global hotkey, system tray app
- Native app icons (including Microsoft Store / UWP apps) and
  language badges for code files
- System locations excluded from the index (`C:\Windows`, `AppData`, hidden files)
- Fully local: no network access, no telemetry
