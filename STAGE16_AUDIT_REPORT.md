# Stage 16 — Audit and limitations

Base: Stage 15 pristine ZIP, backed up unchanged as `VILLAINTRADE_STAGE15_PRISTINE_BEFORE_STAGE16.zip` before edits.

## Changes
- Added read-only compatibility modules with the four legacy module names. These are **not** original executable trading modules. All legacy-facing API requests are authenticated, with no sign/send/swap routes. One endpoint supports the existing six-agent AI Analysis form through a public market evidence report; resulting decision is HOLD and its reference amount is hypothetical.
- Added `devnet_chain_audit.py` with read-only journal access, fixed-cluster validation, RPC receipt verification, and explicit fail-closed states. Up to three recorded `CONFIRMED` signatures per audit. No broadcast method is called from the audit implementation.
- Added `GET /devnet-lab/chain-audit` and a protected Devnet button; never bypasses 2FA/session/API authentication or the local-only operator boundary.
- New successfully verified Devnet self-check receipts record the **public** ephemeral test-wallet address for later independent comparison. Pre-existing records lacking this field are not treated as verifiable.
- Stage 16 locks legacy Base mainnet execution and legacy wallet import OFF, even if previously copied environment files request otherwise.
- `doctor.py` distinguishes research compatibility modules from original transaction code.

## Verification performed here
- Stage 15 ZIP archive integrity and baseline: **154/154** local tests passed before edits.
- Stage 16 new tests cover six-agent HOLD results from mocked provider evidence, API authentication, route inventory, nonexistent journal no mutation, independently checked simulated receipt, wrong-cluster rejection, absent receipt failure, missing historical wallet attribution, duplicate-signature rejection, remote audit denial, local auth enforcement, disabled Mainnet config, and UI assets.
- **165/165 local tests passed**, all tests isolated/offline. Python compilation and JS syntax validation passed.
- External Devnet RPC unreachable in this container (DNS/network disabled), so no real transaction signature can be claimed and no final Windows end-to-end verification was performed.

## Open issues
- Devnet actual proof requires user's local authenticated Windows test; a green local suite doesn't demonstrate a network transaction.
- Historic signing/execution/swap/coordinator source has not been made production safe. Safe compatibility modules do **not** restore this functionality.
- Six agents provide evidence-based interpretations, not independently trained prediction models. Token authorities, executable Jupiter quotes, tick freshness, and accurate trading PnL remain unverified.
- No guarantee of bug-free code or profitability. Phantom signing and any unattended real-money execution remain unavailable.
