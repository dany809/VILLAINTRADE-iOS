# VILLAINTRADE 21.2.0 — source candidate; Windows rebuild blocked

Current source: `0d9adc82eab0f68e1e133ffb6e49acf631bb48c5`. Review: https://github.com/dany809/VILLAINTRADE-iOS/pull/13

Active paper controls, balances and notifications are removed from desktop and mobile. Existing private simulation history remains archived in place, never deleted or relabeled as broker profit. Live Start/Stop is implemented with fresh password/2FA, seven recorded approvals, deterministic broker/risk checks, one exact instrument/timeframe and at most one order attempt within the five-minute authentication window. Stop blocks new submissions; it does not close positions. The iPhone can observe and Stop the desktop session, not start orders.

This source also connects Strategy Lab, Council, Signals and charts, fixes candlestick scaling, and preserves unapplied instrument selections across delayed refreshes. Research30, broker configurations, keys and history are preserved by the implementation; no private runtime data or reference video is in this archive.

## Verification and actual blockers

- Unchanged backend passed **1,655 Windows tests plus six subtests**. Release gates374, desktop unit50, mobile unit112 passed. Frozen Windows backend imported official64-bit MT5 SDK5.0.6231 and passed startup/crash/parent-exit checks, without opening a terminal/account or sending trades.
- The first native Windows interface run then caught a real Strategy Lab draft race. It produced **no installer**. The root-cause fix now passes **112 actual Linux Electron checks and98 browser checks**, including a deterministic delayed-response regression with the exact Stocks expectation unchanged.
- The repaired-source Windows and iOS jobs executed **zero steps** because GitHub reports: “The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings”. This is an account/service blocker, not a passing build or a newly failed code test.
- The existing iOS21.2.0/build27 from source522b15a passed simulator/device builds, five native XCTest,112 mobile tests,374 release checks and17 browser checks against its actual IPA assets. All86 iOS build-input hashes still match this newer source exactly; only desktop code/tests and two documents changed. Keep its actual522b15a build identity. It is **unsigned** and requires compatible legitimate owner signing. Physical iPhone behavior is unverified.
- **MT5/OANDA live Start is still blocked** because their adapters lack verified account-specific commission/financing/total trading costs. MT5 Market/Exchange execution also cannot enforce the implemented price-deviation bound. This source is not a claim of working unattended live trading. Real HFM, seven credentialed AI responses, Phantom and owner-device acceptance remain unverified. No financial transaction was sent for engineering validation.

The detailed machine-readable evidence is BUILD-STATUS.json; the repository contains the full source-level report and rollback guide in docs/LIVE_WORKSPACE_RELEASE.md.

## Resume Windows packaging

1. In the GitHub account settings, resolve the Billing & plans payment/spending-limit restriction. No credentials need to be sent to Codex.
2. Open https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/42207565384 and choose **Re-run all jobs**. It is pinned to the repaired source and publishes a Windows installer only after all required tests, actual installation/reinstallation and upgrade acceptance pass.
3. For a matching newly recorded iOS build, rerun https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/42207570415. The existing verified mobile artifact is at https://github.com/dany809/VILLAINTRADE-iOS/releases/tag/ios-21.2.0-522b15a and has unchanged mobile inputs.

Alternatively, extract this source to a new build directory on Windows with Python3.12 x64 and Node22, then run `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build-Windows.ps1`. That script runs tests and packages the installer without overwriting your installed workspace. If it succeeds, its output is apps/desktop/dist/VILLAINTRADE-FINAL-Setup.exe. Installed/reinstall/upgrade acceptance in the Windows workflow remains necessary before claiming release verification.

## Preserve your workspace

Fully quit the installed app and its tray/backend process before backup or upgrade. Keep a private complete copy of `%APPDATA%\VILLAINTRADE\backend-data` (or the custom path shown in diagnostics), its matching master.key, settings and original Research30 journal. Never upload this directory or combine a database with a different key. Keep the prior application and checkpoint for rollback. Do not run two writable backends against one workspace. Do not reset data to remove archived records.

GitHub downloads require signing into the account with access to this private repository. Verify SHA256SUMS.txt before using the source. Source availability is not evidence of a passing Windows installer or strategy profitability.
