# VILLAINTRADE — Stage 19 / War Room

## What this delivers

An **isolated read-only Groq discussion area** under **AI Agents → THE WAR ROOM**. Enter a **public Solana mint**, optionally ask a short question, explicitly consent to share the public snapshot with Groq, and select **SUMMON THE COUNCIL**. The same validated Dex Screener public quote and six existing deterministic evidence reports are provided to six separately prompted AI personas (Alpha, Bravo, Charlie, Delta, Echo, Foxtrot). The backend then calls Groq six more times: each agent receives the first six messages AND any previous rebuttals and addresses a designated peer. The page polls every ~1.3 seconds to display messages after actual provider responses; no fabricated demo agents. Messages are Gen-Z-styled; the model's claims are explicitly marked **unverified interpretations**.

All six calls can use **one shared foundation model**. This is six context-specific inference calls, **not** six separately trained models, not a live peer-to-peer protocol, and not evidence of a profitable trading strategy. No wallets, Phantom signing, quotes, orders, token purchases, trades, position sizing, buy signals, or PnL calculations are included. Research30 remains separate and its collection is unaffected.

## How to install without overwriting the project

Use the **self-contained `Install-VILLAINTRADE-WarRoom.ps1` script** attached to this delivery **from your current V4-installed project folder**. It checks existing V4 source hashes, stops on unexpected versions, creates timestamped backups, patches only three original app files (`main.py`, `index.html`, `public/index.html`), adds independent files, and runs the complete test suite **twice** with UTF-8 and the async pytest plugin. Failed verification restores the original three files and removes newly added files. It does not write to your Research30 journal or `.env`.

1. Make sure the previously repaired **Research30 V4** has successfully installed. **Keep Research30 running** if you want; War Room installation never accesses its active database. **Stop your FastAPI website backend on port 8000 first** because it must restart to register the new authenticated routes.
2. Save `Install-VILLAINTRADE-WarRoom.ps1` in Windows **Downloads**.
3. Open PowerShell *inside* your existing V4 project's folder (`main.py` is here). Run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$HOME\Downloads\Install-VILLAINTRADE-WarRoom.ps1" -ProjectRoot (Get-Location).Path
```

4. Wait for `SUCCESS: Stage19 War Room installed ...`. If there is any error, do **not** repeat the script automatically; send the complete error output. The installer backs up files under `%LOCALAPPDATA%\VILLAINTRADE\WarRoom\stage19_backups`.
5. Start the backend again from the same project folder:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

6. Visit `http://127.0.0.1:8000/login`, sign in with your existing password/2FA, open **AI Agents**, and scroll to **THE WAR ROOM**, just below the six stars.
7. In **Settings → API Keys & Provider Settings**, securely configure your **Groq API Key** on your own PC (no need to send it here). Stage19 deliberately refuses to begin without it, and provider access / quota / model selection must be verified from your actual PC. Never enter a wallet seed or private key.
8. Paste a public Solana mint, confirm the checkbox, and start a bounded debate. A successful session yields **six first takes + six rebuttals**. You can stop a session, reopen one of the five latest saved discussions, and see explicit errors instead of fake replies.

## Technical notes

- API: `GET /war-room/health`, `GET /war-room/recent`, `POST /war-room/start`, `GET /war-room/status/{id}`, `POST /war-room/cancel/{id}`. Every route uses the existing API key and full password/2FA session gate; POSTs require same-origin CSRF. WebSocket access remains disabled by existing security middleware; ordinary protected HTTP polling is used.
- Boundaries: **one active investigation at a time**, maximum **12 actual Groq requests per session**, maximum **three sessions per hour** across restarts, **public mint only**, up to 220 chars of optional user question.
- Local SQLite journal: `%LOCALAPPDATA%\VILLAINTRADE\WarRoom\journal.sqlite`, **not** the Research30 database. Stores token mint, public source snapshot, agent responses, creation time and error codes; never API keys. No background trading tasks or long-running worker; one background asyncio task runs only after the authenticated user starts an investigation.
- The app needs Internet for market snapshots and Groq. No live provider calls were performed in the isolated builder; offline tests mock provider replies. If the API/model is unavailable or rate-limited, the room will fail clearly with no fabricated messages.
- A quote's capture timestamp does **not** establish an authenticated latest-market trade tick. The original research does **not** independently verify holder concentration, mint/freeze authorities, or executable trade quotes. The AI personas must not claim otherwise.
- This is a demonstration of coordinated evidence-based AI discussions, not proof of accuracy. AI personas may still make errors. Always inspect cited underlying data before forming conclusions.

## Rollback

The installer stores exact backups of the three original source files and a manifest of new files. If installation fails, it restores the originals automatically. For a manual rollback, first stop the website backend; use the recorded backup folder and consult the included installer log. Never replace/remove the active Research30 database to undo Stage19.
