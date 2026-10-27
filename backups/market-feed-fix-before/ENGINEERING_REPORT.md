# VILLAINTRADE engineering verification — 25 October 2026

**Release status: integrated engineering build. Not approved as production-ready for real-money deployment.**

The requested application was implemented, merged, exercised and packaged. Important requested capabilities remain incomplete or unverified; the name `VILLAINTRADE_FINAL_COMPLETE.zip` is the requested delivery filename, not a certification that every production requirement is met. No actual financial transaction was submitted during development or verification.

## Foundation and preservation

The supplied projects were Desktop R1 and **Stage24**, not Stage25. Both original ZIPs are preserved unchanged in `backups/`, with SHA256 digests. Desktop R1 supplies the shared backend and research-journal integration; compatible Stage24 research panels/assets were merged. The original custom strategy/replay code, research modules, War Room and reports remain. The primary application is `final_app:app`; the archived `main.py` retains its mainnet-disable boundary. The source inventory and merge decisions are in `docs/SOURCE_INVENTORY.md`, `docs/ORIGINAL_SOURCE_SHA256.json` and `docs/MERGE_REPORT.md`.

No real research/account databases were supplied. The original CSV is explicitly synthetic. Existing external Research30 journals are not overwritten or silently initialized by this integration. The original V11 procedural canvas renderer is preserved unchanged. The surrounding desktop interface has been rebuilt and browser-tested. This is a local browser-hosted desktop workspace, not a signed native Windows executable or a new hardware-accelerated 3D engine.

## Implemented and locally verified

| Area | Implemented behavior | Verification / limit |
| --- | --- | --- |
| Six specialized agents | Separate model calls for Market Intelligence, Strategy Analyst, Quantitative Researcher, Risk Commander, Consensus and System Commander; structured evidence, shared findings, persistent memory, dissent, abstention, bounded retries and credential redaction | Agent/runtime tests use mocked model transports. No real model credentials were supplied; live model inference is unverified. No fabricated fallback approvals exist. |
| Monitoring pipeline | Async market scans, separate account/Phantom reconciliation, saved watchlists, restart recovery, fresh-candle recomputation, setup deduplication and durable proposals | Integrated mock tests and real public data checks; credentialed account scanning unverified. Missing required evidence blocks proposal creation. |
| Strategy | Configurable nine-step OHLCV interpretation, session checks, liquidity sweep, lower timeframe, BOS/iFVG/Fibonacci confluence, FVG/order/breaker blocks, retests, candle confirmation, stops/targets, sizing and estimated costs | Long/short and boundary tests; original customized modules retained. These are measured candle proxies, not verified exchange order-flow data. |
| Historical research | Closed-candle causal evaluation, next-open fills, spread/fee/slippage assumptions, conservative stops/gaps, chronological train/holdout split, explicit hypothetical units and source hashes | Synthetic engineering tests plus an actual 720-candle Kraken dataset. No trading edge established. |
| Security | Password derivation, TOTP with replay prevention, hashed expiring/revocable sessions, login rate limiting, encrypted local vault, local-peer/Host/Origin controls, bounded request bodies, validation redaction and authenticated WebSockets | Automated API/security tests. Local encryption key is protected by file permissions; this is not an independent security audit or Windows DPAPI integration. |
| Execution gateway | Exactly six recorded approvals plus separate 2FA user approval, immutable proposal integrity, fresh quotes/accounts/economics, exposure/margin/observed-loss limits, atomic submission claims, emergency stop and no automatic retry after uncertainty | Mock execution, concurrency, restart/crash, risk boundary and broker-history reconciliation tests. Real broker execution remains blocked as described below. |
| Performance | Verified realized-net accounting with actual-cost requirements, event deduplication, currency separation, fresh provider unrealized marks and cashflow-aware drawdown only when sufficient verified inputs exist | Accounting tests. Unknown fees/history produce unavailable metrics rather than invented net PnL. No real performance history was supplied. |
| War Room | Actual persisted agent messages, disagreement and explanations; user research messages can queue six bounded model replies without creating orders | API/runtime tests and real-browser persistence check. Unconfigured models explicitly abstain. |
| Desktop UI | Eight workspaces, exact original six-world renderer, live source-labeled candlesticks, three market tabs, account controls, proposal review, session management, strategy research and emergency controls | Real Chromium against the real FastAPI server, including live Kraken chart data. No API interception or synthetic financial display used. |
| Windows delivery | Installation/startup/configuration/diagnostics scripts, dependency pins, venv setup, database initialization, data-directory ACL, optional official MT5 package and recovery documentation | Source reviewed; Python compilation and installer-test selection verified. Actual PowerShell installation and MT5 terminal operation were not executed on this Linux machine. |

