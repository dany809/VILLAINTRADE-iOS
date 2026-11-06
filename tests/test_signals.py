"""Signal Scout acceptance with isolated live-provider fixtures, never market evidence."""
import asyncio
import copy
import json
import sqlite3
import time

import pytest

from vtcore.agents import ModelUnavailable
from vtcore.brokers import BrokerError
from vtcore.runtime import Runtime
from vtcore.signals import SignalError, SignalScanner, _strategy_evidence
from test_council_intelligence import model_reply

NOW = 1794000000.0
SPEC = {'unit_size': 1., 'unit_step': .01, 'min_units': .01, 'max_units': 100000.,
        'quote_currency': 'USD', 'account_currency': 'USD', 'source': 'ENGINEERING_FIXTURE_ONLY', 'timestamp': NOW}


class Model:
    configured = True
    config = {'provider': 'fixture', 'model': 'structured-offline-fixture'}

    def __init__(self):
        self.calls = []
        self.scout = 'approve'
        self.dissent = None
        self.transform = None

    def cooldown_info(self):
        return {'active': False, 'remaining_seconds': 0}

    async def infer(self, role, context, *, budget=None):
        self.calls.append((role, copy.deepcopy(context)))
        if budget:
            budget.claim(100)
        if context.get('request_kind') == 'council_v1':
            result = model_reply(context, 'WAIT' if context.get('agent') == self.dissent else 'BUY')
        else:
            result = {'decision': self.scout, 'confidence': .7, 'reason': 'Synthetic test: measured strategy and risk evidence reviewed.',
                      'evidence_keys': ['strategy', 'quote', 'preflight']}
        return self.transform(context, result) if self.transform else result


class Broker:
    source = 'ENGINEERING_FIXTURE_ONLY'

    def __init__(self):
        self.open_positions = []

    async def account(self):
        return {'account_id': 'PRIVATE-IDENTITY', 'source': self.source,
                'currency': 'USD', 'timestamp': time.time(), 'balance': 10000.,
                'equity': 10000., 'free_margin': 9000., 'password': 'PRIVATE-PASSWORD'}

    async def positions(self):
        return copy.deepcopy(self.open_positions)

    async def history(self):
        return []

    async def instrument(self, symbol):
        return dict(SPEC, timestamp=time.time(), provider_symbol=symbol)

    async def preflight(self, order):
        return {**await self.instrument(order['symbol']), 'costs_verified': True,
                'expected_cost': 2., 'margin_verified': True,
                'margin_required': order['units']*10., 'quote_to_account_rate': 1.}

    async def execute(self, *args, **kwargs):
        pytest.fail('Signal scanner attempted actual broker execution')

    async def instruments(self):
        return [{'symbol': 'EURUSD', 'base_currency': 'EUR', 'quote_currency': 'USD', 'calculation_mode': 0, 'path': 'Forex'},
                {'symbol': 'XAUUSD', 'base_currency': 'XAU', 'quote_currency': 'USD', 'path': 'Metals'},
                {'symbol': '#Intel', 'path': 'Stocks/US', 'calculation_mode': 32},
                {'symbol': '#Bitcoin', 'path': 'Crypto Currencies'}]

    async def close(self):
        pass


def quote(watch):
    return {'market': watch['market'], 'symbol': watch['symbol'], 'source': 'ENGINEERING_FIXTURE_ONLY',
            'bid': 99.99, 'ask': 100.01, 'price': 100., 'timestamp': time.time(),
            'timestamp_verified': True, 'executable': True}


