"""Signal risk previews use genuine engine arithmetic with isolated fixtures only."""
import copy
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

from vtcore.paper import PaperEngine, PaperError
from vtcore.signal_risk import SignalRiskError, prepare_signal, validate_signal
from vtcore.store import Store


def observed(price=100., symbol='FIXTURE', **changes):
    return {'symbol': symbol, 'price': price, 'bid': price - .01, 'ask': price + .01,
            'timestamp': time.time(), 'timestamp_verified': True,
            'source': 'ENGINEERING_FIXTURE_ONLY', **changes}


def setup(identity='fixture-sweep', side='buy'):
    return {'valid': True, 'side': side, 'entry': 100.,
            'stop_loss': 95. if side == 'buy' else 105.,
            'take_profit': 115. if side == 'buy' else 85.,
            'setup_id': identity, 'timestamp': time.time() - 1}


def specification(**changes):
    return {'unit_size': 1., 'unit_step': .01, 'min_units': .01,
            'max_units': 100000., 'quote_currency': 'USD', **changes}


@pytest.fixture
def runtime(tmp_path):
    path = tmp_path / 'isolated.sqlite'
    store = Store(path)
    paper = PaperEngine(path)
    status = {'emergency_engaged': False, 'audit_integrity': True, 'system_fault': False}
    return SimpleNamespace(paper=paper, store=store, broker=None, account_error=None,
                           gateway=SimpleNamespace(status=lambda: dict(status)), gate_status=status)


def connect(runtime):
    runtime.broker = object()
    runtime.store.set('connected_provider', 'FIXTURE_BROKER')
    runtime.store.set('account', {'account_id': 'PRIVATE-ACCOUNT-NOT-FOR-PROMPTS',
        'source': 'ENGINEERING_FIXTURE_ONLY', 'currency': 'USD', 'timestamp': time.time(),
        'balance': 99., 'equity': 99., 'password': 'PRIVATE-PASSWORD-NOT-FOR-PROMPTS'})


def records(runtime):
    with sqlite3.connect(runtime.paper.path) as db:
        return '\n'.join(db.iterdump())


def existing(runtime, identity, market='crypto', symbol='FIXTURE', spec=None):
    runtime.paper.configure({'enabled': True})
    q = observed(symbol=symbol)
    order = runtime.paper.prepare(setup(identity), q, market, symbol, spec)
    return runtime.paper.submit(order, [{'agent_id': i, 'approved': True, 'decision': 'approve'} for i in range(1, 7)], q)


@pytest.mark.parametrize('side', ['buy', 'sell'])
def test_readonly_preview_and_revalidation_keep_order_and_ledger_unchanged(runtime, side):
    quote = observed()
    before = records(runtime)
    prepared = prepare_signal(runtime, setup(side=side), quote, 'crypto', 'FIXTURE')
    checked = validate_signal(runtime, prepared, observed())
    assert checked['order'] == prepared['order']
    assert checked['risk']['passed'] is True
    assert checked['risk']['costs_modeled'] is True
    assert checked['risk']['expected_cost'] > 0
    assert checked['risk']['net_rr'] < checked['risk']['pre_cost_rr']
    assert checked['risk']['risk_fraction'] <= .005000001
    assert checked['account']['simulated'] is True
    assert runtime.paper.config()['enabled'] is False
    assert records(runtime) == before


@pytest.mark.parametrize('change, message', [
    ({'timestamp_verified': False}, 'provider event timestamp'),
    ({'timestamp': None}, 'provider timestamp'),
    ({'timestamp': float('nan')}, 'provider timestamp'),
    ({'timestamp': True}, 'provider timestamp'),
    ({'timestamp': 1}, 'stale or in the future'),
    ({'timestamp': lambda: time.time() + 60}, 'stale or in the future'),
    ({'symbol': 'DIFFERENT'}, 'another instrument'),
    ({'market': 'gold'}, 'another instrument'),
    ({'source': ''}, 'sourced real market observation'),
    ({'bid': 101., 'ask': 99.}, 'spread limit'),
])
def test_bad_market_evidence_never_becomes_risk_approval(runtime, change, message):
    # Future observations are relative to invocation, not test collection:
    # the complete suite may spend more than a minute in preceding modules.
    change = {key: value() if callable(value) else value for key, value in change.items()}
    before = records(runtime)
    with pytest.raises(SignalRiskError, match=message):
        prepare_signal(runtime, setup(), observed(**change), 'crypto', 'FIXTURE')
    assert records(runtime) == before


