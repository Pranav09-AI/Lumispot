# Changelog

## v2.0.0 - 2026-12-25

The finished-app release: URL quick-open, a glassmorphism redesign of the
search bar, and a faster search engine.

### Added

- **URL quick-open**: type a domain (`youtube.com`, `github.com/user/repo`,
  `localhost:3000`, `192.168.1.5:8080/admin`) and the top result opens it in
  your default browser. A real file with that exact name always wins. No
  network code is involved - the address is just handed to your browser.
- **Copy with Ctrl+C**: copies the selected result's path (or the calculator
  result / URL) to the clipboard, with an on-screen confirmation.
- **Round search button**: the glowing button at the bar's right end opens
  the selected result, like Enter.

### Changed

- **Glassmorphism search bar**: frosted mint pill with a soft painted
  shadow, dark-green selection, and a window that fits itself to the number
  of results instead of using a fixed-height card.
- **Mouse interaction**: hovering a result moves the selection to it, and
  clicking opens it (group headers are click-proof).
- **Search speed on large indexes**: 1-3 character queries - the first
  keystrokes of every search - no longer sort ~100k matches. They run
  through a capped candidate set with the app list unioned back in (apps
  can never be dropped), several times faster at identical quality.
- **Startup**: the Alt+Space hotkey is live in ~0.3 s instead of ~1.7 s -
  the update checker, file watcher, indexer and rapidfuzz now load lazily
  after the hotkey is registered.
- Dead code removed (`next_scan_id`, `purge_stale`, unused config/imports).

## v1.5.0 - 2026-12-21

### Added

- **Calculator**: type an expression (`2+2*3`, `(5+3)*2`, `2^10`) and the
  result appears at the top - press Enter to copy it. Parsed safely with
  `ast`, never `eval()`.
- **App aliases**: search apps by the name you actually remember -
  `chrome` -> Google Chrome, `vs code` / `vscode` / `vsc` -> Visual Studio
  Code. Acronyms and last words are generated automatically from app names.

## v1.1.1 - 2026-12-20

### Fixed

- Indexing could stall forever: a crash in the Store-app step killed the
  scan thread silently. Scans are now crash-safe, logged to
  `%LOCALAPPDATA%\Lumispot\lumispot.log`, and reported in the tray.
- Interrupted scans resume on the next launch instead of starting over.
- Full scans are much faster: per-row FTS triggers are disabled during the
  scan and the index is rebuilt once at the end.

## v1.1.0 - 2026-12-20

### Added

- **Size filters**: `>10gb`, `<1mb`, `size:` prefix, combined with names
  (`video >100mb`); file sizes are shown in results and pure size queries
  list the largest files first
- **Update check**: notifies via the tray when a new GitHub release exists,
  with a download link; toggleable from the tray
- **Memory trimming**: working set drops to ~1 MB after the bar is idle in
  the tray (measured 85.6 MB → 1.3 MB)
- Icon cache is bounded; SQLite caches are released after scans

### Changed

- Removed the Windows-key hotkey - Alt+Space only (user feedback)

### Fixed

- Crash when upgrading an index from v1.0.0 (`no such column: size`)

## v1.0.0 - 2026-12-15

### Added

- **Mac-style grouped results**: Applications, Settings, Media, Documents,
  Folders - code/system files hidden unless relevant
- **Windows Settings pages** in search (54 pages, fuzzy matched)
- **Live index updates** via file system watcher - new and deleted files
  appear/disappear in real time
- **Start with Windows** (tray toggle) and a single-instance guard
- **Windows key tap** opens Lumispot (chords like Win+E still work)
- Bundled **Inter** font, logo in the search bar, animated results panel
- Tray menu: Show, Start with Windows, Show all file types, Quit

### Fixed

- Stuck Win-key state that turned later keystrokes into Win chords
  (e.g. Win+C opening Copilot)
- Search field not receiving keyboard focus when the bar opens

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