def strategy(identity='fixture-sweep'):
    return {'valid': True, 'strategy_valid': True, 'setup_id': identity, 'side': 'buy', 'entry': 100.,
            'stop_loss': 95., 'take_profit': 115., 'timestamp': time.time()-1,
            'checks': [{'step': n, 'name': 'Measured gate '+str(n), 'passed': True,
                        'evidence': {'measured': n, 'threshold': n-1}} for n in range(1, 9)]}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    import vtcore.signals as signals
    monkeypatch.setattr(time, 'time', lambda: NOW)
    runtime = Runtime(tmp_path)
    runtime.broker = Broker()
    runtime.store.set('connected_provider', 'fixture')
    runtime._account_snapshot({'account_id': 'PRIVATE-IDENTITY', 'source': 'ENGINEERING_FIXTURE_ONLY',
                      'currency': 'USD', 'timestamp': NOW, 'balance': 10000., 'equity': 10000.,
                      'free_margin': 9000., 'password': 'PRIVATE-PASSWORD'}, [])
    for symbol in ('#Intel', '#Alpha', '#Bravo', '#Charlie', '#A', '#B', '#C'):
        runtime.store.set('backtest:stocks:'+symbol, {'edge_established': True,
            'source': 'ENGINEERING_FIXTURE_ONLY_NOT_A_PROFITABILITY_CLAIM', 'bars': 1000})
    runtime.ai_config = lambda: {'provider': 'fixture', 'model': 'structured-offline-fixture'}
    model = Model()
    monkeypatch.setattr(signals, 'ModelProvider', lambda config: model)
    scanner = runtime.signals

    async def measure(watch):
        return quote(watch), strategy()
    scanner._measure = measure
    # A successful scout must never reach any trading/lifecycle mutation.
    def forbidden(*args, **kwargs):
        pytest.fail('Read-only Signal Scout attempted an order/proposal mutation')
    runtime.paper.submit = forbidden
    runtime.paper.mark = forbidden
    runtime.gateway.create_proposal = forbidden
    runtime.scan = forbidden
    return runtime, scanner, model


WATCH = {'market': 'stocks', 'symbol': '#Intel', 'timeframe': '5m'}


def paper_dump(runtime):
    with sqlite3.connect(runtime.db_path) as db:
        return {table: db.execute('SELECT * FROM '+table).fetchall()
                for table in ('final_paper_positions', 'final_paper_account', 'final_paper_journal', 'final_paper_equity')}


