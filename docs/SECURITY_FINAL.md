# Final security and execution controls

This document describes the added `vtcore/security.py` and
`vtcore/execution.py` implementation. Historical security reports describe their
own archived releases and are not certification of this build.

## Authentication and local custody

There is one local administrator. First-run setup accepts a 15–1024 character
password and returns a TOTP enrollment secret at setup. An authenticated password
session may recover an interrupted enrollment only before confirmation; after
confirmation the secret cannot be retrieved through the application. Passwords are stored
as PBKDF2-HMAC-SHA256 with a random 32-byte salt and 650,000 iterations. TOTP uses
RFC 6238, SHA-1, six digits, a 30-second counter, and ±1 counter clock tolerance.
The last accepted counter is persisted; the same code cannot be reused after a
restart. After enrollment confirmation, all bootstrap sessions are revoked. Wait
for the next authenticator code and sign in again.

Five failed logins within a rolling 15 minutes lock login until attempts age out.
This is a persistent local account-wide rate limit: repeated malicious attempts
can also deny a legitimate local user access for that period. No password reset
endpoint or universal recovery password exists. Back up protected state and store
the authenticator enrollment/recovery material in your own password manager.

Sessions use random 48-byte URL-safe bearer tokens, with only a SHA-256 token
hash in SQLite. Sessions expire after one hour by default, have a 20-minute idle
timeout, and support logout/revocation. Approval, execution and emergency resume
require a session authenticated with confirmed TOTP. An authenticated session can
always stop execution without needing a fresh code.

The credential vault uses authenticated Fernet encryption for broker/API
credentials and the TOTP secret. The key is generated into a separate
`.security/master.key` beside the runtime database by default, with Unix file
mode 0600 and directory mode 0700. On Windows, the installer/administrator must
protect the application state folder with an account-specific NTFS ACL. The key
is an ordinary local file, **not Windows DPAPI, a hardware security module or a
remote key-management service**. Whole-machine compromise or possession of both
the key and database defeats this local encryption. Do not place either in a
shared/public folder. Restore the database and its matching key together; losing
the key causes a deliberate startup failure instead of generating a replacement.

The vault refuses top-level fields named `private_key`, `privatekey`, `mnemonic`,
`seed_phrase` or `recovery_phrase`. It is a provider credential store, not a
wallet keystore. Phantom retains all signing authority in its own extension.
Signing keys, recovery phrases and broker credentials are never legitimate model
context. The runtime must pass bounded account/market facts to agents rather
than raw adapter configuration. Never log credential request bodies, HTTP
authorization headers, environment values or raw provider exceptions.

## Execution boundary

Only the trusted internal runtime may create a proposal. Do not expose
`create_proposal` as a public API that accepts agent votes from a client. Six
unique agent IDs 1–6 must unanimously approve; a conflicting explicit decision
vetoes even when an `approved` flag is true. A model vote is analytical evidence,
not user authorization and not a wallet signature.

The order, six decisions, source quote and account snapshot are stored together
with an internal HMAC integrity tag. Exact canonical order fingerprints are
deduplicated persistently. A new real strategy event must include a new
`signal_id`; repeatedly polling one event must reuse that ID. Neither activating
agents nor connecting an account grants permission to send orders.

Proposal preparation and submission require these measured inputs:

- A finite, positive, uncrossed bid/ask from an executable broker quote, with a
  provider source and timestamp no more than 15 seconds old or 2 seconds ahead.
- An identified broker account with provider source, currency, equity and free
  margin, timestamp no more than 30 seconds old; identity must match at submit.
- Market `crypto`, `forex` or `gold`; side `buy` or `sell`; positive units, entry,
  stop and target; stop and target surrounding the current executable price.
- Entry deviation at most 20 basis points from the approved proposed entry.
- Verified instrument quote currency; a sourced fresh currency conversion when
  account and quote currencies differ; correct contract unit size.
