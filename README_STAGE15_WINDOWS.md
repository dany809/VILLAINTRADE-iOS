# VILLAINTRADE Stage 15 — Clean UI / PnL Intelligence / Local Readiness

## What changed

- **Dashboard design refresh**: calmer graphite/navy palette, refined navigation, cleaner cards, more consistent spacing and responsive layout. This is a CSS layer (`assets/stage15_dashboard.css`); the original sidebar and dashboard navigation logic are preserved.
- **Performance Intelligence PnL dashboard**: a prominent PnL hero, realized/unrealized/win-rate cards, transaction journal breakdown, and an equity-chart area. The chart **does not render invented performance**. Until actual reconciled fills, costs, prices and equity history exist, it clearly reports missing data. Base journal counts do not mean Solana performance.
- **Readiness control center**: an authenticated `GET /system/stage15/diagnostics` endpoint and an interactive dashboard panel. Checks local file presence, protected login setup, required API authentication, read-only SQLite integrity, research modules, and safety flags. The endpoint does not read or output keys, connect to RPC, or change the database.
- **Bug fix**: dashboard refresh no longer calls the PnL endpoint twice.
- **Optional test script**: `Verify-Stage15.cmd` checks local dependencies with `doctor.py`, runs pytest, and checks Stage 15 JavaScript syntax if Node.js is available.
- **3D planets preserved**: the existing 6-agent WebGL2 orbit and CSS fallback stay in place; Stage 15 improves the surrounding presentation but does not replace the actual planet meshes or falsely simulate backend activity.

## Fresh Windows 10/11 setup

1. Install Python **3.12**, including the Python launcher `py`.
2. Extract the Stage 15 ZIP into its **own new folder**; don't overwrite your installed Stage 14 directory, database, or `.env`.
3. Open a Command Prompt in the extracted project and run `Setup-Windows.cmd` (requires internet to install Python dependencies). It creates `.venv` and checks dependencies, but does not start trading.
4. On the *new* local machine, enroll password + TOTP if not set up:

```powershell
.\.venv\Scripts\python.exe setup_security.py
```

This also writes a random `API_ACCESS_KEY` into your local `.env` if necessary. Keep your password and one-time setup seed private. Do **not** upload `.security_auth.json`, `.env`, or a wallet's recovery phrase.

5. Start the private backend + frontend on the same computer:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

6. Sign in at **http://127.0.0.1:8000/login**. The protected dashboard lives under `/ui/index.html` after logging in. Do not run a separate `http.server` on port 5500 to publish private project files.
7. Visit **Dashboard → System readiness → RUN CHECKS**. All checks are scoped to **local configuration**, *not* provider connectivity or security penetration testing.
8. Before any Devnet test, run `Verify-Stage15.cmd` from Command Prompt, then use Devnet Lab to verify a real test-network transaction and its public signature.

## Existing installation & migration

Stage 15 is a separate package. It does **not** include your old `.env`, local TOTP configuration, journal database, Phantom secrets, or wallet keys. To preserve existing data, keep your old stage folder and backups; migration of sensitive local files must be performed locally and deliberately, not through ChatGPT uploads. Preserve the database and existing access controls. Do not replace the installed code while the server is running. Never copy secrets into the public `assets/` or `public/` folders.

## Verifications and limitations

- **154/154 local pytest tests passed** in the build environment. JavaScript syntax was parsed by Node.js and Python sources compiled.
- The full FastAPI backend was **not launched in the build environment** because `web3` isn't installed here. Test the installed Windows backend separately.
- **No authenticated browser/WebGL visual test on real Windows hardware**; the high-quality UI is implemented but appearance and FPS need a device check.
- The original four optional legacy Solana modules are still **not bundled**; unrelated isolated research/devnet tools remain available.
- There is **no verified live Jupiter swap, no complete wallet PnL reconciliation, no claimed profit or win rate, and no real-money autonomous execution**. The Devnet signing tests remain limited to Devnet self-transfers.
- No application or model can be guaranteed bug-free or profitably trade meme coins.

## Troubleshooting

- **No login**: confirm `setup_security.py` ran locally, and open `/login` on `127.0.0.1:8000` in the same PC, not port 5500.
- **System readiness shows Blocked**: check the detail text; missing configured keys or protected files require setup, not bypassing authentication.
- **PnL shows —**: that is intentional unless actual fills, cost basis and equity data are reconciled.
- **3D is static fallback**: a WebGL2-capable browser and enabled graphics acceleration are needed; reduced-motion settings are respected.
- **Windows Python missing**: install Python 3.12 and rerun `Setup-Windows.cmd`, then `Verify-Stage15.cmd`.
- **Devnet unclear outcome**: use the Stage 14 recovery button to check an existing signature before submitting anything else.
