# VILLAINTRADE desktop

The Windows application uses Electron with one managed Python/FastAPI backend. The desktop preserves the V11 planetary renderer, Plotly charts and shared authenticated research/trading services. The native iPhone application connects to that same backend over explicitly configured private HTTPS. Real-money execution is locked in this release; paper results are simulation.

## Install, launch and preserve your workspace

Install the release asset `VILLAINTRADE-FINAL-Setup.exe`, then use its normal desktop or Start menu shortcut. The installer bundles Chromium, Python and the official MetaTrader5 Python SDK. Routine operation requires no PowerShell or browser. The actual HFM/MT5 Windows terminal remains a separate dependency.

Before upgrading, close the old app and retain a protected backup of the existing data directory **including its matching `master.key`**, plus the separate original Research30 journal. In Desktop settings, choose the existing directory containing `villaintrade.sqlite` and `master.key`. A new workspace is an explicit alternative, never a repair for missing/corrupt existing data. No account or research data belongs in a source export.

Native settings are stored in Electron's per-user VILLAINTRADE application-data directory (`desktop-settings.json`). The selected backend directory holds the application database, encryption key and verified startup backups. Research30 retains its configured journal path. The application displays the selected directory and exact embedded source/build identity. Updates and uninstall preserve these directories.

Desktop settings controls the local port, notifications, minimize-to-tray and Windows login startup. An occupied port is rejected; choose a free port in the same settings panel to recover. Start, retry, port changes, workspace selection and quit are serialized. Close-to-tray deliberately keeps monitoring running; **Quit** saves state and stops the backend. The OS database lease and desktop single-instance lock prevent competing local writers. Bounded recovery restarts a crashed managed backend and stops retrying after repeated failures.

Window position is saved across displays; lost-display positions recover. Movement/resizing batches preference writes and flushes the last placement on quit. GPU effects and original artwork are retained; background rendering throttles when hidden.

## Accounts and secure login

For HFM, open the intended 64-bit terminal under the same Windows user, sign in there, then attach it in Wallet & Brokers. Native Browse selects `terminal64.exe` explicitly. Broker Diagnostics tests read-only SDK/account/position/history/instrument access. Inspect exact diagnostic stages if attachment fails. A packaged SDK import test does not prove connection to your actual terminal/account.

**Remember me on this device** is opt-in. Windows DPAPI stores an opaque, revocable credential, not your password. Restart restores monitoring access; sensitive changes still require fresh authentication and configured 2FA. Logout removes remembered access. If OS secure storage is unavailable, use normal login; there is no plaintext fallback. Windows Hello is not implemented.

Phantom connection starts in the in-app wallet dialog. Electron cannot use the Chrome extension itself. Explicit **Authorize with Phantom** opens the official installed extension's approval surface through a short-lived capability handoff, then returns focus. Only the authenticated app claims the public address and reads confirmed RPC balances. No keys, seeds, transaction signatures or automatic transfers are requested. Disconnecting monitoring and revoking Phantom Connected Apps permission are distinct actions.

## Updates and recovery

Automatic updates are disabled unless a trusted build configures an HTTPS feed, expected publisher and matching Windows signing identity. Downloads and installation require confirmation; the backend stops before installation. Unsigned releases must be downloaded from the authenticated private repository and checked against the published SHA-256 manifest. Do not describe an unsigned installer as publisher verified.

To roll back, close the app, preserve the current workspace, reinstall the previous trusted installer, and use a matching verified pre-upgrade database/key backup if its schema is incompatible. Never combine a database with a different key or replace the original Research30 journal with a new experiment.

## Reproducible Windows build

Use Windows x64, Python 3.12 x64 and Node.js 22 or newer, then run from the source root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Build-Windows.ps1
```

The script installs pinned Python/build/MetaTrader5 dependencies, uses npm lockfiles, builds the mobile assets bundled into the backend, runs the complete backend and desktop tests, freezes the current backend and validates its actual native SDK import/restart behavior before NSIS packaging. The output is `apps\desktop\dist\VILLAINTRADE-FINAL-Setup.exe`.

The Windows CI workflow additionally exercises the actual installed application, installer-created shortcut, Unicode/spaced paths, reinstall and uninstall preservation on a disposable Windows runner. Its exact commit and evidence files establish which checks passed. Code signing needs an owner-controlled certificate in encrypted CI secrets; no signing certificate is included in source. A Linux build cannot produce the supported Windows MT5 executable.

Backend packaging records exact input and payload hashes. Packaging refuses changed source, modified or unlisted payload files, links escaping the payload, incompatible application versions and a non-Windows backend. Installed readiness verifies both the process nonce and embedded build identity.

## Tests and remaining provider/device checks

`npm test` exercises settings, workspace serialization, secure remembered credentials, navigation, payload integrity and actual engineering child-process startup/shutdown/crash scenarios. `node test/electron-smoke.cjs` launches real Electron and an isolated real backend, covers password/2FA, six planets, nine workspaces, journal persistence, crash recovery, occupied-port recovery, native preferences and graceful shutdown. It records measured startup, health request latency and Electron process memory. The Windows run also verifies real DPAPI remember-me and restart/logout.

`packaging/backend/smoke_windows_installer.ps1` is restricted to disposable GitHub Windows runners and refuses pre-existing registered installations. It installs the actual artifact, launches a copied installer shortcut using an isolated profile, runs the native UI checks, reinstalls/uninstalls and verifies fixture data preservation. These are software/packaging acceptance checks, not evidence of an owner's HFM account, provider AI quota, Phantom approval, physical-device behavior or profitability. Refer to the current release verification table for those exact acceptance states.
