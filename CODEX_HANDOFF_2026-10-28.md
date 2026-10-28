# VILLAINTRADE — Codex continuation handoff (2026-10-28)

**Authoritative source:** private GitHub repo `dany809/VILLAINTRADE-iOS`, branch `repair/windows-backup-and-security`. Start from that branch's HEAD, not an older VILLAINTRADE ZIP or the `main` branch. Draft PR: https://github.com/dany809/VILLAINTRADE-iOS/pull/1. An archive of this branch includes the complete **tracked source**, tests, packaging files, and this handoff; it does NOT include the user's private Windows workspace.

## Operating restrictions
- Preserve existing V11 six-agent UI, modern desktop/mobile apps, database/journals, 2FA, encrypted credentials, existing working features and project identity.
- **Real-money execution must remain disabled** (desktop launcher sets `VT_ENABLE_LIVE_EXECUTION=false`). Paper/research only until additional independent verification and explicit approval.
- No credential printing, screenshotting or uploading, and never check in `.env`, broker passwords, keys, TOTP seeds, `master.key`, `*.sqlite`, `remote-access.json`, `Caddyfile.tailnet`, or private runtime data.
- Before changing the user's local installed app, use its existing workspace; back it up without resetting or overwriting encrypted data. Source changes do not magically alter the installed packaged executable.
- State verified vs unverified evidence explicitly; passing simulator/CI tests does not certify profitability or live broker access.

## Verified on user's Windows PC in conversation
- Installed native Windows backend process launched (previous PID 26936); MetaTrader5 package directories present inside `resources/backend/_internal`.
- HFM MetaTrader 5 installed at `C:\Program Files\HFM Metatrader 5\terminal64.exe`. Terminal was logged in, connected and streaming.
- Official `MetaTrader5` via Python 3.12 can `initialize(path=...)`; `account_info()` and `positions_get()` succeed, `symbols_total()` returned 403.
- Source `vtcore.brokers.MT5Broker(path=...)` succeeded retrieving account and positions. `MT5Broker()` autodetection also succeeded in `.venv-build`: `AUTO-DETECTION: SUCCESS`; account source `metatrader5-terminal`.
- **Still failed** in previously installed frozen desktop backend when user clicked broker connect/attach, with generic `TERMINAL_UNAVAILABLE` / 'The MT5 terminal could not supply market data' message. Do NOT claim this is fixed on user's live PC until verified with a new installed build.
- Windows and iPhone were both connected to the same private Tailscale tailnet. Local proxy test `http://127.0.0.1:8463/api/v1/health` returned HTTP 200 with JSON `status:running, remote_enabled:true`. Direct backend request with mobile Origin returned HTTP 403, expected by auth proxy controls.
- Private Tailscale Serve pointed HTTPS :443 to local Caddy :8463; prior external HTTPS health returned HTTP 200 **zero-length** body (`Server: Caddy`), producing blank Safari page, so phone connectivity **not yet confirmed**.

## Recent source changes on this branch
1. `vtcore/brokers.py`: MT5 SDK initialization, read operations and shutdown now use one dedicated worker thread because native SDK IPC may behave differently when `asyncio.to_thread` switches workers. A regression test in `tests/test_final_brokers.py` checks thread affinity. This is a targeted *hypothesis-based* reliability fix; real packaged HFM connection remains unverified.
2. `public/assets/final.js`: 'Attach signed-in MT5 terminal' now honors the explicit MT5 path typed into the broker form; if none entered and more than one terminal is detected, it refuses ambiguous attachment rather than silently guessing.
3. `scripts/Configure-Remote.ps1`: Caddy listener was changed from `http://127.0.0.1:$ProxyPort {` (Host matcher that caused blank HTTPS response) to `:$ProxyPort {` plus `bind 127.0.0.1`. **Keep the loopback-only bind; do not expose public Caddy or Tailscale Funnel.**
4. Prior PR commits repaired Windows backup/SQLite/packaging issues. CI has tested backend, frozen backend, Electron UI, NSIS install/reinstall/uninstall on GitHub Windows runners (no real HFM terminal there).
5. Standalone local PowerShell helpers `Setup-VILLAINTRADE-iPhone-HTTPS.ps1` and `Repair-VILLAINTRADE-iPhone-HTTPS.ps1` were shared in the chat; the original setup helper may write an old Caddyfile from an old local source tree. Treat branch `scripts/Configure-Remote.ps1` as current reference. Do not include or reveal live proxy secrets.

## Codex: Priority fixes / next verification
1. Verify the **new frozen and installed** Windows backend uses the correct HFM terminal and actually returns account/positions. Add a local-only, secret-redacted diagnostic that distinguishes `MetaTrader5` native import failure, initialization `last_error`, invalid server/login and account/positions/history errors, while preserving risk-block behavior. Do not leak login or password into logs.
2. Verify the Caddy host fix with `curl.exe --noproxy "*" -i -H "Origin: capacitor://localhost" https://<tailnet-host>.ts.net/api/v1/health`. Expected HTTP 200 with JSON body and `remote_enabled:true`; check actual Safari and native iPhone login only after that. Account for native Capacitor Origin/CORS and HTTPS certificate validation. Do not publish port to internet.
3. Keep existing desktop UI, mobile API and native iOS intact; fix any remaining frontend/backend errors, then run test suites, Windows frozen backend and installer smoke, iOS validation; record exact evidence and blockers.
4. Verify live-data feed, strategy/paper path, Research30 state, broker reconciliation and production security separately. Never manufacture results or enable live money to make tests pass.

## Commands / entrypoints
- Windows source build: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/Build-Windows.ps1` from project root (requires Python 3.12, Node 22+, MT5 SDK). GitHub CI workflow `.github/workflows/windows.yml` is canonical for steps and artifacts.
- Backend tests: `python -m pytest -q tests research30/tests warroom/tests research30_resilient/tests`.
- Mobile tests/build: `cd apps/mobile && npm ci && npm test && npm run build`.
- Desktop tests/build: `cd apps/desktop && npm ci && npm test && npm run build:win` (plus native smoke per CI).
- Installed desktop data-folder settings (user's PC): `%APPDATA%\VILLAINTRADE\desktop-settings.json`. Never bundle its private workspace.
- Windows CI artifacts are installers/binary evidence, **not** authoritative source. Always build from this Git branch.

## Delivery instructions for Codex
Make changes on a new child branch off `repair/windows-backup-and-security`, with focused commits and tests. Provide a reviewed PR, exact Windows installation instructions, real local verification checklist, and an honest status table. Do not overwrite existing HFM accounts or Research30 data; do not represent untested real-money trading as working.
