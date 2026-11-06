# Signal Scout — 21.1.1

See the [21.1.1 feed repair report](SIGNALS_FEED_REPAIR.md) for missing-tick
handling, explicit broker exclusions and scoped diagnostics. The publication
rules below are unchanged.

Signal Scout is a seventh specialist alongside the original six-agent Intelligent
Council. It discovers candidates; it cannot create broker orders, paper fills or
execution proposals. The original six-agent execution contracts and V11 renderer
remain unchanged. Live execution stays locked.

## Use it

1. Connect the intended broker using the existing read-only account controls.
   Forex, gold and stocks need its actual instrument catalog, synchronized account,
   contract metadata, quotes and historical candles. Public crypto uses supported
   USD pairs or verified Solana pool/base-token identities.
2. Configure your AI provider in Security and run Test AI Provider. All seven
   approvals require genuine structured provider responses. Missing credentials,
   inaccessible models, quota exhaustion or invalid responses produce diagnostics
   and abstention, never invented signals.
3. Open **Signals** (desktop) or **More → Signals** (iPhone). On desktop, choose
   markets, 1m/5m/15m confirmation timeframe, batch size, interval and universe limit.
   **Scan now** requests one batch; **Start Scout** enables recurring batches;
   **Pause** cancels its worker. These controls never enable trading.
4. Inspect coverage and blocked-candidate diagnostics. Coverage means the available
   supported catalog, not every instrument in the world. The default is four
   instruments per batch, every 60 seconds, up to 500 discovered instruments.
   A persisted cursor rotates through the catalog. At most one candidate starts
   AI review in each batch; rejected reviews consume that allowance too.
5. Published cards show direction, entry/stop/target, modeled costs and net
   reward/risk, provider, timeframe and expiry. Expand **Why** for the seven actual
   recorded votes and their evidence. Desktop also links the preserved council
   discussion. The mobile journal and configured notification feed reflect the
   real publication event; OS push delivery still requires its existing setup.
6. **View on chart** loads the exact symbol and timeframe. Approved levels are
   read-only overlays, separate from your editable drawings. Studies, zoom and
   saved drawings are retained. Changing account, market, symbol or relevant
   settings clears or invalidates incompatible overlays. Expired records remain
   available as explicitly historical research.

The backend scans while the computer is awake and running. The phone does not
host MT5 or research workers. Closing a Signals tab suppresses its UI polling,
not an explicitly enabled backend scanner. Enabled/paused state survives restart;
an interrupted one-shot scan does not silently become continuous scanning.

## Publication contract

The pipeline uses real provider observations and completed higher/lower timeframe
candles with the existing measurable liquidity-sweep strategy. It then performs
read-only paper-ledger risk evaluation, a separate Scout model assessment, the
six-role council's assessments/review/synthesis, fresh market and contract reads,
and a final risk/context check under a database write reservation.

Publication requires seven distinct genuine-model approvals, a completed BUY
council decision, no unresolved objections, the exact reviewed snapshot, unchanged
setup/account/provider/clock/settings and unexpired approval. Short trade setups
retain their sell direction; BUY in the council protocol means approval of the
proposed setup, not an instruction to reverse a sell setup. No confidence number
is represented as a measured probability of profit.

Current event prices must be within the existing 15-second freshness limit and
at most two seconds in the future. Approval expiry is also bounded by the
council's source-evidence expiry. Slow inference, inactive markets or data changes
can therefore withhold a signal even when some agents approved. Publication does
not extend an expired approval or change timestamps to manufacture freshness.

Record, deduplication key, chronological index and chained publication audit event
commit together. Identical approved setups are not republished. Database history
is retained; no Research30, settings, keys or account tables are reset or migrated.
Read APIs require an authenticated session and recheck it after threaded reads.
Mobile writes reuse the existing idempotency and state-conflict boundary.

## Data and accounting limits

- Crypto public ticker retrieval times remain unverified. Scout uses a separate
  recent-trade endpoint: Kraken's actual trade time, or GeckoTerminal's actual
  block timestamp and price for the verified base token. Pool reserve metadata
  carries its own source/retrieval time, not an invented trade-event timestamp.
- A recent trade is an observation, not an executable bid/ask or guaranteed fill.
  Explicit paper spread/commission/slippage assumptions determine modeled costs.
- Risk is checked against the isolated, clearly simulated paper ledger. No live
  account capital is reserved or approved. Current position valuations, exposure,
  daily loss, drawdown, leverage, quantity and contract constraints remain binding.
- USD economics must be established. Unsupported quote-to-USD conversion blocks
  evaluation. Missing broker contract details are not replaced by spot defaults.
- Existing public-crypto paper positions with only retrieval-timed marks cannot
  establish fresh risk capacity. Their history is preserved and the scan explains
  the rejection; it does not relabel those observations as verified events.
- Candle-based structure and liquidity proxies are the existing strategy's
  approximations. Neither unanimous AI agreement nor a passing simulation proves
  profitability. The seven roles share provider infrastructure and evidence.
- The older manual six-agent Start Monitoring API still accepts crypto, forex
  and gold. Stock signals use Scout's independent all-market scanner and can be
  inspected on either chart; they do not widen that execution-adjacent API.

## Verification scope

Regression tests use isolated stores and explicitly synthetic provider/model
fixtures to exercise unanimity, dissent, missing/corrupt votes, stale evidence,
context changes, duplicate prevention, recovery, cost/risk checks, authentication,
worker cancellation, responsive UI and protected chart interactions. No actual
financial transactions are used in validation.

An actual unauthenticated Kraken SOL/USD trade observation was accepted during
development; an actual GeckoTerminal observation was rejected as stale. These
are market-data checks, not a real seven-agent approval or trading performance
result. Actual configured AI quota/model acceptance and HFM on the owner's PC
remain separate checks. Native builds, source commit, exact counts and hashes
belong to the matching generated release verification reports, not a filename.

See [build, installation and rollback instructions](SIGNALS_BUILD_DELIVERY.md).

Historical 21.1.0 integration verification before native packaging: 1,436 backend tests
passed with two Windows-only skips on Linux; 50 desktop and 96 mobile tests
passed; 82 combined desktop browser checks, 16 mobile browser checks and 324
release rejection tests passed. Both npm audits reported zero vulnerabilities.
The first full run exposed a test timestamp captured at collection that expired
during the suite; it was corrected to use invocation time and the full suite was
rerun. Browser integration also exposed a reset selector defect and a fixture
navigation/render race, both repaired without relaxing acceptance assertions.
These counts are software evidence, not native installer or real AI acceptance.