@pytest.mark.asyncio
async def test_seven_real_protocol_votes_publish_readonly_and_recover(setup):
    runtime, scanner, model = setup
    before = paper_dump(runtime)
    result = await scanner._evaluate(WATCH)
    assert result['published'] is True
    state = scanner.state()
    assert state['total'] == 1 and len(state['signals']) == 1
    signal = state['signals'][0]
    assert signal['approval_count'] == signal['required_approvals'] == 7
    assert {v['agent_id'] for v in signal['votes']} == set(range(1, 8))
    assert all(v['approved'] and v['model_generated'] and v['decision'] == 'approve' for v in signal['votes'])
    assert len(model.calls) == 9  # Scout, six independent specialists, review, synthesis.
    assert signal['mode'] == 'LIVE_RESEARCH' and signal['execution_authorized'] is False
    assert signal['stop'] < signal['entry'] < signal['target'] and signal['net_rr'] > 1.5
    assert paper_dump(runtime) == before and runtime.paper.config()['enabled'] is False
    assert runtime.store.verify_journal() is True
    assert 'PRIVATE-IDENTITY' not in json.dumps(model.calls)
    assert 'PRIVATE-PASSWORD' not in json.dumps(model.calls)
    duplicate = await scanner._evaluate(WATCH)
    assert duplicate['published'] is False and len(model.calls) == 9
    recovered = SignalScanner(runtime)
    assert recovered.detail(signal['id']) == signal
    assert recovered.state()['total'] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('agent', ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot'])
async def test_every_specialist_can_veto_without_signal(setup, agent):
    runtime, scanner, model = setup
    model.dissent = agent
    with pytest.raises(SignalError):
        await scanner._evaluate(WATCH)
    assert scanner.state()['total'] == 0 and paper_dump(runtime)['final_paper_positions'] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('decision', ['reject', 'abstain'])
async def test_scout_can_veto_without_spending_six_council_calls(setup, decision):
    _, scanner, model = setup
    model.scout = decision
    with pytest.raises(SignalError, match='Scout withheld'):
        await scanner._evaluate(WATCH)
    assert len(model.calls) == 1 and scanner.state()['total'] == 0


@pytest.mark.asyncio
async def test_live_mode_keeps_unestablished_research_edge_as_a_hard_blocker(setup):
    runtime, scanner, model = setup
    runtime.store.set('backtest:stocks:#Intel', {'edge_established': False, 'source': 'ENGINEERING_FIXTURE_ONLY'})
    with pytest.raises(SignalError):
        await scanner._evaluate(WATCH)
    assert len(model.calls) == 9 and scanner.state()['total'] == 0
    assert runtime.gateway.list_proposals() == []


@pytest.mark.asyncio
async def test_provider_outage_never_invents_seventh_vote(setup):
    _, scanner, model = setup
    def fail(context, result):
        raise ModelUnavailable('Unavailable', 'AI_RATE_LIMIT')
    model.transform = fail
    with pytest.raises(ModelUnavailable):
        await scanner._evaluate(WATCH)
    assert scanner.state()['total'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['duplicate_id', 'missing', 'fake_vote', 'different_run'])
async def test_transport_vote_corruption_fails_closed(setup, change):
    runtime, scanner, _ = setup
    original = runtime.network.analyze
    async def corrupt(context):
        votes = await original(context)
        if change == 'duplicate_id': votes[0]['agent_id'] = 2
        elif change == 'missing': votes.pop()
        elif change == 'fake_vote': votes[0]['model_generated'] = False
        else: votes[0]['council_run_id'] = 'f'*32
        return votes
    runtime.network.analyze = corrupt
    with pytest.raises(SignalError):
        await scanner._evaluate(WATCH)
    assert scanner.state()['total'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['stale_quote', 'future_quote', 'unverified_quote', 'stale_strategy', 'future_strategy'])
async def test_bad_market_timestamps_block_before_models(setup, kind):
    _, scanner, model = setup
    async def measure(watch):
        q, s = quote(watch), strategy()
        if kind == 'stale_quote': q['timestamp'] -= 30
        if kind == 'future_quote': q['timestamp'] += 30
        if kind == 'unverified_quote': q.update(timestamp=None, timestamp_verified=False, observed_at=NOW)
        if kind == 'stale_strategy': s['timestamp'] -= 1000
        if kind == 'future_strategy': s['timestamp'] += 30
        return q, s
    scanner._measure = measure
    with pytest.raises(ValueError):
        await scanner._evaluate(WATCH)
    assert model.calls == [] and scanner.state()['total'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['strategy', 'config', 'account', 'broker', 'clock', 'model'])
async def test_changed_context_during_deliberation_blocks(setup, change):
    runtime, scanner, model = setup
    def mutate(context, result):
        if context.get('phase') == 'synthesis':
            if change == 'config': scanner.configure({'batch_size': 2})
            elif change == 'strategy': runtime.store.set('strategy', {'risk_fraction': .004})
            elif change == 'account': runtime.store.set('account', dict(runtime.store.get('account'), account_id='NEW-PRIVATE-ACCOUNT'))
            elif change == 'broker': runtime.broker = Broker()
            elif change == 'clock': runtime.mt5_timestamp_basis = lambda: 'changed-fixture-policy'
            elif change == 'model': runtime.ai_config = lambda: {'provider': 'fixture', 'model': 'changed'}
        return result
    model.transform = mutate
    with pytest.raises(SignalError, match='changed'):
        await scanner._evaluate(WATCH)
    assert scanner.state()['total'] == 0


@pytest.mark.asyncio
async def test_changed_completed_setup_and_expired_approval_do_not_publish(setup, monkeypatch):
    _, scanner, model = setup
    count = 0
    async def measure(watch):
        nonlocal count
        count += 1
        return quote(watch), strategy('first' if count == 1 else 'different')
    scanner._measure = measure
    with pytest.raises(SignalError, match='strategy changed'):
        await scanner._evaluate(WATCH)
    assert scanner.state()['total'] == 0
    async def same(watch): return quote(watch), strategy('second')
    scanner._measure = same
    def expire(context, result):
        if context.get('phase') == 'synthesis':
            monkeypatch.setattr(time, 'time', lambda: NOW+30)
        return result
    model.transform = expire
    with pytest.raises(SignalError):
        await scanner._evaluate(WATCH)
    assert scanner.state()['total'] == 0


@pytest.mark.asyncio
async def test_expiry_context_change_and_clock_rollback_are_honest(setup, monkeypatch):
    _, scanner, _ = setup
    await scanner._evaluate(WATCH)
    original = scanner.state()['signals'][0]
    monkeypatch.setattr(time, 'time', lambda: NOW+16)
    assert scanner.detail(original['id'])['status'] == 'expired'
    assert scanner.state(status='active')['total'] == 0
    assert scanner.state(status='expired')['total'] == 1
    monkeypatch.setattr(time, 'time', lambda: NOW-30)
    assert scanner.detail(original['id'])['status'] == 'invalidated'
    monkeypatch.setattr(time, 'time', lambda: NOW)
    scanner.configure({'timeframe': '1m'})
    assert scanner.detail(original['id'])['status'] == 'invalidated'
    assert scanner.detail(original['id'])['votes'] == original['votes']


@pytest.mark.parametrize('changes', [{'markets': [{}]}, {'markets': [['forex']]}, {'markets': ['forex', 'forex']},
    {'timeframe': []}, {'batch_size': 9}, {'batch_size': True}, {'interval_seconds': 14}, {'max_universe': 1001}, {'enabled': True}])
def test_config_rejects_invalid_or_unbounded_input(setup, changes):
    _, scanner, _ = setup
    with pytest.raises(ValueError): scanner.configure(changes)


@pytest.mark.asyncio
async def test_universe_is_classified_balanced_capped_and_durable(setup):
    runtime, scanner, _ = setup
    class Market:
        async def discover(self, query):
            return [{'instrument': 'pool:'+'A'*32}]
    runtime.market_service = lambda: Market()
    runtime.store.set('watchlist', [{'market': 'crypto', 'symbol': '#Intel'}, {'market': 'stocks', 'symbol': 'EURUSD'}])
    catalog = await scanner._universe()
    pairs = {(row['market'], row['symbol']) for row in catalog['rows']}
    assert ('stocks', '#Intel') in pairs and ('crypto', '#Bitcoin') in pairs
    assert ('crypto', '#Intel') not in pairs and ('stocks', 'EURUSD') not in pairs
    assert len([r for r in catalog['unavailable'] if r['code'] == 'SIGNAL_CATALOG_MISMATCH']) == 2
    scanner.configure({'max_universe': 4})
    capped = await scanner._universe()
    assert len(capped['rows']) == 4 and {row['market'] for row in capped['rows']} == set(scanner.config()['markets'])
    assert capped['omitted'] > 0
    assert await SignalScanner(runtime)._universe() == capped


@pytest.mark.asyncio
async def test_dissent_consumes_batch_model_budget_and_cursor_recovers(setup):
    runtime, scanner, model = setup
    scanner.configure({'markets': ['stocks'], 'batch_size': 2})
    async def instruments():
        return [{'symbol': name, 'path': 'Stocks/US', 'calculation_mode': 32} for name in ['#A', '#B', '#C']]
    runtime.broker.instruments = instruments
    model.dissent = 'Alpha'
    await scanner.scan_once()
    assert len(model.calls) == 9
    assert scanner.summary()['coverage']['scanned'] == 2
    assert scanner.state()['total'] == 0
    recovered = SignalScanner(runtime)
    recovered._measure = scanner._measure
    await recovered.scan_once()
    assert recovered.summary()['coverage']['scanned'] == 3
    assert len(model.calls) == 18


@pytest.mark.asyncio
async def test_lifecycle_single_worker_pause_restart_and_no_auto_enable(setup):
    runtime, scanner, _ = setup
    entered, release = asyncio.Event(), asyncio.Event()
    count = 0
    async def controlled():
        nonlocal count
        count += 1
        entered.set()
        await release.wait()
    scanner.scan_once = controlled
    assert scanner.summary()['scout']['enabled'] is False
    assert scanner.request_scan()['accepted'] is True
    await entered.wait()
    assert scanner.request_scan()['accepted'] is False
    assert (await scanner.start())['accepted'] is True and count == 1
    await scanner.shutdown()
    assert runtime.store.get('signals:enabled') is True
    resumed = SignalScanner(runtime)
    resumed.scan_once = controlled
    await resumed.startup()
    await asyncio.sleep(0)
    assert count == 2
    await resumed.pause()
    assert runtime.store.get('signals:enabled') is False and resumed.task is None


@pytest.mark.asyncio
async def test_pause_start_race_keeps_one_worker_and_shutdown_rejects_new_work(setup):
    _, scanner, _ = setup
    entered, cancelling, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    count, active, maximum = 0, 0, 0
    async def controlled():
        nonlocal count, active, maximum
        count += 1
        active += 1
        maximum = max(maximum, active)
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelling.set()
            await release.wait()
            raise
        finally:
            active -= 1
    scanner.scan_once = controlled
    await scanner.start()
    await entered.wait()
    pause = asyncio.create_task(scanner.pause())
    await cancelling.wait()
    start = asyncio.create_task(scanner.start())
    await asyncio.sleep(0)
    assert not start.done() and scanner.request_scan()['accepted'] is False
    entered.clear()
    release.set()
    await pause
    await start
    await entered.wait()
    assert count == 2 and maximum == 1 and scanner.summary()['scout']['running']
    await scanner.shutdown()
    assert (await scanner.start())['accepted'] is False
    assert scanner.request_scan()['accepted'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('metadata', [None, {}, {'unit_size': 1, 'quote_currency': 'USD'}])
async def test_broker_crypto_cannot_fall_back_to_unverified_spot_units(setup, metadata):
    runtime, scanner, model = setup
    async def instrument(symbol): return metadata
    runtime.broker.instrument = instrument
    with pytest.raises(SignalError, match='contract economics'):
        await scanner._evaluate({'market': 'crypto', 'symbol': '#Bitcoin', 'timeframe': '5m'})
    assert model.calls == [] and scanner.state()['total'] == 0


@pytest.mark.asyncio
async def test_audit_write_failure_rolls_back_signal_and_dedup(setup):
    runtime, scanner, _ = setup
    with runtime.store.db() as db:
        db.executescript("""CREATE TRIGGER reject_signal_publication BEFORE INSERT ON final_journal
            WHEN NEW.kind='signal_published' BEGIN SELECT RAISE(ABORT,'injected audit write failure'); END;""")
    with pytest.raises(sqlite3.IntegrityError, match='injected audit'):
        await scanner._evaluate(WATCH)
    with runtime.store.db() as db:
        assert db.execute("SELECT count(*) FROM final_state WHERE key LIKE 'signals:record:%' OR key LIKE 'signals:dedup:%' OR key LIKE 'signals:published:%'").fetchone()[0] == 0
    assert runtime.store.verify_journal() is True


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['entry', 'vote'])
async def test_changed_record_cannot_keep_verified_approval_badge(setup, change):
    runtime, scanner, _ = setup
    await scanner._evaluate(WATCH)
    signal = scanner.state()['signals'][0]
    record = runtime.store.get('signals:record:'+signal['id'])
    if change == 'entry': record['entry'] += 1
    else: record['votes'][0]['reason'] = 'Changed after approval'
    runtime.store.set('signals:record:'+signal['id'], record)
    assert runtime.store.verify_journal() is True  # Unchanged journal still commits original evidence.
    with pytest.raises(SignalError, match='integrity'):
        scanner.detail(signal['id'])
    with pytest.raises(SignalError, match='integrity'):
        scanner.state()


@pytest.mark.asyncio
async def test_filters_apply_before_pagination_and_details_remain_available(setup):
    _, scanner, _ = setup
    for symbol in ['#Alpha', '#Bravo', '#Charlie']:
        await scanner._evaluate({**WATCH, 'symbol': symbol})
    result = scanner.state(limit=1, offset=1, market='stocks', status='active', search='#')
    assert result['total'] == 3 and len(result['signals']) == 1
    filtered = scanner.state(limit=1, search='Bravo')
    assert filtered['total'] == 1 and filtered['signals'][0]['symbol'] == '#Bravo'
    assert scanner.detail(filtered['signals'][0]['id']) is not None
    with pytest.raises(ValueError): scanner.detail('../secret')


@pytest.mark.asyncio
async def test_full_strategy_all_eight_gates_and_risk_reach_actual_specialists(setup):
    from test_final_strategy import complete_setup
    from vtcore.strategy import analyze_strategy
    runtime, scanner, model = setup
    # Existing broker exposure is fixture-sourced, including account-currency
    # risk and notional. No simulated positions or fabricated live rows exist.
    for index in range(19):
        runtime.broker.open_positions.append({'symbol': '#Open'+str(index), 'side': 'buy', 'units': 1.,
            'risk_amount': 1., 'risk_verified': True, 'notional_account': 100., 'notional_verified': True,
            'currency': 'USD', 'source': runtime.broker.source, 'timestamp': NOW})
    before = paper_dump(runtime)
    full = analyze_strategy(*complete_setup())
    full.update(timestamp=NOW-1, setup_id='long-real-shaped-measured-fixture', entry=100., stop_loss=95., take_profit=115.)
    async def measure(watch): return quote(watch), copy.deepcopy(full)
    scanner._measure = measure
    runtime.store.set('backtest:stocks:#Intel', {'edge_established': True, 'bars': 1000,
        'source': 'ENGINEERING_FIXTURE_ONLY_NOT_A_PROFITABILITY_CLAIM',
        'training': {'net_pnl': 10, 'trades': [{'private_test_detail': 'x'*500} for _ in range(1000)]},
        'out_of_sample': {'trade_count': 20, 'net_pnl': -1}, 'configuration': {'huge_unneeded_detail': 'y'*50000}})
    await scanner._evaluate(WATCH)
    bravo = next(c for _, c in model.calls if c.get('agent') == 'Bravo' and c.get('phase') == 'initial')
    delta = next(c for _, c in model.calls if c.get('agent') == 'Delta' and c.get('phase') == 'initial')
    paths = {e['path'] for e in bravo['evidence']}
    assert {f'strategy.checks.step_{i}' for i in range(1, 9)} <= paths
    for row in bravo['evidence']:
        if row['path'].startswith('strategy.checks.step_'):
            assert json.loads(json.loads(row['value']))['passed'] is True
    assert {'preflight.entry', 'preflight.stop_loss', 'preflight.take_profit',
            'preflight.expected_cost', 'preflight.risk_amount', 'preflight.net_rr'} <= {e['path'] for e in delta['evidence']}
    assert json.loads(next(e['value'] for e in delta['evidence'] if e['path'] == 'positions.0.count')) == 19
    assert paper_dump(runtime) == before
    assert scanner.state()['signals'][0]['strategy'] == full


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['missing_tick', 'unverified', 'stale', 'future', 'wrong_symbol'])
async def test_unusable_quote_never_launches_historical_requests(setup, failure):
    runtime, scanner, model = setup
    calls = []
    class Market:
        async def quote(self, market, symbol):
            calls.append('quote')
            if failure == 'missing_tick':
                raise BrokerError('Fixture has no tick', code='MT5_MARKET_DATA_UNAVAILABLE')
            result = quote(WATCH)
            if failure == 'unverified': result['timestamp_verified'] = False
            elif failure == 'stale': result['timestamp'] -= 30
            elif failure == 'future': result['timestamp'] += 30
            elif failure == 'wrong_symbol': result['symbol'] = '#Different'
            return result
        async def candles(self, *args, **kwargs):
            calls.append('candles')
            pytest.fail('Unusable quote launched a historical request')
    runtime.market_service = lambda: Market()
    with pytest.raises((ValueError, BrokerError)):
        await SignalScanner._measure(scanner, WATCH)
    assert calls == ['quote'] and model.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize('cancel', [False, True])
