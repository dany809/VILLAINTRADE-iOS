# VILLAINTRADE Stage 18 + isolated 30-day market research add-on

## What this is (and is not)

Your Stage 18 source files, 3D agents, account page, historical replay, wallet review, Devnet code and Mainnet lock are preserved **byte for byte**. The added `research30/` folder and `Run-30Day-Research.cmd` are entirely separate. No changes to `main.py`, `index.html`, assets, routes, `.env`, or wallet permissions. Uninstall by deleting only `research30/` and `Run-30Day-Research.cmd`; your Stage 18 project remains unchanged.

This add-on implements **read-only educational research**, not an investment product:
- Catalogs a capped cohort of 24 public Solana token profiles from DEX Screener and optionally your manually supplied public mints.
- Uses the **existing six Stage 18 research interpreters** (Alpha–Foxtrot) to record independent evidence-limited HOLD assessments. They are rule-based research modules; **no six-model Groq call or genuine price forecast is claimed**.
- Stores 10-minute-bucketed external spot-price and liquidity observations locally in its own SQLite file.
- Calculates what a token's sampled quote did 1 hour and 24 hours *after the first actual observation*, only if a valid later sample exists. Missing observations remain missing. **This is not trade PnL, win rate, or proof of profitability.**
- Creates a standalone static `research30/local_data/report.html`. It does **not** modify or link to the existing dashboard.

No signing, Phantom requests, swaps, live trading, order routing, recommended entries, stops, profit projections or wallet secrets. All money-related execution remains disabled.

## Windows use (Stage 18 stays untouched)

1. Keep the original Stage 18 ZIP safe. Extract this separate ZIP into a **new folder**, not on top of an existing installed folder. It contains a verbatim Stage 18 copy plus the add-on.
2. In the extracted directory containing `main.py`, install Stage 18's own dependencies with `Setup-Windows.cmd` if not already installed. Do not paste any wallet seed phrase or API keys.
3. Open Command Prompt in that project folder. Run:

```cmd
.venv\Scripts\python.exe -m research30.cli start
.venv\Scripts\python.exe -m research30.cli scan-once
.venv\Scripts\python.exe -m research30.cli report
```

4. Open `research30\local_data\report.html` in Chrome/Edge. This report remains separate from your main interface.
5. To keep collecting while your PC is awake, use `Run-30Day-Research.cmd`, or run:

```cmd
.venv\Scripts\python.exe -m research30.cli run --minutes 15
```

   Leave this console running. Ctrl+C safely stops. Running it again resumes the **same** local journal. The window dates are stored and not reset on repeated `start` calls. **The observation month starts only when you run `start` on your PC**, not when I build or test the ZIP.

6. To include a particular **public address only**, run:

```cmd
.venv\Scripts\python.exe -m research30.cli add-mint PUBLIC_SOLANA_MINT_ADDRESS
```

   This catalogues a public token, not a recommendation. You can disable new profile discovery with `scan-once --no-discovery` or `run --no-discovery`.

## Study phases / acceptance criteria

- Days 1–5: Collect fresh market data and verify provider availability and bad-payload rejection.
- Days 6–12: Document token exclusion and liquidity/data-quality flags and check that six research reports never become BUY/SELL commands.
- Days 13–20: Forward-observe outcomes; no retrospective fabrication of earlier prices.
- Days 21–26: Audit missing/delisted pairs, survivorship bias, sampling intervals, and source outages.
- Days 27–30: Export/check 1h/24h outcomes, missingness, stability, and decide whether further controlled simulation is justified.

Current dataset is a *fixed small cohort (24 tokens maximum) sampled from latest token profiles, not a full universe of meme coin launches*; it can contain unrelated crypto tokens. DEX Screener may show promoted token profiles, which are not independent endorsements. It cannot confirm token contract security, on-chain holders, bot trades, or the token's real executable buy/sell prices.

## Testing, privacy, and limits

From project root:

```cmd
.venv\Scripts\python.exe -m pytest -q research30\tests
.venv\Scripts\python.exe -m pytest -q
```

- If internet access is blocked or the external provider changes/limits its API, the collector records errors. It does not fabricate quotes or silently claim success.
- Observation may stop during PC sleep, shutdown, Windows updates, or network loss. There is no hosted 24/7 server or background ChatGPT process.
- External time is the moment the HTTP response is read, **not independently verified last trade timestamp**; reports are a sampled observational study.
- This add-on intentionally **does not connect to the Stage 18 dashboard**. It uses the existing public-market interpreter modules and its own data journal; isolated UI avoids damaging existing features.
- If creating a 30-day study is not yet authorized, don't run `start`: no data or background tasks are launched by opening the ZIP.
