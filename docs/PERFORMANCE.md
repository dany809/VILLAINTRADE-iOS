# Verified performance accounting

`vtcore.performance.compute_performance(history, account)` calculates only facts
whose provider provenance and accounting meaning are explicit. It does not make
network requests, place trades, create account balances or infer returns from a
chart. The integrated runtime persists provider history in SQLite and computes
this view from those records.

A realized record needs a stable provider event identifier (`event_id`,
`deal_id`, `transaction_id` or `id`), provider source, currency and actual event
timestamp. A `trade_id` alone is usable only for an explicitly labeled complete
closed-trade aggregate. Individual order IDs are not sufficient: multiple fill
events can belong to one order.

The accepted financial forms are:

1. `realized_pnl`, `fees`, `pnl_verified=true`, `costs_verified=true`. `fees` must
   be a nonnegative normalized total of actual applicable execution costs in
   the same currency; net is gross realized PnL minus those costs. Commission
   alone does not establish complete financing, swap, exchange or network fees.
2. `realized_net_pnl`, `net_pnl_verified=true`, meaning the provider has already
   reconciled all applicable costs. No second subtraction occurs. The generic
   `net_pnl` alias requires `pnl_type="realized"` to avoid mistaking unrealized
   values for closed results.

Exact duplicate provider event records count once. Conflicting values sharing an
event identifier block the total. Missing verification, unknown costs, malformed
values, foreign accounts, future timestamps and currency mismatches are excluded
with explicit reasons. Mixed currencies are never added without verified
conversion. A verified subset subtotal is returned per currency, while the main
total stays unavailable if candidate realized events are incomplete. Empty
history returns `null`, not a fictional zero-profit account.

The total covers the supplied provider event window. Even a fully verified
window does not establish lifetime account PnL, completeness beyond that history
window or a future trading edge. Order fill price/size and token price change
never substitute for closed-trade accounting. Current broker adapters deliberately
mark complete PnL/cost evidence unavailable where all financing and account fees
cannot be established.

Unrealized PnL is displayed separately only when an identified provider account
explicitly marks `unrealized_pnl_verified=true`, supplies its currency/source,
and has a fresh non-stale timestamp. Its basis is provider mark-to-market; unknown
future closing costs are not subtracted or invented.

Drawdown requires `equity_curve_verified=true`, an ordered provider equity curve,
`cashflows_verified=true` and an explicit complete cash-flow list (which may be
empty). For each nonzero deposit/withdrawal during the curve, the exact equity
immediately before that flow must be supplied as `equity_before` with
`equity_before_verified=true`. The function unitizes the portfolio at each
verified cash-flow valuation so deposits/withdrawals do not count as returns.
Sparse curve samples plus a cash-flow amount alone cannot establish its valuation
and therefore yield unavailable drawdown. This is distinct from the gateway's
conservative observed-equity emergency loss guard.

Sixteen offline accounting tests verify actual-cost subtraction, already-net
handling, deduplication/conflicts, unknown costs, mixed currencies, account
identity, malformed data, order-fill exclusions, verified unrealized marks,
equity drawdown and deposit-adjusted unitization. Exact output is recorded in
`performance-test-results.txt`. These are arithmetic and evidence-boundary tests,
not evidence of live account PnL or profitability.
