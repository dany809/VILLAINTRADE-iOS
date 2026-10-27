# VILLAINTRADE 20 — dual-platform engineering and delivery report

The newest completed Research30 release was extended into one source tree with an Electron desktop shell, managed Python backend, dedicated Capacitor iPhone interface and native Xcode project. This is an implemented engineering release, **not production certification or verified Windows/iOS distribution**. No financial order was sent and no actual user installation or research database was modified.

## Delivered applications and platform limits

| Deliverable | Actual result |
|---|---|
| Windows desktop | Complete Electron source, pinned dependencies, NSIS configuration, icons, managed backend, one-command build and Windows CI. **No Windows Setup.exe was produced here.** PyInstaller requires Windows to create the Windows sidecar; packaging explicitly rejects the Linux binary. |
| Native iPhone | Officially generated Capacitor7.6.9 Xcode/SwiftPM project, native Keychain/biometric bridge, launch screen, icons, entitlements, privacy configuration, shared scheme and five native XCTest methods. **No iOS app/IPA was compiled or signed here.** macOS/Xcode and owner signing/provisioning are unavailable. |
| Linux native preview | Actual packaged Electron x64 app plus actual frozen Python sidecar built, launched and shut down successfully. Optional preview archive under `previews/linux/`; this is not a Windows installer. |
| Mobile working preview | Production-built dedicated touch interface and real local-backend browser acceptance. Bundled at `apps/mobile/dist` and in native Xcode public assets; developer backend serves `/mobile/`. No externally hosted authenticated preview is claimed. |
| Complete source | Desktop/mobile/backend/shared contract/assets/tests/CI/scripts/docs, with a full baseline ZIP and original uploads preserved. |

Use `README.md`, `BUILD-WINDOWS.cmd`, `apps/desktop/README.md`, `docs/BACKEND_SIDECAR.md`, `docs/IOS_NATIVE.md` and `docs/ecosystem/REMOTE_CONNECTION.md`. The included macOS/Windows workflows are build procedures; their presence does not mean GitHub runners were executed or native builds passed.

## Preserved foundation

The original completed folder/archive remain unchanged outside this working copy. The source-of-truth archive is `backups/before-dual-platform/VILLAINTRADE_19_2_SOURCE_OF_TRUTH.zip`, with its SHA256. All original reports/modules/uploads remain present. `docs/ECOSYSTEM_PRESERVATION.json` records retained and modified files; no baseline file was removed.

`public/assets/v11-worlds.js` is byte-identical, SHA256 `9579303d2c60f9a721f6bd1b7cd4fc8f6d7e572655cabe9be6cf00903dc119d8`. The six original desktop planets, materials/colors, orbital effects, original navigation, War Room, full Plotly chart, markets, strategy, Research30, paper ledger and security are preserved. Mobile CSS/graphics live separately and do not downgrade desktop rendering. The new app icon is original orbital-V branding, not a replacement for the agent artwork.

No existing user database was supplied. First native launch explicitly chooses existing runtime data or a new private workspace. The wrapper checks integrity, schema and the matching vault key; it refuses missing/mismatched/corrupt data rather than replacing it. It takes verified, private SQLite-plus-key backups before migrations and retains seven valid daily snapshots. The original Research30 journal remains separate with its exact October20–November19 UTC window; it is never recreated by the native wrapper. Credentials stored only in an old source `.env` are not silently bundled or imported; use the local Security vault if they were not already saved there.

## Windows desktop implementation

Electron45 retains the complete Chromium/GPU interface, native window controls, maximize/fullscreen/keyboard access, high-DPI rendering, saved multi-monitor placement, tray and optional close-to-tray, opt-in Windows login startup, native preferences and notification plumbing. The selected framework avoids rebuilding/degrading the original rendering in a different web engine.

The parent manages a bundled PyInstaller executable with readiness timeout, a fresh nonce digest, port-collision rejection, single-instance application control, an OS data-folder lease, parent-death monitoring, bounded crash recovery and graceful shutdown. Raw nonce access is limited to the native parent; the shutdown endpoint rejects wrong secrets, remote peers, browser Origins and forwarded requests. Quitting does not close broker positions. Errors point native users to Desktop settings/Retry rather than requiring a terminal.

Sandbox/context isolation are enabled; Node integration, arbitrary navigation/popups, webviews and arbitrary permissions are denied. Narrow IPC validates sender/main frame and input. Provider keys remain in the backend vault. The optional Phantom action opens only the verified loopback workspace in the system browser, where the official extension retains signing keys. Electron does not pretend to include a Phantom extension.

Updates require an explicit HTTPS feed, signing publisher and certificate. Downloads/install need user decisions; unconfigured builds report the blocker and download nothing. Program files and data are separated, existing source upgrade/rollback tooling is preserved and NSIS avoids deleting app data. **Native Windows installer interruption/rollback, Authenticode enforcement, OS notifications, registry autostart, hardware multi-monitor/HiDPI and actual MT5 terminal acceptance remain unverified.**

