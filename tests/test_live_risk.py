"""Isolated broker/economics fixtures. No account access, paper fills or orders."""
import copy
import hashlib
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

from vtcore.live_risk import LiveRiskError, prepare_signal, refresh_signal, validate_signal, inspect_capacity
from vtcore.runtime import Runtime

NOW = 1794000000.
PRIVATE = 'PRIVATE-ACCOUNT-FIXTURE'
SPEC = {'provider_symbol': '#Intel', 'unit_size': 1., 'unit_step': .01,
        'min_units': .01, 'max_units': 1000., 'quote_currency': 'USD',
        'account_currency': 'USD', 'source': 'fixture-broker', 'timestamp': NOW}


def quote(**changes):
    return {'market': 'stocks', 'symbol': '#Intel', 'bid': 99.99, 'ask': 100.01,
            'price': 100., 'source': 'fixture-broker', 'timestamp': NOW,
            'timestamp_verified': True, 'executable': True, **changes}


def strategy(**changes):
    return {'valid': True, 'setup_id': 'MEASURED-ENGINEERING-FIXTURE', 'timestamp': NOW-1,
            'side': 'buy', 'entry': 100., 'stop_loss': 95., 'take_profit': 115., **changes}


class Broker:
    source = 'fixture-broker'
    account_id = PRIVATE

    def __init__(self):
        self.calls = []
        self.cost = 2.
        self.margin_multiplier = 10.
        self.change = None
        self.overrides = {}

    async def preflight(self, order):
        self.calls.append(copy.deepcopy(order))
        if self.change:
            self.change()
        return {**SPEC, 'costs_verified': True, 'commission_verified': True,
                'financing_verified': True, 'expected_cost': self.cost,
                'margin_verified': True, 'margin_required': order['units']*self.margin_multiplier,
                'quote_to_account_rate': 1., **self.overrides}

    async def execute(self, *args, **kwargs):
        pytest.fail('Read-only live risk attempted a broker order')


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setattr(time, 'time', lambda: NOW)
    runtime = Runtime(tmp_path)
    runtime.broker = Broker()
    runtime.store.set('connected_provider', 'fixture')
    runtime.store.set('account', {'account_id': PRIVATE, 'source': Broker.source, 'currency': 'USD',
        'timestamp': NOW, 'equity': 10000., 'balance': 10000., 'free_margin': 9000.,
        'positions_verified': True, 'open_risk_amount': 0., 'password': 'NEVER-MODEL-CONTEXT'})
    runtime.store.set('positions', [])
    identity = hashlib.sha256(json.dumps([Broker.source, PRIVATE, 'USD'], separators=(',', ':')).encode()).hexdigest()
    with runtime.store.db() as db:
        db.execute('INSERT INTO gate_account_equity VALUES(?,?,?,?,?,?)',
            (identity, time.strftime('%Y-%m-%d', time.gmtime(NOW)), 10000., 10000., 10000., NOW))
    def forbidden(*args, **kwargs):
        pytest.fail('Live risk called a mutating gateway or paper method')
    runtime.gateway._risk = runtime.gateway._drawdown = runtime.gateway.create_proposal = forbidden
    runtime.paper.prepare = runtime.paper.submit = runtime.paper.mark = forbidden
    return runtime


def dump(runtime):
    with sqlite3.connect(runtime.db_path) as db:
        return '\n'.join(db.iterdump())


def account_change(runtime, **changes):
    runtime.store.set('account', {**runtime.store.get('account'), **changes})


async def prepare(runtime, **kwargs):
    return await prepare_signal(runtime, strategy(), quote(), 'stocks', '#Intel', dict(SPEC), **kwargs)


