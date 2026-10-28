# Historical strategy research

`vtcore.backtest.backtest(candles, config=None)` evaluates the custom liquidity-sweep strategy implemented in `vtcore.strategy`. It is historical research: all balances, position quantities and fills in this report are hypothetical units and assumptions. These outputs must never be displayed as live executions or verified account performance.

Each candle is an object containing numeric UNIX opening timestamp, open, high, low, close and nonnegative volume. Candles must be chronological, finite and internally consistent. The engine accepts 100–50,000 candles with a uniform cadence. Missing candles are rejected; no prices are interpolated. The minimum required history also depends on the higher timeframe factor and strategy lookback.

The default higher timeframe combines five lower candles into UTC-epoch-aligned buckets. Only complete buckets are used. Signals see preceding fully closed lower candles and higher candles whose closing time is no later than the proposed fill time. A signal fills at the next lower candle opening price, adjusted adversely for half the assumed spread and all assumed slippage.

The default chronological split uses the first 70% for diagnostic training and the remaining 30% as a held-out period. The same fixed strategy settings are used in both periods; this module performs no optimization. The held-out period may use earlier candles as indicator history, never their future outcomes. Each fold begins with independent hypothetical capital. Open positions are cost-adjusted and liquidated at its final close, preventing positions or capital from crossing the split.

Sizing uses equity risk divided by the estimated loss to an adversely filled stop, including entry/exit fees. A notional leverage cap also applies. If the next opening price is already beyond the proposal stop or target, the setup is skipped. A gap through an existing stop fills at the worse opening price. When the same candle touches both stop and target, the stop executes first. Open positions are marked to close with estimated exit costs for drawdown calculation. Only one position exists at a time.

Configuration keys:

| Key | Default | Meaning |
|---|---:|---|
| `higher_factor` | 5 | Number of lower candles per higher candle, integer 2–60 |
| `train_fraction` | 0.7 | Chronological diagnostic training fraction, 0.5–0.9 |
| `initial_equity_units` | 10000 | Hypothetical units independently allocated per fold |
| `risk_fraction` | 0.005 | Risk budget as fraction of equity, maximum 0.02 |
| `max_leverage` | 1 | Maximum position notional / equity, maximum 10 |
| `spread_bps` | 2 | Full spread assumption, split on entry and exit |
| `fee_bps` | 2 | Per-side fee on notional |
| `slippage_bps` | 2 | Per-side adverse slippage |
| `max_holding_bars` | 120 | Exit at close after this number of lower candles |
| `strategy` | `{}` | Custom-strategy configuration documented in STRATEGY.md |

All cost values are user-adjustable assumptions and require calibration to the intended instrument, broker, session and order size. The report includes a SHA-256 of canonical input candles, raw trades, net expectancy, net R multiples, win rate, profit factor and maximum marked drawdown. The optional 95% mean-R interval is a simple normal approximation that can fail for small, dependent, selected or nonstationary trade samples.

No dataset is independently authenticated by this function. OHLCV does not establish executable liquidity or intrabar order, and the model excludes financing, overnight swaps, token transfer taxes, MEV, market impact, partial fills and broker-specific margin behavior. A profitable historical result does not establish an edge. The report deliberately returns `edge_established: false`: independent source verification, adequate unseen samples, robustness analysis and broker-specific execution validation remain necessary.

Automated tests use clearly labeled synthetic engineering fixtures and mocked strategy signals to verify chronology, cost arithmetic, short/long fills, gap handling, same-candle ambiguity, data rejection, fold isolation and aggregation boundaries. They are engineering evidence, never market-performance evidence.