## iPhone implementation

The dedicated phone UI provides Home; all six named agents with evidence/status; direct/council War Room and separate audit view; Crypto/Forex/Gold with instrument discovery and timeframes; touch Plotly candle/line chart, SMA/EMA/RSI and known numeric position levels; Research30 health/theses/assessments/gaps/outcomes and safe controls; isolated paper monitoring/controls; verified broker account/positions/history; separate live/paper/backtest performance; shared alert preferences; connection/session/emergency controls.

Web and native builds use the same `/api/v1` backend, not a simulated phone service. Unknown prices/accounts remain unavailable. Mobile research resume uses the already selected original backend journal, never a caller-supplied filesystem path. The phone does not run the collector. Stored observations are sampled prices, not invented OHLCV or realized trading profit. Paper equity/drawdown/PnL stay explicitly simulated and separate from live broker results and historical tests.

Native opaque sessions are bound to an HTTPS origin in non-syncing device-only Keychain with optional biometryCurrentSet protection. Native bridge registration, source membership and dependency pinning are checked. Requested biometrics are never silently disabled when unavailable. A fresh-app unlock configures the origin before reading Keychain. Longer backgrounding locks the in-memory native session when the biometric preference is enabled; background refresh/socket activity pauses. Browser preview tokens are memory-only. Web storage contains origin/preferences and hashed idempotency metadata, never bearer/password/provider/wallet keys.

The app has explicit offline/stale/error/loading/empty states, reconnection/resnapshot, server session rotation with an absolute lifetime, native local-notification permission plumbing and APNs-capable project configuration. **Actual APNs remote delivery is not configured**, and the app says so. Suspended iOS is not a guaranteed alert channel. Physical-device Keychain/Face ID, notifications, native transitions/rotation and native Swift compilation require macOS/device acceptance. The optional web/PWA convenience shell never caches authenticated API responses and is not presented as the native application.

## Shared backend and security

The v1 contract is in `shared/api-v1.json`. It exposes authenticated snapshots, bounded cursor events, allowlisted read endpoints, confirmed-TOTP login, rotating renewal, actual journal notifications and sanitized stored backtest summaries. No mobile live-order approval/submission, broker passwords, model-key setup, remote bootstrap, arbitrary research paths or native shutdown is exported.

State-changing commands use UUID idempotency keys, canonical payload fingerprints, durable pending/completed records, serialized execution and optimistic state revisions. Repeats replay a confirmed result; uncertain outcomes remain pending and are not automatically re-executed. The client retains the same key/version across network failure/restart without storing the question/body/token. Desktop configuration writes serialize against mobile commands and advance the shared revision. Market/account changes use source timestamps, server receipt time and audit cursor rather than pretending every market tick is a control revision.

Events authenticate in the first WebSocket frame, not a URL token, and recheck sessions while connected. Server-side authorization, independent risk limits, emergency stop, separate real/paper ledgers and the existing six-agent/unanimity gateway remain authoritative. Managed launches force live execution disabled. No modified phone client can use v1 to turn it on or approve an order.

The listener stays loopback-only. Remote access needs private configuration, exact origins, trusted HTTPS proxy metadata and a random server-only proxy secret. The provided guide uses tailnet-only Tailscale Serve and a loopback Caddy proxy exposing only v1. Forwarded-peer interpretation is disabled in Uvicorn so untrusted headers cannot redefine the trust boundary. The computer must stay awake, connected and running; a separate always-on Windows host is needed for uninterrupted MT5 collection. No public ingress or external cloud infrastructure was provisioned here.

## Tests actually performed

