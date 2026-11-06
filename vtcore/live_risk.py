"""Read-only broker-capital validation for live research and approved orders.

No paper balances, modeled fees, order submissions, ledger writes or risk-history
updates belong here. Provider preflight and account synchronization must establish
the evidence; missing economics remain a blocker, including on MT5 and OANDA.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import time
from decimal import Decimal, ROUND_FLOOR

from .mt5_time import MT5MarketClock, MT5TimeError
from .strategy import configuration

PERIODS = {'1m': 60, '5m': 300, '15m': 900}


class LiveRiskError(ValueError):
    def __init__(self, detail, code='LIVE_RISK_REJECTED', hint='Refresh verified account and market evidence before requesting a new assessment.'):
        super().__init__(detail)
        self.code, self.hint = code, hint

    def public(self):
        return {'code': self.code, 'detail': str(self), 'hint': self.hint}


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _number(value, name, zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or (value < 0 if zero else value <= 0):
        raise LiveRiskError('Verified ' + name + ' is unavailable', 'LIVE_EVIDENCE_INVALID')
    return float(value)


def _fresh(stamp, age, name):
    stamp = _number(stamp, name + ' timestamp')
    if not -2 <= time.time()-stamp <= age:
        raise LiveRiskError(name + ' is stale or future-dated', 'LIVE_EVIDENCE_STALE')
    return stamp


def _clock(quote):
    basis = quote.get('timestamp_basis', 'utc')
    try:
        clock = MT5MarketClock(basis)
        if quote.get('timestamp_policy', clock.policy) != clock.policy:
            raise MT5TimeError('timestamp_policy_invalid')
        if basis != 'utc' or 'provider_timestamp_raw' in quote or 'timestamp_offset_seconds' in quote:
            metadata = clock.metadata(quote.get('provider_timestamp_raw'), quote['timestamp'])
            offset = quote.get('timestamp_offset_seconds')
            if isinstance(offset, bool) or offset != metadata['timestamp_offset_seconds']:
                raise MT5TimeError('timestamp_normalization_mismatch')
        return {'timestamp_basis': basis, 'timestamp_policy': clock.policy}
    except (MT5TimeError, KeyError, TypeError):
        raise LiveRiskError('Quote timestamp interpretation is unverified', 'LIVE_CLOCK_UNVERIFIED') from None


def _quote(quote, market, symbol, source):
    if (not isinstance(quote, dict) or quote.get('timestamp_verified') is not True
            or quote.get('executable') is not True):
        raise LiveRiskError('A fresh executable broker quote is required', 'LIVE_QUOTE_UNVERIFIED')
    if quote.get('symbol') != symbol or quote.get('market') != market or quote.get('source') != source:
        raise LiveRiskError('Quote instrument, market or account provider differs', 'LIVE_SOURCE_MISMATCH')
    stamp = _fresh(quote.get('timestamp'), 15, 'Broker quote')
    bid, ask = _number(quote.get('bid'), 'bid'), _number(quote.get('ask'), 'ask')
    if ask < bid:
        raise LiveRiskError('Broker quote is crossed', 'LIVE_QUOTE_UNVERIFIED')
    return {'source': source, 'market': market, 'symbol': symbol, 'timestamp': stamp,
            'bid': bid, 'ask': ask, **_clock(quote),
            **{key: quote[key] for key in ('provider_timestamp_raw', 'timestamp_offset_seconds', 'provider_symbol') if key in quote}}


def _health(runtime):
    health = runtime.gateway.status()
    if health.get('emergency_engaged'):
        raise LiveRiskError('An explicit emergency stop is engaged', 'LIVE_EMERGENCY_STOP')
    if health.get('system_fault') or health.get('audit_integrity') is not True or not runtime.store.verify_journal():
        raise LiveRiskError('Audit or reconciliation requires attention', 'LIVE_AUDIT_BLOCKED')


def _snapshot(runtime, market, timeframe):
    if market not in ('crypto', 'forex', 'gold', 'stocks') or not isinstance(timeframe, str) or timeframe not in PERIODS:
        raise LiveRiskError('Unsupported market or strategy timeframe', 'LIVE_CONTEXT_INVALID')
    broker = runtime.broker
    if broker is None or getattr(runtime, 'account_error', None):
        raise LiveRiskError('A verified broker account is required', 'LIVE_ACCOUNT_UNAVAILABLE')
    with runtime.store.db() as db:
        db.execute('BEGIN')
        def get(key, default=None):
            row = db.execute('SELECT value FROM final_state WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default
        account, positions = get('account'), get('positions')
        provider, saved_strategy = get('connected_provider'), get('strategy', {})
        saved_clock = [get('mt5_market_timestamp_basis'), get('mt5_history_time_policy')]
        if (not isinstance(account, dict) or not account.get('account_id') or not account.get('source')
                or not account.get('currency') or not provider or account.get('stale')):
            raise LiveRiskError('Verified broker identity and account currency are required', 'LIVE_ACCOUNT_UNAVAILABLE')
        _fresh(account.get('timestamp'), 30, 'Broker account')
        try:
            identity = _hash(list(runtime.gateway._account_identity(account)))
        except (ValueError, TypeError):
            raise LiveRiskError('Broker account scope is invalid', 'LIVE_ACCOUNT_CHANGED') from None
        try:
            row = db.execute('SELECT * FROM gate_account_equity WHERE identity=?', (identity,)).fetchone()
            history = dict(row) if row else None
        except Exception:
            raise LiveRiskError('Observed account risk history is unavailable', 'LIVE_EQUITY_HISTORY_UNAVAILABLE') from None
    if getattr(broker, 'source', account['source']) != account['source']:
        raise LiveRiskError('Account provider differs from the active broker', 'LIVE_SOURCE_MISMATCH')
    private_identity = getattr(broker, '_account_identity', None)
    if private_identity is not None and str(private_identity[0]) != str(account['account_id']):
        raise LiveRiskError('Terminal account identity changed', 'LIVE_ACCOUNT_CHANGED')
    if hasattr(broker, 'account_id') and str(broker.account_id) != str(account['account_id']):
        raise LiveRiskError('Broker account identity changed', 'LIVE_ACCOUNT_CHANGED')
    scope = account.get('account_scope')
    if scope is not None:
        if not isinstance(scope, str) or len(scope) != 64 or any(c not in '0123456789abcdef' for c in scope):
            raise LiveRiskError('Broker account scope is invalid', 'LIVE_ACCOUNT_CHANGED')
    else:
        scope = _hash([provider, account['source'], str(account['account_id']), account['currency'], private_identity])
    if not isinstance(positions, list) or account.get('positions_verified') is not True:
        raise LiveRiskError('Verified open-position risk is required', 'LIVE_POSITION_RISK_UNVERIFIED')
    equity = _number(account.get('equity'), 'account equity')
    _number(account.get('balance'), 'account balance', zero=True)
    margin = _number(account.get('free_margin', account.get('available_margin')), 'available margin', zero=True)
    exposure, notional, public_positions = 0., 0., []
    for position in positions:
        if not isinstance(position, dict) or position.get('risk_verified') is not True or position.get('source') != account['source']:
            raise LiveRiskError('Existing position risk or source is unverified', 'LIVE_POSITION_RISK_UNVERIFIED')
        _fresh(position.get('timestamp'), 30, 'Existing position')
        if position.get('currency') != account['currency'] or position.get('notional_verified') is not True:
            raise LiveRiskError('Existing position account-currency notional is unverified', 'LIVE_POSITION_RISK_UNVERIFIED')
        if position.get('account_scope') is not None and position['account_scope'] != scope:
            raise LiveRiskError('Position belongs to another account', 'LIVE_ACCOUNT_CHANGED')
        if position.get('account_id') is not None and str(position['account_id']) != str(account['account_id']):
            raise LiveRiskError('Position belongs to another account', 'LIVE_ACCOUNT_CHANGED')
        risk = _number(position.get('risk_amount'), 'existing position risk', zero=True)
        value = _number(position.get('notional_account'), 'existing position notional', zero=True)
        exposure += risk
        notional += value
        public_positions.append({k: position.get(k) for k in ('symbol', 'side', 'units', 'risk_amount',
            'currency', 'notional_account', 'source', 'timestamp', 'risk_verified', 'notional_verified')})
    declared = _number(account.get('open_risk_amount'), 'account open risk', zero=True)
    if abs(declared-exposure) > max(1e-7, exposure*1e-7):
        raise LiveRiskError('Account and position exposure snapshots disagree', 'LIVE_POSITION_RISK_UNVERIFIED')
    if history is None or history.get('day') != time.strftime('%Y-%m-%d', time.gmtime(time.time())):
        raise LiveRiskError('Current observed account equity history is required', 'LIVE_EQUITY_HISTORY_UNAVAILABLE',
                            'Synchronize broker account risk monitoring. No historical daily baseline is invented.')
    _fresh(history.get('observed'), 30, 'Account risk history')
    peak = max(equity, _number(history.get('peak'), 'observed peak equity'))
    baseline = _number(history.get('day_start'), 'observed daily equity baseline')
    cfg = configuration({**saved_strategy, 'market': market, 'higher_interval_seconds': 3600,
                         'lower_interval_seconds': PERIODS[timeframe]})
    limits = copy.deepcopy(runtime.gateway.limits)
    binding = {'account_scope': scope, 'provider': provider, 'strategy': _hash(cfg), 'limits': _hash(limits),
               'timeframe': timeframe, 'market': market, 'broker_object': id(broker),
               'terminal_identity': _hash(private_identity),
               'clock_configuration': _hash(saved_clock+[getattr(broker, 'market_timestamp_basis', None),
                                                          getattr(broker, 'history_time_policy', None)])}
    return {'binding': binding, 'account_scope': scope, 'account': account, 'positions': public_positions,
            'equity': equity, 'free_margin': margin, 'open_risk': exposure, 'open_notional': notional,
            'drawdown': max(0., (peak-equity)/peak), 'daily_loss': max(0., (baseline-equity)/baseline),
            'strategy': cfg, 'limits': limits, 'broker': broker}


def _instrument(spec, snapshot, symbol):
    if not isinstance(spec, dict):
        raise LiveRiskError('Verified broker contract metadata is required', 'LIVE_INSTRUMENT_UNVERIFIED')
    _fresh(spec.get('timestamp'), 30, 'Instrument metadata')
    if spec.get('source') != snapshot['account']['source'] or spec.get('account_currency') != snapshot['account']['currency']:
        raise LiveRiskError('Instrument account/source differs', 'LIVE_SOURCE_MISMATCH')
    if not spec.get('quote_currency'):
        raise LiveRiskError('Instrument quote currency is unverified', 'LIVE_INSTRUMENT_UNVERIFIED')
    stable = {key: spec[key] for key in ('provider_symbol', 'unit_size', 'unit_step', 'min_units', 'max_units',
               'quote_currency', 'account_currency', 'source', 'digits', 'point', 'execution_mode', 'filling_mode',
               'margin_rate', 'trade_mode') if key in spec}
    for key in ('unit_size', 'unit_step', 'min_units', 'max_units'):
        _number(stable.get(key), 'instrument ' + key)
    if stable['min_units'] > stable['max_units']:
        raise LiveRiskError('Instrument quantity range is invalid', 'LIVE_INSTRUMENT_UNVERIFIED')
    if 'provider_symbol' in stable and (not isinstance(stable['provider_symbol'], str) or not stable['provider_symbol']):
        raise LiveRiskError('Instrument mapping is unverified', 'LIVE_INSTRUMENT_UNVERIFIED')
    return stable


def _conversion(economics, snapshot, instrument):
    if instrument['quote_currency'] == snapshot['account']['currency']:
        if _number(economics.get('quote_to_account_rate', 1.), 'same-currency conversion') != 1.:
            raise LiveRiskError('Same-currency conversion is inconsistent', 'LIVE_CONVERSION_UNVERIFIED')
        return 1.
    conversion = economics.get('conversion_quote')
    if (not isinstance(conversion, dict) or conversion.get('timestamp_verified') is not True
            or not conversion.get('source') or conversion.get('from_currency') != instrument['quote_currency']
            or conversion.get('to_currency') != snapshot['account']['currency']):
        raise LiveRiskError('Verified quote-to-account conversion is unavailable', 'LIVE_CONVERSION_UNVERIFIED')
    _fresh(conversion.get('timestamp'), 15, 'Currency conversion')
    rate = _number(economics.get('quote_to_account_rate'), 'currency conversion rate')
    if rate != _number(conversion.get('rate'), 'observed conversion rate'):
        raise LiveRiskError('Currency conversion observation disagrees', 'LIVE_CONVERSION_UNVERIFIED')
    return rate


def _economics(value, snapshot, instrument):
    if not isinstance(value, dict) or value.get('costs_verified') is not True:
        raise LiveRiskError('Verified total transaction costs are unavailable', 'LIVE_COSTS_UNVERIFIED',
            'The current MT5/OANDA adapters cannot verify account-specific commission and financing. No zero fees or modeled assumptions substitute for this evidence.')
    if value.get('commission_verified') is False or value.get('financing_verified') is False:
        raise LiveRiskError('Commission or financing remains explicitly unverified', 'LIVE_COSTS_UNVERIFIED')
    _fresh(value.get('timestamp'), 15, 'Broker economics')
    if value.get('source') != snapshot['account']['source']:
        raise LiveRiskError('Broker economics source differs', 'LIVE_SOURCE_MISMATCH')
    for key in ('unit_size', 'unit_step', 'min_units', 'max_units', 'quote_currency', 'account_currency'):
        if value.get(key) != instrument.get(key):
            raise LiveRiskError('Broker contract changed during preflight', 'LIVE_INSTRUMENT_CHANGED')
    if value.get('margin_verified') is not True:
        raise LiveRiskError('Provider-computed margin is unavailable', 'LIVE_MARGIN_UNVERIFIED')
    provider_profit = {}
    if 'gross_stop_loss_account' in value or 'gross_target_profit_account' in value:
        if not isinstance(value.get('profit_calculation_source'), str) or not value['profit_calculation_source'].strip():
            raise LiveRiskError('Provider stop/target profit calculation is unverified', 'LIVE_PROFIT_UNVERIFIED')
        provider_profit = {'gross_stop_loss_account': _number(value.get('gross_stop_loss_account'), 'provider stop loss'),
                           'gross_target_profit_account': _number(value.get('gross_target_profit_account'), 'provider target profit'),
                           'profit_calculation_source': value['profit_calculation_source'][:120]}
    return {**{key: copy.deepcopy(value[key]) for key in ('timestamp', 'source', 'conversion_quote') if key in value},
            **provider_profit,
            'expected_cost': _number(value.get('expected_cost'), 'total transaction cost', zero=True),
            'margin_required': _number(value.get('margin_required'), 'provider margin', zero=True),
            'quote_to_account_rate': _conversion(value, snapshot, instrument),
            'costs_verified': True, 'margin_verified': True}


def _rounded(value, step):
    return float((Decimal(str(value))/Decimal(str(step))).to_integral_value(rounding=ROUND_FLOOR)*Decimal(str(step)))


def _check(order, quote, snapshot, instrument, economics):
    observation = _quote(quote, order['market'], order['symbol'], snapshot['account']['source'])
    if instrument.get('provider_symbol') and instrument['provider_symbol'] != quote.get('provider_symbol', order['symbol']):
        raise LiveRiskError('Quote differs from the verified broker contract', 'LIVE_INSTRUMENT_CHANGED')
    if _clock(order['prepared_observation']) != _clock(quote) or observation['timestamp'] < order['prepared_observation']['timestamp']:
        raise LiveRiskError('Quote chronology or clock policy changed', 'LIVE_CONTEXT_CHANGED')
    _fresh(order.get('analysis_timestamp'), 120, 'Analysis')
    _fresh(order.get('strategy_timestamp'), 2*PERIODS[order['timeframe']], 'Strategy confirmation')
    if order['side'] not in ('buy', 'sell'):
        raise LiveRiskError('Unsupported order direction', 'LIVE_CONTEXT_INVALID')
    if instrument.get('trade_mode') in (0, 3) or instrument.get('trade_mode') == (2 if order['side']=='buy' else 1):
        raise LiveRiskError('Broker does not allow this entry direction', 'LIVE_INSTRUMENT_UNAVAILABLE')
    entry, stop, target = [_number(order.get(k), k) for k in ('entry', 'stop_loss', 'take_profit')]
    bid, ask = observation['bid'], observation['ask']
    if not (stop < bid <= ask < target if order['side']=='buy' else target < bid <= ask < stop):
        raise LiveRiskError('Observed price breached the stop or target', 'LIVE_PRICE_INVALIDATED')
    price = ask if order['side']=='buy' else bid
    tolerance = min(20., _number(snapshot['limits']['max_entry_deviation_bps'], 'entry tolerance'))
    if abs(price-entry)/entry*10000 > tolerance:
        raise LiveRiskError('Price moved beyond the approved entry tolerance', 'LIVE_PRICE_MOVED')
    slippage = _number(order.get('max_slippage_bps'), 'approved slippage bound', zero=True)
    if slippage > tolerance:
        raise LiveRiskError('Approved slippage exceeds the account limit', 'LIVE_CONTEXT_CHANGED')
    worst_fill = entry*(1+slippage/10000 if order['side']=='buy' else 1-slippage/10000)
    if not (stop < worst_fill < target if order['side']=='buy' else target < worst_fill < stop):
        raise LiveRiskError('The permitted execution bound breaches a protective level', 'LIVE_PRICE_INVALIDATED')
    if (price > worst_fill if order['side']=='buy' else price < worst_fill):
        raise LiveRiskError('Executable price exceeds the approved execution bound', 'LIVE_PRICE_MOVED')
    size, step = _number(order.get('units'), 'order quantity'), instrument['unit_step']
    if size < instrument['min_units'] or size > instrument['max_units'] or abs(size/step-round(size/step)) > 1e-7:
        raise LiveRiskError('Order quantity is outside instrument bounds', 'LIVE_QUANTITY_INVALID')
    conversion = economics['quote_to_account_rate']
    scale = size*instrument['unit_size']*conversion
    cost = economics['expected_cost']
    # This is a conservative possible-fill bound, never a fabricated fill.
    # Adapters must enforce the same immutable bound at submission.
    adverse_move = abs(worst_fill-entry)*scale
    gross_risk = max(abs(entry-stop), abs(price-stop), abs(worst_fill-stop))*scale
    gross_reward = min(abs(target-entry), abs(target-price), abs(target-worst_fill))*scale
    # Never discard a larger loss or smaller reward supplied by the broker's
    # account-currency calculator in favor of optimistic contract-unit math.
    if 'gross_stop_loss_account' in economics:
        gross_risk = max(gross_risk, economics['gross_stop_loss_account']+adverse_move)
        gross_reward = min(gross_reward, economics['gross_target_profit_account']-adverse_move)
    risk, reward = gross_risk+cost, gross_reward-cost
    fraction = min(.005, snapshot['strategy']['risk_fraction'], snapshot['limits']['max_risk_fraction'])
    risk_limit = snapshot['equity']*fraction
    if risk > risk_limit+max(1e-8, risk_limit*1e-8):
        raise LiveRiskError('Verified order stop risk exceeds the account budget', 'LIVE_RISK_LIMIT')
    if reward/risk < snapshot['strategy']['min_rr']:
        raise LiveRiskError('Verified costs invalidate minimum net reward/risk', 'LIVE_REWARD_RISK_LIMIT')
    if snapshot['open_risk']+risk > snapshot['equity']*snapshot['limits']['max_total_risk_fraction']:
        raise LiveRiskError('Aggregate account exposure exceeds its limit', 'LIVE_EXPOSURE_LIMIT')
    notional = max(entry, price, worst_fill)*scale
    if snapshot['open_notional']+notional > snapshot['equity']*snapshot['limits']['max_notional_leverage']:
        raise LiveRiskError('Aggregate account notional exceeds its leverage limit', 'LIVE_LEVERAGE_LIMIT')
    if economics['margin_required']+cost > snapshot['free_margin']:
        raise LiveRiskError('Verified costs and margin exceed available margin', 'LIVE_MARGIN_LIMIT')
    if snapshot['drawdown'] > snapshot['limits']['max_observed_drawdown_fraction'] or snapshot['daily_loss'] > snapshot['limits']['max_observed_daily_loss_fraction']:
        raise LiveRiskError('Observed equity loss limit blocks added exposure', 'LIVE_DRAWDOWN_LIMIT')
    return {'passed': True, 'basis': 'verified-broker-account', 'costs_modeled': False, 'costs_verified': True,
            'risk_amount': risk, 'risk_fraction': risk/snapshot['equity'], 'risk_budget': risk_limit,
            'pre_cost_rr': abs(target-entry)/abs(entry-stop), 'net_rr': reward/risk,
            'expected_cost': cost, 'margin_required': economics['margin_required'], 'notional': notional,
            'max_slippage_bps': slippage, 'worst_permitted_fill': worst_fill,
            'open_risk': snapshot['open_risk'], 'open_notional': snapshot['open_notional'],
            'observed_drawdown_fraction': snapshot['drawdown'], 'observed_daily_loss_fraction': snapshot['daily_loss'],
            'observation': observation, 'observed_at': time.time(),
            'limitations': ['Provider observations can change; approval does not reserve margin or guarantee a fill.',
                            'Observed equity drawdown begins at the stored observation baseline; it is not reconstructed broker daily PnL.']}


def _result(order, risk, snapshot, instrument, economics):
    account = {key: snapshot['account'].get(key) for key in ('source', 'currency', 'balance', 'equity',
               'free_margin', 'available_margin', 'timestamp', 'positions_verified', 'open_risk_amount')}
    limits = {**snapshot['limits'], 'risk_fraction': min(.005, snapshot['strategy']['risk_fraction'], snapshot['limits']['max_risk_fraction']),
              'min_rr': snapshot['strategy']['min_rr']}
    return {'order': copy.deepcopy(order), 'risk': risk, 'account': account,
            'positions': copy.deepcopy(snapshot['positions']), 'risk_limits': limits,
            'scope_hash': _hash(snapshot['binding']), 'account_scope': snapshot['account_scope'],
            '_binding': snapshot['binding'], '_instrument': instrument, '_economics': economics,
            '_order_fingerprint': _hash(order)}


def inspect_capacity(runtime, market, symbol, timeframe, quote, spec):
    """Read-only capacity preflight; this is not cost or execution approval."""
    _health(runtime)
    snapshot = _snapshot(runtime, market, timeframe)
    instrument = _instrument(spec, snapshot, symbol)
    observation = _quote(quote, market, symbol, snapshot['account']['source'])
    if instrument.get('provider_symbol') and instrument['provider_symbol'] != quote.get('provider_symbol', symbol):
        raise LiveRiskError('Quote differs from the verified broker contract', 'LIVE_INSTRUMENT_CHANGED')
    if instrument.get('trade_mode') in (0, 3):
        raise LiveRiskError('Broker does not permit new entries', 'LIVE_INSTRUMENT_UNAVAILABLE')
    limits = snapshot['limits']
    if snapshot['drawdown'] > limits['max_observed_drawdown_fraction'] or snapshot['daily_loss'] > limits['max_observed_daily_loss_fraction']:
        raise LiveRiskError('Observed equity loss limit blocks added exposure', 'LIVE_DRAWDOWN_LIMIT')
    if snapshot['free_margin'] <= 0:
        raise LiveRiskError('Available broker margin is exhausted', 'LIVE_MARGIN_LIMIT')
    if snapshot['open_risk'] >= snapshot['equity']*limits['max_total_risk_fraction']:
        raise LiveRiskError('Aggregate account exposure limit is exhausted', 'LIVE_EXPOSURE_LIMIT')
    conversion = _conversion(spec, snapshot, instrument)
    minimum = instrument['min_units']*instrument['unit_size']*observation['ask']*conversion
    available = snapshot['equity']*limits['max_notional_leverage']-snapshot['open_notional']
    if minimum > available:
        raise LiveRiskError('Broker minimum quantity exceeds available account notional capacity', 'LIVE_LEVERAGE_LIMIT')
    return {'capacity_verified': True, 'execution_authorized': False,
            'account_scope': snapshot['account_scope'], 'scope_hash': _hash(snapshot['binding']),
            'equity': snapshot['equity'], 'free_margin': snapshot['free_margin'],
            'open_risk': snapshot['open_risk'], 'open_notional': snapshot['open_notional'],
            'observed_drawdown_fraction': snapshot['drawdown'], 'observed_daily_loss_fraction': snapshot['daily_loss'],
            'currency': snapshot['account']['currency'], 'source': snapshot['account']['source'],
            'instrument': instrument, 'observation': observation,
            'risk_fraction': min(.005, snapshot['strategy']['risk_fraction'], limits['max_risk_fraction']),
            'limitations': ['Capacity does not establish verified costs, a qualified strategy, agent consensus or permission to submit an order.']}


async def prepare_signal(runtime, strategy, quote, market, symbol, instrument, timeframe='5m'):
    _health(runtime)
    snapshot = _snapshot(runtime, market, timeframe)
    spec = _instrument(instrument, snapshot, symbol)
    observation = _quote(quote, market, symbol, snapshot['account']['source'])
    if not isinstance(strategy, dict) or strategy.get('valid') is not True or not strategy.get('setup_id'):
        raise LiveRiskError('Measured strategy confirmation is required', 'LIVE_STRATEGY_UNVERIFIED')
    side = strategy.get('side')
    if side not in ('buy', 'sell'):
        raise LiveRiskError('Unsupported strategy direction', 'LIVE_STRATEGY_UNVERIFIED')
    entry = observation['ask'] if side=='buy' else observation['bid']
    strategy_entry = _number(strategy.get('entry'), 'measured strategy entry')
    tolerance = min(20., _number(snapshot['limits']['max_entry_deviation_bps'], 'entry tolerance'))
    if abs(entry-strategy_entry)/strategy_entry*10000 > tolerance:
        raise LiveRiskError('Executable price moved beyond the measured strategy entry', 'LIVE_PRICE_MOVED')
    stop, target = _number(strategy.get('stop_loss'), 'stop'), _number(strategy.get('take_profit'), 'target')
    if not (stop < entry < target if side=='buy' else target < entry < stop):
        raise LiveRiskError('Strategy levels no longer surround the quote', 'LIVE_PRICE_INVALIDATED')
    # Initial sizing requires a sourced conversion; never assume foreign account
    # currency equals the contract quote currency.
    conversion = _conversion(instrument, snapshot, spec)
    slippage = tolerance
    worst_fill = entry*(1+slippage/10000 if side=='buy' else 1-slippage/10000)
    if not (stop < worst_fill < target if side=='buy' else target < worst_fill < stop):
        raise LiveRiskError('The permitted execution bound breaches a protective level', 'LIVE_PRICE_INVALIDATED')
    unit_risk = max(abs(entry-stop), abs(worst_fill-stop))*spec['unit_size']*conversion
    budget = snapshot['equity']*min(.005, snapshot['strategy']['risk_fraction'], snapshot['limits']['max_risk_fraction'])
    size = min(budget/unit_risk, spec['max_units'],
               max(0., snapshot['equity']*snapshot['limits']['max_notional_leverage']-snapshot['open_notional'])/(max(entry, worst_fill)*spec['unit_size']*conversion))
    size = _rounded(size, spec['unit_step'])
    order = {'market': market, 'symbol': symbol, 'side': side, 'entry': entry, 'strategy_entry': strategy_entry, 'stop_loss': stop,
             'take_profit': target, 'units': size, 'unit_size': spec['unit_size'], 'quote_currency': spec['quote_currency'],
             'setup_id': strategy['setup_id'], 'strategy_timestamp': strategy.get('timestamp'),
             'analysis_timestamp': time.time(), 'strategy_timeframe_seconds': PERIODS[timeframe], 'timeframe': timeframe,
             'source': snapshot['account']['source'], 'account_scope': snapshot['account_scope'],
             'execution_basis': 'live-account-v1',
             'risk_fraction_limit': min(.005, snapshot['strategy']['risk_fraction'], snapshot['limits']['max_risk_fraction']),
             'min_net_rr': snapshot['strategy']['min_rr'],
             'max_total_risk_fraction': snapshot['limits']['max_total_risk_fraction'],
             'max_notional_leverage': snapshot['limits']['max_notional_leverage'],
             'max_slippage_bps': slippage,
             'strategy_configuration_sha256': snapshot['binding']['strategy'], 'prepared_observation': observation,
             'instrument_limits': {k: spec[k] for k in ('unit_step', 'min_units', 'max_units')}, 'simulated': False}
    if spec.get('provider_symbol'):
        order['provider_symbol'] = spec['provider_symbol']
    for _ in range(3):
        if size < spec['min_units']:
            raise LiveRiskError('Account budget is below the broker minimum quantity', 'LIVE_QUANTITY_INVALID')
        if not callable(getattr(snapshot['broker'], 'preflight', None)):
            raise LiveRiskError('Broker preflight is unavailable', 'LIVE_COSTS_UNVERIFIED')
        order['units'] = size
        async with asyncio.timeout(30):
            raw = await snapshot['broker'].preflight(copy.deepcopy(order))
        current = _snapshot(runtime, market, timeframe)
        if current['binding'] != snapshot['binding']:
            raise LiveRiskError('Account or configuration changed during preflight', 'LIVE_CONTEXT_CHANGED')
        economics = _economics(raw, current, spec)
        unit_scale = spec['unit_size']*economics['quote_to_account_rate']
        actual_unit = max(max(abs(entry-stop), abs(worst_fill-stop))*unit_scale,
                          economics.get('gross_stop_loss_account', 0)/size+abs(worst_fill-entry)*unit_scale)
        if size*actual_unit+economics['expected_cost'] <= budget+1e-8:
            break
        reduced = _rounded((budget-economics['expected_cost'])/actual_unit, spec['unit_step'])
        if reduced >= size:
            raise LiveRiskError('Cost-aware sizing did not converge', 'LIVE_RISK_LIMIT')
        size = reduced
    else:
        raise LiveRiskError('Cost-aware sizing did not converge', 'LIVE_RISK_LIMIT')
    order.update({k: copy.deepcopy(economics[k]) for k in ('expected_cost', 'costs_verified', 'margin_required',
                  'margin_verified', 'quote_to_account_rate', 'conversion_quote', 'gross_stop_loss_account',
                  'gross_target_profit_account', 'profit_calculation_source') if k in economics})
    risk = _check(order, quote, current, spec, economics)
    order.update(risk_amount=risk['risk_amount'], net_rr=risk['net_rr'])
    return _result(order, risk, current, spec, economics)


def validate_signal(runtime, prepared, quote, spec):
    """No writes, even under a publication write reservation. No provider calls."""
    order, snapshot, instrument = _validated_context(runtime, prepared, quote, spec)
    economics = prepared['_economics']
    _fresh(economics.get('timestamp'), 15, 'Broker preflight')
    _conversion(economics, snapshot, instrument)
    risk = _check(order, quote, snapshot, instrument, economics)
    return _result(order, risk, snapshot, instrument, economics)


def _validated_context(runtime, prepared, quote, spec):
    """Ownership gates without treating an expired preflight as fresh evidence."""
    _health(runtime)
    if not isinstance(prepared, dict) or _hash(prepared.get('order')) != prepared.get('_order_fingerprint'):
        raise LiveRiskError('Approved order changed', 'LIVE_CONTEXT_CHANGED')
    order = prepared['order']
    snapshot = _snapshot(runtime, order['market'], order['timeframe'])
    instrument = _instrument(spec, snapshot, order['symbol'])
    if snapshot['binding'] != prepared.get('_binding') or instrument != prepared.get('_instrument'):
        raise LiveRiskError('Account, broker, contract or configuration changed', 'LIVE_CONTEXT_CHANGED')
    observation = _quote(quote, order['market'], order['symbol'], snapshot['account']['source'])
    if _clock(order['prepared_observation']) != _clock(quote) or observation['timestamp'] < order['prepared_observation']['timestamp']:
        raise LiveRiskError('Quote chronology or clock policy changed', 'LIVE_CONTEXT_CHANGED')
    return order, snapshot, instrument


async def refresh_signal(runtime, prepared, fresh_quote, spec):
    """Refresh verified economics without changing the unanimously approved order."""
    # Validate ownership before requesting anything from a replacement broker.
    _validated_context(runtime, prepared, fresh_quote, spec)
    broker = runtime.broker
    async with asyncio.timeout(30):
        raw = await broker.preflight(copy.deepcopy(prepared['order']))
    order = prepared['order']
    snapshot = _snapshot(runtime, order['market'], order['timeframe'])
    if broker is not runtime.broker or snapshot['binding'] != prepared['_binding']:
        raise LiveRiskError('Account or configuration changed during refresh', 'LIVE_CONTEXT_CHANGED')
    economics = _economics(raw, snapshot, prepared['_instrument'])
    if economics['expected_cost'] > order['expected_cost'] or economics['margin_required'] > order['margin_required']:
        raise LiveRiskError('Broker costs or margin increased beyond the approved order', 'LIVE_ECONOMICS_CHANGED')
    refreshed = {**prepared, '_economics': economics}
    return validate_signal(runtime, refreshed, fresh_quote, spec)