- Explicit verified transaction-cost and margin inputs. Unknown commissions,
  conversion rates, contract economics or margin requirements block execution;
  passing zero as a guessed fee does not make it verified.
- Verified position exposure. Positions with unknown stop loss, account-currency
  risk or conversion block additional exposure.

Defaults limit each order's projected stop-loss exposure plus transaction costs
to 1% of equity, aggregate open risk to 3%, and notional to five times equity.
Observed account equity is persisted across restart. Additional defaults block
new orders after a 3% loss from the first equity observed that UTC day or a 10%
drawdown from the highest observed equity. These are conservative monitoring
guards, **not broker day-PnL accounting**: missed overnight history and deposits/
withdrawals are not reconstructed, and withdrawals may block new orders. They
do not prove that maximum realized loss is bounded; gaps, fills, stop behavior
and provider failures remain real execution risks.

Emergency stop starts active on a new database. Explicit authenticated two-factor
resume is required before proposals can be created. Stop persists across restart
and cancels pending/approved proposals. It prevents future submissions; it does
not cancel an order already sent, forcibly liquidate positions or revoke remote
provider credentials.

The user must approve the exact persisted proposal. Proposals expire after five
minutes and approvals after one minute. When supplied, the model analysis start
timestamp must be within 120 seconds; the strategy close timestamp must be within
twice its configured lower timeframe (1, 5 or 15 minutes). Future timestamps beyond
two seconds are rejected. Submission freshly reads quote, account, positions and
provider trade economics, rechecks risk, confirms the approving session and
emergency state, and commits an atomic `submitting` claim **before** the broker
call. Concurrent requests therefore cannot send the same proposal twice. A
generation check also prevents different concurrent orders from reusing exposure
read before another submission. Costs and required margin cannot silently increase
beyond the approved values; changed contract economics require a new proposal. A
submitted non-final order blocks further submissions pending reconciliation.

The broker is called once with a stable client/idempotency reference. A timeout,
cancellation, unknown response or purported success without a provider reference
becomes `unknown`. A restart preserves `submitting`/`unknown`; neither is retried
automatically. Broker-side idempotency differs by provider and is not assumed to
guarantee exactly-once execution. Reconcile actual account/order history before
resolving an uncertain result. `Gateway.reconcile` reads the connected adapter's
account and history and accepts only one matching client reference, instrument,
side, provider reference, event timestamp and verified fill quantity/price.
Missing, duplicate, unsourced or incomplete events keep the order blocked. The
adapter must expose normalized provider events; otherwise reconciliation remains
unavailable. This build does not expose a manual API that can declare an uncertain
order filled without provider evidence. No live transactions
were submitted during engineering validation.

Gateway audit records form an HMAC-linked sequence. Modified existing records
are detected and block execution. This is local tamper evidence, not an external
immutable ledger: a privileged attacker with the local key can rewrite records,
and truncating a valid suffix is not detected without an independently retained
anchor. Use off-host protected audit export before production deployment.

## Verified boundaries and outstanding production checks

The offline suite includes 14 authentication/vault tests and 25 gateway tests.
It verifies password rules, stored secret encryption, TOTP enrollment/replay,
session expiry/revocation/restart, rate-limit persistence, unavailable-key
failure, unanimous votes, user approval, stale/future/nonfinite prices,
quantity/stop/margin/cost/currency/exposure boundaries, account/price changes,
observed-loss guards, emergency stop, concurrent duplicate submission, uncertain
network outcomes, read-only provider reconciliation, restart preservation, and
proposal/audit tamper rejection.

These use temporary databases and explicitly labeled software mocks. They do
not establish Windows ACL enforcement, broker authentication, live fills,
provider fees, wallet transaction correctness, resistance to a compromised local
administrator, or future strategy profitability. Verified provider economics,
production account permissions, Windows endpoint testing, broker reconciliation,
independent security review and credentialed end-to-end validation remain
deployment gates. See `INTEGRATIONS.md` and the final engineering report for the
actual provider verification results.