| Verification | Outcome and scope |
|---|---|
| Python complete preserved/new suite | **621 passed**, zero failed/skipped; one upstream Starlette TestClient deprecation warning. `docs/ecosystem-backend-tests.txt/xml`. Includes original593 plus sharedAPI16, host9, actualTLS1 and packaging2. |
| Mobile unit suite | **43 passed**: URL/auth/errors, durable dedup/restart, conflicts, socket/renew/background behavior, indicator/drawdown calculations four native-session regressions and five conversation-provenance checks. `docs/ecosystem-mobile-tests.txt`. Native plugin calls are mocked here, not physical Keychain verification. |
| Desktop Node suite | **19 passed**: settings, ports, monitor bounds, notification provenance, process readiness/shutdown/crash budget, update/navigation security. `docs/ecosystem-desktop-tests.txt`; process fixtures are software tests. |
| Actual mobile browser/backend | **17 acceptance groups passed**, all11 workspaces at360/390/430px plus landscape, no uncaught JS errors. Real password/TOTP, stream sync, actual Kraken chart/RSI, journal persistence, missing-study refusal, paper confirmation, token revocation, preserved chart zoom, offline/reconnect and real emergency transition. `docs/MOBILE_E2E_REPORT.json`. No HTTP interception or fabricated market data. |
| Actual native Electron window | **11 acceptance groups passed** on Linux Xorg: managed backend, auth/2FA, unchanged six planets, nine workspaces, native preferences/maximize, clear update blocker and graceful quit. `docs/DESKTOP_NATIVE_E2E.json`. |
| Actual packaged native app | **6 checks passed**: production packaged resource paths, first-run controls, bundled frozen backend20, auth UI, no replacement study and actual quit. `docs/PACKAGED_DESKTOP_SMOKE.json`. Linux x64 only. |
| Actual frozen sidecar | Two boots, unchanged vault key, verified backup, fresh identity, wrong shutdown rejection and graceful exit passed. `docs/LINUX_SIDECAR_SMOKE.json`. |
| Actual HTTPS integration | Included in621: trusted test-CA TLS proxy, certificate verification enabled, native Origin/CORS, password/TOTP login, snapshot/command/dedup and forbidden legacy/live routes. This is a real local TLS fixture, **not** a deployed Tailscale/Caddy or physical phone test. |
| iOS structural checks | **8 passed**, Xcode OpenStep project parsed, pinned official SwiftPM revision verified, generated native sync succeeded. `docs/IOS_NATIVE_VERIFICATION.json`, `IOS_PROJECT_STRUCTURE.json`, `ecosystem-ios-sync.txt`. Five Swift XCTest methods authored but not executed here. |
| Static/dependencies | Python compile, edited JS syntax and pip consistency passed; production npm audits for both apps reported zero known vulnerabilities. This is not an independent security audit. |
| Windows packaging | Attempted command was **blocked deliberately** because the sidecar is Linux, not PE/Windows. `apps/desktop/windows-build-blocker.txt`. Windows compilation/installer installation remain incomplete. |
| Native iOS build | Build script refused Linux with an explicit macOS/Xcode error, exit2. `docs/ecosystem-ios-build-blocker.txt`. No IPA/Apple signing/TestFlight operation attempted. |

Browser review found and repaired the unbound browser fetch call, confirmation-dialog event interception, immediate-offline priority, biometric-save downgrade and fresh-launch Keychain-origin setup. Repaired builds were followed by passing regression/acceptance runs. Early interrupted/failing review runs are not counted as successful verification.

Headless Linux native acceptance uses an explicit developer-only `--no-sandbox` launch flag because of executor constraints. Application BrowserWindow configuration retains sandbox/context isolation for normal production launch; a successful headless test is not proof of production OS sandbox enforcement. Native Windows and physical iPhone acceptance remain necessary.

The complete archive was extracted into an empty directory and passed the same **621 Python +43 mobile +19 desktop tests**. Mobile dependencies installed from the lockfile and rebuilt successfully; rebuilt web assets and implementation files match the tested release. See `docs/ecosystem-packaged-*` and `docs/ECOSYSTEM_VERIFICATION.json`. Only documentation/evidence and packaging-log exclusions were updated afterward.

## What remains externally blocked or incomplete

- Windows runner, official terminal/account and target PC acceptance are required for a genuine Setup.exe, installed shortcut/rollback/autostart/notification verification and live HFM synchronization. The supplied workflow was not remotely dispatched.
- macOS/Xcode are required for native Swift compilation and simulator tests; valid owner signing/provisioning and a physical iPhone are needed for an installable device build, biometrics and TestFlight. No Apple credentials are requested or stored in source.
- Real model credentials and broker sessions were not available. Six-agent transport/schema/council/rate-limit behavior is tested with mocks; actual authenticated private inference and broker synchronization are not claimed. Existing official connection tests remain available locally.
- Remote tailnet HTTPS, real APNs delivery, signed update feeds and native OS notification behavior require configured owner services and live acceptance. No invented endpoint/account/certificate substitutes for those services.
- The original user journal was absent. Migration/restart/date/data preservation are tested with isolated real SQLite fixtures; actual original-study continuation must be checked on Windows. Unobserved gaps remain gaps.
- Existing foundation limitations remain: complete real broker fees/reconciliation still block live execution; MT4/Phantom swap/exchange execution and some advanced chart/research/microstructure features are incomplete. See the preserved foundation completion report/matrix. This UI/native work does not certify those trading features.
- Independent security review, exhaustive every-control/hardware acceptance, prolonged uptime/outage stress and installer failure injection remain incomplete. Passing the listed tests is not a zero-defect or production-quality certification.

No trading edge is established. The genuine earlier strategy diagnostic produced zero qualifying trades in both folds. Paper software lifecycle tests and observed meme-token appreciation do not establish executable profit or future profitability.
