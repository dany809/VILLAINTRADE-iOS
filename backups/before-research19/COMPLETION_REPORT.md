# VILLAINTRADE integrated completion build — 25 October 2026

This report supersedes the original engineering report. This is a tested engineering release, **not a certified production trading system**. No real-money orders were submitted. Real account credentials cannot be created by software or included in a downloadable release.

## Inputs and preservation

The newly uploaded complete ZIP matches the earlier delivery. The V18.1 ZIP is a surgical patch, not a complete V18 installation: its prerequisites include missing V15 Plotly files, a V16 paper engine and V17 reliability code. The patch could not safely be applied wholesale to the supplied complete project. Its compatible council-board styling, direct-agent workflow and quota policy were reviewed and adapted; its five supplied regression tests now pass. Both new uploads and the request text are preserved in `backups/completion-inputs/`; the original Desktop/Stage24 ZIPs remain preserved too.

The actual customized Windows installation was not available for inspection. New upgrade tooling identifies incompatible custom source rather than overwriting it. The original V11 renderer is byte-identical to the supplied Desktop renderer. The full Plotly bundle in this release was downloaded and browser-tested; it cannot be described as the user's missing original V15 implementation. Existing databases are not dropped, reset or exported. New simulation tables use the `final_paper_` prefix to avoid colliding with unprovided earlier paper ledgers; those earlier schemas are not silently migrated or combined.

## Repairs to the reported errors

The old HTTP handlers discarded all provider details and returned only `BrokerError`, including for historical research. Typed public errors now distinguish missing connections, authentication, permission, rate limit, unavailable/ambiguous instruments, stale ticks, network/TLS failure and invalid/missing candles, with safe actionable hints. Raw upstream bodies, API keys and broker passwords remain excluded.

Crypto accepts common Kraken formats (`SOLUSD`, `SOL/USD`, `solusd`), Solana mints and verified pool addresses. Discovered pools can be selected explicitly with `pool:`. Pool resolution and public reads share bounded cache/in-flight coordination, and one incomplete discovery record does not invalidate neighboring records. Venue substitution is not silent: `#` broker CFDs route to the broker while public spot/pool symbols retain their source.

MT5 discovers actual terminal symbols, resolves aliases against real metadata and refuses ambiguous suffixes. HFM examples `EURUSD`, `XAUUSDr`, `XAUUSD247r`, `#BTCUSDr` and `#SOLUSDr` are accepted as exact names where the terminal actually supplies them. A generic `XAU_USD` is not arbitrarily mapped when multiple gold contracts exist. Candle retrieval selects Market Watch instruments and retries missing initial history a bounded number of times. Broker ticks older than 15 seconds are rejected as stale; historical candles remain a separate request.

The new Check feed and Load broker instruments controls provide local diagnosis. These repairs address confirmed code defects. They do not establish which network, terminal or permission failure occurred on the user's computer before the underlying error was exposed.

## AI and service availability

Groq, OpenAI and fixed-loopback Ollama adapters validate structured responses. Authentication/access/model/rate-limit/network/JSON failures are separately classified. Authentication and quota failures open a shared circuit; a 429 does not trigger immediate retries. Numeric/date Retry-After and Groq reset durations are honored. Requests have bounded retries, concurrency, response/context limits, local rate budgets, exact-context research caching and shared provider identity. Execution-context answers are not reused as cached approvals. Changing a model with an empty key field preserves the provider's saved key; switching providers does not send another provider's key.

Security now offers an official-provider model picker and an actual structured-response connection test. Wallet & Brokers offers local MT5 detection and attachment to the already signed-in terminal without collecting another broker password. Signed-in attachment persists across restart. Existing Groq environment keys are considered only for Groq, preventing accidental cross-provider routing. Private credentials must still be supplied by the account owner through the local UI; there are no real keys or broker sessions in this package. Model-list success is distinct from a successful structured-inference test.

The adapted War Room has the six-member council board, direct specialist or full-council messages, persistent/searchable conversation, a separate audit view, provider/cooldown status and explanatory failure states. Direct research cannot authorize execution. Automated model requests are deferred when no measured technical setup exists. WebSocket events and polling carry completed agent messages; token-by-token provider streaming is not implemented.

## Isolated paper lifecycle

Paper trading is opt-in and disabled initially. It is now explicitly allowed by the latest request, replacing the earlier no-paper requirement. The paper engine has no broker submission API. It uses sourced fresh market observations, measured strategy signals, six separate structured votes and independent paper risk arithmetic. It persists simulated entries, positions, stop/target exits, manual closes, spread/commission/slippage assumptions, fees, net PnL, cash/equity, journal records and signal deduplication. Restart recovery reads the existing ledger. Monitoring continues to mark open simulated positions when new paper orders are disabled. Emergency stop disables new paper orders; closing an existing simulated position is separate.

Paper risk checks include per-trade and aggregate risk, same-market risk grouping, notional leverage, position count, spread, stale observations, net reward/risk, daily observed loss and drawdown limits. The same-market cap is not an empirical cross-market correlation model. Native MT5 lot size and increment metadata are used when a broker supplies it. Unsupported currency conversion is rejected.

A deterministic integration test uses actual strategy code to recognize a synthetic setup, obtains six mocked specialist responses, opens a simulated position, processes a subsequent exit, calculates assumed costs/net PnL and verifies persistence in a new runtime. Its live gateway is replaced with an assertion that fails if called. This verifies software behavior only, not live fills or trading profitability.

