# VILLAINTRADE — Solana Signing & Transaction Audit (Stage 4)

**Status: PRELIMINARY / INCOMPLETE. NO LIVE EXECUTION APPROVED.**

This is a **read-only** structural review of the **eight** uploaded Python 3.12 `.pyc` Solana modules. We inspected embedded code-object names, referenced globals and literal diagnostic strings without importing or executing the modules, contacting wallets, sending an RPC request or submitting any transaction. The Stage 3 application copy is preserved; this Stage 4 folder is a separate copy. A separate timestamped **pre-Stage-4 backup** preserves the Stage 3 work.

## What is supported by the bytecode evidence

| Module | Observed read-only evidence | Audit conclusion |
|---|---|---|
| `solana_signer` | `sign_transaction` contains an HTTP 503 refusal stating that no verified signing-provider adapter is installed; its health wording says signing is not implemented. | Signing is apparently a disabled/stub path. This is **not** proof that other modules cannot sign or that no alternate entrypoints exist. |
| `solana_execution` | `submit_signed_transaction` references `SOLANA_SIGNED_SUBMISSION_ENABLED`, transaction deserialization, signature verification and network submission machinery. Its diagnostics say submission is blocked without instruction-level validation. | **Critical review needed**: inspect exact branch order, method guards, signing verification, instruction/ALT checks, durable idempotency, and whether a failed or timed-out RPC response can lead to double submission. Do not switch the flag on. |
| `solana_transaction_policy` | `validate_transaction_base64`, `validate_instruction_policy`, `decode_verified_swap_instruction`, `validate_simulation_evidence` exist. The literals include “Address lookup tables require separate validation”, “Instruction-specific validation is not implemented. Signing remains blocked”, and “verified_instruction_decoder_required”. | **Critical gap**: complete interpretation of every instruction, loaded ALT account, writable/signer account and actual token balance/authority effects is not proven. |
| `solana_swap` | `prepare_swap`, `inspect_unsigned_swap_transaction` and `simulate_solana_transaction` exist. The swap preparation docstring says the endpoint does not sign or submit. The inspection diagnostic says `REQUIRES_INSTRUCTION_LEVEL_VALIDATION`. | A quote/simulation/structural inspection does **not** authorize signing. Provider identity, response bindings, destination mints, amounts, fees, slippage, and mutable accounts all need source review. |
| `solana_trade_coordinator` | `coordinate_analysis`, `extract_decision`, `coordinator_swap_parameters` exist, with apparent blocked/error paths. | Audit every transition between AI recommendation, risk decision, proposed swap and permitted execution. AI output must not grant execution authorization. |
| `solana_routes` | Read-only-looking health, balance and transaction endpoints exist. | Confirm authentication, RPC endpoint provenance, chain consistency, rate limiting and no sensitive leakage. |
| `solana_agents`, `solana_ai_engine` | Code objects are available for structural inspection. | Require full `.py` source before reviewing decision provenance, data quality or risk-gate bypasses. |

### The most important immediate finding

**The uploaded signing module appears to explicitly reject signing, and the policy layer appears intentionally incomplete.** It would be unsafe to treat the existing `.pyc` artifacts as a functioning, audited Solana signing stack or to bypass those refusal checks. This finding is based on bytecode metadata and literals, **not** complete source-level or runtime testing.

## What a complete audit requires

1. **Editable source:** obtain the actual `.py` sources for all eight Solana modules, plus the source `.py` tests, dependency lockfiles and migrations. `.pyc` files alone cannot give a complete, dependable picture of source control-flow, exception handling, exact dependency behavior or code provenance. A bytecode decompiler can sometimes help investigate, but is not a substitute for sources or reproducible builds.
2. **Call graph and privilege boundaries:** trace `AI analysis → independent risk gate → quote → transaction construction → instruction decoding / address lookups → simulation → explicit approval → signing → submission → status reconciliation → ledger`. Identify every route that can skip the required gates.
3. **Transaction payload inspection:** independently decode legacy and versioned Solana messages, program IDs, **resolved** address lookup tables, account writable/signer flags, token accounts and any inner instructions. Verify intended input/output mint, destination, minimum output, fee payer, exact amount, permitted fees and authorized signer; reject any unknown program/extra transfer. Never trust labels supplied by an unverified provider.
4. **Wallet signing boundary:** check that a user-approved message is exactly the one signed, secrets never reach frontend/logs/API responses, authorized signers are explicitly scoped and no endpoint silently authorizes arbitrary payloads. Fail closed for mismatched hash, wallet, chain or expiry.
5. **Simulation and confirmation:** simulation status, context slot, error and expected balance deltas must match policy, but simulation alone is not a guarantee. A sent signature is **not** confirmation. Require status plus confirmed `getTransaction` metadata, accounting for absent/pending/failed/expired outcomes.
6. **Exactly-once state machine:** persistent order ID, content hash, unique constraints, pending/broadcast/confirmed/failed/unknown states, timeout reconciliation and safe retries **without re-signing / resubmitting a fresh transaction simply due to timeout**. Test crashes between request and database commit.
7. **Security and adversarial tests:** signature substitution, address lookup aliasing, foreign fee payer, altered destination mint, stale quotes, high priority fees, unexpected writable accounts, RPC outages, 429/5xx, duplicate requests, replay and contradictory confirmations. No signing material or real funds in tests.
8. **Source, dependency and runtime validation:** run lint/type/security checks and unit/contract/integration suites on Python 3.12; verify provider endpoints against current documentation; inspect provider responses rather than relying solely on happy-path mocks. Use an isolated test network for authorized non-financial functional validation, and leave real-money automation disabled.

## Limits of this stage

- **No full audit has occurred**: no editable source modules, dependency pin set, complete local Windows runtime, secrets-free config or database snapshots were provided for Solana signing.
- **No actual execution path** was run, no signer was used, no wallet loaded, no external requests were made, and no transactions were submitted.
- Bytecode literal strings are indicative of designed guards, not proof those guards are reachable or cannot be bypassed.
- No profitability, win-rate or real execution-readiness claims are made.

## Next input needed from Windows

Run the included `Export-Solana-Source.ps1` locally with the path of the actual working project. It will copy only the selected `.py` source files into a **separate export ZIP**, with file hashes, leaving the original untouched. **Review the exported sources for hard-coded secrets before sharing them**, as a source file may still contain one. Never send `.env`, private keys, keypair JSON, wallet secrets or database files.

This report is a preliminary evidence inventory, not security certification.
