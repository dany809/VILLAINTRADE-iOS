# Connected workspace 21.2.0

This release connects the exact chart instrument and timeframe to Council, Strategy Lab and Signals. It preserves the six-specialist identities, seventh Signal Scout, unified War Room, Research30 dates and history, broker settings, encrypted credentials and native iPhone client. Active paper controls, simulated balances and paper notifications are retired. Existing paper tables remain archived in place; they are neither deleted nor presented as broker executions.

The verified starting point is `a676cc9e445eecbe3b0a0a66dde57c65f0fdfd86` (21.1.1). That earlier source passed Windows run `42195575657` and iOS run `42195580381`; those runs do **not** verify this changed source. New native artifacts must identify their exact source commit, version 21.2.0 and iOS build 27. See each new release's verification JSON and checksum manifest for actual results. This document defines the implementation and acceptance boundaries, not a claim that unpublished builds passed.

## Daily workflow

1. Launch the installed desktop app using its existing workspace. Connect the intended broker and run read-only account/feed diagnostics. Keep provider timestamps, exact symbols and unavailable data visible.
2. Select an instrument and timeframe in Markets. Council, Strategy Lab and Signals carry that same subject; navigation does not authorize execution. Research charts remain labeled historical observations.
3. Review Council's actual structured provider responses and expandable evidence. All roles share evidence and infrastructure; seven votes are not seven independent market sources. Failed or missing model responses produce abstention.
4. Edit strategy rules in Strategy Lab and explicitly save them. Leaving the page retains unsaved draft input without changing the backend configuration or starting trading. Historical tests keep their exact subject, costs, assumptions and held-out results distinct from live fills.
5. Start Scout separately to inspect eligible instruments. A published `LIVE_RESEARCH` record requires the Scout and all six specialists to approve the same evidence, plus deterministic chronology, strategy and account-risk validation. It has `execution_authorized=false`. Missing account economics, stale observations or disagreement withhold eligibility. Legacy simulated records remain archived and do not enter live signal/chart views.
6. View on chart opens the exact signal instrument/timeframe and read-only entry/stop/target levels. It preserves measured candles, studies, user drawings and useful automatic/manual scales. Position overlays require the current account, instrument and source.

## Live authorization and its current blockers

Monitoring, Council, chart inspection and Scout activation are not order authorization. The desktop's separate **Start live** action requires all of:

- A fresh authenticated password/2FA session and explicit real-money acknowledgment.
- The current server `readiness_revision`, bound to server epoch, Stop generation, account/settings and exact market/symbol/timeframe. This revision is a read-only precondition, not an order grant.
- Verified account, positions, exposure, instrument economics, market observations, margin, audit integrity and a current successful six-specialist provider test.
- For an eligible signal, seven genuine approvals and fresh deterministic risk, cost and price checks immediately before submission.

A grant covers one selected instrument/timeframe, expires no later than five minutes after fresh authentication and permits **at most one order attempt**. It is consumed after an attempt, including an uncertain outcome. There is no silent retry or automatic restart. Logout, expiration, Stop, changed account/settings, process restart and failed readiness invalidate authorization. An uncertain broker result remains unresolved until provider reconciliation supplies evidence.

**Stop** prevents new submissions and invalidates a queued Start. It does not liquidate positions, cancel an already-submitted broker request or assert that an uncertain request failed. Check broker state and execution history before any later explicit authorization. Emergency stop remains a separate persistent safety control.

**Current MT5 and OANDA live Start is blocked:** their adapters do not verify account-specific commission, financing and total costs. MT5 contract/margin metadata alone is insufficient. Missing costs must not be guessed, set to zero or replaced with historical-test assumptions. MT5 Market and Exchange execution modes also cannot enforce the implemented approved-price deviation bound; only Request/Instant modes satisfy that separate execution check. These restrictions do not prevent supported read-only account, feed and research functions. They mean this release is not verified for unattended live trading on those adapters.

The phone observes the desktop's grant and offers a confirmed **Stop** request. It has no Start or order endpoint/control. The backend remains authoritative, including for a modified client. No real financial transaction is part of the engineering acceptance process.

## Windows and iPhone verification

Both native releases must use the same reviewed source. Existing tests are retained with active-paper UI assertions replaced by equivalent broker-history/privacy and retired-API archival preservation coverage. Required native checks now include connected Strategy Lab, exact-context charts, live readiness, failed Start, queued-Start/Stop races, expiry, account/instrument boundaries and seven-agent signal inspection. The release gates require the exact labels in both development and installed Electron reports, not just a total count.

Windows acceptance builds and runs the actual frozen backend with official MT5 SDK import; tests the source and installed Electron app; and exercises clean install, shortcut launch, reinstall, uninstall and immutable 20.0.0-to-21.2.0 upgrade against isolated data. That does not verify the owner's HFM terminal or native dependencies on another PC.

iOS acceptance runs current mobile web tests, dependency audit, simulator compilation, native origin-policy XCTest and unsigned arm64 iPhoneOS compilation. It compares the complete compiled device/simulator bundles to the exported IPA/ZIP and verifies source identity. A simulator ZIP cannot install on an iPhone. An unsigned IPA requires a valid compatible owner-controlled certificate and provisioning profile; signing changes its hash. No Apple credentials or profiles belong in source.