## Live data and provider verification

`docs/PUBLIC_FEED_VERIFICATION.json` contains real application-adapter responses and observation times from **2026-10-25 09:07:21 UTC**. Four public checks passed:

1. Kraken SOLUSD public ticker.
2. Kraken SOLUSD 5-minute completed OHLCV, 720 candles.
3. GeckoTerminal wrapped-SOL mint-to-base-pool discovery and price/liquidity snapshot.
4. Solana mainnet RPC confirmed public-address balance read, using a public system address rather than a user's wallet.

The final browser check additionally loaded a real Kraken quote and candlestick chart. Public snapshots without a provider trade timestamp expose `timestamp=null`, `timestamp_verified=false`, `executable=false`; observation time is not substituted for market event time. These checks verify actual live public service delivery, not broker account access or executable prices. GeckoTerminal OHLCV, mint metadata and actual Phantom extension behavior were not live-verified; their contracts/validation are implemented or mocked as documented.

Forex and gold rely on authenticated OANDA v20 or a configured official MT5 terminal. No such credentials or terminal were available. Their three-market UI and shared pipeline are implemented, but **live forex/gold feeds and broker authentication remain unverified**. Market sessions, instrument symbols/suffixes, entitlements and regional availability require account-specific testing.

OANDA account/position/pricing/candle/instrument/history/protected-order adapters and the official MT5 terminal adapter are implemented and mock-tested. HFM uses the user's actual supported MT5 account/server; no HFM-specific web endpoint was fabricated. MT4 requires a separately supported and reviewed bridge and is not implemented as a generic Python connector. Kraken integration is public/read-only; authenticated exchange trading is not implemented.

Phantom connects through the injected browser provider and exposes a public address. The backend reads and refreshes public balances. Public address ownership is explicitly unverified; the application does not accept wallet keys, construct swaps, simulate routes or submit Solana trades. All signing remains with the user's wallet.

Official documentation was checked separately; references and restrictions appear in `docs/PROVIDER_RESEARCH.md` and `docs/INTEGRATIONS.md`. Documentation retrieval is not counted as broker authentication.

## Exact automated outcomes

| Validation | Result | Evidence |
| --- | --- | --- |
| New unit/integration/API suites | **209 passed**, zero failed; one upstream TestClient deprecation warning | `docs/final-tests.txt`, `docs/final-tests.xml` |
| Preserved original suites | **270 passed**, zero failed; one upstream TestClient deprecation warning | `docs/legacy-tests.txt`, `docs/legacy-tests.xml` |
| Real browser integration | **23 checks passed**, zero uncaught JavaScript errors | `docs/UI_E2E_REPORT.json`, `docs/ui-e2e-output.txt`, `docs/desktop-preview.png` |
| Public provider checks | **4 passed**, no financial transactions | `docs/PUBLIC_FEED_VERIFICATION.json` |
| Dependency consistency | `pip check` passed | Actual package versions in `docs/VALIDATION_ENVIRONMENT.txt` |
| Python / JavaScript | Primary Python compilation and final JavaScript syntax passed; 15 original JavaScript assets passed syntax checks | `docs/legacy-javascript-checks.txt`; commands below |

