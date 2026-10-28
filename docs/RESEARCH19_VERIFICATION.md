# Research30 integration verification — VILLAINTRADE 19.2

This adds the uploaded V19.1 Research30 addon to the newest integrated application. It does not install into or modify an external Stage18 project. The supplied archive and directive are preserved under `backups/research19-inputs/`; previous source and reports remain backed up. The original V11 renderer, current War Room, vendored full Plotly chart, broker adapter, Forex/Gold, custom strategy, paper ledger and authentication/2FA remain in this release.

## Original study and data preservation

The manager requires an existing, initialized READ_ONLY journal with exactly these boundaries:

| Boundary | Authoritative UTC |
|---|---|
| Original start | `2026-10-20T16:54:23Z` |
| Scheduled completion | `2026-11-19T16:54:23Z` |

The default Windows path resolves through LOCALAPPDATA to `VILLAINTRADE\Research30\study.sqlite`. The owner may select another existing path in Research30. Missing, corrupt, unrelated or mismatched journals are refused; no new study, reset, date extension or fabricated backfill is attempted. The original user's database was **not uploaded**, so its actual contents, migration and resumed collection have not been verified here.

Before addon migration, the manager holds the shared OS collector lock, checks integrity/metadata, fingerprints all four original core tables, creates a unique SQLite backup, verifies backup integrity and core fingerprints, adds separate research19 tables, and verifies the original core fingerprints remain unchanged. Original observations and their legacy HOLD execution field are preserved. The optional Windows helper additionally checks the complete schema and all-table backup contents, including custom tables and binary values. SQL, fingerprint and manager backup work have time budgets. Cancellation retains ownership until a bounded writing worker finishes. Native PowerShell/ACL behavior remains unverified.

Only the integrated manager owns collection. Its lock is shared with the supplied old observer's run loop; this release disables standalone CLI writer commands. **Stop external old copies and their manual one-shot writers first.** No operating-system lock can constrain arbitrary older code that ignores it. The helper and launcher never start a competing observer.

## Collection and recovery

The earlier age filter could permanently retire all candidates after 27 hours. The addon rotates old and never-priced cohorts rather than abandoning them, and reserves sample capacity for unpriced candidates. This is a confirmed source defect; the exact reason for the user's original October 21 failure cannot be established without that machine's logs/database.

Collection uses bounded async reads, per-read timeout, limited transient retry/backoff, numeric/date Retry-After handling, access/rate-denial suppression and at most two validated GeckoTerminal fallback lookups per scan. A fallback must match the requested Solana base token and pool identity. Duplicate observation buckets retain the exact original saved baseline. Provider timestamps are not invented: public snapshot receipt time is distinguished from a verified market-event timestamp.

The integrated lifecycle persists the selected journal, enabled flag, checkpoint, heartbeat, scan results, valid-quote status and recorded gaps. A live heartbeat is separate from a recent quote. Stale/malformed checkpoints, no valid quotes and missing journals produce degraded states. A watchdog attempts recovery of an enabled failed collector, while pause explicitly disables recovery. Wall-clock scheduling detects sleep jumps; restart/wake resumes bounded work and records gaps. The application cannot collect while the PC sleeps, is powered off or lacks network access. It stops at the original scheduled end. No long-duration/native-Windows uptime claim is made.

Historical replay uses bounded atomic batches with an append-ID checkpoint and validity ledger. It advances over corrupt/preclassified rows, handles later backdated inserts and tails beyond 100,000 rows, and persists causal sample counts without using later timestamps. The manager continues unfinished passes. Existing thesis JSON and original observations are preserved. Reconstructed labels are explicitly retrospective and excluded from prospective outcomes. A replay error is visible in the checkpoint/audit and is not silently replaced with invented labels.

## Theses and six-agent integration

Rule assessments expose STRONG THESIS, DEVELOPING THESIS, INSUFFICIENT EVIDENCE or BROKEN THESIS, measured features, a growth hypothesis, risks, missing domains and invalidation conditions. Thin liquidity or meme volatility alone is not a broken thesis. Defaults have explicit numerical criteria; they are research heuristics, not validated predictors.

The existing six specialist model calls share real persisted evidence and bounded preceding findings. They produce structured research classifications and disclose disagreement. These opinions persist in a separate AI ledger and flow to War Room/agent cards. The UI distinguishes deterministic feature lenses, verified/provider-reported observations and model opinions. Missing credentials, quota or invalid responses remain unavailable; no model output is invented. Six mocked calls verify the protocol, but no authenticated private-provider inference was run here.

