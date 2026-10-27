# VILLAINTRADE — Stage 23 Unified Workspace

## What changed

**One browser application, not another dashboard.** All tools use the existing protected VILLAINTRADE window and FastAPI backend. The sidebar organizes 14 workspaces, with shortcuts at the top for the core ones:

- **Overview** — existing backend status and reconciled PnL placeholders.
- **Six AI Agents** — all six original workstations plus existing controls and legacy labs.
- **War Room** — existing six-role Groq discussion and interactive message composer.
- **Solana Evidence** — existing read-only public token evidence desk.
- **Historical Lab** — Stage 21 CSV input, structure research, paper simulation.
- **Validation** — Stage 22 chronological 70/30 holdout and cost-stress report, reading the SAME Historical Lab input element (no second upload needed).
- **Crypto Search, Trading, Positions, Orders, Transactions, AI Chat, Account, Settings** — preserved existing app sections.

Research and Validation no longer sit deep inside the War Room inside the Agents page. Every workspace remains part of **one local, authenticated app**. Switching workspaces doesn't reload the browser or clear a currently loaded historical CSV. Navigation also works on narrow mobile layouts. Stage 23 fixes an earlier typo where the Trading menu called an undefined JavaScript function.

**No modifications to wallet signing, swap execution, agent engines or trading backend.** Backend source hashes are in `STAGE23_BACKEND_HASHES.txt`. Stage 23 does not create new broker connections, risk parameters, or automated execution controls. Research stages 21 and 22 remain **offline historical / paper-only**. Simulations are not trade signals or assurances of accuracy.

## First-time Windows setup (separate safe copy)

1. Extract the **full Stage 23 ZIP to a NEW folder**, not over your current working folder. Keep the older Stage 19/20 folder as an independent backup.
2. In the new folder, run `Setup-Windows.cmd`, which creates an isolated `.venv` with Python 3.12 and installs requirements. Python 3.12 must be available through the Windows `py` launcher. The installer does not enable trading.
3. For a new local installation only, set up your local password and 2FA from PowerShell or Command Prompt:
   ```powershell
   .\.venv\Scripts\python.exe setup_security.py
   ```
   Choose a unique password and securely enroll the authenticator code; **do not upload or share the TOTP seed**. If you have previous local credentials, do not overwrite them or casually copy old credential files. Preserve existing secrets and databases separately.
4. Run `START_STAGE23_LOCAL.cmd` and open **http://127.0.0.1:8000/login** on the SAME Windows computer. You should see the VILLAINTRADE login, then the one-window Stage 23 interface.
5. Under Settings, configure any required **local** backend keys on that same PC. Public Solana market research and the Groq War Room require their respective providers to be available. No live provider calls were verified in this build environment.
6. Optional: run `VERIFY_STAGE23_WINDOWS.cmd` to execute offline regression checks (once dependencies are installed).

**Please don't run `python -m http.server` to serve the private UI or expose port 8000 on a LAN.** The static files are mounted behind the existing password / TOTP / session gate. Open `/login`, not `index.html` directly.

## If you already have a configured VILLAINTRADE installation

Do **not** overwrite your `.env`, local SQLite journals, 2FA data, key files, or live working folder with this ZIP. This deliverable is a complete project copy, not a zero-risk in-place patch. Make a full offline backup first, stop the server, compare versioned source/config, and merge carefully. If your actual Stage 19 folder contains changes not present in the uploaded ZIP, a blind overwrite could lose them. The full ZIP supplied here contains merged Stage 19 + Stage 20 + Stage 21 + Stage 22 + the new Stage 23 UI sections.

## Validation performed in the builder environment

- **261 Python tests passed** (includes 3 Stage 23 integration invariants).
- All shipped JavaScript assets passed Node syntax validation.
- The index HTML is structurally balanced, has no duplicate element IDs, and matches `public/index.html`.
- In an isolated Chromium browser test, 14 navigation sections switched, historical CSV remained loaded across research → validation → research, and quick-nav worked on mobile viewport. No uncaught runtime exception during the offline navigation test.
- Backend source for Stage 19–22 matched the pre-Stage23 integrated copy by SHA256; no live wallet connection, real trading, Groq calls, Windows service startup, or authenticated API end-to-end test was run.

## Project internals

- `index.html`, `public/index.html`: reorganized into clearly labeled sections.
- `assets/stage23-unified.css` and `public/assets/stage23-unified.css`: new in-app navigation and section styling.
- Stage 21/22 CSS selectors changed from the old `#vt-warroom` parent to their own single-app section IDs; JavaScript requests and inputs stay unchanged.
- `tests/test_stage23_unified_workspace.py`: checks layout isolation, shared input, untouched backend source code, and matching static files.
- `STAGE23_BACKEND_HASHES.txt`: exact checked source-code hashes.

**Known limitations:** Stage 21 historical OHLCV and Stage 22 validation require correctly formatted CSV. No provider verifies CSV provenance or live market timing. The historical methodology is simplified, transaction costs are hypothetical, and backtest performance is not a reliable forward-performance estimate. The prior Base trading backend and other legacy controls remain part of the original project; review their safety configuration before starting anything beyond offline research.
