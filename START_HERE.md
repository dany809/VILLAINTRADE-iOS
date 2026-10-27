# VILLAINTRADE — integrated build entry point

Use [README_FINAL.md](README_FINAL.md), [ENGINEERING_REPORT.md](ENGINEERING_REPORT.md), `INSTALL.cmd` and `START.cmd` for this package's primary application. Original archives are in `backups/`. The notes below document the preserved Desktop R1 release; its old startup commands are archival and do not launch the integrated runtime.

# Original VILLAINTRADE Desktop R1 notes

A consolidated local desktop research terminal, built from your Stage 23 package. The original v11 procedural planets are integrated into Six Inner Worlds; the six names and roles match the existing backend. This is a research release, not a completed autonomous live trader.

## Install in a separate folder

Extract this ZIP to a NEW folder, outside the previous project. Keep the previous folder unchanged as your rollback. Use PowerShell in the new folder. If Windows blocks these scripts, use the process-only commands below; they do not change the machine-wide execution policy.

For a new setup:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-VILLAINTRADE.ps1 -Mode Setup
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-VILLAINTRADE.ps1
```

Setup asks you to enroll a password and authenticator. Open http://127.0.0.1:8000/login on your PC, then configure Groq in Settings. Never share your .env, authenticator seed, or private keys.

## Keep your existing configuration and records

Before running Setup in a fresh release folder, optionally import your existing state. Stop the old web backend first; keep the original project. Your separate Research30 collector does not need to be restarted or reset.

```powershell
py -3.12 -m venv .venv
powershell -NoProfile -ExecutionPolicy Bypass -File .\Import-ExistingState.ps1 -ExistingProject "C:\path\to\your\existing\VILLAINTRADE"
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-VILLAINTRADE.ps1 -Mode Setup
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-VILLAINTRADE.ps1
```

The import refuses to overwrite local state. It copies existing credentials and snapshots supported local SQLite journals through SQLite's backup API. The source is unchanged. Shared LOCALAPPDATA Research30 and WarRoom journals stay in place. Custom database paths in your .env remain custom paths; review them before starting. To roll back, stop the new web backend and start the old one. Never run two web backends against the same trading journal.

## Your 30-day research

Open **30-day Observatory**. It reads the same `%LOCALAPPDATA%\VILLAINTRADE\Research30\study.sqlite` used by the existing Windows research launcher. It never starts or resets the study. If your database is elsewhere, set `RESEARCH30_DB_PATH` locally and restart the web backend. Missing data displays as missing; a recent scan is not proof that the collector remains running.

## What works in this release

- Fifteen workspaces in one authenticated app.
- Original v11 planet drawing, six selectable agents, animation pause and workstation navigation.
- Existing Groq council and chat integrations; provider status refreshes after key changes and when entering the War Room.
- Existing historical CSV research, holdout validation, paper replay, evidence collection, monitoring controls, and Devnet test tools.
- New read-only live journal view with timeline, coverage, missing observations, and stale-scan detection.
- Preserved password/TOTP login, CSRF protection, content security policy, and loopback-only access.

## Boundaries

Starting a legacy agent starts connection monitoring, not automated trades. War Room responses require a configured provider. The v11 planets are decorative; their status labels use actual backend responses. Existing browser paper orders remain browser-local, separate from historical replay. Neither is a production execution engine.

Mainnet signing and execution remain disabled. This build does not add autonomous swaps, forex/gold broker execution, live verified equity accounting, or a proven trading strategy. The Stage 24 market expansion is not part of the supplied Stage 23 source. No live provider calls, real wallet transactions, or Windows execution are certified by the offline checks.

## Verify

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-VILLAINTRADE.ps1 -Mode Verify
```

See RELEASE_NOTES.md for recorded checks. Historical README files describe their respective earlier stages; this file is the entry point for Desktop R1.
