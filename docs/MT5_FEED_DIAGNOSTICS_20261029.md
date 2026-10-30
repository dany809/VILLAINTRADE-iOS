> Historical report for the prior diagnostic release. The subsequent explicit HFM market-time option and chart repair are documented in [HFM_MARKET_CLOCK_AND_CHART_20261030.md](HFM_MARKET_CLOCK_AND_CHART_20261030.md). UTC remains the default.

# MT5 feed rejection investigation — 29 October 2026

The installed21.0.0 release returned403 instrument names successfully. The owner
then reported `PROVIDER_DATA_INVALID` for both quote and5-minute candles, first
for `#Baidu` and then for the exact `EURUSD` symbol. Catalog discovery does not
establish a usable live feed. No owner account or native terminal is available
in this engineering environment.

## Confirmed defects and scoped repairs

- The Forex desk offered the entire MT5 catalog, including stock CFDs. Suggestions
  now use the broker's base/quote currencies and calculation metadata, retaining
  exact suffixes and legitimate FX CFD contracts. Unknown classification is
  omitted rather than inferred from arbitrary symbol text. OANDA uses its
  official CURRENCY classification. Gold and crypto behavior is retained.
- Different validation failures were reduced to one generic public error.
  Check feed now preserves fixed, safe reason/field identifiers and the
  quote/candle validation stage. Future timestamps include the provider epoch,
  backend epoch and their measured difference. No raw SDK exception, credentials,
  account identifiers or complete provider rows are exposed.
- Missing tick/rate fields, invalid numeric values, crossed prices, impossible
  candle geometry and duplicate/unordered candles remain rejected. The existing
  five-second future tolerance and15-second live quote freshness limit are
  unchanged. No timestamp is shifted, relabeled, or replaced by receipt time.
- Instrument counts now explicitly say `Loaded N ... instrument suggestions`.

## Evidence and limits

The new tests exercise the actual MT5 adapter and its dedicated native worker
using official-shaped namedtuple ticks and NumPy structured candle arrays.
Normal values pass without changing their prices/timestamps. Injecting a7200-second
future offset reproduces both reported generic failures on the previous source;
the repaired diagnostics identify `timestamp_in_future` and the exact measured
offset while continuing to reject the data. This is controlled fixture evidence,
**not evidence that the owner's HFM server has that offset**.

Tests cover positive cases, invalid fields, stale quotes, future timestamps,
OHLC geometry, chronology, incomplete current candles, credential-safe errors,
desktop/mobile authenticated routes and catalog filtering. Native Windows CI
must pass separately before an installer is offered as tested. Existing iOS
source, private databases, encryption keys and Research30 history are untouched.
Real-money execution remains disabled and no transaction is used for verification.

Local verification: complete backend/research suites996 passed, one Windows-only
ACL test skipped on Linux, one existing Starlette test-client deprecation warning
(64.17seconds). Both new suites total62 passed, including28 SDK/validation/API
cases and34 catalog cases. Independent review reran all62 and found no blocker.
JavaScript syntax and whitespace checks passed. Local tests used actual NumPy2.3.5;
the Windows workflow separately uses its pinned native dependency. These results
do not substitute for native packaging or an owner terminal test.

## Owner verification after installing the corresponding tested build

1. Retain the original selected workspace and matching key. Confirm the new
   source/build identity in Desktop settings; a changed source ZIP alone cannot
   update the installed frozen backend.
2. Attach the intended signed-in terminal, select the exact EURUSD instrument,
   and run Check feed. If timestamps are ahead, inspect the numeric provider and
   backend clocks; verify Windows automatic time and Sync now. Do not assume the
   broker timezone or disable validation.
3. If the backend clock is correct or another reason appears, provide only the
   sanitized Check feed result and installed build ID. Further repair depends on
   those actual observations; a guessed timezone correction is not authorized.
4. Quote and candle success, plus appropriate source/timestamps, are required
   before calling the real feed operational. Until then owner HFM acceptance
   remains incomplete and no claim that this patch fixes the underlying EURUSD
   data rejection is made.