@pytest.mark.asyncio
async def test_verified_account_cost_aware_sizing_refresh_and_publication_validation_write_nothing(live):
    before = dump(live)
    prepared = await prepare_signal(live, strategy(), quote(password='QUOTE-SECRET'), 'stocks', '#Intel', dict(SPEC))
    assert len(live.broker.calls) == 2
    assert prepared['order']['units'] == pytest.approx(9.21)
    assert prepared['risk']['risk_amount'] <= 50 and prepared['risk']['net_rr'] > 1.5
    assert prepared['risk']['basis'] == 'verified-broker-account'
    assert prepared['risk']['costs_modeled'] is False and prepared['order']['simulated'] is False
    refreshed = await refresh_signal(live, prepared, quote(), dict(SPEC))
    with live.store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        final = validate_signal(live, refreshed, quote(), dict(SPEC))
    assert final['order'] == prepared['order'] and final['scope_hash'] == prepared['scope_hash']
    assert dump(live) == before
    assert all(secret not in json.dumps(final) for secret in (PRIVATE, 'NEVER-MODEL-CONTEXT', 'QUOTE-SECRET'))


def test_capacity_is_readonly_account_evidence_and_never_execution_approval(live):
    before = dump(live)
    capacity = inspect_capacity(live, 'stocks', '#Intel', '5m', quote(), dict(SPEC))
    assert capacity['capacity_verified'] is True and capacity['execution_authorized'] is False
    assert capacity['equity'] == 10000 and capacity['free_margin'] == 9000
    assert PRIVATE not in json.dumps(capacity) and dump(live) == before
    assert live.broker.calls == []


@pytest.mark.parametrize('change', ['bid', 'source', 'equity', 'margin', 'contract', 'drawdown'])
def test_capacity_rejects_invalid_quotes_sources_capital_and_contracts(live, change):
    observed, spec = quote(), dict(SPEC)
    if change == 'bid': observed['bid'] = -1
    elif change == 'source': observed['source'] = 'different-provider'
    elif change == 'equity': account_change(live, equity=0)
    elif change == 'margin': account_change(live, free_margin=0)
    elif change == 'contract': spec['unit_size'] = 0
    else: account_change(live, equity=9000)
    before = dump(live)
    with pytest.raises(LiveRiskError):
        inspect_capacity(live, 'stocks', '#Intel', '5m', observed, spec)
    assert dump(live) == before


@pytest.mark.asyncio
@pytest.mark.parametrize('changes,code', [
    ({'costs_verified': False, 'expected_cost': None}, 'LIVE_COSTS_UNVERIFIED'),
    ({'costs_verified': False, 'expected_cost': 0}, 'LIVE_COSTS_UNVERIFIED'),
    ({'commission_verified': False}, 'LIVE_COSTS_UNVERIFIED'),
    ({'financing_verified': False}, 'LIVE_COSTS_UNVERIFIED'),
    ({'margin_verified': False}, 'LIVE_MARGIN_UNVERIFIED'),
    ({'source': 'different-provider'}, 'LIVE_SOURCE_MISMATCH'),
    ({'unit_size': 100}, 'LIVE_INSTRUMENT_CHANGED'),
    ({'timestamp': NOW-16}, 'LIVE_EVIDENCE_STALE'),
    ({'expected_cost': True}, 'LIVE_EVIDENCE_INVALID'),
    ({'quote_to_account_rate': True}, 'LIVE_EVIDENCE_INVALID'),
])
async def test_unverified_or_changed_provider_economics_block(live, changes, code):
    live.broker.overrides = changes
    before = dump(live)
    with pytest.raises(LiveRiskError) as error:
        await prepare(live)
    assert error.value.code == code
    assert dump(live) == before and live.gateway.list_proposals() == []


@pytest.mark.asyncio
async def test_zero_cost_is_accepted_only_when_provider_explicitly_verifies_it(live):
    live.broker.cost = 0.
    result = await prepare(live)
    assert result['risk']['expected_cost'] == 0 and result['order']['costs_verified'] is True


