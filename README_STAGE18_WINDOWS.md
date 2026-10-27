# VILLAINTRADE Stage 18 — Account clarity & offline structure replay

## Scope and deliberate restrictions

Stage 18 is a **historical research upgrade, not a live auto-trading release**. It never connects the new market-structure rules to Phantom signing, a Jupiter quote, Base swap execution or mainnet spending. The one-tap switch in Account controls only a **locally authenticated sandbox-replay preference**. It defaults OFF after a backend restart, and new replays are refused while OFF. It does not place paper orders either.

This build preserves the six individual decorative 3D star workstations, read-only token research, and the previously verified Devnet *zero-value self-transfer* laboratory. Prior Stage 17 functionality is still subject to verifying on your Windows PC. No profitability or filled token trades are claimed.

## Installation (new Windows folder)

1. Back up your current Stage 17 folder. **Do not overwrite it** while the backend is running. Never send secret keys or login material to anyone.
2. Extract the Stage 18 ZIP, enter the folder containing `main.py`, then run `Setup-Windows.cmd`. Python 3.12 recommended.
3. On a *fresh* installation, run `.\.venv\Scripts\python.exe setup_security.py` and privately configure your local password and 2FA.
4. Launch `.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000`.
5. Open `http://127.0.0.1:8000/login`, complete login and 2FA. Do not use Live Server port 5500 for protected features.
6. In Account, check Phantom address status and verify the unrelated Base/EVM wallet only appears in collapsed **Advanced / Legacy Base**.
7. In Account, toggle **Enable sandbox research mode** ON. Confirm **Mainnet LOCKED** and **Real wallet execution OFF** remain visible.
8. In AI Agents, find **Key Levels · Sweep · Structure · Continuation** beneath the Historical Strategy Evaluation section. Provide *two matching-time-span CSV files* and click **Run historical replay**.
9. Turn the sandbox OFF and confirm new requests refuse with HTTP 409 (historical replay disabled). Agent monitoring and the separate Stage13 SMA evaluator are unaffected.

## Generate correctly overlapping 1h + 15m historical CSVs

The included `Download-VILLAINTRADE-Timeframes.py` uses Coinbase Exchange public SOL/USD spot OHLCV. It needs internet access but no API key and **never submits trades**. Run from the project folder:

```powershell
.\.venv\Scripts\python.exe .\Download-VILLAINTRADE-Timeframes.py
```

Expected successful result: two files named `VILLAINTRADE_SOL_USD_1h_....csv` (~200 closed hourly candles) and `VILLAINTRADE_SOL_USD_15m_....csv` (~800 closed 15-minute candles). It checks gaps and skips the current incomplete hour. Coinbase public market API can return unavailable/rate-limited/error; if so no trustworthy data is manufactured. It may refuse the data rather than guess.

In the replay panel, choose **1h as Higher**, **15m as Lower**. Each CSV must have `timestamp,open,high,low,close,volume` plus 160–5000 contiguous rows with timezone-aware timestamps. You can also supply your own historical datasets. Original uploads are not persisted by this feature.

## What the replay actually detects

- Previous 8 fully closed higher-timeframe candle highs/lows as *historical* key-level proxies.
- A historical wick beyond a prior level that closes back inside (sweep proxy).
- Only afterward, closed lower-timeframe candles crossing prior five-bar highs/lows (break-of-structure *price* proxy).
- A 79% **retracement reference**, not an independently meaningful "extension" or a trading entry.
- Three-candle fair-value-gap **price** proxy, later retest and separate departure candle, when observed.
- Timeline of historical contexts and a chart of historical closes with a selected prior level.

**Not implemented or verified**: true order-flow changes, inverse FVG or breaker-block/order-block classification, authenticated market open (Solana spot is 24/7), liquidatable executions, stop-loss/TP placement, Jupiter swap routing, live signing, order sizing, profit/loss prediction or six-agent-specific backtesting. No feature may convert replay patterns into executable live orders.

## Security and startup verification

Run `.\Verify-Stage17.cmd` for baseline Stage17 code checks (still included). Additional Stage18 tests are in `tests/test_stage18_account_structure_sandbox.py`. From project root run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The local test suite does not verify startup on your specific Windows PC, browser's Phantom extension behavior, third-party providers, real network availability, or historical predictions.

## Known design constraints

- Phantom public address must be connected explicitly from a browser tab. A 0 SOL balance does **not** mean the wallet is disconnected. A stale balance response must not label a disconnected wallet connected.
- The old ETH/ERC-20 balances refer to Base EVM, **not** Phantom. They remain under the collapsed advanced section for legacy compatibility.
- Sandbox enable/disable is held in the backend process memory, not written to `.env`. It resets OFF on every restart; it is not a wallet permission.
- Existing 2FA and API keys do not magically follow a ZIP to another PC. Never copy wallet secrets into project folders or send them to this chat.
