# VILLAINTRADE — Stage 16: safe Solana compatibility + independent Devnet receipts

Stage 16 addresses two specific issues from Stage 15:

1. **The four missing historical Solana router names** (`solana_routes`, `solana_agents`, `solana_ai_engine`, `solana_trade_coordinator`) now have **new, explicitly restricted research-only compatibility modules**. They are **not** the original unsafe/unaudited source modules, and they do not sign transactions or submit swaps. The AI Analysis form now uses the existing six evidence interpreters and returns HOLD when execution-grade evidence is missing. No fabricated confidence or profit.
2. **Devnet verification** adds a read-only, authenticated **Verify Recorded Devnet Receipts On-Chain** button. It validates the fixed official Devnet genesis hash, signature status and transaction receipt against a previously recorded successful test. It performs **zero** broadcasts, signing requests or wallet changes. New verified test receipts now include the public test-wallet address in the local journal so they can be rechecked later. Older journal entries without an address cannot be independently verified and are shown as incomplete, not "passed".

**Important:** Stage 16 also **forces Base live trading OFF and disables legacy wallet import even if a copied `.env` contains `TRADING_ENABLED=true`**. Solana Mainnet and autonomous real-money trading remain disabled. The existing isolated Devnet test can only send zero-lamport transfers back to its own ephemeral test account, with small Test SOL fees.

## How to install safely on your Windows PC

1. Stop Stage 15 in PowerShell with `Ctrl+C`.
2. Keep the **entire Stage 15 folder** as a backup. Extract this ZIP to a **new** `VILLAINTRADE_STAGE16_SOLANA_VERIFICATION` folder. Never overwrite a working database or credential file.
3. In PowerShell, open the extracted project folder (where `main.py` and `Setup-Windows.cmd` live) and run:

```powershell
.\Setup-Windows.cmd
.\Verify-Stage16.cmd
```

4. **Fresh PC / fresh login:** run `.\.venv\Scripts\python.exe setup_security.py` and finish password + TOTP setup, privately. For an existing installation, preserve your existing `.env`, `.security_auth.json` and SQLite data securely on your own machine; do not upload them or copy them into `public/`. Your existing sessions will not migrate. Re-run setup only if no security config exists.
5. Start local backend and protected frontend together:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

6. Open **http://127.0.0.1:8000/login** and sign in with password + 2FA. Do not start `python -m http.server` on port 5500.
7. Check **AI Agents → Devnet Lab → Check Devnet RPC (read-only)**. This should validate the Devnet identity and get a blockhash. Next, use **Prepare Test Wallet**, put a **small amount of free TEST SOL** into the displayed public **ephemeral Devnet address**, and only then run **Start Devnet Auto Test**. **Never send real SOL to that ephemeral address.** Its private key is discarded when the process exits.
8. Only after an actual Devnet test is recorded as `CONFIRMED`, click **Verify Recorded Devnet Receipts On-Chain**. Expect a success result **only if the public chain independently confirms the recorded signature, wallet, self-transfer, and fee**. A successful RPC probe alone does **not** prove a transaction worked.
9. A previously uncertain transaction should be checked with **Verify Previously Uncertain Devnet Receipt** before considering any further test; do not automatically retry uncertain submissions.

## API diagnostics

These routes require the existing session/access authentication:

- `GET /system/stage16/solana-modules` — four compatibility module import statuses, never proof of trade readiness.
- `GET /solana/health`, `/solana/agents/health`, `/solana/ai/health`, `/solana/coordinator/health` — read-only compatibility status.
- `POST /solana/ai/analyze` — six research interpretations of a **public** Solana mint, HOLD by default. Reference trade amount is **hypothetical only**.
- `GET /devnet-lab/chain-audit` — loopback-only; checks up to three saved confirmed Devnet self-test signatures **against actual Devnet RPC**. No signature data, no wallet, or no real network = NOT VERIFIED.

## Known limitations and proof boundaries

- The release build passed **165 local automated tests** (including mocks) and code syntax checks. These do not prove a real Devnet broadcast.
- **No actual Devnet RPC request or transaction was completed in the build environment** because it had no external DNS/network access; test results from your Windows computer will be needed to establish real confirmation.
- Four historical Solana modules were recovered in your earlier export but had not received a full signing/security audit. Stage 16 **does not run or re-enable their transaction adapters**; it installs safe replacements under the same router names.
- Your originally deployed Base server said "Live trading enabled: True" at one point. Stage 16 ignores that legacy enable switch and always blocks it. Review your local `.env` and set `TRADING_ENABLED=false` as well.
- **No Jupiter swap, production signer, real-money PnL or profitability is demonstrated.** Old Stage 15 UI, 3D planets, PnL visualization, Phantom public connection, password and 2FA are retained.
- A journal with a prior confirmed entry can still be corrupt or malicious; only an independent on-chain receipt check can verify it. Older journal entries that lack public test-wallet attribution stay unverifiable.
- This upgrade hasn't undergone independent penetration testing. Do not expose your backend publicly or store seed phrases/private keys in this project.