Physical Windows/iPhone behavior, actual HFM/account feed responses, real AI-provider quota and seven-role responses, Phantom authorization and private remote-network reliability require owner-side checks. A successful fixture or compilation does not prove these external integrations, strategy profitability or long-running stability.

## Available source-level evidence

The frozen Linux backend suite completed with **1,653 passed parent tests, six passed subtests and two Windows-only skips** (117.82 seconds). The skips are actual Windows DACL enforcement and native process-handle lifecycle; Windows publication therefore requires at least **1,655 passed parent tests**, with subtests counted separately and zero skips/failures. The existing Starlette TestClient deprecation warning remains visible.

The local release rejection suite passed **374** tests. Publication requires all **68** current feature assertions in both native development and installed Electron reports, including the previous 53 requirements with two active-paper-history assertions replaced by equivalent broker-execution-history coverage. It also requires 44 specified source/regression inputs, mobile 112 tests and desktop 50 tests. The direct iOS workflow must additionally pass native compilation and XCTest; none of these source-level results substitutes for new native acceptance.

The isolated actual-backend mobile browser suite passed 17 checks, including genuine public Kraken candles and authenticated Stop idempotency, without intercepted API responses or financial transactions. The separate desktop browser suite passed seven checks using real Chromium/FastAPI with clearly identified controlled market/state/error fixtures. Full production-interface fixture suites passed desktop 98 and mobile 17 plus seven scoped-diagnostics checks. These are distinct tests, not owner-account or physical-device verification.

The first Windows attempt at `522b15a` passed 1,655 backend tests plus six subtests and the frozen SDK/startup checks, then correctly failed native UI acceptance: a delayed Strategy Lab refresh replaced an unapplied Stocks selection with Crypto. The repaired form tracks its draft independently of focus and only applies it explicitly; a controlled delayed-response regression retains the exact Stocks assertion. The subsequent actual Linux Electron sequence passed 112 checks and the combined browser sequence passed 98. That earlier failed run produced no installer; matching-commit Windows acceptance remains mandatory.

## Exact builds and publication

Windows x64: Python 3.12 and Node 22, then `scripts/Build-Windows.ps1` from the source root. Successful installer output is `apps/desktop/dist/VILLAINTRADE-FINAL-Setup.exe`; a leftover EXE is not proof of a successful run.

On macOS/Xcode, from `apps/mobile`: `npm ci`, `npm test`, `npm run build`, `bash scripts/ios-build.sh simulator`, `bash scripts/ios-build.sh test`. Native project versions and dependency lockfiles are included. The authoritative unsigned packaging procedure is the `verified_native_release` job in `.github/workflows/ios.yml`, including the `xcodebuild -sdk iphoneos -destination 'generic/platform=iOS'` build with `CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO` and `scripts/package-device-ipa.py` verification; do not label a hand-zipped web build an IPA.

After the reviewed commit is pushed, dispatch these two workflows at its unchanged branch:

```sh
gh workflow run windows.yml --repo dany809/VILLAINTRADE-iOS --ref REVIEWED_BRANCH -f publish_verified_release=true
gh workflow run ios.yml --repo dany809/VILLAINTRADE-iOS --ref REVIEWED_BRANCH -f publish_verified_release=true -f runner=macos-15-intel
```

Direct publication runs every native gate before exposing a private prerelease and avoids Actions artifact-storage quota. It creates `windows-21.2.0-SHA7` and `ios-21.2.0-SHA7` only after successful checks. Keep those artifacts immutable. The compatible combined publisher remains available when normal-job Actions artifacts can be downloaded. All publication excludes credentials, private databases, runtime workspaces, signing material, source videos and development clutter.

## Installation, verification and recovery

Fully quit the application, including its tray/backend process. Make a private complete backup of the selected workspace, matching `master.key`, preferences and original Research30 journal. The common default is `%APPDATA%\VILLAINTRADE\backend-data`; use the actual path shown in desktop diagnostics if changed. Never upload it or pair a database with another key.

Verify the release checksums, install over the existing application under the same Windows user and retain its workspace. Confirm source/build identity, attach the intended HFM terminal and compare read-only account/position/history/quote data with MT5. Review actual AI provider tests and readiness blockers without pressing live Start. Retired paper endpoints return an authenticated 410 and preserve original tables; do not reset a workspace to remove archived records.

Use the matching iPhone build and the existing private authenticated HTTPS/Tailscale connection. The PC must be awake and reachable; the phone does not host MT5, research or scanning. Validate login renewal, background/foreground recovery and expired/offline states on the physical phone. Do not publish the local backend unauthenticated to the internet.

For rollback, close VILLAINTRADE and retain the current data/key pair before installing the prior verified application. Prefer a separate copy of the complete checkpoint if data restoration is necessary; preserve both copies rather than overwriting newer research history. The older release had active paper workers: review their stored configuration before running that older code. Never run two writable backends against one workspace. Existing private 21.1.1 releases remain unchanged.
