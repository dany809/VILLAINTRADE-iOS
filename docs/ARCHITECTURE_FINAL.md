# Integrated runtime

The primary entry point is `final_app:app`. It serves the local desktop web UI and authenticated API on one origin, normally `http://127.0.0.1:8000`. A browser-hosted desktop workspace is provided; this is not a signed native Windows executable.

`vtcore.runtime.Runtime` coordinates a durable SQLite journal, account polling, watchlists, model agents, strategy evaluation and the execution gateway. One account connection supplies authorized information to all six roles. Background monitoring resumes when its persisted enabled flag is set. Trading permission never follows from that flag.

The six model roles make distinct, structured requests to an explicitly configured OpenAI, Groq or local Ollama model. They share bounded evidence, research memory and preceding findings. Missing credentials or invalid model responses produce logged abstentions, never fabricated votes. Alpha through Foxtrot retain the original visual identities. The backend role descriptions follow the final directive.

The live pipeline obtains closed candles and a sourced quote, evaluates the technical sequence, reads account/position evidence, checks provider economics, and gathers six votes. The technical setup is checked again after inference. Only unanimous approvals and deterministic risk checks can create a proposal. No public endpoint can supply fabricated agent approvals or construct executable proposals. Proposals are persisted with integrity protection and deduplication. A separate 2FA-authenticated user action approves the exact order. Execution is disabled by installation configuration unless explicitly enabled. The emergency stop starts active.

The execution gateway refreshes price, account, positions and economics, applies expiry, exposure, margin and observed-equity loss checks, and commits a submission claim before contacting a broker. An uncertain response or crash remains blocked until provider evidence resolves it. Software cannot make a network side effect and a local database transaction atomic; this conservative uncertainty state prevents automatic resubmission.

`vtcore.strategy` and `vtcore.backtest` implement measurable candle-based interpretations of the requested liquidity-sweep strategy. Order-flow patterns are OHLCV proxies. Original `structure_replay.py`, Research30, War Room, Solana research and all reports remain in the package. Original legacy simulation interfaces are archival source; the primary UI exposes monitoring, historical research and controlled live execution only. The original backend retains its mainnet-disable switch.

## Data and trust boundaries

- `final_*`: configuration, public evidence snapshots, research memory and operational journal.
- `auth_*`: password derivation, encrypted TOTP secret, hashed sessions, login attempts and encrypted credential records.
- `gate_*`: immutable proposals, approvals, submission states and integrity-protected execution events.
- A local encryption key lives beside runtime data. Protect the directory with operating-system permissions and back it up with the database. Encryption does not protect a compromised logged-in computer.
- Broker secrets and model API keys enter credential forms and the local vault. Agent context uses explicit public/account allowlists with defense-in-depth redaction.
- Phantom retains all private keys and signing. This build does not construct or submit Solana swaps.
- Market snapshots are distinct from execution-grade broker ticks. A snapshot without a verifiable provider trade timestamp cannot authorize an order.

HTTP authentication uses a bearer session in browser session storage. The API checks loopback peers, Host and Origin, restricts body size, omits rejected values from validation errors, and serves a restrictive content-security policy. Authenticated WebSockets receive the token in their first message rather than in a logged URL. The UI also polls state so it can recover without a permanent socket.

## Extending integrations

Broker adapters expose async account, positions, history, quote, candles, preflight and execute methods. A usable execution adapter must return verified contract units, currency conversion, costs and margin, plus an unambiguous broker reference. An adapter with missing economics may still monitor accounts and analyze markets but cannot execute. Never fill missing financial fields with zero or reinterpret a network timeout as rejection.

Production operation requires credentialed acceptance tests, actual Windows testing, complete provider economics and reconciliation, adequate authentic research, and a separate deployment/security assessment. This package does not certify those requirements as complete.
