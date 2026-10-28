# Requirements-to-implementation matrix

Statuses below apply to the supplied source build. Native Windows and private-service results are not inferred from Linux/mocks. The completion request is preserved in `backups/completion-inputs/Pasted text.txt`; the subsequent Research30 directive is preserved in `backups/research19-inputs/`. Current Research30 evidence is in `RESEARCH19_VERIFICATION.md`.

| Requirement group / capability | Status | Implementation / precise limit |
|---|---|---|
| Supplied archive audit, backup and compatibility map | Implemented and verified | Original hashes, source inventory, original/new uploads, patch inspection, safe upgrade tests. |
| Exact active Windows V15–V18 source/ledger preservation and merging | Blocked by an external dependency | Actual customized files and old database schemas were not supplied. Originals stay untouched; staging is available. |
| Original V11 six planets, names, orbital appearance | Implemented and verified | Exact unchanged renderer hash; actual Chromium rendering, selection and pause. |
| Six distinct roles, structured evidence, context, abstention, persistent memory | Implemented and verified | agents/runtime tests; actual private inference remains separate below. |
| Groq/OpenAI actual authenticated inference and account models | Implemented but externally unverified | Model-list UI and structured connection test; no real key supplied. |
| Secret storage/redaction, key retention on model change | Implemented and verified | Fernet vault, allowlisted model context, API redaction/key regression tests. |
| AI error classification, circuit/cooldown, bounded retry, rate budget, concurrency | Implemented and verified | 401/403/400/429/invalid JSON and shared circuit tests. |
| Token budgets and provider billing accounting | Partially implemented | Response-token/character budgets; no model tokenizer/billing reconciliation. |
| War Room council/direct messages, history, search, audit split, status | Implemented and verified | Supplied V18 tests, HTTP persistence, actual rendered council; real responses require provider credentials. |
| Provider token-by-token response streaming | Not implemented | Completed-message WebSocket/poll updates only. |
| MT5/HFM account, balance/equity, positions/history/specs | Implemented but externally unverified | Official terminal adapter/mocks; no Windows terminal/account here. |
| Exact HFM names, broker symbol discovery, stale tick rejection | Implemented and verified | Metadata resolution, ambiguity rejection and code-level tests including provided examples. Real HFM availability remains unverified. |
| Signed-in terminal detection/attachment/restart | Implemented but externally unverified | Local discovery/attachment controls and passwordless restart mock test; native execution unverified. |
| Pending broker orders, full deal fees and complete real-account net PnL | Partially implemented | Account/position/history transport exists; authoritative full cost/exposure attribution incomplete. |
| Broker reconnection, account-switch/disconnect races | Partially implemented | Restart/reconciliation/late-response tests and terminal reinitialization; native outage stress unverified. |
| Real public crypto ticker, pool price/liquidity and OHLCV | Implemented and verified | Four live public checks plus actual browser chart; snapshot timestamps remain explicitly unverified. |
| Live Forex/Gold prices/candles | Implemented but externally unverified | Require the user's actual authenticated broker/terminal and open session. |
| Token/pool resolution, wrapped SOL, explicit venue/CFD routing | Implemented and verified | Alias/base-token identity/coalescing tests, source-specific routing. |
| Token authority metadata | Implemented but externally unverified | Public RPC inspector; no full live token security validation. |
| Holder concentration, sellability, depth-based impact and advanced token safety | Not implemented | No false safety certification or fabricated market-cap/impact metrics. |
| Full Plotly bundle, price/volume types and interaction | Implemented and verified | Genuine chart, line/RSI/drawing browser checks; bundle 3.3.0. |
| Exact unprovided original V15 chart preservation | Blocked by an external dependency | Original V15 files absent; existing installation is not overwritten by staging. |
| EMA/SMA/VWAP/RSI/MACD/Bollinger/ATR/Fibonacci | Partially implemented | All code paths present; cumulative window VWAP/window Fibonacci; numerical validation not exhaustive. |
| Chart drawing/layout persistence, basic alerts, position/key-level overlay | Partially implemented | Local drawings/layout and open-page alerts; no server synchronization or all requested structure overlays. |
| Full chart workstation, anchored Fibonacci, all trade/signal markers and pagination | Not implemented | No proprietary TradingView equivalence claimed. |
| Measured custom liquidity-sweep strategy and causal confirmation | Implemented and verified | Original modules retained, 41 strategy tests and causal historical tests. Optional legacy Fibonacci criteria remain configurable, not silently redefined. |
| Exact later custom strategy variants absent from uploads | Blocked by an external dependency | Cannot infer modifications in the active Windows project. |
| Opt-in automated paper workflow and six-vote gate | Implemented and verified | Real strategy + mocked six votes + isolated paper entry/exit/net PnL/restart integration test; no live broker send. |
| Simulated balances, fees/spread/slippage, stops/targets/manual close, journal/dedup | Implemented and verified | Isolated final_paper tables; deterministic cost/risk/lifecycle tests. |
| Paper depth/market impact, partial fills, financing, ATR trailing | Not implemented | Unsupported trailing configuration rejected; no fabricated microstructure. |
| Paper/live/backtest separation | Implemented and verified | Separate ledger/UI, simulation labels, no paper submit API in live adapters. |
| Live gateway auth, 2FA, unanimity, risk, dedup, uncertain-state recovery | Implemented and verified | Mock gateway tests, submission claims, integrity tags and no timeout retry. |
| Actual supported live order submission | Blocked by an external dependency | Fee/margin/conversion/account/terminal acceptance outstanding; provider preflights fail closed. |
| MT4 bridge, Phantom swap workflow, authenticated exchange execution | Not implemented | No invented retail API or wallet signing-key collection. |
| Risk per trade/day/drawdown/total exposure/leverage/spread/staleness | Implemented and verified | Independent gateway/paper checks and boundary tests; live economics still external. |
| Empirical correlated portfolio risk and calendar-aware multi-session analysis | Not implemented | Same-market paper cap and contiguous-candle safeguards are documented substitutes, not equivalent models. |
| Existing Research30 period/data | Implemented but externally unverified | Exact-window verification, SQLite backup/migration, original-row fingerprints; actual user journal absent and never reset. |
| Research30 collector ownership, recovery, gaps, rate limits, fallback | Implemented and verified | API/SQLite/provider-failure/sleep-clock fixtures; actual Windows sleep and original study continuation unverified. |
| Research30 bounded incremental historical replay | Implemented and verified | Durable cursor, atomic batches, late backdated inserts, invalid snapshots and no future evidence; reconstructed labels excluded from prospective outcomes. |
| Research30 theses, six-agent research, chart/War Room/strategy/paper links | Implemented and verified | Rule/AI separation and real-strategy-to-paper fixture lifecycle; private model inference requires local keys. |
| Research30 1h/6h/24h/7d and sampled excursions | Implemented and verified | Exact saved baseline/pool matching, pending/missing cases and false-positive bounds; no actual user-journal results asserted. |
| Research30 organic social/community/holders/smart-money/catalysts/market cap | Not implemented | No authorized data source supplied; fields explicitly unknown, self-reported promotion is qualified. |
| Closed-candle backtest, costs, held-out evaluation, uncertainty | Implemented and verified | Historical module tests and genuine 720-bar diagnostic; no trading edge found. |
| Walk-forward optimization, broad unseen regimes, market/agent empirical attribution | Not implemented | Single fixed-configuration chronological holdout only. |
| Verified real PnL arithmetic | Implemented and verified | Finite/currency/cost provenance tests; actual complete broker inputs unavailable. |
| Paper journal balance/equity/net fees/win rate/average wins-losses/profit factor/expectancy | Implemented and verified | Separate simulated dashboard and deterministic ledger tests. |
| Full analytics including meaningful Sharpe, average holding time and all attribution panels | Partially implemented | Not all requested metrics/visualizations are present; no fabricated null substitutes. |
| Authentication/TOTP/sessions/WebSocket/Origin/Host/body validation/encryption | Implemented and verified | Security/API tests; not an independent security audit. |
| Backup/rollback/staging/custom conflict protection | Implemented and verified | Filesystem/rollback/staging tests; native Windows behavior is below. |
| Native Windows install, ACL, actual SDK/package/terminal use | Implemented but externally unverified | Scripts supplied; no Windows executor here. |
| Publicly accessible interactive preview | Blocked by an external dependency | Local app/Chromium preview works; no public authenticated hosting/port route supplied. |
| Security certification, long-running stress, complete fault injection | Partially implemented | Useful automated failures covered; no exhaustive audit/certification claimed. |
| Profitable trading edge | Not implemented | This is an evidentiary conclusion, not a software feature: genuine sample produced zero trades; simulation is not evidence of profitability. |
