# Signals feed and diagnostics repair — 21.1.1

Baseline: `bd100feb18a0009bbbbd71b559d3b2c50273ffe5` (21.1.0), retained in
`backup/pre-signal-feed-bd100fe` and the immutable 21.1.0 Windows/iOS releases.
The matching release verification JSON identifies this repair's exact commit,
native artifacts, checksums and actual test outcomes.

## Reported observations and verified causes

The owner reported `quote_validation / timestamp_invalid` for `#ALGOUSDr` and
`#AIB` under the explicit `hfm_server_eu_legacy_v1` interpretation. These reports
do not include the raw native time fields. They establish invalid timestamps,
not a measured UTC offset or proof that the owner's PC clock is wrong.

Source inspection and isolated native-shaped fixtures established these defects:

- Every withheld candidate, including ordinary absence of a setup, populated
  the same global error field. A single rejected instrument therefore produced
  a persistent whole-scanner warning even while the cursor advanced.
- Quote and both candle reads started together. A rejected quote could leave
  unneeded history work active while scanning moved to another instrument.
- Discovery did not use explicit provider disabled/close-only metadata.
- Falsy malformed `time_msc` values could incorrectly select the seconds-field
  fallback. Valid numeric zero and an absent legacy attribute need a different
  treatment from `False`, `None`, strings or containers.
- Desktop/mobile diagnostics presented repeated raw JSON instead of a readable
  summary. Literal pasted HTML entities/SVG text were not reproduced in source
  or rendered empty states; no unsafe entity-decoding workaround was added.

An exact-zero native tick reproduces the old timestamp rejection. The owner's
actual raw tick remains unverified: the repair handles that condition without
asserting that every reported invalid timestamp was a zero tick.

## Implemented behavior

After selecting the exact symbol, quote/snapshot reads retry only absent or
exact-zero native event clocks: at most three reads, with 100 ms and 250 ms waits.
The adapter preserves the dedicated single SDK thread and existing connection
ownership. It does not reinitialize the terminal for an empty tick. If no event
arrives, `MT5_MARKET_DATA_UNAVAILABLE` explains the availability problem; it does
not suggest changing the clock profile or invent a receipt-timed quote.

Malformed, stale and future observations still fail their normal validation.
An actual numeric zero in `time_msc`, or an absent legacy attribute, can use the
real SDK seconds field. Other malformed values cannot. Safe diagnostics expose
numeric native time fields, receipt time, read count and empty/missing state;
strings, secrets, arbitrary SDK rows and invalid numerics are excluded.

Scout validates a fresh quote before starting either history request. Once
history begins, a failed/cancelled request cancels and drains the scanner-owned
peer task. Already dispatched native or shared cached HTTP work remains governed
by existing shielding, inflight guards and timeouts; native calls are not
force-killed.

Only explicit numeric broker `trade_mode=0` (disabled) or `3` (close-only) is
excluded from new-entry discovery. Unknown, hidden and unselected symbols are
not guessed unavailable. Exclusion counts and sourced reasons remain visible;
old catalog caches are refreshed under the new metadata contract.

Candidate omissions now use `scout.last_candidate`. Worker and AI-provider
failures retain `last_error` and actionable diagnostics, including a specialist
provider error after Scout itself succeeded. Old stored candidate errors are
reclassified for presentation without deleting diagnostic history. Both clients
group repetitions, show instrument/time/reason/remediation, and retain original
records under expandable Technical details. Polling preserves open disclosures.

Seven genuine approvals, immutable signal evidence, expiry, account/risk checks
and no-order boundaries are unchanged. No database migration, research reset,
credential export or financial transaction is part of this repair.

## Install and verify on the owner's terminal

1. Pause Scout, quit VILLAINTRADE, and retain a complete protected backup of the
   selected workspace, matching `master.key` and original Research30 journal.
2. Install the matching 21.1.1 Windows artifact over the existing application;
   keep its data path and saved broker/clock settings. The iPhone build is
   21.1.1/build 26 and requires valid owner signing.
3. Keep the intended HFM terminal connected. In MT5 Market Watch inspect the
   exact instrument, including suffix, and whether it actually has quotes.
4. Run Check feed, then resume Scout. A single unavailable contract should be a
   withheld candidate; coverage/cursor should continue to other instruments.
5. If a supported instrument still has no usable event, expand Technical details
   and inspect `sdk_tick_time`, `sdk_tick_time_msc`, `tick_state`, read count and
   selected policy. Do not replace timestamps or switch policy to silence a
   missing-tick failure. Remove private account details before sharing diagnostics.

Software tests cover all three retry outcomes, strict malformed/future/stale
rejection, cancellation, source/clock preservation, filtered catalog accounting,
candidate/provider recovery and both interfaces. The complete regression and
native build reports distinguish controlled fixtures from genuine compilation,
installation and provider checks. Actual HFM feed availability on the owner's
PC, live AI acceptance and physical iPhone behavior remain separate verification.
