# VILLAINTRADE — integrated terminal workspace

The terminal upgrade is part of the canonical cinematic release, alongside the unified Intelligent Council and the preserved V11 renderer. This file is a feature/build reference, not a separate overlay to install. Exact baseline identities are in [docs/CINEMATIC_BASELINE_VERIFICATION.md](docs/CINEMATIC_BASELINE_VERIFICATION.md); current scope and native verification requirements are in [docs/LIVE_WORKSPACE_RELEASE.md](docs/LIVE_WORKSPACE_RELEASE.md). Cinematic reports remain dated historical evidence.

## Market and timestamp behavior

- The official MT5 SDK UTC contract remains the default. No offset is inferred from a stale tick or silently applied to every broker.
- Existing verified-account clock selections retain their meanings. The conservative `hfm-server-calendar` market profile and the reconstructed `hfm-server-eu` profile remain separate choices. Their DST assumptions and unsupported boundaries are documented in [docs/MT5_CLOCK_RECONCILIATION.md](docs/MT5_CLOCK_RECONCILIATION.md).
- Raw provider timestamps, selected policy, offset and normalized timestamps accompany market observations. Future-time, freshness, OHLC and chronology checks remain enforced.
- Deal history has an independent setting and defaults to UTC. A verified current tick does not establish the semantics of historical deals. Do not change history merely to suppress an error.
- Last-known quotes are marked non-executable. Staleness alone does not prove a market is closed. Chart candles may include the forming bar; strategy requests remain completed-only.
- Stocks / CFDs use broker metadata and exact symbols for discovery, charts, Council and the measurable multi-market strategy. Strategy support does not establish executable broker economics: live Start remains subject to verified account costs, contract, margin, conversion and price-bound requirements, including current MT5/OANDA blockers.
- The original Research30 dates, observations and collector continuity remain preserved. No replacement study is created.

## Chart capability coverage

| Area | Implemented in the custom desktop chart | Boundary |
|---|---|---|
| Workspace | Dense menu/toolbars, Market Watch, Navigator, OHLC data, right-hand price scales, chart tabs, toolbox, UTC status | Not a native MT5 embedded window; tabs reload one active chart, not 100 simultaneous charts |
| Charts | Candlesticks, OHLC bars, line, area; zoom/pan/crosshair; grid, themes, logarithmic price scale, auto-scroll, right shift, fullscreen | Actual data and timeframe availability depend on the provider |
| Timeframes | M1, M2, M3, M4, M5, M6, M10, M12, M15, M20, M30; H1, H2, H3, H4, H6, H8, H12; D1, W1, MN1 | Unsupported provider periods report an error, not fabricated candles |
| Studies | 38 local formula-based indicators, settings, subpanes, up to six simultaneous studies | Not native indicator buffers; exact MT5 seeding and numerical parity are not certified |
| Drawings | Horizontal/vertical/trend/ray/arrow lines, parallel channel, pitchfork, Fibonacci retracement/expansion/fan/time zones, cycles, rectangle, ellipse, triangle, text, ruler, freehand, editing/deletion, undo/redo, OHLC snap | This is a useful subset, not every native object, handle or keyboard interaction |
| Persistence/export | Per-symbol/timeframe layouts and drawings, named study templates, PNG and OHLCV CSV export | Layouts stay in this app; no native MT5 chart synchronization |
| Prices/positions | Bid/ask or explicitly last-known lines, position display, entry/SL/TP overlays, source and quote age | A display quote cannot authorize an order |
| Depth/alerts | Native provider book snapshots when supplied; foreground fresh-observation price alerts | No invented liquidity; no guaranteed background/system push alerts |
| Full native MT5 | Windows button selects and opens installed terminal64.exe, with explicit confirmation | Separate application. Existing native accounts and Expert Advisors remain governed by MT5 settings |

