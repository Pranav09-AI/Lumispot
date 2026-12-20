# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | ✅        |

## Reporting a Vulnerability

If you find a security issue, please **do not open a public issue**.
Report it privately via GitHub's *Security → Report a vulnerability*
(Security Advisories) on this repository. You can expect an answer within
a few days.

## Security Design

Lumispot is a local desktop tool. Everything happens on your machine:

- **Local data only.** The search index is stored in
  `%LOCALAPPDATA%\Lumispot\index.db` on your own machine. Nothing is
  uploaded or synchronized anywhere.
- **One optional network access: the update check.** Once a day (and at
  startup) Lumispot may query the public GitHub releases API
  (`api.github.com`) for the latest version number. It sends no personal
  data, is read-only, and can be disabled from the tray menu
  (*Check for updates*). There is no telemetry, analytics, remote
  configuration or auto-downloading of code.
- **Metadata only.** The indexer reads file and folder *names, paths,
  types and modification times*. It never opens or reads the contents of
  your files.
- **Standard user privileges.** Lumispot does not require administrator
  rights, does not install services or drivers. The only registry write is
  the optional "Start with Windows" entry under the current user's Run key
  (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`), which you can turn
  off from the tray menu.
- **Limited index scope.** System locations such as `C:\Windows`,
  `AppData`, hidden/system files and junction points are excluded from
  indexing.
- **Minimal process spawning.** Lumispot only starts `explorer.exe`
  (to open apps/folders) and a local, non-interactive PowerShell query
  that lists installed Start Menu apps.

## Release Integrity

Windows may show a SmartScreen warning because the executable is not
code-signed. Download releases only from this repository's Releases page,
and optionally verify the published SHA256 checksum before running:

```powershell
Get-FileHash .\Lumispot.zip -Algorithm SHA256
```