Paper simulation does not model partial fills, depth/impact, financing, trailing ATR stops, intrabar execution or unobserved price movement. Unsupported trailing-stop configuration is rejected rather than presented as functional. Old unprovided paper databases remain separate. The paper dashboard is explicitly labeled and never combined with real HFM PnL or historical backtest capital.

## Chart and research

The complete Plotly.js 3.3.0 bundle is vendored. Candlestick/line/area price charts and provider volume, pan/zoom/crosshair/scroll interaction, fullscreen, resizable chart, drawing/erasure tools, horizontal/vertical levels and locally saved drawings/layout are implemented. SMA, EMA, cumulative-window VWAP, RSI, MACD, Bollinger Bands, ATR and window Fibonacci calculations are available. Browser acceptance exercises real Kraken candles, line selection, RSI and a persisted horizontal drawing. Other indicator formulas/drawing interactions have not received exhaustive independent numerical validation. Position and available numeric strategy-level overlays are supported.

This is not a complete TradingView clone: a full multi-pane workstation, anchored interactive Fibonacci drawing, historical pagination, all FVG/breaker overlays, trade-history markers, server-side cross-device layout storage and unattended/server-side alerts are incomplete. Browser alerts require the page to stay open.

Existing Research30 journals have a read-only discovery/status endpoint and Strategy Lab viewer. It never initializes or restarts the study. Actual user journals were not supplied, and the collector's continued operation is not asserted. The historical engine still uses causal closed candles, assumed transaction costs and a chronological held-out period; multi-window parameter-selection walk-forward research, agent-attributed empirical returns and adequate independent unseen datasets remain incomplete.

## Validation evidence

- New unit/integration/API suites: see `docs/completion-tests.txt` and XML for the exact final count and outcomes. The source build passed 242 tests before packaging validation, with zero failed/skipped and one upstream TestClient deprecation warning.
- Original preserved suites: 270 passed, zero failed/skipped; `docs/completion-legacy-tests.txt` and XML.
- The five regression tests supplied in the V18.1 patch pass unchanged (`tests/test_final_v18_compatibility.py`).
- Real Chromium/FastAPI acceptance: 25 checks passed before final packaging, no uncaught JavaScript errors. Includes a genuine public Kraken chart and Plotly interaction. See `docs/UI_E2E_REPORT.json`, `docs/completion-browser.txt` and the preview PNGs.
- Four actual public application-adapter checks passed again: Kraken ticker/OHLCV, GeckoTerminal wrapped-SOL pool snapshot and confirmed public-address Solana RPC balance. Raw evidence and timestamps are in `docs/PUBLIC_FEED_VERIFICATION.json`.
- Python compilation, JavaScript syntax and dependency consistency checks passed. The original V11 asset hash matches exactly.
- Real Groq credentials, HFM login, Windows terminal dispatch and native PowerShell installation were not verified here. Provider/broker mocks are explicitly identified in tests; no mock is counted as live account access.

The genuine Kraken research sample again generated zero qualifying trades in both folds. No expectancy, profitability or statistical trading edge is established by this sample or by simulated lifecycle tests.

## Windows installation and safe upgrades

For a fresh folder, run `Install-Final.ps1 -WithMT5` then `Start-Final.ps1`. Never extract an update directly over a customized active installation. For an existing installation, stop its backend and run the supplied Upgrade-Final wrapper from the separately extracted update:

```powershell
.\Upgrade-Final.ps1 -ExistingPath 'C:\VILLAINTRADE\VILLAINTRADE_FINAL_COMPLETE' -CheckOnly
.\Upgrade-Final.ps1 -ExistingPath 'C:\VILLAINTRADE\VILLAINTRADE_FINAL_COMPLETE' -SideBySide
```

The side-by-side command stages a separate tested release, preserves original source, points to the existing private data directory and reuses the existing virtual environment. It prints the new Start-Final path. Live execution remains disabled. The original active app must be stopped before starting the staged release. Unknown older database-schema compatibility is not certified simply because the path is preserved.

The in-place path permits known-reference or semantically unchanged Python/line-ending variants, reports custom conflicts, snapshots source/configuration and SQLite data, and rolls back written source if regression checks fail. Staging and rollback are unit-tested on Linux; native Windows ACL/PowerShell/terminal behavior remains externally unverified. Existing venv and account/research files are not payload replacement targets. Use the PowerShell wrapper to enforce private backup/release ACLs.

A functional local preview is the running application at `http://127.0.0.1:8000` after launch. No publicly hosted preview is claimed; this environment does not expose an authenticated desktop server to the user's browser. Preview PNGs document browser validation and do not replace the software.

## Remaining production blockers and incomplete requirements

Read `docs/REQUIREMENTS_MATRIX.md` for classifications. Specifically: actual service credentials and terminal access are external dependencies; the exact active V15–V18 sources and old ledger schemas were not supplied; account-specific verified fees, conversion, position risk and reconciliation still block real execution; MT4/Phantom swaps/exchange execution are not implemented; some requested professional chart, statistical, analytics and paper microstructure features remain partial or absent; independent security/stress review and native Windows acceptance are outstanding. No zero-defect or production-completion claim is made.

Live orders still require the existing six-agent unanimity, separate user approval, 2FA and deterministic gateway. Starting agents or enabling paper trading never grants unrestricted fund access. This release did not enable live trading or submit a real-money test transaction.
