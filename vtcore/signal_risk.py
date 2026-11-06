"""Read-only, cost-aware signal evaluation against the isolated paper ledger.

This module cannot submit orders, create proposals, enable paper trading or mark
positions. A passed preview is an informational paper-evaluation risk assessment,
not live broker readiness or a reservation of account capacity.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import time

from .paper import PaperEngine, PaperError


class SignalRiskError(ValueError):
    """A safe, actionable signal risk rejection, containing no account identity."""


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _number(value, label, *, zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or (value < 0 if zero else value <= 0):
        raise SignalRiskError('Verified ' + label + ' is required')
    return float(value)


def _observation(quote, market, symbol):
    if market not in ('crypto', 'forex', 'gold', 'stocks') or not isinstance(symbol, str) or not symbol.strip():
        raise SignalRiskError('Unknown signal market or instrument')
    if not isinstance(quote, dict) or quote.get('timestamp_verified') is not True:
        raise SignalRiskError('A verified provider event timestamp is required; retrieval time is insufficient')
    if quote.get('symbol') != symbol or quote.get('market', market) != market:
        raise SignalRiskError('Signal observation belongs to another instrument or market')
    stamp = _number(quote.get('timestamp'), 'provider timestamp')
    if not -2 <= time.time() - stamp <= 15:
        raise SignalRiskError('Signal provider observation is stale or in the future')
    try:
        return PaperEngine._observation(quote, market, symbol)
    except PaperError as exc:
        raise SignalRiskError(str(exc)) from None


def _instrument(spec, market):
    if spec is None:
        if market != 'crypto':
            raise SignalRiskError('Verified instrument contract economics are required')
        spec = {}
    if not isinstance(spec, dict):
        raise SignalRiskError('Verified instrument contract economics are required')
    required = {'unit_size', 'unit_step', 'min_units', 'quote_currency'}
    if market != 'crypto' and not required <= spec.keys():
        raise SignalRiskError('Verified instrument contract economics are incomplete')
    result = {key: spec[key] for key in (*sorted(required), 'max_units', 'source') if key in spec}
    if result.get('quote_currency', 'USD') != 'USD':
        raise SignalRiskError('Verified quote-to-USD conversion is unavailable for this paper evaluation')
    for key in ('unit_size', 'unit_step', 'min_units', 'max_units'):
        if key in result and result[key] is not None:
            _number(result[key], 'instrument ' + key)
    if result.get('max_units') is not None and result['max_units'] < result.get('min_units', 0):
        raise SignalRiskError('Instrument quantity bounds are inconsistent')
    return result


def _snapshot(runtime, market):
    """Read config, equity, positions and private account binding in one snapshot."""
    paper = runtime.paper
    with paper.db() as db:
        db.execute('BEGIN')
        config = json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
        ledger = dict(db.execute('SELECT * FROM final_paper_account WHERE id=1').fetchone())
        rows = [dict(row) for row in db.execute("SELECT * FROM final_paper_positions WHERE state='open' ORDER BY id")]
        def stored(key, default=None):
            row = db.execute('SELECT value FROM final_state WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default
        broker_account = stored('account') or {}
        provider = stored('connected_provider')
    config = paper._configuration(config, {})
    broker = runtime.broker
    if market != 'crypto' and broker is None:
        raise SignalRiskError('Connect a supported broker before evaluating this instrument')
    if broker is not None:
        if (not isinstance(broker_account, dict) or not broker_account.get('account_id') or
                not broker_account.get('source') or not broker_account.get('currency') or
                getattr(runtime, 'account_error', None)):
            raise SignalRiskError('Broker account identity is unavailable; synchronize the account')
        stamp = _number(broker_account.get('timestamp'), 'account timestamp')
        if not -2 <= time.time() - stamp <= 30 or broker_account.get('stale'):
            raise SignalRiskError('Broker account observation is stale')
    account_identity = {key: broker_account.get(key) for key in ('account_id', 'source', 'currency')}
    binding = {'provider': provider, 'broker_present': broker is not None,
               'account_scope': _digest(account_identity), 'paper_config': _digest(config)}
    positions = []
    equity = _number(ledger['cash'], 'paper cash')
    for row in rows:
        order = json.loads(row.pop('order_json'))
        if not isinstance(order, dict) or order.get('side') not in ('buy', 'sell'):
            raise SignalRiskError('An existing paper position has invalid accounting')
        units = _number(row['units'], 'position size')
        unit = _number(order.get('unit_size', 1), 'position contract size')
        entry = _number(row['entry'], 'position entry')
        mark = _number(row['mark'], 'position valuation')
        equity += (1 if order['side'] == 'buy' else -1) * (mark - entry) * units * unit
        positions.append({**row, 'order': order})
    _number(equity, 'paper equity')
    peak = max(_number(ledger['peak'], 'paper peak equity'), equity)
    today = time.strftime('%Y-%m-%d', time.gmtime(time.time()))
    # Match the ledger's first-observed-day convention without writing a day
    # rollover or claiming a market observation at an unobserved midnight.
    day_start = equity if ledger['day'] != today else _number(ledger['day_equity'], 'paper daily baseline')
    return {'config': config, 'ledger': ledger, 'equity': equity, 'peak': peak,
            'day_start': day_start, 'positions': positions, 'binding': binding,
            'broker_object': id(broker) if broker is not None else None}


def _health(runtime):
    status = runtime.gateway.status()
    if status.get('emergency_engaged'):
        raise SignalRiskError('An explicit emergency stop blocks signal publication')
    if status.get('system_fault') or status.get('audit_integrity') is not True or runtime.store.verify_journal() is not True:
        raise SignalRiskError('Audit integrity or unresolved execution state blocks signal publication')


def _check(runtime, order, quote, snapshot, instrument):
    """Validate the immutable approved order and current worst-case risk; no fill."""
    market, symbol = order['market'], order['symbol']
    observation = _observation(quote, market, symbol)
    cfg = snapshot['config']
    if order.get('source') != observation['source']:
        raise SignalRiskError('Signal provider source changed; new approval is required')
    prepared_observation = order.get('prepared_observation') or {}
    if PaperEngine.timestamp_policy(prepared_observation) != PaperEngine.timestamp_policy(observation):
        raise SignalRiskError('Signal timestamp interpretation changed; new approval is required')
    if observation['timestamp'] < prepared_observation.get('timestamp', 0):
        raise SignalRiskError('Signal observation precedes the approved observation')
    assumptions = {key: cfg[key] for key in ('fee_bps', 'spread_bps', 'slippage_bps')}
    if order.get('cost_assumptions') != assumptions:
        raise SignalRiskError('Signal cost assumptions changed; new approval is required')
    try:
        bid, ask = runtime.paper._prices(quote, cfg)
    except PaperError as exc:
        raise SignalRiskError(str(exc)) from None
    side = order.get('side')
    if side not in ('buy', 'sell'):
        raise SignalRiskError('Signal direction is invalid')
    direction = 1 if side == 'buy' else -1
    entry = _number(order.get('entry'), 'approved entry')
    stop = _number(order.get('stop_loss'), 'approved stop')
    target = _number(order.get('take_profit'), 'approved target')
    units = _number(order.get('units'), 'approved size')
    unit = _number(order.get('unit_size'), 'approved contract size')
    if not (stop < entry < target if side == 'buy' else target < entry < stop):
        raise SignalRiskError('Signal stop and target do not surround the approved entry')
    limits = order.get('instrument_limits') or {}
    step = _number(limits.get('unit_step'), 'quantity increment')
    minimum = _number(limits.get('min_units'), 'minimum quantity')
    expected_limits = {'unit_step': instrument.get('unit_step', .000001),
                       'min_units': instrument.get('min_units', instrument.get('unit_step', .000001)),
                       'max_units': instrument.get('max_units')}
    if unit != instrument.get('unit_size', 1) or limits != expected_limits:
        raise SignalRiskError('Signal contract economics differ from the verified instrument')
    maximum = limits.get('max_units')
    if maximum is not None:
        maximum = _number(maximum, 'maximum quantity')
    if units < minimum or maximum is not None and units > maximum + step * 1e-8 or abs(units / step - round(units / step)) > 1e-7:
        raise SignalRiskError('Signal size is outside instrument bounds')
    market_entry = ask if side == 'buy' else bid
    liquidation = bid if side == 'buy' else ask
    if not (stop < market_entry < target and stop < liquidation < target if side == 'buy'
            else target < market_entry < stop and target < liquidation < stop):
        raise SignalRiskError('Signal stop or target has already been reached by observed prices')
    if abs(entry - market_entry) / entry * 10000 > max(20, cfg['slippage_bps'] * 2):
        raise SignalRiskError('Signal price moved beyond the approved slippage allowance')
    risk_per_unit, reward_per_unit = runtime.paper._economics(entry, stop, target, side, unit, cfg)
    risk_amount = risk_per_unit * units
    if abs(risk_amount - _number(order.get('risk_amount'), 'approved risk')) > max(.000001, risk_amount * .000001):
        raise SignalRiskError('Signal risk arithmetic does not match its approved levels')
    if abs(reward_per_unit / risk_per_unit - _number(order.get('net_rr'), 'approved net reward/risk')) > 1e-7:
        raise SignalRiskError('Signal reward/risk arithmetic is inconsistent')
    current_entry = market_entry * (1 + direction * cfg['slippage_bps'] / 10000)
    current_risk, current_reward = runtime.paper._economics(current_entry, stop, target, side, unit, cfg)
    _number(current_risk, 'current modeled stop risk')
    if min(reward_per_unit / risk_per_unit, current_reward / current_risk) < cfg['min_rr']:
        raise SignalRiskError('Signal net reward/risk is below the configured minimum')
    risk = max(risk_amount, current_risk * units)
    equity, positions = snapshot['equity'], snapshot['positions']
    if equity <= snapshot['day_start'] * (1 - cfg['max_daily_loss']):
        raise SignalRiskError('Paper daily loss limit blocks this signal')
    if equity <= snapshot['peak'] * (1 - cfg['max_drawdown']):
        raise SignalRiskError('Paper drawdown limit blocks this signal')
    if len(positions) >= cfg['max_positions']:
        raise SignalRiskError('Paper position limit blocks this signal')
    open_risk = 0.0
    market_risk = 0.0
    notional = 0.0
    for p in positions:
        existing = p['order']
        last = existing.get('last_observation') or {}
        if runtime.paper._valuation_state(existing) != 'current' or last.get('timestamp_kind') != 'provider_event':
            raise SignalRiskError('Existing paper position valuation is stale or unverified')
        amount = _number(existing.get('risk_amount'), 'existing position risk')
        open_risk += amount
        if existing.get('market') == market:
            market_risk += amount
        notional += p['mark'] * p['units'] * existing.get('unit_size', 1)
        if existing.get('market') == market and runtime.paper._symbol_identity(existing.get('symbol')) == runtime.paper._symbol_identity(symbol):
            if existing.get('source') != observation['source']:
                raise SignalRiskError('Existing instrument exposure uses another provider source')
            prior = existing.get('fill_observation') or existing.get('prepared_observation') or {}
            if runtime.paper.timestamp_policy(prior) != runtime.paper.timestamp_policy(observation):
                raise SignalRiskError('Existing instrument exposure uses another timestamp interpretation')
    if risk > equity * cfg['risk_fraction'] * 1.00000001:
        raise SignalRiskError('Signal stop risk exceeds the paper position budget')
    if open_risk + risk > equity * cfg['max_total_risk']:
        raise SignalRiskError('Signal would exceed the paper total-exposure limit')
    if market_risk + risk > equity * cfg['max_correlated_risk']:
        raise SignalRiskError('Signal would exceed the paper same-market exposure limit')
    current_notional = max(entry, current_entry) * units * unit
    if notional + current_notional > equity * cfg['max_leverage'] * 1.000001:
        raise SignalRiskError('Signal would exceed the paper notional-leverage limit')
    stopped = stop * (1 - direction * cfg['slippage_bps'] / 10000)
    # A conservative stop-path modeled cost, not a verified broker commission.
    fees = (entry + stopped) * units * unit * cfg['fee_bps'] / 10000
    slippage = (market_entry + stop) * units * unit * cfg['slippage_bps'] / 10000
    spread = (ask - bid) * units * unit
    return {'passed': True, 'basis': 'isolated-paper-ledger', 'costs_modeled': True,
            'risk_amount': risk_amount, 'current_risk_amount': current_risk * units,
            'risk_fraction': risk / equity, 'pre_cost_rr': abs(target - entry) / abs(entry - stop),
            'net_rr': reward_per_unit / risk_per_unit,
            'current_net_rr': current_reward / current_risk, 'expected_cost': fees + slippage + spread,
            'cost_breakdown': {'modeled_round_trip_fees_at_stop': fees, 'modeled_adverse_slippage': slippage,
                               'observed_or_modeled_spread': spread},
            'open_risk': open_risk, 'same_market_open_risk': market_risk,
            'observed_at': time.time(), 'observation': observation,
            'limitations': ['Read-only paper-evaluation risk preview; no capital is reserved and no order was placed.',
                           'Fees and slippage are configured simulation assumptions, not verified broker commissions.',
                           'Same-market exposure is a conservative grouping, not measured statistical correlation.',
                           'Publication does not establish profitability or live execution readiness.']}


def _public(snapshot, order, risk):
    return {'order': copy.deepcopy(order),
            'account': {'source': 'isolated-paper-ledger', 'currency': 'USD', 'simulated': True,
                        'balance': snapshot['ledger']['cash'], 'equity': snapshot['equity']},
            'positions': [{'symbol': p['order'].get('symbol'), 'market': p['order'].get('market'),
                           'side': p['order'].get('side'), 'units': p['units'], 'risk_amount': p['order']['risk_amount'],
                           'valuation_state': 'current'} for p in snapshot['positions']],
            'risk_limits': dict(snapshot['config']), 'risk': risk,
            'scope_hash': _digest(snapshot['binding']),
            '_binding': snapshot['binding'], '_broker_object': snapshot['broker_object']}


def prepare_signal(runtime, strategy, quote, market, symbol, spec=None):
    """Prepare a candidate against current paper capacity without changing it."""
    _health(runtime)
    _observation(quote, market, symbol)
    instrument = _instrument(spec, market)
    if not isinstance(strategy, dict) or strategy.get('valid') is not True or not strategy.get('setup_id'):
        raise SignalRiskError('A measured, qualifying strategy setup is required')
    try:
        order = runtime.paper.prepare(strategy, quote, market, symbol, instrument)
        snapshot = _snapshot(runtime, market)
        risk = _check(runtime, order, quote, snapshot, instrument)
    except PaperError as exc:
        raise SignalRiskError(str(exc)) from None
    result = _public(snapshot, order, risk)
    result['_instrument'] = instrument
    result['_order_fingerprint'] = _digest(order)
    return result


def validate_signal(runtime, prepared, fresh_quote, spec=None):
    """Recheck the same approved levels; never replace them with a new order."""
    _health(runtime)
    if not isinstance(prepared, dict) or not isinstance(prepared.get('order'), dict):
        raise SignalRiskError('Prepared signal evidence is missing')
    order = prepared['order']
    if _digest(order) != prepared.get('_order_fingerprint'):
        raise SignalRiskError('Prepared signal levels or economics changed after assessment')
    instrument = _instrument(spec, order['market'])
    if instrument != prepared.get('_instrument'):
        raise SignalRiskError('Instrument economics changed; new approval is required')
    try:
        snapshot = _snapshot(runtime, order['market'])
        if snapshot['binding'] != prepared.get('_binding') or snapshot['broker_object'] != prepared.get('_broker_object'):
            raise SignalRiskError('Account, connection or paper configuration changed; new approval is required')
        risk = _check(runtime, order, fresh_quote, snapshot, instrument)
    except PaperError as exc:
        raise SignalRiskError(str(exc)) from None
    result = _public(snapshot, order, risk)
    result.update(_instrument=instrument, _order_fingerprint=prepared['_order_fingerprint'])
    return result
