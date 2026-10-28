# Research30 isolated reliability patch V2 (Stage 18 preserved)

**IMPORTANT:** This V2 build supersedes the older `Repair-VILLAINTRADE-Research30.ps1` installer. The first version used a SQLite context manager during database migration, which does not close the database handle and may fail a rename on Windows. V2 explicitly closes every source/temp SQLite connection before publishing its migrated snapshot. V2 also refuses a missing or uninitialized study in health checks and excludes future-only baseline observations in time-scoped reports. Regression tests cover these cases. Do not run the old installer.

This patch is **read-only market research only**, with no wallet, Phantom signing, swap routing, mainnet orders, or AI provider connections.

## Changes

- Existing Stage 18 files, 3D view, account pages, trading gates, `main.py`, static UI and all security files are left byte-for-byte unchanged.
- Research30 now tracks sampled price follow-ups only when the **same liquidity pool** (Solana pair address) matches the original quote. Pair switches become a separate category; they cannot produce false +900% performance claims.
- The 1h and 24h reports separate **observed**, **pending**, **missing after deadline**, **pair changed**, and **never priced** (including never-priced candidates in denominators).
- Candidate discovery changes from a fixed 24-token cohort to bounded prospective admission: 8 additional profile candidates per UTC day, up to 480 total. The scanner checks at most 40 candidates per cycle, prioritizes 1h and 24h follow-ups, and retires old candidates from *sampling only*, keeping the original catalog and first observations intact. Profile discovery is biased; it is NOT a complete market census.
- Error reports distinguish invalid profiles, rate limits, missing pairs, network errors, and unavailable quotes; six rule-based research reports continue to say HOLD.
- Atomic dashboard writes and `health.json` record the last heartbeat/success, gaps, failure counts, and free disk space. Automatic daily consistent SQLite backups keep the seven most recent days.
- Installer migrates the existing **stopped** research SQLite WAL database to `%LOCALAPPDATA%\VILLAINTRADE\Research30\study.sqlite` using SQLite's consistent backup API. The original journal is kept untouched at `research30\local_data\study.sqlite`, and study start/end timestamps are verified unchanged. The existing HTML report stays at `research30\local_data\report.html` so old bookmarks work.
- The patch does NOT set up a Windows auto-start task; the collector still needs the PC awake and its CMD window open. Windows sleep/reboots interrupt collection. Do not infer financial performance from observational quotes.

## PowerShell installation

1. In the **existing** black CMD collector window press `Ctrl+C`, then close it. Do NOT run the installer while the collector is still running. Other VILLAINTRADE windows can remain open.
2. Download `Repair-VILLAINTRADE-Research30-V2.ps1` into Downloads (do not use the previous V1 script).
3. In File Explorer open your existing VILLAINTRADE project folder containing `main.py`, then enter `powershell` into the address bar and press Enter.
4. Paste this PowerShell command:

   `powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$HOME\Downloads\Repair-VILLAINTRADE-Research30-V2.ps1" -ProjectRoot (Get-Location).Path`

   The command requires that your PowerShell is already open in the project folder containing `main.py`. The installer checks hashes, makes a source rollback snapshot, copies the journal to LOCALAPPDATA, runs the entire test suite, compiles Python, checks SQLite integrity, verifies study dates, regenerates a dashboard, and checks Stage18 source preservation.
5. After a PASS result, double-click the **existing** `Run-30Day-Research.cmd`. It now points to the verified local database. Leave it running.
6. Open the same `research30\local_data\report.html` (refresh the browser). For monitor health in PowerShell:

```powershell
Get-Content -LiteralPath (Join-Path $env:LOCALAPPDATA 'VILLAINTRADE\Research30\health.json') -Raw | ConvertFrom-Json | Format-List
```

## Rollback

The installer prints its backup folder under `%LOCALAPPDATA%\VILLAINTRADE\Research30\patch_backups\...`. The original project ZIP and its old `research30\local_data\study.sqlite` are not overwritten. A rollback of source files uses the copy in that backup folder. **Do not copy a live SQLite database with Explorer**; use a SQLite consistent backup after stopping the collector.

## Validation scope

Build tests run against synthetic fixtures and bundled Stage18 source; **live DEX Screener API connectivity, 72-hour uptime, actual Windows install, exchange quotes, AI model calls, and profitability cannot be guaranteed** by these tests. A working dashboard is not proof that a token can be traded at its quoted price.


## V3: Windows compatibility

V3 closes every Research30 SQLite connection explicitly, including rollback cases.
It also closes SQLite handles in the regression fixtures, forces Python UTF-8
for validation, and checks pytest-asyncio before installation. The research journal
remains in LocalAppData, with the old OneDrive journal retained for recovery.
The installer requires the original Stage18+Research30 (or intact V2 source),
and backs up original Research30 files before applying changes.

If verification fails, do **not** restart the patched collector. Share the
full failure log. No wallet or exchange actions are part of this update.
