# VILLAINTRADE — Stage 24: Three Market Intelligence Desks

Stage 24 is a complete, self-contained project copy based on **Stage 23 All-in-One**. Its new contribution is exactly three research sections in the **same existing terminal**:

1. **Crypto / Meme Coins** — historical OHLCV research desk plus the pre-existing Base / GeckoTerminal pool search, price lookup and trending results.
2. **Forex** — currency pair picker, timeframes, local OHLCV import and research.
3. **Gold** — XAU/USD / XAU/EUR picker and the same analysis pipeline with metal-market caveats.

## What really works

- Sidebar, top quick navigation and home hub link to the three sections. Existing Agents, War Room, Research, Validation, Trading, Positions, Orders, Transactions, AI Chat, Account and Settings remain in the project.
- Import local **CSV** with columns `timestamp,open,high,low,close,volume` (volume optional), **140–10,000** historical rows. Timestamps must be ISO 8601 with explicit UTC/offset or Unix seconds/milliseconds; rows oldest first, with a selected timeframe matching the actual candle interval (1m, 5m, 15m, 1h, 4h, 1d).
- Strict OHLC geometry, timestamp-order and interval checks; warnings for holes, incomplete volume, unverified source and candle completion.
- Offline locally computed **EMA20/50, RSI14, ATR14, confirmed historical pivots, 20-bar wick sweeps and three-bar gap proxies**, plus a **4×-bar** higher-timeframe proxy based on complete groups of candles.
- Six labeled **deterministic analyst lenses** (momentum, risk, structure, liquidity-pattern proxies, participation, skepticism). These are transparent rules, **not six newly trained AI models**.
- Chronological **70/30 historical holdout** for an intentionally simple EMA one-bar paper baseline, and adjustable hypothetical round-trip cost scenarios. Test labels indicate that agreement statistics are **not win probability** and paper sums are **not real returns**.
- A clearly marked **synthetic demo** for inspecting the interface without any real prices.
- **Open existing AI Chat** prefills (does not submit) an evidence summary asking the configured backend AI to criticize the assumptions. That pre-existing chat requires its existing authenticated backend and model/provider. This is not an automatic feed to all six War Room participants.

## Explicit limits

**This stage does not provide guaranteed or real-time signals.** The new three market sections **do not** access a live broker/price API, place trades, sign swaps, operate wallet automation or attach real-time forex/gold market data. Existing legacy trading features elsewhere in the base project remain untouched; this release is **historical / paper-only** and is not designed for real-money use. Imported CSV source, symbol and final-candle completion cannot be verified automatically. A historical EMA-based directional comparison cannot certify a trading strategy. Crypto token security, tradability, slippage and contract risk cannot be inferred from a price CSV.

Existing Stage 23 backend sources and wallet modules have **not** been modified in Stage 24. Compare carefully against your own installation before merging; do not overwrite local `.env`, databases, keys or live settings.

## Windows startup

1. **Extract ZIP into a NEW folder.** Keep a separate backup of your installed project.
2. First time only: run `Setup-Windows.cmd` (requires Python 3.12 via `py`).
3. Set up local authentication from a trusted local terminal: `.\.venv\Scripts\python.exe setup_security.py`. Never upload your passwords, 2FA seed or API keys.
4. Run `START_STAGE24_LOCAL.cmd` (wrapper of the existing local-only Stage 23 startup). Then open `http://127.0.0.1:8000/login` **on the same Windows PC**.
5. Optional: `VERIFY_STAGE24_WINDOWS.cmd` runs the offline Python regression suite.
6. Choose **Crypto / Meme Coins**, **Forex** or **Gold** on the sidebar; import historical CSV or load the clearly marked demo.

The local protected app requires a PC for the backend. This package does not run as a standalone iPhone webpage. Do not publish the private UI using a public static file server or expose it on the Internet.

## Verification performed here

- Full Python test suite: **264 passed** (existing Stage 23 tests + new Stage 24 regression tests).
- New JavaScript passes Node syntax checks and functional engine tests, including missing data, duplicate timestamps, timeframe mismatches and cost sensitivity.
- Isolated Chromium DOM test: three navigation destinations, demo analysis, six lenses, eight metrics, mobile switching, and AI Chat draft handoff passed without a browser JavaScript exception.
- No actual Windows installation, provider feed, authenticated end-to-end login or trade execution was tested here.

## Files changed or added

- `index.html`, `public/index.html`: integrated three sections/navigation.
- `assets/stage24-market-desks.js`, `public/assets/stage24-market-desks.js`: local calculations and data handling.
- `assets/stage24-market-desks.css`, `public/assets/stage24-market-desks.css`: responsive styling.
- `tests/test_stage24_market_desks.py`: invariants / offline regression checks.
- `START_STAGE24_LOCAL.cmd`, `VERIFY_STAGE24_WINDOWS.cmd`, `README_START_HERE_STAGE24.md`.

**Previous Stage 23 notes and scripts are intentionally retained for reference.**
