# VILLAINTRADE — Stage 18 + Research30 add-on — verification report

**Build date:** 2026-10-20. **Input:** exact user-supplied `VILLAINTRADE_STAGE18_ACCOUNT_STRUCTURE_REPLAY_20261020(1).zip`.

## Change boundaries

- **145 original source/document/assets files preserved byte for byte**, verified using SHA-256 against original archive entry data (not filename alone).
- Added an isolated `research30/` package, its tests and documentation, and `Run-30Day-Research.cmd` at project root. No original main.py, index.html, assets, account/sandbox UI, routes, passwords, private keys, or 3D visualization edited.
- Separately maintained SQLite journal, no calls to Phantom, signing/transaction APIs, 0x, Jupiter or RPC providers. No real-money trading enabled.

## Local checks actually performed

- `python -m pytest -q`: **189 passed**, including Stage18 legacy tests + 9 new research30 tests.
- `python -m compileall -q research30`: passed.
- `node --check assets/stage18_ui.js`: passed.
- Research30 CLI start/report smoke test with temporary local database: passed; temporary study removed.
- Release archive cross-check against original hashes: **145 of 145 preserved**, no changes.
- All tests use synthetic fixtures or mocks; no live DEX provider, Windows deployment, Groq model, wallet or long-running 30-day simulation has been tested.

## Design and statistical limits

- Read-only collection of up to 24 Solana public mint listings from DEX Screener latest token profiles; incomplete, potentially sponsored/selection-biased catalog, not verified meme-coin classifications.
- Reuses existing six deterministic Stage18 agents as independent HOLD-only evidence interpreters; **not six independent LLMs, not profitable strategies**.
- Samples may be unavailable or stale; follows only public provider observations with no authenticated last-trade timestamp.
- Per-token first-observation cohorts are held fixed; computes raw price movement at later 1h and 24h observation windows with strict missing-data tracking. This is not executable trades, simulated fill PnL or a win rate.
- A 30-day study **does not begin in ChatGPT**; it begins after the user explicitly executes `python -m research30.cli start` on their computer. `Run-30Day-Research.cmd` runs only while the terminal/PC is awake; no cloud daemon was deployed.
- No statistical edge or profitability demonstrated. Samples could be too few and highly biased for strong claims.

## Release instructions

Unpack new ZIP into a **separate folder** (do not overwrite existing Windows project), see `README_STAGE19_RESEARCH30.md`.