@pytest.mark.asyncio
async def test_broker_stop_loss_calculation_cannot_be_ignored_for_lower_unit_arithmetic(live):
    live.broker.overrides = {'gross_stop_loss_account': 1000., 'gross_target_profit_account': 3000.,
                            'profit_calculation_source': 'ENGINEERING_ACCOUNT_CURRENCY_CALCULATOR'}
    with pytest.raises(LiveRiskError) as error:
        await prepare(live)
    assert error.value.code in ('LIVE_RISK_LIMIT', 'LIVE_QUANTITY_INVALID')
    assert len(live.broker.calls) <= 3


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [
    {'timestamp': NOW-16}, {'timestamp': NOW+3}, {'timestamp': True},
    {'timestamp_verified': False}, {'executable': False}, {'symbol': '#Baidu'},
    {'market': 'forex'}, {'source': 'ticker-proxy'}, {'bid': 102, 'ask': 101},
    {'timestamp_basis': 'hfm_server_eu', 'timestamp_policy': 'utc_v1'},
])
async def test_unusable_market_observations_never_launch_preflight(live, change):
    with pytest.raises(LiveRiskError):
        await prepare_signal(live, strategy(), quote(**change), 'stocks', '#Intel', dict(SPEC))
    assert live.broker.calls == []


@pytest.mark.asyncio
async def test_initial_sizing_cannot_replace_a_stale_strategy_entry_with_current_price(live):
    with pytest.raises(LiveRiskError) as error:
        await prepare_signal(live, strategy(entry=99.), quote(), 'stocks', '#Intel', dict(SPEC))
    assert error.value.code == 'LIVE_PRICE_MOVED' and live.broker.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [{'timestamp': NOW-31}, {'stale': True}, {'positions_verified': False},
    {'open_risk_amount': 1.}, {'account_id': 'CHANGED'}, {'equity': 0.}])
async def test_account_freshness_identity_and_reconciliation_are_authoritative(live, change):
    account_change(live, **change)
    with pytest.raises(LiveRiskError):
        await prepare(live)
    assert live.broker.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['broker', 'account', 'strategy', 'limits'])
async def test_preflight_cannot_cross_replacement_or_configuration_race(live, change):
    broker = live.broker
    def mutate():
        if change == 'broker': live.broker = Broker()
        elif change == 'account': account_change(live, account_id='CHANGED')
        elif change == 'strategy': live.store.set('strategy', {'risk_fraction': .001})
        else: live.gateway.limits['max_total_risk_fraction'] = .02
    broker.change = mutate
    with pytest.raises(LiveRiskError):
        await prepare(live)
    assert len(broker.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['levels', 'config', 'broker', 'contract', 'clock', 'clock_setting', 'stop', 'target', 'drift'])
async def test_final_validation_preserves_agreed_order_and_context(live, change):
    prepared = await prepare(live)
    observed, spec = quote(), dict(SPEC)
    if change == 'levels': prepared['order']['units'] += 1
    elif change == 'config': live.store.set('strategy', {'risk_fraction': .001})
    elif change == 'broker': live.broker = Broker()
    elif change == 'contract': spec['unit_size'] = 2
    elif change == 'clock': observed.update(timestamp_basis='hfm_server_eu', timestamp_policy='hfm_server_eu_legacy_v1')
    elif change == 'clock_setting': live.store.set('mt5_market_timestamp_basis', 'hfm_server_eu')
    elif change == 'stop': observed.update(bid=94.9, ask=95.)
    elif change == 'target': observed.update(bid=115., ask=115.1)
    else: observed.update(bid=100.4, ask=100.5)
    before = dump(live)
    with pytest.raises(LiveRiskError):
        validate_signal(live, prepared, observed, spec)
    assert dump(live) == before


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['cost', 'margin'])
async def test_fresh_preflight_cannot_raise_approved_cost_or_margin(live, change):
    prepared = await prepare(live)
    if change == 'cost': live.broker.cost = 3.
    else: live.broker.margin_multiplier = 11.
    with pytest.raises(LiveRiskError) as error:
        await refresh_signal(live, prepared, quote(), dict(SPEC))
    assert error.value.code == 'LIVE_ECONOMICS_CHANGED'