async def test_history_fetches_start_after_quote_and_are_drained_on_failure(setup, cancel):
    runtime, scanner, model = setup
    quote_entered, quote_release, both_started = asyncio.Event(), asyncio.Event(), asyncio.Event()
    active = set()
    finished = set()
    class Market:
        async def quote(self, market, symbol):
            quote_entered.set()
            await quote_release.wait()
            return quote(WATCH)
        async def candles(self, market, symbol, timeframe, count):
            active.add(timeframe)
            if len(active) == 2: both_started.set()
            try:
                await both_started.wait()
                if not cancel and timeframe == '1h':
                    raise BrokerError('Fixture unavailable history', code='CANDLES_UNAVAILABLE')
                await asyncio.Event().wait()
            finally:
                active.discard(timeframe)
                finished.add(timeframe)
    runtime.market_service = lambda: Market()
    worker = asyncio.create_task(SignalScanner._measure(scanner, WATCH))
    await quote_entered.wait()
    assert not active
    quote_release.set()
    await both_started.wait()
    if cancel: worker.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else BrokerError):
        await worker
    assert not active and finished == {'1h', '5m'} and model.calls == []


def test_scoped_diagnostics_keep_candidate_rejections_out_of_worker_faults(setup):
    runtime, scanner, _ = setup
    rejected = scanner._diagnostic(WATCH, BrokerError('Fixture tick invalid', validation_reason='timestamp_invalid'))
    assert rejected['scope'] == 'candidate'
    assert scanner.summary()['scout']['last_candidate'] == rejected
    assert scanner.summary()['scout']['last_error'] is None
    ordinary = scanner._diagnostic(WATCH, SignalError('No completed setup', 'SIGNAL_AWAITING_SETUP'))
    assert scanner.summary()['scout']['last_candidate'] == ordinary
    provider = scanner._diagnostic(WATCH, ModelUnavailable('Fixture quota', 'AI_RATE_LIMIT'))
    assert provider['scope'] == 'provider' and scanner.summary()['scout']['last_error'] == provider
    fault = scanner._diagnostic(None, RuntimeError('PRIVATE-INTERNAL-DETAIL'))
    assert fault['scope'] == 'worker' and scanner.summary()['scout']['last_error'] == fault
    assert 'PRIVATE-INTERNAL-DETAIL' not in json.dumps(scanner.summary())
    assert runtime.store.get('signals:diagnostics') == [rejected, ordinary, provider, fault]


