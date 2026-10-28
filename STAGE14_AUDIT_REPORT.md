# VILLAINTRADE — Stage 14 Implementation & Verification

**Source:** Existing Stage 13 project folder, independently copied before modification. Backup: `VILLAINTRADE_STAGE13_BEFORE_STAGE14_BACKUP_20261018.zip`.

## Scope completed

### Devnet robustness (test network only)
- Stage 13: an uncertain broadcast wrote a durable marker, but it could lack a public signature and test-wallet address if the RPC call timed out.
- Stage 14: the isolated ephemeral Solders signer derives the public transaction signature locally, and the journal reserves public signature + test-wallet address **before** the potentially ambiguous broadcast call.
- Schema migration adds `wallet_address` to existing SQLite pending-journal records without deleting their content.
- New `POST /devnet-lab/reconcile` checks the fixed Devnet cluster and confirms status and exact receipt, or reports manual review required. It **never calls `sendTransaction`**. Previous failure blocks still require explicit human review/acknowledgment.
- RPC response signature mismatch blocks the operation. Journal confirmation rejects a signature differing from the stored expected signature.
- A matching on-chain receipt is necessary; a generic confirmed signature is not enough.

### Historical research quality
- Validated user-supplied OHLCV data receive a reproducible SHA-256 fingerprint (normalized values only), **not** proof that prices are real.
- Each fold reports base model 10/20 bps, higher 30/60 bps, and severe 50/120 bps fee/slippage assumptions **per side**.
- Parameter selection still occurs on prior training periods; no test-period reoptimization is performed. A positive baseline becoming nonpositive under costs receives an explicit warning.
- Model is still a simplistic, hypothetical SMA crossover; not an executable Jupiter meme-coin strategy, not agent PnL.

### Secondary new-PC setup
- `Setup-Windows.cmd` installs Python requirements inside a fresh virtual environment, then runs offline diagnostics, without launching live processes or editing an existing `.env`.
- `doctor.py` checks expected installation components **without reading credentials, querying wallets, or making network requests**. It reports missing optional legacy Solana routers rather than pretending those components ship in the package.
- Existing login/2FA, Phantom view-only wallet, planet visualization, current PnL UI and existing default-disabled trading flags are preserved.

## Local test results
- Stage 13 baseline: **127 passed** before any modifications.
- Stage 14 after changes: **141 passed**, including **14 additional tests**.
- Python source compilation and Node.js JS syntax checks passed.
- Regressions: old journal upgrade, incorrect cluster, missing status, failed status, missing/mismatched receipt, no-signature legacy record, valid recovery (without rebroadcast), historic CSV hash, cost scenarios and frontend mirror consistency.
- Full backend import / startup on Windows and live Solana Devnet broadcasts were **NOT** verified here. Builder Python was 3.13 (not requested Windows 3.12) and optional web3, Groq, solders were not installed. Test results rely on mocked RPCs for new Devnet code.
- No Mainnet or Jupiter trades were attempted, and no operational profitability data were produced.

## Known limitations / prioritized next steps
1. On a fresh Windows Python 3.12 machine install and run `doctor.py`, pytest, password + 2FA login, and the authenticated frontend.
2. Verify fixed Devnet RPC identity; with a separately prepared valueless test wallet and proper user supervision, verify on-chain zero-lamport self-test against Solana Explorer and inspect the receipt.
3. Test simulated network interruptions and restarts; check the operator-driven reconciliation and emergency stop in the actual deployment.
4. Evaluate **verified historical market data**, realistic pool liquidity and quote behavior, robust research signals by agent, and provenance of every claimed trade result.
5. Audit optional legacy Solana source integrations separately. Do not claim full parity with Mainnet/Jupiter or unrestricted Phantom signing.
6. Independent security review before any financial or public exposure. Keep the API on `127.0.0.1`, never expose keys, and leave real-money trading disabled.