@pytest.mark.asyncio
async def test_expired_economics_can_be_refreshed_without_reusing_them_as_current(live, monkeypatch):
    prepared = await prepare(live)
    monkeypatch.setattr(time, 'time', lambda: NOW+20)
    account_change(live, timestamp=NOW+20)
    with live.store.db() as db:
        db.execute('UPDATE gate_account_equity SET observed=?', (NOW+20,))
    fresh_quote, spec = quote(timestamp=NOW+20), {**SPEC, 'timestamp': NOW+20}
    with pytest.raises(LiveRiskError) as rejected:
        validate_signal(live, prepared, fresh_quote, spec)
    assert rejected.value.code == 'LIVE_EVIDENCE_STALE'
    live.broker.overrides = {'timestamp': NOW+20}
    before = dump(live)
    refreshed = await refresh_signal(live, prepared, fresh_quote, spec)
    assert refreshed['order'] == prepared['order']
    assert refreshed['_economics']['timestamp'] == NOW+20
    assert refreshed['risk']['passed'] is True and dump(live) == before


@pytest.mark.asyncio
async def test_strategy_risk_fraction_and_half_percent_ceiling_apply(live):
    live.store.set('strategy', {'risk_fraction': .001})
    prepared = await prepare(live)
    assert prepared['risk']['risk_amount'] <= 10
    assert prepared['order']['risk_fraction_limit'] == .001
    assert prepared['order']['execution_basis'] == 'live-account-v1'
    assert prepared['order']['min_net_rr'] == prepared['risk_limits']['min_rr']
    for key in ('max_total_risk_fraction', 'max_notional_leverage'):
        assert prepared['order'][key] == live.gateway.limits[key]
    live.store.set('strategy', {'risk_fraction': .02})
    prepared = await prepare(live)
    assert prepared['risk']['risk_amount'] <= 50
    assert prepared['order']['risk_fraction_limit'] == .005


@pytest.mark.asyncio
async def test_provider_gross_profit_calculations_remain_bound_in_approved_order(live):
    live.broker.overrides = {'gross_stop_loss_account': 20., 'gross_target_profit_account': 120.,
                            'profit_calculation_source': 'fixture-provider-account-calculation'}
    prepared = await prepare(live)
    for key, value in live.broker.overrides.items():
        assert prepared['order'][key] == value
    # Provider economics may be refreshed, but the actual approved snapshot is
    # immutable and the gateway can compare against its later broker snapshot.
    fresh = await refresh_signal(live, prepared, quote(), dict(SPEC))
    assert fresh['order'] == prepared['order']
    fresh['order']['risk_fraction_limit'] = .01
    with pytest.raises(LiveRiskError) as rejected:
        validate_signal(live, fresh, quote(), dict(SPEC))
    assert rejected.value.code == 'LIVE_CONTEXT_CHANGED'


@pytest.mark.asyncio
@pytest.mark.parametrize('side', ['buy', 'sell'])
async def test_risk_and_reward_cover_full_broker_enforced_slippage_bound(live, side):
    setup = strategy(side=side, stop_loss=95. if side=='buy' else 105.,
                     take_profit=115. if side=='buy' else 85.)
    prepared = await prepare_signal(live, setup, quote(), 'stocks', '#Intel', dict(SPEC))
    order = prepared['order']
    assert order['max_slippage_bps'] == 20.
    bound = order['entry']*(1.002 if side=='buy' else .998)
    stop_risk = abs(bound-order['stop_loss'])*order['units']+order['expected_cost']
    reward = abs(bound-order['take_profit'])*order['units']-order['expected_cost']
    assert prepared['risk']['risk_amount'] == pytest.approx(stop_risk)
    assert prepared['risk']['net_rr'] == pytest.approx(reward/stop_risk)
    assert stop_risk <= 50.
    at_bound = quote(bid=bound-.02, ask=bound) if side=='buy' else quote(bid=bound, ask=bound+.02)
    assert validate_signal(live, prepared, at_bound, dict(SPEC))['risk']['passed']
    moved = quote(bid=bound, ask=bound+.01) if side=='buy' else quote(bid=bound-.01, ask=bound)
    with pytest.raises(LiveRiskError) as rejected:
        validate_signal(live, prepared, moved, dict(SPEC))
    assert rejected.value.code == 'LIVE_PRICE_MOVED'