def test_existing_candidate_error_is_reclassified_without_erasing_history(setup):
    runtime, scanner, _ = setup
    legacy = {**WATCH, 'checked_at': NOW-30, 'code': 'PROVIDER_DATA_INVALID', 'validation_reason': 'timestamp_invalid'}
    progress = scanner._progress()
    progress['last_error'] = legacy
    runtime.store.set('signals:progress', progress)
    runtime.store.set('signals:diagnostics', [legacy])
    state = scanner.summary()
    assert state['scout']['last_error'] is None
    assert state['scout']['last_candidate'] == {**legacy, 'scope': 'candidate'}
    assert state['diagnostics'] == [legacy]
    assert runtime.store.get('signals:progress')['last_error'] == legacy


@pytest.mark.asyncio
async def test_unquoted_candidate_does_not_block_round_robin_or_raise_scanner_fault(setup):
    runtime, scanner, model = setup
    scanner.configure({'markets': ['stocks'], 'batch_size': 2})
    async def instruments():
        return [{'symbol': name, 'path': 'Stocks/US'} for name in ('#AIB', '#Intel', '#Next')]
    runtime.broker.instruments = instruments
    seen = []
    async def evaluate(watch, allow_review=True):
        seen.append(watch['symbol'])
        if watch['symbol'] == '#AIB':
            raise BrokerError('Fixture absent tick', code='MT5_MARKET_DATA_UNAVAILABLE')
        return {'published': False, 'reviewed': False, 'reason': 'Fixture has no completed setup', 'code': 'SIGNAL_AWAITING_SETUP'}
    scanner._evaluate = evaluate
    await scanner.scan_once()
    assert seen == ['#AIB', '#Intel'] and scanner._progress()['cursor'] == 2
    first = scanner.summary()
    assert first['coverage']['scanned'] == first['coverage']['blocked'] == 2
    assert first['scout']['last_error'] is None and first['scout']['last_candidate']['symbol'] == '#Intel'
    await scanner.scan_once()
    assert seen == ['#AIB', '#Intel', '#Next'] and scanner._progress()['cursor'] == 0
    assert scanner.summary()['coverage']['scanned'] == 3 and model.calls == []
    assert {d['symbol'] for d in scanner.summary()['diagnostics']} == {'#AIB', '#Intel', '#Next'}