def test_forex_stock_gold_contract_economics_and_connection_are_required(runtime):
    for market in ('forex', 'gold', 'stocks'):
        with pytest.raises(SignalRiskError, match='contract economics'):
            prepare_signal(runtime, setup(), observed(), market, 'FIXTURE')
        with pytest.raises(SignalRiskError, match='Connect a supported broker'):
            prepare_signal(runtime, setup(), observed(), market, 'FIXTURE', specification())
    connect(runtime)
    for market in ('forex', 'gold', 'stocks'):
        prepared = prepare_signal(runtime, setup(), observed(), market, 'FIXTURE', specification())
        assert prepared['order']['market'] == market
        assert prepared['account']['equity'] == 10000.
        assert 'PRIVATE-ACCOUNT' not in json.dumps(prepared)
        assert 'PRIVATE-PASSWORD' not in json.dumps(prepared)
        with pytest.raises(SignalRiskError, match='conversion'):
            prepare_signal(runtime, setup(), observed(), market, 'FIXTURE', specification(quote_currency='EUR'))


@pytest.mark.parametrize('field,value', [('fee_bps', 11), ('max_positions', 2), ('risk_fraction', .004)])
def test_config_changes_require_fresh_assessment(runtime, field, value):
    prepared = prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    runtime.paper.configure({field: value})
    before = records(runtime)
    with pytest.raises(SignalRiskError, match='configuration changed'):
        validate_signal(runtime, prepared, observed())
    assert records(runtime) == before


def test_identity_connection_and_contract_changes_require_new_assessment(runtime):
    connect(runtime)
    spec = specification()
    prepared = prepare_signal(runtime, setup(), observed(), 'stocks', 'FIXTURE', spec)
    with pytest.raises(SignalRiskError, match='Instrument economics changed'):
        validate_signal(runtime, prepared, observed(), dict(spec, unit_size=100))
    account = runtime.store.get('account')
    runtime.store.set('account', dict(account, account_id='DIFFERENT-ACCOUNT'))
    with pytest.raises(SignalRiskError, match='Account, connection'):
        validate_signal(runtime, prepared, observed(), spec)
    runtime.store.set('account', account)
    runtime.broker = object()
    with pytest.raises(SignalRiskError, match='Account, connection'):
        validate_signal(runtime, prepared, observed(), spec)


def test_stale_account_and_audit_or_explicit_emergency_block(runtime):
    connect(runtime)
    runtime.store.set('account', dict(runtime.store.get('account'), timestamp=time.time() - 31))
    with pytest.raises(SignalRiskError, match='account observation is stale'):
        prepare_signal(runtime, setup(), observed(), 'stocks', 'FIXTURE', specification())
    runtime.broker = None
    for name in ('system_fault', 'emergency_engaged'):
        runtime.gate_status[name] = True
        with pytest.raises(SignalRiskError):
            prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
        runtime.gate_status[name] = False
    runtime.store.event('fixture', {'safe': True})
    with runtime.store.db() as db:
        db.execute("UPDATE final_journal SET payload='{}'")
    with pytest.raises(SignalRiskError, match='Audit integrity'):
        prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')


@pytest.mark.parametrize('price,message', [(116, 'already been reached'), (94, 'already been reached'), (101, 'slippage allowance')])
def test_fresh_price_breaches_do_not_rewrite_approved_levels(runtime, price, message):
    prepared = prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    original = copy.deepcopy(prepared)
    with pytest.raises(SignalRiskError, match=message):
        validate_signal(runtime, prepared, observed(price))
    assert prepared == original


def test_source_clock_order_tampering_and_out_of_order_observations_rejected(runtime):
    quote = observed()
    prepared = prepare_signal(runtime, setup(), quote, 'crypto', 'FIXTURE')
    with pytest.raises(SignalRiskError, match='provider source changed'):
        validate_signal(runtime, prepared, observed(source='OTHER_PROVIDER'))
    with pytest.raises(SignalRiskError, match='precedes'):
        validate_signal(runtime, prepared, observed(timestamp=quote['timestamp'] - 1))
    changed = copy.deepcopy(prepared)
    changed['order']['take_profit'] += 1
    with pytest.raises(SignalRiskError, match='levels or economics changed'):
        validate_signal(runtime, changed, observed())
    bad_clock = observed(timestamp_basis='hfm_server', timestamp_policy='hfm_server_calendar_v1')
    with pytest.raises(SignalRiskError, match='provenance'):
        validate_signal(runtime, prepared, bad_clock)


def test_current_reprice_risk_must_fit_original_budget(runtime):
    prepared = prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    with pytest.raises(SignalRiskError, match='position budget'):
        validate_signal(runtime, prepared, observed(100.02))


