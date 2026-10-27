# VILLAINTRADE Stage 8 — Windows instructions / הוראות

## What the reported statuses actually mean

* **Base RPC Connected** verifies the EVM **Base** network only. It says nothing about Solana.
* **Wallet Not configured** refers to the *server-side Base/EVM wallet*. It does **not** indicate that the Phantom extension failed. Phantom is connected in the browser under Account.
* **0x Missing API key** affects *Base quotes/swaps*, not Solana balance or read-only token research. Leave blank if not using Base.
* **Groq Missing API key** means optional Groq AI chat cannot contact its provider; it is separate from the `API_ACCESS_KEY` used for Start Agents. Credentials must come from the user's own provider account and are never supplied by this package.
* **Solana RPC** is now separately checked by `GET /solana/readiness` and cached 30 seconds, with accurate failure status.

## Deploy in new directory and keep backup

1. Stop the old Uvicorn server with Ctrl+C. Do not overwrite the existing project/database/.env.
2. Extract Stage 8 into `C:\VILLAINTRADE_SAFE_STAGE8` (or any fresh directory). Existing Stage 7.1 contents were backed up in a separate downloadable zip. Back up your current Windows project and any SQLite databases locally before doing any future migration.
3. Open PowerShell in the Stage 8 directory. Use these commands:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

4. In a second PowerShell window in the same Stage 8 folder:

```powershell
py -3.12 -m http.server 5500 --bind 127.0.0.1
```

5. Visit `http://127.0.0.1:5500/index.html` in your Phantom-enabled browser and check Dashboard -> System Health. `http://127.0.0.1:8000/solana/readiness` checks Solana separately. `http://127.0.0.1:8000/system/capabilities` returns *configuration presence only*, not secrets or validated provider authorization.
6. In Settings use Backend URL `http://127.0.0.1:8000` and the same **local** `API_ACCESS_KEY` that you set in the Stage 8 `.env`. Do not share it or the `.env` file with anyone.

## Local configuration notes

`API_ACCESS_KEY` is your application's local authorization secret. If you have not created one, generate a random value locally and replace the example placeholder. Keep `TRADING_ENABLED=false` and `ALLOW_WALLET_IMPORT=false`.

Do NOT set `TRADING_PRIVATE_KEY` or submit wallet seed phrases. Phantom browser connection is used only for displaying a public wallet address and balance in this stage.

If you have your **own** Groq account and want chat, configure `GROQ_API_KEY` in your **local** `.env` without sharing it; verify that your chosen `GROQ_MODEL` exists in that account. This file is only a template. The interface will then say 'Configured (not verified)' until actual provider use is tested. No API key can be invented or installed by the assistant.

## Limitations

* Stage 8 is an **honest diagnostic enhancement** to the working Stage 7.1 backend and frontend, not a certified complete Solana trading platform.
* Stage 8 keeps the original optional legacy Solana modules **unloaded** if their independently audited source and dependencies are missing. It does not quietly copy legacy signing/execution code from the upload.
* Base mainnet swap routes are preserved from Stage 7.1 and are not audited here; default remains disabled.
* Six-agent monitoring and the 3D Council are preserved. **No unattended live-money execution** was enabled.
* The cache checks only Solana RPC `getHealth`, not liquidity, wallet authorization, trade permission, or transactions.
* Existing paper-trading sections from the old frontend remain, but are not used by this new feature.
* Stage 8 requires a local Windows smoke test with your browser and connected services. Do not interpret passed offline tests as approval to trade.