@pytest.mark.asyncio
async def test_worker_fault_survives_failing_batch_then_clears_after_recovery(setup):
    runtime, scanner, _ = setup
    scanner.configure({'markets': ['stocks'], 'batch_size': 1})
    async def evaluate(watch, allow_review=True):
        raise RuntimeError('Fixture internal worker error')
    scanner._evaluate = evaluate
    await scanner.scan_once()
    assert scanner.summary()['scout']['last_error']['scope'] == 'worker'
    async def recovered(watch, allow_review=True):
        return {'published': False, 'reviewed': False, 'reason': 'No completed setup'}
    scanner._evaluate = recovered
    await scanner.scan_once()
    state = scanner.summary()
    assert state['scout']['last_error'] is None
    assert state['scout']['last_candidate']['scope'] == 'candidate'
    assert any(row['scope'] == 'worker' for row in state['diagnostics'])


@pytest.mark.asyncio
async def test_valid_structured_scout_response_clears_previous_provider_fault(setup):
    _, scanner, model = setup
    scanner._diagnostic(WATCH, ModelUnavailable('Fixture old outage', 'AI_NETWORK'))
    model.scout = 'abstain'
    with pytest.raises(SignalError, match='Scout withheld'):
        await scanner._evaluate(WATCH)
    assert len(model.calls) == 1 and scanner.summary()['scout']['last_error'] is None
    assert scanner.summary()['diagnostics'][0]['scope'] == 'provider'


