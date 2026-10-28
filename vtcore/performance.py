"""Conservative performance calculations from explicitly verified provider facts.

No fill price, notional, token price movement or account balance is treated as
realized PnL. Unknown financing/commissions remain unknown. This module performs
no network I/O, sends no orders and changes no state.
"""
from __future__ import annotations

from collections import defaultdict
import math
import time


def _finite(value, positive=False):
    if isinstance(value, bool):
        raise ValueError('Boolean is not a financial amount.')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Financial amount is missing or invalid.') from None
    if not math.isfinite(number) or (positive and number <= 0):
        raise ValueError('Nonfinite or invalid financial amount.')
    return number


def _metadata(record, now):
    if not isinstance(record.get('source'), str) or not record['source'].strip():
        raise ValueError('Provider source missing.')
    currency = record.get('currency')
    if not isinstance(currency, str) or not currency or len(currency) > 16:
        raise ValueError('Currency missing.')
    timestamp = _finite(record.get('timestamp'), positive=True)
    if timestamp > now + 2:
        raise ValueError('Future financial timestamp.')
    return currency, timestamp


def _event_id(record):
    for field in ('event_id', 'deal_id', 'transaction_id', 'id'):
        value = record.get(field)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value):
            return str(value)
    if record.get('event_type') in ('closed_trade', 'trade_closed') and record.get('trade_id'):
        return str(record['trade_id'])
    raise ValueError('Stable provider event identifier missing.')


def _realized(record):
    """Return verified realized net value, never infer from a fill or commission."""
    if record.get('net_pnl_verified') is True:
        value = record.get('realized_net_pnl')
        if value is None and record.get('pnl_type') == 'realized':
            value = record.get('net_pnl')
        return _finite(value)
    if record.get('pnl_verified') is not True or record.get('costs_verified') is not True:
        raise ValueError('Realized PnL or complete actual costs are unverified.')
    gross = _finite(record.get('realized_pnl'))
    fees = _finite(record.get('fees'))
    if fees < 0 or record.get('fees_currency', record['currency']) != record['currency']:
        raise ValueError('Fees must be normalized total cost in the PnL currency.')
    return gross - fees


def _candidate(record):
    return any(key in record for key in ('realized_pnl', 'realized_net_pnl', 'net_pnl', 'net_pnl_verified', 'pnl_verified')) or record.get('event_type') in ('closed_trade', 'trade_closed')


def _drawdown(account, now):
    """Unitized equity drawdown with verified cash-flow valuations.

    Nonzero deposits/withdrawals need a verified equity_before at the cash-flow
    instant. Merely knowing an amount between sparse equity samples cannot
    establish the exact portfolio return at that instant.
    """
    if not account or account.get('equity_curve_verified') is not True or account.get('cashflows_verified') is not True:
        raise ValueError('Verified equity curve and complete cash-flow history are unavailable.')
    curve, flows = account.get('equity_curve'), account.get('cashflows')
    if not isinstance(curve, list) or len(curve) < 2 or not isinstance(flows, list):
        raise ValueError('At least two verified equity observations and an explicit cash-flow list are required.')
    currency = account.get('currency')
    if not currency:
        raise ValueError('Account currency missing.')
    rows, previous_time = [], -math.inf
    for row in curve:
        if not isinstance(row, dict):
            raise ValueError('Malformed equity observation.')
        normalized = dict(row)
        normalized.setdefault('currency', currency)
        normalized.setdefault('source', account.get('source'))
        row_currency, stamp = _metadata(normalized, now)
        if row_currency != currency or stamp <= previous_time:
            raise ValueError('Equity observations must be ordered and in account currency.')
        rows.append((stamp, _finite(row.get('equity'), positive=True)))
        previous_time = stamp
    cash = []
    for flow in flows:
        if not isinstance(flow, dict):
            raise ValueError('Malformed cash-flow event.')
        normalized = dict(flow)
        normalized.setdefault('currency', currency)
        normalized.setdefault('source', account.get('source'))
        flow_currency, stamp = _metadata(normalized, now)
        if flow_currency != currency:
            raise ValueError('Cash-flow currency is not account currency.')
        amount = _finite(flow.get('amount'))
        if not rows[0][0] < stamp <= rows[-1][0] or amount == 0:
            continue
        if flow.get('equity_before_verified') is not True:
            raise ValueError('A cash-flow valuation is unverified; exact adjusted drawdown is unavailable.')
        cash.append((stamp, amount, _finite(flow.get('equity_before'), positive=True)))
    cash.sort(key=lambda item: item[0])
    if any(cash[i][0] == cash[i-1][0] for i in range(1, len(cash))):
        raise ValueError('Simultaneous cash flows must be provider-normalized to one verified event.')
    shares, peak, maximum, flow_index = rows[0][1], 1.0, 0.0, 0
    for stamp, equity in rows[1:]:
        while flow_index < len(cash) and cash[flow_index][0] <= stamp:
            _, amount, equity_before = cash[flow_index]
            unit_value = equity_before / shares
            peak = max(peak, unit_value)
            maximum = max(maximum, (peak - unit_value) / peak)
            shares += amount / unit_value
            if shares <= 0 or equity_before + amount <= 0:
                raise ValueError('Cash flow exhausts the portfolio; return series requires a new baseline.')
            flow_index += 1
        unit_value = equity / shares
        peak = max(peak, unit_value)
        maximum = max(maximum, (peak - unit_value) / peak)
    return maximum