The new suites cover strategy boundaries, causal historical evaluation, model failures/redaction, account sync and restart, authentication/2FA/session revocation, authenticated WebSocket revocation, encrypted credentials, stale/future/nonfinite prices, missing costs/margin/conversion, duplicate/concurrent orders, emergency cancellation, approval expiry, crash/uncertain outcomes, integrity tampering and verified accounting. Provider/broker authentication tests use mocks; a successful mock is not a successful live login.

Commands executed from the project directory:

```text
python -m pytest -q tests/test_final_*.py --junitxml=docs/final-tests.xml
python -m pytest -q tests warroom/tests research30/tests --ignore-glob=tests/test_final_*.py --junitxml=docs/legacy-tests.xml
python tests/e2e_final.py
python verify_public_feeds.py
python -m pip check
python -m compileall -q vtcore final_app.py verify_public_feeds.py
node --check public/assets/final.js
```

Initial local HTTP tests stalled because the restricted command sandbox prevented local asynchronous socket communication. Re-running with network capability completed successfully; this was not established as a source/dependency defect. The initial incomplete log is retained for transparency. No final automated suite failures remain. Live broker authentication, live model inference, actual wallet extension use, Windows installation and real execution tests remain incomplete.

## Historical result and trading edge

The genuine Kraken 720-candle, 5-minute SOLUSD sample was evaluated with the fixed strategy, a 1-hour higher timeframe, a chronological 70/30 split, 10 bps spread, 26 bps per-side fee and 10 bps per-side adverse slippage assumptions. It produced **zero qualifying setups and zero completed hypothetical trades** in both training and holdout periods. The unchanged hypothetical research balance is not a real account balance, a profitable result or evidence of safety. Costs were explicit research assumptions, not a verified user account fee schedule. The raw candles, hash, settings and fold statistics are in the public verification JSON.

This short sample cannot establish expectancy, win rate or a statistical trading edge. Larger independently sourced histories, unseen regimes, broker-specific costs/financing, liquidity/market-impact analysis and forward acceptance work remain necessary. No profitability claim is made.

## What prevents production deployment

1. **Live execution is deliberately unavailable in the supplied provider preflight implementations.** Both return `costs_verified=false` while a complete authoritative account-specific commission/financing/conversion schedule is unavailable. The gateway refuses to submit these orders. Toggling the installation flag or starting all six agents cannot override this boundary.
2. OANDA/MT5/HFM credentialed login, account synchronization, live forex/gold data, broker order permissions, fill/fee attribution, position-stop risk and account reconciliation require acceptance testing. Many MT5 market/exchange execution modes ignore a hard deviation bound and are explicitly rejected. OANDA MT4-linked accounts restrict client extensions and are not claimed compatible with this adapter.
3. MT4 bridge support, authenticated crypto-exchange execution and Solana swap construction/simulation/signing workflow are not complete. Phantom connectivity is public-address monitoring only.
4. Complete broker-recorded net performance cannot be verified without actual fills, all charges and cash flows. Unknown data remains unavailable. Quantitative position-correlation modeling, a broker-calendar-aware cross-session strategy and advanced token holder/sellability/contract-risk checks are not implemented as validated production controls.
5. No actual AI provider/model account, Windows/MT5 environment or production operational deployment was available for verification. The installer is supplied and reviewed, not certified on the user's computer. This package is not code-signed.
6. Independent security review, long-running fault/stress acceptance, external audit anchoring/key custody, backup restoration on the target system and adequate authentic strategy research remain outstanding. Audit records detect covered edits but do not claim resistance to a compromised host or deletion of an unanchored journal suffix.

There is one integrated live-operation interface. Original simulations are preserved as archival source and clearly labeled historical/test artifacts; they are not exposed as a separate paper-trading product mode and are never presented as live execution. Missing financial evidence is never filled with fictional balances, trades or performance.

Use `README_FINAL.md` and `docs/WINDOWS_FINAL.md` to install, configure credentials and review the implemented system. Keep live execution disabled until the listed provider and deployment blockers have been resolved and independently accepted.
