# MT5 clock compatibility retained by the cinematic baseline

This baseline reconciles the verified 99b0338 market-clock repair with the reconstructed terminal/Council source. The physical Windows installation is not accessible; no new real HFM or deal-history acceptance is claimed.

## Distinct selections

| Market setting | Connection `market_timestamp_basis` | Observation `timestamp_policy` | Boundary |
|---|---|---|---|
| `utc` | `utc` | `utc_v1` | Default, official Python SDK UTC contract |
| `hfm-server-calendar` | `hfm_server` | `hfm_server_calendar_v1` | Existing conservative profile; rejects entire last Sundays of March/October |
| `hfm-server-eu` | `hfm_server_eu` | `hfm_server_eu_legacy_v1` | Reconstructed terminal profile; assumes conventional 01:00 UTC EU switches, rejects ambiguous/nonexistent wall times; exact HFM transition hour remains unverified |

These HFM selections are deliberately distinct. No automatic offset guessing or silent alias conversion occurs. Existing calendar-profile settings retain their meaning. The terminal profile is an explicit compatibility choice, not newly verified broker behavior.

The original Wallet/Broker connection payload (`credentials.market_timestamp_basis`) and the terminal `/api/final/settings/mt5-time` GET/PUT routes both remain available. GET returns `allowed_market`, `allowed_history`, existing `allowed`, and `auto_detect:false`. The history setting remains independent (`utc` default or explicit `hfm-server-eu`). Market interpretation does not imply history interpretation.

Observations keep the released canonical fields `provider_timestamp_raw`, `timestamp_basis`, `timestamp_policy`, `timestamp_offset_seconds`. The terminal's `raw_provider_timestamp` alias is retained; `requested_timestamp_policy` carries its human-selectable setting name. The reconstructed tests previously used a request-name string in `timestamp_policy`; those assertions now verify the versioned canonical ID **and** the preserved request-name field. Validation coverage is retained.

## Persistence and safety

- Both existing storage shapes are read: encrypted broker connection configuration and account-specific `mt5_time_policies` keyed by verified SDK server/login identity.
- Startup rejects disagreement between the two saved selections rather than selecting one silently. A fresh authenticated connection or timestamp-setting operation can resolve a conflict explicitly.
- The settings operation requires fresh authentication and 2FA, repeats authorization after the account check, and retains measured-shift confirmation at the endpoint.
- Both control paths serialize with scanning and account changes. Monitoring, incompatible paper positions and unresolved orders prevent changing interpretation; rejected settings preserve the prior configuration and ledger.
- Reconnect preflight uses the existing verified account identity, never an unrelated account-map entry. An ambiguous target with active evidence requires explicit settings before replacement. Policy rejection cannot retire the active native SDK owner first.
- The last confirmed market and history selections persist independently across restart and disconnect. A verified legacy account map can supply missing state, but cannot override established selections. Repeated restoration of unchanged profiles remains permitted while monitoring is enabled.
- A successful settings operation updates the two configuration shapes consistently. Historical observations, paper rows, Research30 records and research reports are not rewritten. No database migration or key reset is introduced.
- An immutable active clock is captured before each asynchronous quote, candle or history read. A concurrent selection cannot mix policies within one returned batch.
- Paper and research provenance accept all three named profiles and reject unknown/mixed/inconsistent policy evidence. Legacy records with no provenance retain their prior UTC interpretation; their meaning is not inferred from a newly selected profile.
- Freshness, future-time, OHLC and chronology validation remain enforced. Forming candles are display-only and accessed through the chart route; strategy requests remain completed-only. Last-known quotes are explicitly non-executable.
- Stocks/CFDs remain catalog, chart and Council research features; the three-market paper/strategy execution boundary is unchanged.

## Verification

The initial merged targeted broker/paper/runtime/mode suites passed 385 tests. Independent review then identified three reconnect/history-restoration regressions: rejection after retiring an active SDK owner, loss of an explicit non-UTC history selection on monitored restart, and failure of repeated map-only history restoration. These defects were repaired and added to the regression suite. Follow-up review caught a preflight identity tuple ordering defect; the comparison now matches the SDK's `(login, server)` contract, canonicalizes numeric login forms and compares server names without case sensitivity.

Final available checks:

- Expanded broker, paper, runtime, modes, terminal and clock suites: **405 passed** in 13.73 seconds.
- Focused review probes, reconciliation and runtime-clock suite: **53 passed** in 5.11 seconds.
- Independent review rerun across its five external probes plus reconciliation, runtime clock and adapter suites: **166 passed** in 6.12 seconds; no remaining blocking findings.

These runs include unknown-target preflight, established-history protection, legacy encrypted configuration restoration, and explicit same-account reconnect using integer/string login and mixed-case server values.

Existing fake brokers were extended to expose the actual adapter's new policy properties; no assertions or safety checks were removed. Tests use isolated SDK-shaped fixtures and temporary databases. Real HFM terminal, historical-deal clock semantics and physical Windows state remain separate acceptance requirements. Live execution stays locked.