@pytest.mark.asyncio
async def test_slippage_bound_cannot_cross_target_even_while_current_quote_is_valid(live):
    with pytest.raises(LiveRiskError) as rejected:
        await prepare_signal(live, strategy(stop_loss=99.99, take_profit=100.1), quote(), 'stocks', '#Intel', dict(SPEC))
    assert rejected.value.code == 'LIVE_PRICE_INVALIDATED'
    assert live.broker.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('change,code', [
    ({'free_margin': 1.}, 'LIVE_MARGIN_LIMIT'),
    ({'equity': 9600.}, 'LIVE_DRAWDOWN_LIMIT'),
])
async def test_real_margin_and_observed_equity_limits_are_enforced(live, change, code):
    account_change(live, **change)
    with pytest.raises(LiveRiskError) as error:
        await prepare(live)
    assert error.value.code == code


@pytest.mark.asyncio
async def test_missing_risk_history_is_not_invented_or_written(live):
    with live.store.db() as db:
        db.execute('DELETE FROM gate_account_equity')
    before = dump(live)
    with pytest.raises(LiveRiskError) as error:
        await prepare(live)
    assert error.value.code == 'LIVE_EQUITY_HISTORY_UNAVAILABLE'
    assert dump(live) == before


@pytest.mark.asyncio
async def test_broker_account_scope_uses_its_own_history_and_preserves_legacy_rows(live):
    scope = hashlib.sha256(b'FIXTURE-SERVER-A').hexdigest()
    account_change(live, account_scope=scope)
    before = dump(live)
    # The historical unscoped row must not become a baseline for a different
    # broker server merely because a login number happens to be reused.
    with pytest.raises(LiveRiskError) as rejected:
        await prepare(live)
    assert rejected.value.code == 'LIVE_EQUITY_HISTORY_UNAVAILABLE' and dump(live) == before
    identity = hashlib.sha256(json.dumps(list(live.gateway._account_identity(live.store.get('account'))),
                                        separators=(',', ':')).encode()).hexdigest()
    with live.store.db() as db:
        db.execute('INSERT INTO gate_account_equity VALUES(?,?,?,?,?,?)',
            (identity, time.strftime('%Y-%m-%d', time.gmtime(NOW)), 10000., 10000., 10000., NOW))
    prepared = await prepare(live)
    assert prepared['account_scope'] == prepared['order']['account_scope'] == scope
    with live.store.db() as db:
        assert db.execute('SELECT count(*) FROM gate_account_equity').fetchone()[0] == 2
    account_change(live, account_scope=hashlib.sha256(b'FIXTURE-SERVER-B').hexdigest())
    with pytest.raises(LiveRiskError):
        validate_signal(live, prepared, quote(), dict(SPEC))
    assert 'FIXTURE-SERVER-A' not in json.dumps(prepared)


@pytest.mark.asyncio
async def test_unknown_conversion_and_open_position_economics_fail_closed(live):
    with pytest.raises(LiveRiskError) as error:
        await prepare_signal(live, strategy(), quote(), 'stocks', '#Intel', {**SPEC, 'quote_currency': 'EUR'})
    assert error.value.code == 'LIVE_CONVERSION_UNVERIFIED'
    live.store.set('positions', [{'symbol': '#Other', 'risk_verified': True, 'risk_amount': 10.,
        'source': Broker.source, 'timestamp': NOW, 'currency': 'USD'}])
    account_change(live, open_risk_amount=10.)
    with pytest.raises(LiveRiskError) as error:
        await prepare(live)
    assert error.value.code == 'LIVE_POSITION_RISK_UNVERIFIED'


@pytest.mark.asyncio
@pytest.mark.parametrize('risk,notional,code', [(290., 100., 'LIVE_EXPOSURE_LIMIT'),
                                             (0., 49999.5, 'LIVE_QUANTITY_INVALID')])
async def test_all_open_exposure_counts_against_new_order(live, risk, notional, code):
    live.store.set('positions', [{'symbol': '#Other', 'risk_verified': True, 'risk_amount': risk,
        'notional_verified': True, 'notional_account': notional,
        'source': Broker.source, 'timestamp': NOW, 'currency': 'USD'}])
    account_change(live, open_risk_amount=risk)
    with pytest.raises(LiveRiskError) as error:
        await prepare(live)
    assert error.value.code == code
