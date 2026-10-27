# VILLAINTRADE Stage 5 — Phantom connection fix (Windows)

**Scope:** read-only Phantom public-address connection and Solana public SOL balance retrieval. No signing, approving, transfers, Jupiter order execution or unattended trading. Do not import a wallet seed phrase or private key into this app.

## What was broken

1. The original Phantom balance script used `localStorage.apiBaseUrl` / `localStorage.apiUrl` while VILLAINTRADE Settings uses `villaintrade_api_url`, so it could silently contact the wrong backend.
2. The original HTML fetched `/solana/balance/{address}`; the staged backend normally did not expose that endpoint, because the optional legacy `solana_routes.py` source was not packaged or loaded.
3. A missing backend balance response was presented as a wallet problem. A successful Phantom connection must remain visible when only the balance service is down.
4. The dashboard can be opened as `file://`, but Phantom injects its wallet provider into supported HTTPS or localhost browser pages (not ordinary local files). Use a browser with the Phantom extension.
5. The original account panel displayed the Base mainnet label twice underneath the Phantom balance. The duplicate has been removed and the Base label is clearly marked as legacy EVM wallet information.

## Running on Windows (keep your original folder untouched)

1. Extract the Stage 5 ZIP into a **new folder** `VILLAINTRADE_SAFE_STAGE5` and review its files. Keep the original Stage 4 and original project separately backed up. Stage 5 does not install an extension.
2. Open **PowerShell #1** in the extracted Stage 5 folder:

   ```powershell
   py -3.12 -m http.server 5500 --bind 127.0.0.1
   ```

3. Open `http://127.0.0.1:5500/index.html` in the **same browser profile that has Phantom installed and enabled**. Do not double-click the HTML file (`file://`). Go to **Account → Connect Phantom** and approve the address-view connection in the extension. Do not approve transaction/signature prompts from unexpected pages.
4. The Phantom public address should now appear **even if the backend isn't running**. A balance needs the backend, as follows.
5. Open **PowerShell #2** in the same extracted Stage 5 folder (fresh isolated environment):

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements-base.txt
   Copy-Item .env.example .env
   .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```

   Put any personal credentials only in the **local** `.env`, never in chat, front-end files or a shared ZIP. The `.env.example` contains placeholders only. On port 8000, the Stage 5 backend exposes `GET /solana/balance/{PUBLIC_ADDRESS}` for public-only RPC lookups.
6. In the dashboard's **Settings**, set API URL to `http://127.0.0.1:8000` and save; click **Refresh SOL**. The wallet balance should display if the RPC service is accessible.
7. Stop both processes with `Ctrl+C`. Do not expose the local backend to the public internet.

**Note:** Running Stage 5 from a new folder does not automatically apply it to your original Windows project. To integrate into an existing installation, back up the **actual** project and database first, then manually review and copy only the needed changes. Stage 5 never alters files on your Windows computer itself.

## New/modified files

- `assets/phantom_wallet.js`: handles extension detection, human-approved public key connection, account-change/disconnect events, status and diagnostics, and read-only balance fetch. It does not persist public keys or use any wallet signing method.
- `solana_wallet_readonly.py`: independent public-address validator and JSON-RPC `getBalance` endpoint using HTTPS. It is registered only when there is no preexisting balance endpoint.
- `index.html`: replaces the old inline wallet script, adds environment diagnostics, fixes the duplicate network label.
- `main.py`: registers the fallback public wallet router without touching existing swap/agent function bodies.
- `.env.example`: adds optional `SOLANA_READONLY_RPC_URL` for public balance reading. For accurate network labels, use the documented mainnet default.
- `tests/test_phantom_wallet.py`, `tests/phantom_dom_smoke.cjs`: offline tests.

## Troubleshooting

- **"Phantom extension: not detected"**: Verify it is installed and enabled in the same browser profile, not just another profile. Reload after installation. Try Chrome or another supported desktop browser outside an embedded app.
- **"This page is open as file://"**: Use PowerShell HTTP server above and `http://127.0.0.1:5500/index.html`.
- **"Connection was declined"**: The wallet request was rejected; click Connect again when you want to approve.
- **Address visible but "SOL unavailable"**: Phantom connected; investigate the **backend**, not the extension. Confirm the Settings URL and `http://127.0.0.1:8000/docs` in your browser. The public balance route returns 502 when RPC is down or rate limited. The route accepts public addresses only.
- **RPC/provider rate limits**: The default public RPC may be rate-limited. A separately configured HTTPS RPC can be used through `SOLANA_READONLY_RPC_URL`; never use a wallet seed or private key for balance lookups.
- **No Python 3.12 installation**: The `py -3.12` launcher will say so. Install Python 3.12 before running these commands; don't change the project's live environment blindly.

## Verification boundaries

Offline isolated unit/static regression tests and synthetic DOM connection tests passed in the build container. Actual Windows + Phantom extension connection, browser WebGL3D rendering, external public RPC, Base backend import and live exchange workflows were **not** verified on your machine. The older source export supplied for a signing audit is not imported or executed by this new wallet component; signing and autonomous live trading remain out of scope and unverified.