Research evidence is included in the existing strategy/model context. Saved prices render as sampled observation points in the professional chart, not manufactured candles. Users can compare theses, inspect evidence, request a council assessment and add a strategy scan. Opt-in paper scanning may follow at most two fresh strong candidates; stale automatic entries are removed while manual entries remain. The actual custom strategy, six execution votes and independent paper risk checks still gate simulated entry. A research label does not authorize a trade. Real-money execution remains disabled.

## Performance and evidence limits

The outcome engine measures matched sampled returns at 1h, 6h, 24h and 7d, pending/missing/pool-changed observations, sampled favorable/adverse excursions, positive-return outcome rates and false-positive/missing-data bounds. It anchors labels to the exact persisted baseline observation/price/time/pool and excludes retrospective reconstructions from prospective accuracy. Sparse observations do not reveal intraperiod extrema. A positive sampled token return is never called realized trading profit.

Research-linked simulated closed trades retain thesis attribution and net PnL after configured spread, fees and slippage assumptions, separately from token returns, historical backtests and broker PnL. Simulated execution does not model depth, partial fills, financing, unobserved intrabar movement or reliable liquidation of thin pools. The paper attribution panel summarizes its displayed bounded subset, not an asserted complete original study history.

The available discovery universe is promotion/profile biased. Never-priced and unavailable assets are retained in coverage/missingness rather than treated as wins or zero returns. Pool changes are not silently combined. Survivor selection, incomplete provider history, sparse sampling and unobserved liquidity still prevent unbiased performance conclusions. Organic social attention, community/holder growth, accumulation, smart-money identity, catalysts, market-cap potential and executable impact lack authorized data sources; they stay unknown. Creator-controlled descriptions/links are promotional leads, not verified traction.

## Exact validation and deliverable evidence

| Validation | Result and scope |
|---|---|
| Current unit/integration/API suites plus supplied addon tests | **323 passed**, zero failed/skipped; one upstream Starlette TestClient deprecation warning. `research19-full-tests.txt/xml`. |
| Preserved legacy suites | **270 passed**, zero failed/skipped; same upstream warning. `research19-legacy-tests.txt/xml`. |
| Browser against real isolated backend | **26 checks passed**, no uncaught JavaScript errors. Includes auth/2FA, all existing workspaces, actual Kraken chart and honest missing-journal Research30 state. `research19-browser.txt`, `UI_E2E_REPORT.json`. |
| Actual Research30 public adapters | **2 passed**: discovery returned 45 Solana listings and wrapped-SOL quote returned source/pool/receipt time. `RESEARCH19_LIVE_FEED_CHECK.json`; no study opened. |
| Other actual public adapters | Four recorded checks: Kraken ticker/candles, Gecko pool and Solana public-address balance. `PUBLIC_FEED_VERIFICATION.json`. |
| Final side-by-side upgrade | **323 passed**, custom source unchanged, original journal not accessed, live execution disabled. `RESEARCH19_STAGING_CHECK.json`. |
| Clean archive | **593 passed**, zero failed/skipped; 26 browser checks, zero page errors. `research19-packaged-tests.txt/xml`. See `RESEARCH19_STAGING_CHECK.json`, staging and packaged-test logs, `PACKAGE_VERIFICATION.json` for completed final counts, CRC, manifest and preservation results. |
| Static/dependencies | Python compile, edited JavaScript syntax and pip dependency consistency passed. V11 hash remains identical to original. |
| Native Windows, original study and private services | **Unverified**: no Windows executor, original journal, broker session or model credentials supplied. No actual order submitted. |

Migration, ownership, pause/start cancellation, missing/stalled feeds, duplicate baseline, sleep-clock recovery, restart/persistence, six structured research calls, continued replay and research-to-strategy-to-six-mocked-votes-to-paper-entry/exit/cost/PnL/restart are covered using isolated SQLite files, fixture observations and mocked provider/model transports. The workflow test fails if a live submission API is called. These are software checks, not live account authentication or trading evidence.

Initial interrupted environment/test attempts and review failures were repaired and followed by passing runs; an interrupted run is not counted as a pass. Real-service acceptance is restricted to the public reads above. Browser coverage is a smoke test, not exhaustive UI acceptance of every control with the original dataset.

## Continuation and blockers

See `RESEARCH19_WINDOWS.md` for exact commands. Extract separately, stop the existing backend and old observer gracefully, use the main upgrade helper, launch the printed current Start-Final path, authenticate and select/start the existing study from Research30. The optional helper performs a private verified backup first. Never extract over active customized source or delete a journal to clear an error.

Original-journal local acceptance, target Windows installation/sleep behavior, private model/broker authentication, authoritative live execution economics/reconciliation, unsupported connectors, premium evidence domains and independent security/stress review remain blockers. The genuine historical strategy diagnostic produced zero qualifying trades in both folds; neither the research heuristics nor engineering simulations establish a credible trading edge. No production certification or future profitability is claimed.
