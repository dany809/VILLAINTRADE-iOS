# VILLAINTRADE — Stage 17 / Six separate 3D star workstations

## What changed

- Replaced the large six-planet orbit with six **individual agent workstations**, each with a rotating, faceted **3D star** above Alpha, Bravo, Charlie, Delta, Echo and Foxtrot. Each agent now has its **own** monitoring status, activity, cycles, recorded errors, research evidence, Start/Stop, Chat and collapsible settings.
- The cards are now at the **top** of AI Agents; the Solana evidence desk, Devnet Lab, historical evaluator, watchtower and existing PnL are still present below.
- The stars use a true 3D vertex/face mesh with perspective and light calculations, rendered locally to six independent 2D canvases. They require **no GPU WebGL feature, external CDN or downloaded 3D library**. They are **visuals**, not claims about agent profitability or trading activity.
- Preserved the existing backend agent control API, password + TOTP login, read-only Solana research, security restrictions, Stage 16 Solana compatibility modules, wallet public-address UI, existing PnL and Devnet journal.
- New **Run System Check** is an authenticated read-only `GET /system/stage17/agent-readiness` route reporting six agent registrations, four Solana compatibility module import states, and a mainnet-disabled indicator. It **does not** claim or trigger a Devnet transaction.
- Offline status now displays **UNAVAILABLE**, rather than incorrectly showing all six as stopped. Expanded settings persist through refresh; unsaved inputs are not overwritten while focused.
- Refreshed the offline Windows doctor and added `Verify-Stage17.cmd`.

## Install on Windows (fresh Stage 17 directory)

1. Stop any existing server with **Ctrl+C**. Keep your Stage 16 directory intact as a rollback copy. Do **not** overwrite it.
2. Extract the entire Stage 17 ZIP. Enter its **`VILLAINTRADE_STAGE17_INDIVIDUAL_STARS`** folder — the one containing `main.py` and `Setup-Windows.cmd` — using Windows Explorer and **Open in Terminal**.
3. Install Python **3.12** if needed and run:

```powershell
.\Setup-Windows.cmd
.\Verify-Stage17.cmd
```

4. New login installation only (if `setup_security.py` hasn't already configured login for **this folder**):

```powershell
.\.venv\Scripts\python.exe setup_security.py
```

While typing a password into `getpass`, **nothing is displayed**; type at least 15 characters twice, configure an authenticator privately, and never send secrets to the chat. If you already have a Stage 16 login on your own PC, carefully preserve your **private** login config and `.env` outside any shared ZIP. No local sessions migrate automatically. Do not copy secrets into `public/`.

5. Start the backend, which also serves the protected frontend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

6. Open `http://127.0.0.1:8000/login` in Chrome or Edge, complete local password + TOTP, and open **AI Agents**. Refresh the browser after switching stage folders.

## Verify six agent workstations (the actual acceptance gate)

- At top of **AI Agents** you should see six **separate** cards with unique colors and faceted 3D stars — no combined orbit or planets. Each card has its own Start monitor / Stop / Chat / Monitoring configuration.
- Click **Run System Check**. Expected with healthy fresh Stage 17 import: `BACKEND CHECK OK · 6/6 agents · 4/4 Solana modules · mainnet OFF` (if not, share the error message but **never** credentials). This verifies registrations, imports and safety switch, **not real data delivery or profitability**.
- With a running backend, each agent should show STOPPED or MONITORING based on `/agents`, **not UNAVAILABLE**. Start **one monitoring agent** and refresh its status. It should increment cycles after an interval, with a last action and message. These are monitoring checks, **not orders or swaps**. Stop it. Repeat for other agents if desired.
- In **Solana / Six Agents Evidence Desk**, analyze a **public** mint. The read-only HOLD findings should appear inside the corresponding agent cards. If no reliable provider evidence exists, HOLD/unavailable findings are the **correct** output.
- Verify **PnL remains unavailable** until the accounting source has genuine reconciled entry/exit data. A Devnet self-transfer is **not** a profitable trade and must not show profit.
- In **Devnet Lab**, click **Check Devnet RPC**. For a genuine transaction proof, follow the instructions in `README_STAGE16_WINDOWS.md` using **free Devnet Test SOL only**, then use **Verify Recorded Devnet Receipts On-Chain**. Never send real SOL to a temporary test wallet. This step requires real Internet and has **not** been independently run in the builder.

## Verification boundaries

- **171/171 offline/local Python regression tests passed** in the build environment; JavaScript syntax checks passed. A headless Chromium QA rendering pass showed six canvases/cards, all initialized, and no JavaScript page exceptions. Offline loading correctly reported the backend as unavailable.
- **Not established here:** successful full Python backend startup with Windows-specific dependencies, actual Phantom extension connectivity on your PC, live Solana public-provider coverage, a successful Devnet broadcast/independent receipt confirmation, sustained agent stability under real network conditions, or profitable market strategy performance.
- Four Solana legacy-named modules are **read-only compatibility replacements**, not the original unreviewed Solana trading implementations.
- **Mainnet money execution is disabled**. Stage 17 does not add an automated wallet signer, real-money token swapping or executable agent trade signals.
- The label "6/6 agents" counts registrations. It is **not** proof that all agents have live market data, independently profitable decisions, or fault-free production operation.
- Don't expose this local server to a public network and don't upload `.env`, `.security_auth.json`, temporary keys or local databases.

If a test fails on Windows, send the **redacted** terminal error or `Run System Check` text and the precise button pressed. A reproducible failure is more useful than adding another stage.
