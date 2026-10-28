# Managed backend and Windows packaging

The native desktop shell starts `resources/backend/villaintrade-backend.exe` itself, with no console window or manual Uvicorn command. The complete PyInstaller onedir folder is required, including `_internal`; copying the executable alone will not work. Linux uses the corresponding executable without `.exe`. The original full desktop renderer is served by the same backend, and a prebuilt mobile web preview is included when `apps/mobile/dist` exists at freeze time.

## Process, storage and recovery contract

The parent passes `--port`, an absolute `--data-dir`, `--parent-pid` and a random `VT_DESKTOP_NONCE` in the child environment. The server binds only `127.0.0.1`; there is no public bind argument. Uvicorn forwarded-peer processing is disabled so remote access is validated by the application's explicit authenticated proxy policy instead. Health exposes SHA256 of the native nonce, never the privileged raw value. The shell refuses to attach to an unrelated server occupying its port.

The backend owns an OS file lock in the selected data folder. The lock is released by the OS on process death; a leftover filename is not treated as a live process and must not prompt deleting user data. A legacy manually launched backend may not obey this new lease, so the owner must stop old instances before selecting their data folder. No arbitrary Python or MT5 process is killed.

On each managed launch, the wrapper verifies the existing integrated database schema, SQLite integrity and matching vault key before importing the application's single runtime. Missing/mismatched keys, corruption and a Research30 journal selected as the application database cause a clear refusal, never a new replacement database. A new explicitly selected folder can initialize a new runtime. Existing Research30 remains separate and is opened only by its original-journal manager; this wrapper never resets or snapshots it as if it were the main application database.

A private, logically verified SQLite-plus-master-key snapshot is created at most once per UTC day before migrations. It verifies the whole schema and every table, including custom tables and blobs, against a consistent SQLite snapshot. Standalone snapshots use DELETE journal mode and do not depend on omitted WAL files. The vault key is copied into that protected backup; never share backup directories. POSIX directories use owner-only permissions; Windows applies owner/SYSTEM ACLs. Seven verified native snapshots are retained; unknown or tampered directories are not silently restored. Restoration is an explicit offline owner operation, preserving the failed source for diagnosis. Never combine a database with a different key.

The native-only shutdown endpoint is `POST /api/desktop/shutdown` with `X-VT-Desktop-Nonce`. It rejects incorrect secrets, remote peers, Origin headers and all Forwarded/X-Forwarded headers. It requests graceful Uvicorn/runtime shutdown without closing financial positions. Parent liveness is monitored once per second. The desktop shell performs bounded restart after crashes. Closing or sleeping the computer still stops collection; no 24/7 continuity while powered off is claimed.

Managed launches force `VT_ENABLE_LIVE_EXECUTION=false`. This is a product safety default; mobile/native clients cannot override the real execution gateway. An explicit future live deployment must undergo separate verified configuration and acceptance.

## Secure remote opt-in

The desktop wrapper reads an owner-private `remote-access.json` in the selected application data folder before importing the backend. Its exact fields are `enabled`, `origins` (exact HTTPS origins and/or `capacitor://localhost`) and `proxy_secret` (random 32+ character token). Managed startup ignores inherited remote environment variables when that local configuration is absent. Invalid, broad, insecure or non-private configuration fails closed. Use the supplied remote-configuration guide/script rather than placing secrets in app source or bundles. The token remains server-side; the phone receives only its own authenticated user session.

## Build and verification

From the complete repository on Windows x64 with Python 3.12 and Node 22 installed:

```powershell
.\scripts\build-backend.ps1 -WithMT5
cd apps\mobile
npm ci
npm test -- --run
npm run build
cd ..\..
.\scripts\build-backend.ps1 -WithMT5
python packaging/backend/smoke_sidecar.py --binary packaging/backend/dist/villaintrade-backend/villaintrade-backend.exe --report docs/WINDOWS_SIDECAR_SMOKE.json
cd apps\desktop
npm ci
npm test
npm run build:win
```

The first freeze may be omitted if only the final bundled mobile assets are needed. The output directory is `packaging/backend/dist/villaintrade-backend`; the desktop build embeds it. The build script pins PyInstaller and the optional official MetaTrader5 Windows binding. The broker's real installed Windows terminal, signed-in account and broker-specific instruments remain separate runtime dependencies. Bundling the Python binding does not eliminate the terminal requirement or verify HFM authentication.

`.github/workflows/windows.yml` performs the Windows pipeline on a real Windows runner, executes the actual frozen backend twice to verify restart/key/backup behavior, packages NSIS and uploads installer plus checksums and test evidence. Windows code signing is optional through encrypted CI secrets `WINDOWS_CSC_LINK`/`WINDOWS_CSC_KEY_PASSWORD`; without them an installer is unsigned and Windows may warn. No signing key or broker/provider credentials belong in source. A release should additionally verify Authenticode signing and complete native target-machine acceptance.

PyInstaller does not cross-compile Windows binaries on Linux. A Linux executable, successful Python tests or buildable NSIS source is not proof of a Windows installer. See the current engineering report for the platforms actually built, tests actually run and remaining blockers. No `VILLAINTRADE-Setup.exe` is fabricated when a Windows build has not run.
