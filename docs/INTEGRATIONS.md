# Provider integrations and actual verification

This build implements network adapters against the providers' documented API
families. Offline contract tests do **not** verify broker authentication, trading
permission, provider entitlement, accepted live orders, or profitability.

| Provider | Implemented path | Actual verification in this build |
|---|---|---|
| OANDA | Official v20 live REST account summary, positions, pricing, completed candles, instrument specs, protected MARKET orders, transaction history | HTTP contract tests using `httpx.MockTransport`; no live account credentials supplied |
| MetaTrader 5 | Official `MetaTrader5` Windows terminal package: account_info, positions_get, symbol_info_tick, copy_rates_from_pos, symbol_info, order_calc_margin, order_send, history_deals_get | Terminal API contract tests using an injected fake terminal; Windows/terminal authentication unavailable in Linux |
| HFM | MT5 terminal configured with the user's actual HFM login/server using the official terminal connection | No account, server, entitlement or terminal verified; HFM is not represented as a fictional REST API |
| MetaTrader 4 | Unsupported in this build | There is no equivalent official retail MT4 Python interface. A broker-authorized licensed bridge/EA with an independently reviewed permission and signing boundary is required; no fabricated MT4 endpoint is supplied |
| Phantom / Solana | Existing browser extension connection preserved; public-key-only Solana RPC `getBalance` and mint metadata | Public-key balance verified live by root plus offline RPC contracts. No private keys, recovery phrases, wallet signing or on-chain orders accepted by the new adapters |
| Kraken | Official public Ticker and OHLC for pairs such as `SOLUSD` | Public ticker/5m OHLCV verified live by root plus offline contracts; read-only, no exchange execution integration or credentials |
| GeckoTerminal | Solana token pools, trending/search discovery, pool snapshot and completed pool OHLCV | Wrapped-SOL pool snapshot verified live by root; offline contracts and candle validation; read-only. No executable route, bid/ask, token safety certification or authoritative last-trade timestamp is inferred |

## Official documentation references

- OANDA REST v20: <https://developer.oanda.com/rest-live-v20/introduction/>
- OANDA order endpoint: <https://developer.oanda.com/rest-live-v20/order-ep/>
- OANDA instrument schema: <https://developer.oanda.com/rest-live-v20/primitives-df/>
- MetaTrader5 Python integration: <https://www.mql5.com/en/docs/python_metatrader5>
- MetaTrader5 order_send: <https://www.mql5.com/en/docs/python_metatrader5/mt5ordersend_py>
- Phantom injected provider: <https://docs.phantom.com/solana/establishing-a-connection>
- Solana getBalance: <https://solana.com/docs/rpc/http/getbalance>
- Kraken public OHLC: <https://docs.kraken.com/api/docs/rest-api/get-ohlc-data/>
- GeckoTerminal API: <https://apiguide.geckoterminal.com/>

Initial documentation/public-feed HTTP attempts were denied by the execution
sandbox. Root later obtained network capability and successfully verified the
actual application adapters against Kraken SOLUSD ticker and 5m OHLCV,
GeckoTerminal wrapped-SOL mint-to-pool snapshot, and Solana public-key-only
getBalance. See `docs/PUBLIC_FEED_VERIFICATION.json` for timestamps, source
responses and authentic historical data. Broker authentication, account-specific
entitlements and accepted live orders remain unverified without credentials and
a Windows terminal. Public feed success does not verify a trading edge.

## Execution boundaries

The application-level execution gateway is mandatory. Provider adapters are
internal transport components; they do not constitute user approval themselves.
The gateway supplies an immutable approved order and a unique client identifier.
No adapter retries a submission after a timeout or server ambiguity. Such outcomes
raise `ExecutionUnknown` and require broker-history reconciliation. Read-only
requests retry at most three times with bounded delay; no redirects are followed.

OANDA orders use FOK MARKET orders with both stop-loss and take-profit-on-fill.
They carry an official `priceBound` derived from the approved entry and bounded
slippage setting (default 20 bps, hard maximum 100 bps). A current quote outside
that bound is rejected before submission. MetaTrader uses broker protective stops
and bounded deviation relative to the approved entry; invalid volume steps/minimums are rejected. Terminal market/exchange execution modes that can ignore deviation are rejected because this adapter cannot enforce a hard approved price bound there. This includes many real broker configurations, requiring an alternative broker-supported protected-order path before live release. MT5 client
identifiers must fit the terminal's 31-character comment field to avoid silently
truncated reconciliation identities.

**Live execution is currently blocked by unavailable authoritative pretrade cost
evidence.** MT5's retail Python API does not expose a reliable account-specific
pretrade commission schedule. OANDA instrument commission metadata alone does not
prove complete account commissions, financing and currency conversions. Both
`preflight` methods return `costs_verified=False` and `expected_cost=None`; the
strict gateway refuses such orders. This is deliberate, visible enforcement,
not evidence that order placement has been verified. Do not set those fields true
without independent, account-specific verification and review.

Position risk remains unverified when protective-stop and currency-conversion
information cannot be reconciled. Adapter account snapshots set
`positions_verified=False` and `open_risk_amount=None`; the runtime/gateway may
only replace those after actual position reconciliation. No zero exposure is
invented from unknown position data.

Provider fill profit, commission and swap components remain source facts. Histories
set `pnl_verified=False` / `costs_verified=False` while complete financing,
conversion and fee attribution are unavailable. They do not fabricate verified
net PnL, cash-flow-adjusted drawdown, performance or a trading edge.

## Market semantics

- FX/gold data require a supported, authenticated broker and provider-specific
  symbol (`EUR_USD`/`XAU_USD` at OANDA; actual terminal symbol at MT5).
- Crypto accepts a Solana base-token mint, `pool:<Solana pool address>`, or a
  Kraken pair such as `SOLUSD`. Token-to-pool lookup checks that the queried mint
  is the pool **base** token so it never displays the quote token's base price.
- Snapshot price sources without an authoritative event timestamp return
  `timestamp=None`, `timestamp_verified=False`, `executable=False`. A local
  `observed_at` is receipt time and is never substituted as market event time.
- Broker quotes include their provider timestamp and finite ordered bid/ask;
  future timestamps and crossed quotes are rejected. The execution path rejects
  stale ticks. Completed OHLCV only is returned, in strictly increasing order,
  with finite positive price geometry and nonnegative volume.
- Kraken's latest unfinished OHLC bar and GeckoTerminal's current unfinished bar
  are excluded using interval completion time. GeckoTerminal 30m aggregation is
  unavailable and fails clearly; supported intervals are 1m,5m,15m,1h,4h,1d.
- Solana mint authority/freeze metadata is a narrow source observation, not proof
  of sellability, liquidity, absence of malicious code, or token safety.

## Offline validation

`python -m pytest tests/test_final_brokers.py -q` passed **22 tests**. The suite
uses mocks throughout; it sent no financial transaction. MT5 calls run against an
injected fake terminal; its `asyncio.to_thread` dispatch is also replaced inline
in the mocked terminal tests because executor thread teardown hung in the Linux sandbox.
Actual Windows terminal dispatch, authentication and account synchronization
remain unverified. See the overall engineering report for subsequent totals and
integration checks.
