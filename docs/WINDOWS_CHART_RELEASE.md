# Windows chart and workspace responsiveness release

## Source and preservation

The canonical branch is `repair/windows-stocks-smoothness-20261105`, based on `d349b2af94b511e1e81e30ba66047b91b40634df`. That baseline includes the separately verified mobile 21.0.3 opening-screen fixes. Main's older mobile workflow registration was reconciled without downgrading that workflow. The final exact source revision is embedded in the Windows build manifest and the release's `WINDOWS-VERIFICATION.json`; the installer and source archive must identify the same revision.

Checkpoint `08cd212` preserves the completed motion, request-ordering, clock-diagnostic and release-delivery repairs before the expanded chart work. `3f550cd44bb5d15a89922912ff70b31b12a89b0b` is the independently verified Windows chart release preceding the app-wide performance changes; its immutable release is `windows-21.0.0-3f550cd`. A complete baseline source backup was also retained outside the source archive. No owner database, encryption key, account password or Research30 journal was opened or migrated for this work. Native tests use disposable isolated data. The mobile application source is unchanged from the baseline.

## Repairs

- Replaced the desktop's mismatched photo background with a restrained dark environment. The existing image remains available for the unchanged mobile app.
- Stopped continuous agent-canvas redraws while paused, hidden or under reduced-motion preferences. Original six-agent world materials remain intact.
- Coalesced chart resize notifications into layout-only changes, preserving the plotted data and view.
- Repaired delayed market, broker-clock and council-response ordering. An older request cannot restore obsolete prices or erase a newer council result.
- Delivered quotes and history independently rather than withholding both until the slower request finishes. Historical fallback cannot block a ready candle chart.
- Preserved tiny positive prices in the display and scoped delayed instrument catalogs to the requested market/account.
- Made MT5 future-time diagnostics point to the existing explicit account-specific clock settings when validated provenance supports that explanation. Timestamp math and freshness thresholds are unchanged. The owner reported the stock feed working after selecting the appropriate existing HFM policy; this is not an independently observed broker integration result.
- Updated the chart's default dark appearance to a black plotting surface with clear candle colors, focused controls, planning tools and visible study management. See `CHART_WORKSTATION.md`.
- Removed duplicate native-MT5 launch buttons and grouped less-common timeframes under More. All 21 periods and the native launcher in Tools remain functional and keyboard accessible.
- Stopped rebuilding unchanged workspace sections every poll. Focused buttons, text selection, scroll position and research comparison choices survive unchanged refreshes; changed values and stale-state warnings still render. Pending proposal actions remain disabled across polling.
- Repaired council expiry tracking for discussions longer than the 40-card reuse cache. Every connected decision still ages to STALE, including evicted cache entries, without retaining detached cards or repeatedly rewriting the same warning.
- Paged the simulated journal and Research30 theses at 50 visible records, retaining all fetched records and cross-page comparison. Authentication and account boundaries clear rendering caches and page controls.
- Reused unchanged icon labels and date formatting instead of repeatedly walking text nodes and replacing identical text. Same-text DOM replacement and genuinely changed labels still receive their correct icons.

## Verification procedure

The release workflow runs the full backend suite, indicator tests, desktop and mobile tests/builds and complete dependency audits. It then freezes the Python backend, imports the official MT5 SDK inside that Windows executable, launches the actual native Electron window, builds the NSIS installer, installs and opens it, and exercises reinstall, uninstall and upgrade with isolated data-preservation checks.

Both native UI runs execute the same chart, clock, progressive-loading, workspace-performance, council and motion fixtures. The publisher requires all 35 added behavior checks in both native reports, rejects failures/skips/inconsistent evidence, verifies frozen source hashes and produces an immutable private release only after installer acceptance. The release ZIP contains only an explicit evidence allowlist. Source export uses tracked files and rejects private runtime/signing material; it excludes reference video and generated development clutter.

Local browser checks use the actual shipped renderer and FastAPI with explicitly labeled intercepted engineering observations. They are software integration evidence, not actual HFM, AI-provider or wallet tests. Native CI uses the same distinction. The accompanying release verification file contains exact counts, checksums, source ID and workflow URL.

Representative commands from the repository root:

