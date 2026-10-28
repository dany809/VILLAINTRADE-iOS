# VILLAINTRADE — Stage 13 / Transaction verification & historical evaluation

**What changed:** This stage upgrades the limited Devnet-only self-check transaction laboratory, adds a historical evaluation panel and keeps the Stage 12 local login, 2FA, Phantom address/balance display, 3D planets, agent reports and PnL UI. It **does not** enable real-money automation, Jupiter swaps or Phantom auto-signing.

## Safe Windows setup

1. Extract the new ZIP to a **new folder**. Keep the Stage 12 ZIP and your existing folder separately. Don't overwrite an existing `.env`, `.security_auth.json`, database, or wallet configuration. Credentials cannot be transplanted automatically by this distribution.
2. Open PowerShell **inside the new project folder**. Run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-devnet.txt
```

3. For a **new installation**, initialize local password + authenticator 2FA (do not publish the output):

```powershell
.\.venv\Scripts\python.exe setup_security.py
```

4. Start the protected local backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

5. On **the same PC**, open **http://127.0.0.1:8000/login**, enter the password and an authenticator app code, then open **AI Agents**. No port 5500 frontend is needed. Do **not** open firewall access to port 8000, use `--host 0.0.0.0`, or use insecure LAN sharing.

## Devnet read-only RPC probe

In **AI Agents → Devnet Lab**, press **Check Devnet RPC (read-only)**. It calls the official Devnet endpoint and verifies cluster identity and a recent blockhash. The button itself never signs or broadcasts anything. Public Devnet RPC has rate limits and may be temporarily unavailable. A read-only probe passing is **not** proof that transactions can be signed, landed, or reconciled.

The older experimental **Prepare Test Wallet / Start Devnet Auto Test** controls still operate *only* on a new ephemeral Devnet wallet for 0-lamport **self-transfers** (network test fees may be paid in valueless Devnet SOL). The system imposes a maximum of three confirmed checks per session and spacing between attempts. It never accepts arbitrary recipient addresses, spend amounts or external private keys. Your Phantom wallet is not connected to this signer.

Stage 13 now checks `getSignatureStatuses` **and** the transaction receipt (`getTransaction`), recorded fee and exact zero-lamport self-transfer. Unknown or inconsistent confirmations fail closed. A potential broadcast is journaled **before** network submission so it remains visible after a crash; an operator must investigate and explicitly acknowledge uncertain outcomes before new tests. This is an incident-control exercise, not evidence of a profitable trading strategy.

**Important:** The Devnet test wallet exists only in process memory. If the server restarts, its key is lost. Do not transfer Mainnet SOL or real assets to it. Devnet is not Mainnet and its tokens have no real monetary value.

## Historical Strategy Evaluation (new)

From **AI Agents → Historical Strategy Evaluation**, choose a CSV file with 160–5000 regular chronological bars and this exact header:

```csv
timestamp,open,high,low,close,volume
```

Timestamps must include a time-zone designator (e.g. `2026-01-01T00:00:00+00:00`). Each candle must have a consistent interval, strictly positive OHLC, valid high/low and non-negative volume. Gaps, duplicates, NaNs, infinite values and implausible OHLC ranges are rejected rather than silently fixed. The file is analyzed only on the authenticated local server and is **not persisted by this tool**.

If you want to check that the panel functions, try `samples/SYNTHETIC_ONLY_240_CANDLES.csv`. It contains **invented demonstration prices**, never historical market data. **Do not use its results to evaluate a real strategy.**

The benchmark is deliberately modest: long-only SMA crossover, candidate windows selected on a preceding training interval, test execution at the next candle's open, two separate out-of-sample folds, hypothetical 25% allocation, 10 bps fee and 20 bps slippage per side, and a buy-and-hold comparison. Open positions are separately identified; win rates are unavailable when no trade was completed. The model does not verify exchange fills, price provenance, liquidity, token security, gas/MEV, taxes or actual PnL. **These are modeled assumptions, not exchange-verified transaction costs.**

## Local tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

This package passed **127 local tests on the builder's Python environment**, including 14 new Stage 13 test cases. Other results may vary. Node JavaScript syntax checks passed. Live Devnet RPC requests, actual on-chain transactions, Phantom signing and Windows browser rendering **were not tested in the builder environment**. The source's Base execution remains from Stage 12, with `TRADING_ENABLED=false` in `.env.example`; no change was made to enable it.

## Troubleshooting

- `No module named solders`: reinstall `requirements-devnet.txt` inside `.venv`.
- `/login` returns 503: initialize credentials using `setup_security.py` locally; do not upload the credential file.
- Devnet probe fails: check the internet connection and rate limits; do not change RPC to Mainnet. Never blindly retry an uncertain transaction.
- Historical evaluation returns 422: check CSV header, regular timestamps, ranges, and minimum 160 bars.
- Browser shows unauthorized: use the secure URL on the PC; do not open `index.html` using `file://` or a separate server on port 5500.

**Scope:** educational Devnet integration and research validation only, not a certified production financial system. Never disclose API keys, wallet secrets or 2FA seeds.