@pytest.mark.asyncio
@pytest.mark.parametrize('code,status', [('AI_AUTH', 401), ('AI_RATE_LIMIT', 429)])
async def test_specialist_provider_failure_remains_actionable_after_scout_succeeds(setup, code, status):
    runtime, scanner, model = setup
    scanner.configure({'markets': ['stocks'], 'batch_size': 1})
    def unavailable(context, result):
        if context.get('request_kind') == 'council_v1' and context.get('agent') == 'Alpha':
            raise ModelUnavailable('Fixture specialist failure', code,
                                   {'http_status': status, 'retry_after_seconds': 37, 'provider': 'fixture'})
        return result
    model.transform = unavailable
    await scanner.scan_once()
    state = scanner.state()
    assert state['total'] == 0 and model.calls[0][1].get('request_kind') != 'council_v1'
    fault = state['scout']['last_error']
    assert fault['scope'] == 'provider' and fault['code'] == code and fault['http_status'] == status
    assert fault['retry_after_seconds'] == 37 and fault['council_agent'] == 'Alpha'
    assert state['scout']['last_candidate']['code'] == 'SIGNAL_NOT_UNANIMOUS'
    assert runtime.paper.state()['positions'] == []


@pytest.mark.asyncio
async def test_catalog_excludes_only_explicit_disabled_and_close_only_contracts(setup):
    runtime, scanner, _ = setup
    scanner.configure({'markets': ['stocks', 'crypto']})
    async def instruments():
        return [{'symbol': '#Disabled', 'path': 'Stocks/US', 'trade_mode': 0},
                {'symbol': '#CloseOnly', 'path': 'Crypto Currencies', 'trade_mode': 3},
                {'symbol': '#Hidden', 'path': 'Stocks/US', 'trade_mode': 4, 'visible': False, 'select': False},
                {'symbol': '#Unknown', 'path': 'Stocks/US'},
                {'symbol': '#BooleanNotMode', 'path': 'Stocks/US', 'trade_mode': False}]
    class Market:
        async def discover(self, query): return []
    runtime.market_service = lambda: Market()
    runtime.broker.instruments = instruments
    runtime.store.set('watchlist', [{'market': 'stocks', 'symbol': '#Disabled'}])
    catalog = await scanner._universe()
    names = {r['symbol'] for r in catalog['rows']}
    assert '#Disabled' not in names and '#CloseOnly' not in names
    assert {'#Hidden', '#Unknown', '#BooleanNotMode', 'SOLUSD', 'BTCUSD'} <= names
    assert catalog['excluded'] == 2 and catalog['excluded_per_market'] == {'stocks': 1, 'crypto': 1}
    assert catalog['discovered'] == len(catalog['rows'])+catalog['omitted']+catalog['excluded']
    reasons = {r['code']: r for r in catalog['unavailable']}
    assert reasons['SIGNAL_INSTRUMENT_DISABLED']['symbols'] == ['#Disabled']
    assert reasons['SIGNAL_INSTRUMENT_CLOSE_ONLY']['count'] == 1
    assert 'SIGNAL_CATALOG_MISMATCH' not in reasons
    async def ordinary(watch, allow_review=True):
        return {'published': False, 'reviewed': False, 'reason': 'No setup'}
    scanner._evaluate = ordinary
    await scanner.scan_once()
    assert scanner.summary()['coverage']['excluded'] == 2
    assert scanner.summary()['coverage']['per_market']['stocks']['excluded'] == 1