@pytest.mark.parametrize('field,value,message', [
    ('day_equity', 11000., 'daily loss'),
    ('peak', 12000., 'drawdown'),
])
def test_persisted_loss_limits_block_without_mutating_baselines(runtime, field, value, message):
    with runtime.paper.db() as db:
        db.execute('UPDATE final_paper_account SET '+field+'=?', (value,))
    before = records(runtime)
    with pytest.raises(SignalRiskError, match=message):
        prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    assert records(runtime) == before


def test_new_utc_day_preview_uses_first_observed_baseline_without_writing(runtime):
    with runtime.paper.db() as db:
        db.execute("UPDATE final_paper_account SET day='2000-01-01',day_equity=100000")
    before = records(runtime)
    prepared = prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    assert prepared['risk']['passed']
    assert records(runtime) == before


def test_position_limit_and_stale_existing_valuation_block(runtime):
    existing(runtime, 'one')
    runtime.paper.configure({'max_positions': 1})
    with pytest.raises(SignalRiskError, match='position limit'):
        prepare_signal(runtime, setup('two'), observed(), 'crypto', 'FIXTURE')
    runtime.paper.configure({'max_positions': 3})
    with runtime.paper.db() as db:
        row = db.execute('SELECT id,order_json FROM final_paper_positions').fetchone()
        order = json.loads(row['order_json'])
        order['last_observation']['timestamp'] = time.time() - 31
        db.execute('UPDATE final_paper_positions SET order_json=? WHERE id=?', (json.dumps(order), row['id']))
    before = records(runtime)
    with pytest.raises(SignalRiskError, match='valuation is stale'):
        prepare_signal(runtime, setup('two'), observed(), 'crypto', 'FIXTURE')
    assert records(runtime) == before


@pytest.mark.parametrize('configuration,message', [
    ({'max_total_risk': .006}, 'total-exposure'),
    ({'max_correlated_risk': .006}, 'same-market'),
    ({'max_leverage': .1}, 'notional-leverage'),
])
def test_open_exposure_limits_rechecked(runtime, configuration, message):
    existing(runtime, 'one')
    runtime.paper.configure(configuration)
    with pytest.raises(SignalRiskError, match=message):
        prepare_signal(runtime, setup('two'), observed(), 'crypto', 'FIXTURE')


def test_new_exposure_after_approval_is_rechecked_without_opening_more_positions(runtime):
    prepared = prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    # This test setup enables paper first; it is not a scanner side effect.
    runtime.paper.configure({'enabled': True})
    prepared = prepare_signal(runtime, setup(), observed(), 'crypto', 'FIXTURE')
    existing(runtime, 'one')
    existing(runtime, 'two')
    existing(runtime, 'three')
    before = records(runtime)
    with pytest.raises(SignalRiskError, match='position limit'):
        validate_signal(runtime, prepared, observed())
    assert records(runtime) == before


def test_stock_paper_entry_mark_exit_uses_verified_contract_sizes(runtime):
    connect(runtime)
    runtime.paper.configure({'enabled': True})
    quote = observed(symbol='#FixtureStock')
    spec = specification(unit_size=10, unit_step=.1, min_units=.1)
    order = runtime.paper.prepare(setup(), quote, 'stocks', '#FixtureStock', spec)
    votes = [{'agent_id': i, 'approved': True, 'decision': 'approve'} for i in range(1, 7)]
    opened = runtime.paper.submit(order, votes, quote)
    runtime.paper.mark('stocks', '#FixtureStock', observed(101, symbol='#FixtureStock'))
    assert runtime.paper.state()['positions'][0]['unrealized_gross_pnl'] > 0
    runtime.paper.mark('stocks', '#FixtureStock', observed(116, symbol='#FixtureStock'))
    state = runtime.paper.state()
    assert state['positions'] == []
    assert state['history'][0]['id'] == opened['id']
    assert state['history'][0]['net_pnl'] < (state['history'][0]['exit'] - order['entry']) * order['units'] * 10
    assert state['statistics']['trades'] == 1


def test_retrieval_only_existing_valuation_does_not_establish_signal_capacity(runtime):
    existing(runtime, 'one')
    with runtime.paper.db() as db:
        row = db.execute('SELECT id,order_json FROM final_paper_positions').fetchone()
        order = json.loads(row['order_json'])
        order['last_observation']['timestamp_kind'] = 'retrieval'
        db.execute('UPDATE final_paper_positions SET order_json=? WHERE id=?', (json.dumps(order), row['id']))
    with pytest.raises(SignalRiskError, match='valuation is stale or unverified'):
        prepare_signal(runtime, setup('two'), observed(), 'crypto', 'FIXTURE')