The native terminal remains the place for **MetaEditor/MQL5, custom indicators and EAs, Strategy Tester/optimization, complete order management and native trailing stops, all native drawing objects, time & sales, calendar/news, Signals, Market and VPS services**. Availability depends on MT5, broker, subscription and account settings. These are not secretly recreated by a Python connection or a web chart.

## Build and upgrade on Windows

1. Use the complete current source in a new writable local folder, separate from the installed app and all private data. Keep the existing known-working installer and source.
2. Install the prerequisites used by the Windows pipeline: Node.js 22 or newer and Python 3.12 x64 with the Windows `py` launcher. From the source root run:
   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build-Windows.ps1
   ```
3. The pipeline installs locked dependencies, checks the terminal indicators and mobile application, freezes the official MT5-enabled backend, runs the full backend suite and native sidecar/desktop acceptance, audits dependencies and packages Windows. A failure stops the build; do not install a leftover EXE.
4. `BUILD-TERMINAL-UPGRADE.ps1` is retained only as a compatibility wrapper. It calls the same pipeline, checks prerequisites and output freshness, records a transcript and selects the output in Explorer. It does not start an installer, a second backend or a second database.
5. The expected successful build output is `apps\desktop\dist\VILLAINTRADE-FINAL-Setup.exe`. Its existence alone is not installed-application acceptance. Match the artifact to the current release report before installation.
6. Fully Quit VILLAINTRADE, including its tray process. Privately copy the entire `%APPDATA%\VILLAINTRADE\backend-data` folder, its encryption key and any separately configured Research30 journal while stopped. Follow [docs/CINEMATIC_ROLLBACK.md](docs/CINEMATIC_ROLLBACK.md); never upload these folders.
7. Install over the existing application under the same Windows account. Do not uninstall/reset setup or rerun old overlay scripts. Keep the existing private HTTPS/Tailscale configuration and real-money execution lock.
8. The native mobile feature source and remote API contracts remain preserved, but the connected workspace changes mobile web assets. A previous IPA cannot be assumed to contain those changes. Fresh native build/signing status is recorded separately in the release report. The desktop terminal chart does not replace the iPhone chart.

## Review an MT5 clock selection

Connect the intended account and use a fresh authenticated session with 2FA where required. Open **Markets → Tools → Broker timestamp settings** to review the saved policy. Existing selections are restored; connecting is not permission to reinterpret historical evidence.

Keep UTC unless measured provider behavior justifies an explicit compatibility profile. The older conservative calendar profile must not be silently replaced by the EU-switch profile. Deal history remains independent. A setting change requires the measured-offset confirmation and is rejected while monitoring, incompatible paper positions or unresolved orders make it unsafe. Pending proposals are invalidated on an accepted change. Conflicting persisted settings produce an actionable failure rather than an arbitrary selection.

For any stale instrument, compare the exact broker symbol and latest tick with native MT5 and the broker's session/specification. Historical candles loading successfully does not make an old quote executable. Reverify broker-clock assumptions after provider changes or DST transitions.

## Verification boundaries

The preserved [historical terminal report](docs/TERMINAL_VERIFICATION.md) describes the earlier overlay only. Current scope is in [docs/LIVE_WORKSPACE_RELEASE.md](docs/LIVE_WORKSPACE_RELEASE.md); actual current counts and platform results are in each matching release verification JSON. Fixtures use temporary databases and synthetic observations; they do not query the owner's account or prove a live integration. The owner's physical Windows installation, HFM terminal and signed-in iPhone have not been inspected from this cloud workspace.

## Upstream references

- MT5 chart/analysis capabilities: https://www.metatrader5.com/en/terminal/help/charts_analysis
- Official Python rates UTC contract: https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrom_py
- HFM server-time policy: https://www.hfm.com/int/en/trading-instruments/trading-hours

Use the source export's newly generated manifest and source commit to identify a release. The reconstructed handoff's old `SOURCE-COMMIT.txt` and terminal-change manifest are historical baseline records, not hashes of the integrated cinematic tree.