```bash
python -m pytest -q tests research30/tests warroom/tests research30_resilient/tests
python -m pytest -q .github/scripts
node --test tests/test_terminal_indicators.cjs
VT_CHROMIUM=/usr/bin/chromium node apps/desktop/test/chart-workstation-fixture.cjs
VT_CHROMIUM=/usr/bin/chromium VT_PYTHON=python node apps/desktop/test/market-loading-fixture.cjs
VT_CHROMIUM=/usr/bin/chromium VT_PYTHON=python node apps/desktop/test/workspace-performance-fixture.cjs
python tests/e2e_cinematic.py
python tests/e2e_terminal_upgrade.py
```

The Chromium path shown is for the Linux engineering environment. Windows packaging uses `.github/workflows/windows.yml` and its pinned Node/Python dependencies. The manual `publish_verified_release=true` path publishes the tested files directly to a private release after all checks; it does not depend on available Actions artifact storage.

## Update and rollback

Close VILLAINTRADE before installing the matching release installer. Retain the configured workspace location. Protect a consistent backup of the database, matching encryption key, settings and original research journal. Never substitute another installation's key. No private workspace is included in this source or installer.

On launch, confirm the source/build ID against `WINDOWS-VERIFICATION.json`. Check the intended MT5 terminal and instrument using read-only account/feed diagnostics. Retain the account's verified timestamp settings. Live execution remains disabled.

To roll back, close the app, preserve the current private workspace as a separate protected copy, and reinstall the prior verified application. Do not overwrite newer research history with an older copy or mix keys. Keep both data versions if recovery is necessary.

## Limits

This update does not eliminate provider/network latency, replace MT5's required HFM terminal dependency, supply unavailable market entitlements or claim parity/superiority with every feature of another chart product. Price plans do not place orders. No real financial transactions are used for validation. The owner's physical Windows installation, current broker connection and sustained market operation require their own read-only acceptance; CI cannot certify those devices or credentials. The unchanged iPhone app is not recompiled or re-signed by this Windows release. Passing tests does not establish trading profitability.

## Local engineering results before native packaging

The combined Chromium/FastAPI suite passed 65 behavior groups with zero page errors and zero unexpected console errors. It exercises the same chart/market/workspace sequence as the installed Windows test, plus responsive layouts and actual session lock. An earlier combined run correctly surfaced six browser HTTP-error messages from deliberately rejected fixture requests; the harness was corrected to verify those exact same-origin URLs and statuses, then retain the original zero-unexpected-error assertion. No error path or existing test was disabled.

The dedicated progressive-delivery runner passed 11 groups, including a real disposable-session logout. The workspace runner passed its 10 shared checks and then all 11 checks including logout in the same session, proving cleanup and reuse. Seven workstation groups, 13 existing chart groups, five resize/polling groups, nine existing terminal workflow groups, 50 formula tests, 50 desktop unit tests and 239 release rejection tests also passed. Before/after rendering checks used synthetic observations clearly labeled as engineering fixtures; screenshots are not market evidence. The prior-controller negative control reproduced the blocked-quote behavior before the repair.

Independent review reproduced a still-visible council card failing to expire after eviction from the 40-card reuse cache. The corrected shared regression renders 41 cards and advances the clock before any rerender, verifying that the oldest card becomes STALE while its focused explanation control remains intact.

The final Windows workflow repeats the backend, unit/security and native tests against the committed release. Use its accompanying verification report for platform-specific outcomes and exact final counts rather than treating these local browser results as an installer result.

The full local backend run passed 1,316 parent tests and six successful subtests. Two platform checks were skipped on Linux because they require actual Windows DACL/process-handle behavior; those must run without skips in the Windows publication gate. One existing Starlette/httpx deprecation warning remains; no backend test failed.

Controlled Chromium profiling used the actual renderer, isolated authentication, all eight pages and bounded synthetic lists of 1,000 paper-history records and research theses. Across three unchanged-refresh repetitions per page, observed long tasks fell to zero on every page. Performance-page navigation fell from 121.3 to 29.2 ms to two animation frames; unchanged research refresh fell from 342.3 to 45.4 ms. These are sampled engineering measurements, not a physical-PC frame-rate guarantee or provider-latency measurement. First and last pages were checked at 1440 and 820 pixels: 50 records visible, all 1,000 reachable, no horizontal overflow or JavaScript errors.
