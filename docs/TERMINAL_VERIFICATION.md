# Terminal upgrade — historical verification record

The counts below were inherited from the reconstructed terminal-upgrade source supplied for this task. They describe that earlier overlay, **not the current cinematic release**. They are retained as provenance and were not copied into the current pass total. The accompanying `TERMINAL_CHANGE_MANIFEST.json` and `TERMINAL_OFFLINE_BROWSER_ACCEPTANCE.json` likewise identify that earlier source/evidence, not current file hashes.

For the current baseline, see [CINEMATIC_BASELINE_VERIFICATION.md](CINEMATIC_BASELINE_VERIFICATION.md). Current tests, artifact identities and platform limitations belong to [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md); dependency changes are detailed in [CINEMATIC_DEPENDENCY_AND_PACKAGING.md](CINEMATIC_DEPENDENCY_AND_PACKAGING.md).

The inherited run used Linux / Python 3.13 and that environment's installed dependencies. It was not Windows acceptance or evidence of profitability.

## Completed in the inherited overlay run

- Full Python suite: `python -m pytest -q tests research30/tests warroom/tests research30_resilient/tests`
  - **1028 passed, 1 skipped, 2 deprecation warnings**.
  - Skipped: actual Windows DACL enforcement (`tests/test_backup_permissions_completion.py`). That check needs Windows.
  - Warnings: installed websockets legacy API deprecations in an HTTPS integration test.
- Terminal indicator unit suite: `node --test tests/test_terminal_indicators.cjs`
  - **46 passed**, zero failures.
  - Covers 38 identifier/formula outputs, finite/aligned buffers, warmups, simple arithmetic references, invalid configuration and non-mutating calculations. Does not prove native MT5 buffer equivalence.
- Existing desktop Node tests: `node --test apps/desktop/test/*.test.cjs`
  - **42 passed**, zero failures.
- Actual chart assets rendered in Chromium using explicitly labelled synthetic test candles:
  - Four chart types; simultaneous RSI/MACD panes; horizontal drawings, undo/redo and serialized layouts; timeframe loader dispatch; catalog/depth-unavailable behaviour; capability boundaries; no desktop horizontal overflow; private renderer reset.
  - Nine renderer checks passed, zero page script errors.
  - API and storage were test doubles in this offline browser harness. They are not claimed as actual broker data or a full native app/login test.
  - See `TERMINAL_OFFLINE_BROWSER_ACCEPTANCE.json`.
- API tests independently cover real ASGI auth enforcement, fresh two-factor requirement, explicit measured-offset confirmation, account-scoped persistence/restore, unknown-account defaults, quote/candle separation and non-executable stale snapshots.

## Not performed in the inherited overlay run

- Windows Python freeze, compiled `.exe`/NSIS installer, native-launch execution, file-picker/DACL enforcement, native desktop smoke, full pinned npm audit/build pipeline.
- HFM login and live tick/history/depth requests, an actual daylight-saving rollover, cross-comparison of all 38 calculated studies with native MT5 buffers, iPhone/native app acceptance.
- Full online browser acceptance: the installed Chromium environment blocks navigations including localhost. An attempted browser dependency download also failed DNS. No browser policy was changed. Offline renderer checks and independent API tests were used instead.

The canonical Windows command is `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build-Windows.ps1` from the project root. `BUILD-TERMINAL-UPGRADE.ps1` remains a compatibility wrapper around that same pipeline, with prerequisites, transcript and installer-freshness checks; it is not a separate startup path and does not run an installer. Current native acceptance must succeed before claiming a current installer works.

## Provenance / testing boundary

The historical overlay was based on the uploaded upstream source plus its listed terminal changes. The cinematic baseline reconciles that source with newer verified clock/provenance fixes; see [MT5_CLOCK_RECONCILIATION.md](MT5_CLOCK_RECONCILIATION.md). The expected Research30 dates are existing project metadata, not new observations. Synthetic test quotes remain test evidence and must not be represented as live market data.
