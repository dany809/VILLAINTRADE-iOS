# Stage 18 Audit — Account clarity, sandbox gate and structure replay

## Change log

1. Reorganized `#page-account`: Phantom public account first, live Mainnet explicitly locked, sandbox toggle and historical-replay navigation adjacent, legacy Base ETH/ERC-20 in a clearly separated collapsed panel. Preserved original element IDs for existing account handlers.
2. Fixed an asynchronous Phantom balance race: disconnect and account changes invalidate pending reads; outdated replies cannot mark the balance as connected. Added wallet badge that derives from displayed public address rather than RPC balance status.
3. Added `/sandbox/status` and `/sandbox/toggle` backend endpoints guarded by existing local API auth + password/TOTP gate + CSRF on non-GET requests. Strict boolean toggle, process-memory only. No wallet, order, signer, or Mainnet permissions in endpoint.
4. Added sandbox gate for the new `/strategy-lab/structure-replay`. While OFF, HTTP 409; while ON, only reads user-supplied OHLCV arrays. Original Stage13 baseline evaluator remains unchanged.
5. Added historical replay for prior-level sweeps, later lower-timeframe structure breaks, simplified candle gap proxies, historical retracement and retest/departure context. Declines to claim real order-flow or executable setups.
6. Added optional public SOL/USD 1h+15m historical downloader with strict continuity checks. It does not access wallets.
7. Added CSS/JS files isolated to Stage18 and synchronized protected `public/index.html` and `public/assets` copies.

## Risk and correctness limitations

- The 79% value is a *historical retracement reference* from already-closed bars, not an approved order entry or a verified Fibonacci extension.
- Price-candle proxies are not genuine order-flow data. `events` may include incidental sweeps in trending data; they are historical annotations, not reliable reversal signals.
- Past observations can be selectively chosen and are **not** an agent PnL backtest.
- No AI-agent-to-wallet execution path, no autonomous mainnet trading, no real-money signing enable button. A green sandbox switch **never** means money movement is authorized.
- External API downloads, Windows login/Phantom integrations, and any future live execution require independent verification; this environment did not connect to user devices.
