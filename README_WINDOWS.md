> **Stage 7 users:** Start with `README_STAGE7_WINDOWS_HE.md` and `AUDIT_STAGE7.md`. This document is historical Stage 3 instructions; do not run an unsigned script or overwrite an existing project.

**Stage 5 Phantom repair:** For up-to-date read-only wallet instructions, see `README_STAGE5_PHANTOM_WINDOWS.md`. Earlier Stage 3 instructions below are retained for historical context.

# VILLAINTRADE — Stage 3 (October 17, 2026)

**Status:** Isolated 3D + authenticated Solana read-only research. **NOT an autonomous live trading system.** No new paper-trading feature was added. Legacy browser paper-trading controls were preserved to avoid destroying existing functionality, but this stage does not use them.

## Before integrating: backup the *actual* Windows project

These exported files cannot back up anything located only on your Windows machine. Stop the local backend and database writers, then run the included local backup script **from the extracted Stage 3 folder**, pointing to the actual original project root:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\Backup-VILLAINTRADE.ps1 -ProjectRoot 'C:\path\to\YOUR-EXISTING-VILLAINTRADE'
```

It creates a timestamped sibling backup folder with SHA256 checksums. Never share it because `.env`, wallet configuration, and local DB data may be inside. Independently retain the original 22-file upload backup and the Stage-2-before-Stage-3 snapshot.

## Preview the 3D display without a backend

From inside the new **extracted Stage 3 directory**:

```powershell
py -3.12 -m http.server 5500 --bind 127.0.0.1
```

Open `http://127.0.0.1:5500/index.html`, select **AI Agents**. The existing robot scene works as a visual preview and shows `OFFLINE` if the backend is not running. It never pretends that an animation is a successful trade. Stop the server with `Ctrl+C`.

## Run the read-only research backend locally

The staged backend also has the original Base network routes. **It is not a completed Solana exchange integration.** It requires the Base dependencies from `requirements-base.txt`, including Web3, for the original source to import. Optional original Solana routers are skipped when their Python source is absent.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-base.txt
Copy-Item .env.example .env -ErrorAction Stop
```

Edit `.env` locally with a unique secret for `API_ACCESS_KEY`. Keep `TRADING_ENABLED=false`, `ALLOW_WALLET_IMPORT=false`, and `TRADING_PRIVATE_KEY` unset. Do not upload `.env`, wallets, or secrets. Then:

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open the frontend at `http://127.0.0.1:5500/index.html` while both servers run. In **Settings**, configure the backend URL `http://127.0.0.1:8000` and your **local API authentication key**; the existing frontend stores this in browser localStorage, which is a known security flaw. Use only a dedicated local, non-public environment. The **AI Agents > Solana Evidence Desk** reads public market-pair observations, evaluates six independent, evidence-limited HOLD reports, and never signs, swaps, or broadcasts.

Test the health endpoint or use the interface to inspect the source response. An invalid token, empty pair result, API rate limit, stale timestamp, missing required field, or rejected credentials means no research signal is produced. The upstream response time is **not** proof of the underlying exchange's last-trade timestamp.

**Do not expose port 8000 to the internet.** Stop each process with `Ctrl+C`, then `deactivate` to leave the venv. Do not activate unattended real-money trades.

## What changed in Stage 3

- Original Base trading, limits and monitor-agent function bodies preserved (SHA256 on AST source segments in tests). A separate archived original backup exists.
- Missing imported Solana `.py` modules are now treated as optional; route availability is not fabricated.
- New `research/market_data.py`: fixed-host read-only DEX Screener Solana pair API adapter, strict public mint validation, payload/chain/token checks, highest-liquidity valid base pool, request timeout, serialization, cache and request pacing. No wallet data.
- New `research/agents.py`: six independent research roles: Alpha, Bravo, Charlie, Delta, Echo, Foxtrot. Each returns source-derived observations, unknowns, missing evidence, and a HOLD decision. No buy signal, approvals or live trades.
- New `solana_research_routes.py`: authenticated `GET /solana/research/{public_mint}`. Errors fail closed.
- New optional Solana Evidence Desk in the Agents page; the 3D robot detail cards can show actual read-only research findings, **separately** from existing monitoring state.
- Groq default changed from deprecated `llama-3.3-70b-versatile` to `openai/gpt-oss-120b`, with **categorical** HTTP error diagnostics (401 / 404 / 429 / 5xx / timeout) without exposing upstream bodies. The model is not authenticated or live-tested in this environment.
- No `.env` with credentials, no wallet signers, no Solana swap-execution automation added.

## Tests

```powershell
python -m py_compile .\main.py .\solana_research_routes.py .\research\agents.py .\research\market_data.py
node --check .\assets\agent_command_center.js
node --check .\assets\solana_research_panel.js
python -m pytest .\tests -q
```

39 automated unit/API/static tests passed in the build sandbox (Python 3.13.5, Node.js v22.16.0). **Python 3.12, WebGL2 rendering on Windows, actual source API connectivity, Web3 startup and live Groq integration remain untested.** These tests do not assert execution readiness.

## Known blockers

1. Original Solana router/swap/security modules were uploaded as Python 3.12 compiled `.pyc`, **not `.py`**. This package does not execute or redistribute that unreviewed bytecode. A full Solana/Jupiter audit is blocked.
2. This is primarily an existing Base mainnet + 0x backend. Existing Base swap endpoints remain present and require their own security review even with `TRADING_ENABLED=false`.
3. This stage does not calculate real executions, account PnL, wallet exposures, token mint/freeze authority or slippage. It refuses to infer them from DEX Screener.
4. The imported frontend still uses localStorage for its shared API key and the existing backend permits `null` CORS origin. These require a separate tested authentication redesign before any public deployment.
5. No complete local DB, real wallet, Solana RPC configuration, historical datasets or editable transaction-signing source was supplied. No production trade-ready release has been built.

**Do not bulk overwrite your working Windows folder with this archive.** Compare and merge only the intended changes into your project after backing up your actual local files and DB. The package is a standalone working *copy* for preview and local auditing.
