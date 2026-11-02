# Intelligent council / compact decision workspace

The Intelligent Council is integrated into the canonical VILLAINTRADE backend and unified Agents workspace. This document describes its behavior; build, provider and device verification are recorded separately in [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md). The supplied reconstructed Council source was reconciled with verified main rather than installed as a second overlay; see [CINEMATIC_BASELINE_VERIFICATION.md](CINEMATIC_BASELINE_VERIFICATION.md).

## Interaction

Open the unified AI Agents workspace. Address the council to analyze the selected instrument, an explicit broker symbol, or one Solana mint/pool. Initial assessments are isolated from peer views. Echo reviews the independent board. Targeted objections/questions are delivered to the appropriate specialist; sourced replies return to the challenger, who must acknowledge a material resolution. Foxtrot synthesizes the recorded discussion. Agreement is not manufactured and disagreement is not required.

A trade-analysis request produces one compact asset + verdict card. Why? loads the authenticated persisted explanation, support, objections, blockers, six positions, observations and explicit communications. These are actual application messages, not a model's private chain-of-thought. Coin statistics and the transcript are collapsed, not deleted. A card is not an order control. Expired results are marked STALE rather than left looking actionable.

A direct agent question uses one specialist call. An ordinary council question uses Foxtrot once. Role and asset-scoped prior findings/conversation are timestamped and explicitly labelled historical opinions, not current evidence. The six specialists use the configured provider/model with different responsibilities; they are not six independent model architectures and do not have claimed consciousness.

## Integration and boundaries

- Runtime.discuss uses the new Council instead of sequential research essays.
- AgentNetwork.analyze retains its six-vote API, but obtains independent assessments, review, actual exchanges and synthesis before returning compatible votes.
- Existing strategy, risk, account-identity, refreshed-candle/quote checks, unanimity requirements, emergency stop and approval gateway remain in place. No new order-submission tool exists.
- Paper simulations remain explicitly paper. They need not already have a proven live edge; this is an experiment, not a claim that it will make money. Research BUY requires verified evidence/risk and supplied established-edge evidence; missing prerequisites produce WAIT. A model alone cannot set those deterministic fields.
- A slow discussion can outlive its quote: that yields WAIT/stale rather than relabelling an old quote as fresh. If a read-only evidence refresh materially changes the snapshot, a new analysis is required; votes are not silently transferred.
- Existing read-only providers resolve quotes, completed candle summaries and supported Solana authority observations. No arbitrary user URLs or unrestricted model tools are executed. Holder distribution, sellability, complete order-book coverage and an asset safety audit are NOT fabricated when unavailable.
- The older native iPhone client receives one explicitly tagged compatibility projection of the actual result through its existing agent_message contract. No extra model call or duplicate desktop reply is generated. Its native layout/Why drawer is not replaced by this desktop source update; shared backend reasoning and existing mobile access are retained.

## Budgets and provider handling

Defaults: at most 12 HTTP attempts, 24,000 estimated/settled tokens, 100 seconds, two targeted-review rounds, concurrency two. A completed all-council analysis without questions normally uses eight logical calls: six isolated assessments, Echo review, Foxtrot synthesis. Direct questions use one. Retries consume the same budget; a shared provider lock/quota may serialize requests. Existing per-account request/token limits and cooldowns remain authoritative. A council budget is not permission to exceed them.

Authenticated GET /api/final/council/limits returns limits. PUT at the same path accepts max_calls (7–24), max_tokens (4,000–96,000), max_seconds (20–180), max_rounds (0–3), concurrency (1–3); it requires fresh authentication and enrolled 2FA where enabled. Unknown fields and invalid/bool values are rejected. Seven calls cannot complete the normal eight-call review, so choosing that cap intentionally yields an incomplete result. No credentials are stored in this configuration. Defaults are suitable for bounded testing, not a claim about your provider's available quota.

Groq GPT-OSS strict schemas use required fields and additionalProperties:false; local reference/value checks remain mandatory. Different schemas cover ordinary answers, initial/revised assessments and synthesis. Failed/truncated/malformed outputs use bounded retry and preserve provider diagnostics. Missing specialists remain unavailable. A valid schema does not prove that free-text inference is factually correct. Observation values are checked against source references; semantic factuality and improved trading performance are not guaranteed.

Official capability reference checked 2026-11-01:
https://console.groq.com/docs/structured-outputs

## Canonical build and rollback

Use the complete current source and its locked dependencies. From the project root on Windows, run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build-Windows.ps1
```

This runs the complete Windows pipeline, including backend tests, dependency audits, native sidecar/desktop acceptance and packaging. A successful source-level Council test is not evidence that this pipeline or a live provider test passed. Install only an artifact with successful acceptance evidence for its actual commit. The old separate Council-overlay installer is not part of this release and must not be reapplied over the integrated source.

Before upgrading, fully Quit the app and privately preserve the entire backend-data folder, its encryption key and any separately configured Research30 journal. Install under the same Windows account without resetting setup. Keep real-money execution disabled. [CINEMATIC_ROLLBACK.md](CINEMATIC_ROLLBACK.md) gives source checkpoint identities and the data-preserving rollback procedure.

## Verification scope

Use [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md) for current commands, counts, artifact identities and limitations. Model/API failure tests use explicit synthetic fixtures and HTTP mock transport; they do not prove live Groq access or a profitable strategy. Genuine provider acceptance requires the configured account/model to return validated responses and cited evidence.

The inherited `COUNCIL_DECISION_BROWSER_ACCEPTANCE.json` records the earlier reconstructed overlay's browser checks, including its Python bridge and WebSocket stub. It is historical evidence, not a native Windows/iPhone test or proof that the redesigned release passed. Current browser and native results must be associated with their own commit and test report. No UI redesign grants permission to submit a real broker order.
