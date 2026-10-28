# VILLAINTRADE — Stage 14: Devnet Recovery + Cost Robustness + Fresh-PC Check

## What this stage adds

**Primary goals:** More reliable verification of a Solana Devnet-only zero-lamport self-check transaction, including unknown outcomes after a restart; a reproducible stress comparison for research backtests.

- The Devnet signer records its public, signed transaction signature and test-wallet address **before** it asks RPC to broadcast a self-transfer. No private key is stored in the journal. If RPC returns a different signature, it treats the outcome as uncertain.
- After an unexpected shutdown, click **AI Agents → Devnet Lab → Verify Previously Uncertain Devnet Receipt**. This action only queries the **fixed Devnet cluster** and validates the on-chain receipt. It never signs, resubmits, or retries a transaction.
- An inconclusive receipt is **not** a success. Older Stage 13 database records that don't contain the test wallet address cannot be reconciled automatically. Operator investigation remains necessary; existing failure blocks are not cleared until explicitly acknowledged.
- Historical Strategy Evaluation now includes a fingerprint (SHA-256) of normalized, user-supplied candles and two higher hypothetical cost scenarios (30/60 and 50/120 fee/slippage bps per side), using **the same training-selected parameters on out-of-sample periods**. The fingerprint **does not authenticate the price source**. These results are not trades.

**Secondary goal:** A new Windows installation helper (`Setup-Windows.cmd`) and read-only `doctor.py` inspect Python 3.12, package presence, and project files. They do not provision accounts, publish services, expose stored API keys, or enable trading. On a new PC, runtime packages still need downloading with internet access.

## Install on a fresh Windows computer

1. Install Python **3.12** and make sure the `py -3.12` launcher is available. Do not use PowerShell execution-policy bypasses.
2. Extract this ZIP **into a new folder**, not over the previous Stage folder. Double-click `Setup-Windows.cmd` (or inspect and run it from CMD). It creates `.venv`, installs `requirements-devnet.txt` (which includes the base requirements), and runs the offline installation checker. It never starts a server. A clean install requires internet to download Python dependencies.
3. In a PowerShell window *inside the extracted project folder*, initialize the new local login and 2FA once:

```powershell
.\.venv\Scripts\python.exe setup_security.py
```

Record your 2FA seed privately in your authenticator app. Never upload `.security_auth.json`, `.env`, seed phrases, or keys. If you already configured Stage 13, do not overwrite its files: migrate local secrets only yourself using the local instructions and backups, or initialize new credentials for the new folder.

4. Start the **same-PC-only** secured backend (the frontend is served by the backend):

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

5. Open `http://127.0.0.1:8000/login`; enter password and authenticator code. Under **AI Agents**, use **Check Devnet RPC** before experimenting with the separate test-wallet check. Under **Historical Strategy Evaluation**, upload local OHLCV CSV.

6. Run the full local tests after installation:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

For a safe system check without starting anything:

```powershell
.\.venv\Scripts\python.exe doctor.py
```

## Do not confuse these tests with live trading

- **No** automatic Mainnet trading, no Jupiter swap execution, no Phantom background signature authority, and no unrestricted wallet access are included in Stage 14.
- Devnet operations are limited to zero-lamport **self-transfers**, with up to three confirmed tests per session and an emergency stop; Devnet fees are paid in worthless test SOL. There are no arbitrary transfer amounts, external recipients, or imported signing keys.
- Transaction reconciliation never calls `sendTransaction`. If pending information is incomplete, it leaves the record pending for manual review.
- Historical cost scenarios are **research assumptions**, not Jupiter quotes or measured meme-coin slippage. The existing strategy evaluator is a baseline SMA crossover, not verified performance of the six individual research agents.
- Prior optional legacy `solana_routes.py`, `solana_agents.py`, `solana_ai_engine.py`, and `solana_trade_coordinator.py` source files are still not bundled. The new isolated modules are included, but those old features remain unavailable until separately audited and restored.
- Security has not received an independent penetration test; there is no guarantee of 100% security, profitable trading, or universally successful Windows installs.

## If a Devnet transaction is left uncertain

1. STOP the Devnet worker if running.
2. Use **Verify Previously Uncertain Devnet Receipt**. Only a correct on-chain receipt resolves it automatically. No new transaction will be sent during this check.
3. If receipt is missing, malformed, failed, or identifiers are missing, investigate the signature manually using **Solana Explorer on Devnet**. Avoid guessing that a timeout means the transaction never landed.
4. Only after investigation should you use **Acknowledge Investigated Failures**. An emergency stop is still not reset until restart.

## Known unverified environments

The builder validated 141 local tests on Python 3.13 with mocks but **could not import optional web3/solders/Groq libraries or run against Windows, Phantom, Devnet RPC or Mainnet**. Run `Setup-Windows.cmd`, `doctor.py`, and pytest on your own Windows Python 3.12 installation. Public Devnet RPC requests may be rate-limited and on-chain confirmation could remain unavailable. A self-transfer confirmation is not evidence of profitable agent behavior.