def compute_performance(history: list[dict], account: dict | None = None) -> dict:
    """Return known financial facts and explicit coverage gaps.

    ``realized_net_pnl`` covers only the supplied realized event window. It is
    unavailable if any candidate realized event has missing costs/verification,
    duplicate-ID conflicts, foreign accounts or mixed currencies. A verified
    subset subtotal is returned separately and never represented as complete
    account performance.
    """
    now = time.time()
    account = account if isinstance(account, dict) else None
    records = history if isinstance(history, list) else []
    totals, accepted, ignored, excluded, duplicates = defaultdict(list), {}, 0, [], 0
    candidates = 0
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            excluded.append({'index': index, 'reason': 'Malformed history record.'})
            continue
        if not _candidate(record):
            ignored += 1
            continue
        candidates += 1
        try:
            currency, stamp = _metadata(record, now)
            event_id = _event_id(record)
            net = _realized(record)
            if account and account.get('account_id') and record.get('account_id') and str(record['account_id']) != str(account['account_id']):
                raise ValueError('History event belongs to a different account.')
            key = (record['source'], event_id)
            fact = (currency, stamp, net)
            if key in accepted:
                duplicates += 1
                if accepted[key] != fact:
                    accepted[key] = None
                    raise ValueError('Conflicting financial facts share one provider event identifier.')
                continue
            accepted[key] = fact
        except (TypeError, ValueError, OverflowError, KeyError) as exc:
            # Messages contain metadata descriptions only, never record contents.
            excluded.append({'index': index, 'reason': str(exc)})
    for key, fact in accepted.items():
        if fact is not None:
            currency, _, net = fact
            totals[currency].append(net)
    by_currency = {}
    for currency, amounts in sorted(totals.items()):
        try:
            total = math.fsum(amounts)
            if not math.isfinite(total):
                raise OverflowError()
            by_currency[currency] = total
        except OverflowError:
            excluded.append({'index': None, 'reason': 'Financial aggregate exceeds finite calculation bounds.'})
    verified_count = sum(fact is not None for fact in accepted.values())
    currency = next(iter(by_currency)) if len(by_currency) == 1 else None
    if account and account.get('currency') and currency and account['currency'] != currency:
        excluded.append({'index': None, 'reason': 'Verified PnL currency differs from account currency; conversion unavailable.'})
    complete = bool(verified_count) and not excluded and len(by_currency) == 1
    realized = by_currency[currency] if complete else None
    unrealized = None
    if account and account.get('unrealized_pnl_verified') is True and not account.get('stale', False):
        try:
            _, stamp = _metadata(account, now)
            if now - stamp <= 30:
                unrealized = _finite(account.get('unrealized_pnl'))
        except (TypeError, ValueError, OverflowError):
            pass
    drawdown, drawdown_reason = None, None
    try:
        drawdown = _drawdown(account, now)
    except (TypeError, ValueError, OverflowError, KeyError) as exc:
        drawdown_reason = str(exc)
    if not verified_count:
        message = 'Verified realized net PnL is unavailable: complete provider PnL and actual cost evidence has not been supplied.'
    elif not complete:
        message = 'Only a verified subset is available; incomplete costs, conflicting events, account identity or mixed currencies prevent a total.'
    else:
        message = 'Verified net PnL for the supplied realized event window only; this does not establish lifetime account performance or a trading edge.'
    return {'realized_net_pnl': realized, 'unrealized_pnl': unrealized,
            'unrealized_pnl_basis': 'provider mark-to-market; complete closing costs are not inferred' if unrealized is not None else None,
            'drawdown': drawdown, 'drawdown_pct': drawdown * 100 if drawdown is not None else None,
            'drawdown_basis': 'cashflow-adjusted unitized verified equity curve' if drawdown is not None else None,
            'drawdown_unavailable_reason': drawdown_reason, 'currency': currency,
            'verified_net_pnl_by_currency': by_currency, 'verified_realized_events': verified_count,
            'candidate_realized_events': candidates, 'duplicate_records_ignored': duplicates,
            'non_pnl_records_ignored': ignored, 'excluded_records': excluded,
            'coverage_complete_for_supplied_realized_events': complete,
            'scope': 'supplied provider event window', 'message': message}
