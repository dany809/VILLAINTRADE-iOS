"""Explicit market-clock integration; all accounts, prices and votes are fixtures."""
import asyncio
import json
import time

import pytest

import vtcore.brokers as brokers
import vtcore.runtime as runtime_module
from vtcore.mt5_time import MT5MarketClock
from vtcore.paper import PaperError
from vtcore.runtime import Runtime


class BrokerFixture:
    instances = []

    def __init__(self, **credentials):
        self.credentials = credentials
        self.market_timestamp_basis = credentials.get('market_timestamp_basis', 'utc')
        self.history_time_policy = credentials.get('history_time_policy', 'utc')
        self.time_policy = MT5MarketClock(self.market_timestamp_basis).setting
        self.closed = False
        self.instances.append(self)

    async def account(self):
        return {'account_id': 'ENGINEERING_ACCOUNT_ONLY', 'source': 'metatrader5-terminal',
                'timestamp': time.time(), 'currency': 'USD', 'balance': 10000,
                'equity': 10000, 'free_margin': 9000}

    async def positions(self):
        return []

    async def history(self):
        return []

    async def close(self):
        self.closed = True


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    # A normal HFM winter date, outside the deliberately unverified DST days.
    monkeypatch.setattr(time, 'time', lambda: 1793361097.0)
    BrokerFixture.instances = []
    monkeypatch.setattr(brokers, 'MT5Broker', BrokerFixture)
    result = Runtime(tmp_path)
    monkeypatch.setattr(result, 'ensure_account_monitor', lambda: None)
    return result


def quote(basis='utc', price=100):
    stamp = time.time()
    raw = stamp + (7200 if basis == 'hfm_server' else 0)
    return {'source': 'metatrader5-terminal', 'market': 'forex', 'symbol': 'EURUSD',
            'timestamp': stamp, 'bid': price-.01, 'ask': price+.01,
            **MT5MarketClock(basis).metadata(raw, stamp)}


def approvals():
    return [{'agent_id': i, 'approved': True, 'decision': 'approve'} for i in range(1, 7)]


def open_position(runtime, basis='utc'):
    runtime.paper.configure({'enabled': True})
    order = runtime.paper.prepare(
        {'valid': True, 'side': 'buy', 'stop_loss': 95, 'take_profit': 115,
         'setup_id': 'ENGINEERING_SWEEP_ONLY'}, quote(basis), 'forex', 'EURUSD',
        {'unit_size': 1, 'quote_currency': 'USD', 'unit_step': .01, 'min_units': .01})
    runtime.paper.submit(order, approvals(), quote(basis))
    return order


@pytest.mark.asyncio
async def test_default_is_utc_and_setting_is_explicit_and_persists_encrypted(runtime, tmp_path, monkeypatch):
    assert runtime.state()['connection']['market_timestamp_basis'] == 'utc'
    await runtime.connect('mt5', {'path': 'ENGINEERING_FIXTURE_ONLY'})
    assert runtime.broker.market_timestamp_basis == 'utc'
    await runtime.connect('mt5', {'path': 'ENGINEERING_FIXTURE_ONLY',
                                  'password': 'NOT_A_REAL_PASSWORD_FIXTURE',
                                  'market_timestamp_basis': 'hfm_server'})
    assert runtime.security.credentials.get('broker.mt5')['market_timestamp_basis'] == 'hfm_server'
    assert b'NOT_A_REAL_PASSWORD_FIXTURE' not in runtime.db_path.read_bytes()
    runtime.store.set('research30_preservation_fixture', {'start': 1780000000, 'observations': [1, 2]})
    await runtime.shutdown()
    restored = Runtime(tmp_path)
    monkeypatch.setattr(restored, 'ensure_account_monitor', lambda: None)
    try:
        await restored.startup()
        assert restored.broker.market_timestamp_basis == 'hfm_server'
        assert restored.state()['connection']['market_timestamp_basis'] == 'hfm_server'
        assert restored.store.get('research30_preservation_fixture') == {'start': 1780000000, 'observations': [1, 2]}
        assert restored.gateway.execution_enabled is False
        await restored.disconnect()
        assert restored.security.credentials.get('broker.mt5') is None
        assert restored.state()['connection']['market_timestamp_basis'] == 'hfm_server'
    finally:
        await restored.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize('active', ['monitoring', 'paper_position', 'uncertain_order'])
async def test_policy_change_rejected_before_native_initialization_and_without_data_reset(runtime, monkeypatch, active):
    await runtime.connect('mt5', {})
    old = runtime.broker
    if active == 'monitoring':
        runtime.store.set('monitor_enabled', True)
    elif active == 'paper_position':
        open_position(runtime)
    else:
        original_status = runtime.gateway.status
        monkeypatch.setattr(runtime.gateway, 'status', lambda: {**original_status(), 'unreconciled_orders': 1})
    before = runtime.paper.state()
    with pytest.raises(brokers.BrokerError) as error:
        await runtime.connect('mt5', {'market_timestamp_basis': 'hfm_server'})
    assert error.value.code == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
    assert runtime.broker is old and not old.closed
    assert len(BrokerFixture.instances) == 1
    assert runtime.paper.state() == before
    assert runtime.mt5_timestamp_basis() == 'utc'
    assert runtime.security.credentials.get('broker.mt5') == {}


@pytest.mark.asyncio
async def test_disconnect_cannot_bypass_policy_guard_and_same_policy_can_reconnect(runtime):
    await runtime.connect('mt5', {'market_timestamp_basis': 'hfm_server'})
    open_position(runtime, 'hfm_server')
    before = runtime.paper.state()
    await runtime.disconnect()
    with pytest.raises(brokers.BrokerError) as error:
        await runtime.connect('mt5', {})
    assert error.value.code == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
    assert len(BrokerFixture.instances) == 1
    assert runtime.paper.state() == before
    await runtime.connect('mt5', {'market_timestamp_basis': 'hfm_server'})
    assert runtime.paper.state() == before
    assert runtime.state()['connection']['market_timestamp_basis'] == 'hfm_server'


@pytest.mark.asyncio
async def test_invalid_basis_never_initializes_sdk_or_persists(runtime):
    for value in (None, True, 'auto', 'UTC', '+02:00'):
        with pytest.raises(brokers.BrokerError) as error:
            await runtime.connect('mt5', {'market_timestamp_basis': value})
        assert error.value.code == 'MT5_CLOCK_POLICY_INVALID'
    assert not BrokerFixture.instances
    assert runtime.security.credentials.get('broker.mt5') is None
    assert runtime.mt5_timestamp_basis() == 'utc'


@pytest.mark.asyncio
async def test_recorded_position_policy_protects_reconnect_even_if_saved_setting_differs(runtime):
    open_position(runtime, 'hfm_server')
    # The ledger is authoritative even if settings are restored separately.
    runtime.store.set('mt5_market_timestamp_basis', 'utc')
    with pytest.raises(brokers.BrokerError) as error:
        await runtime.connect('mt5', {})
    assert error.value.code == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
    assert not BrokerFixture.instances


@pytest.mark.asyncio
async def test_replacement_waits_for_complete_scan_before_using_new_clock(runtime, monkeypatch):
    await runtime.connect('mt5', {})
    old = runtime.broker
    entered, release = asyncio.Event(), asyncio.Event()

    class Feed:
        async def quote(self, *args):
            entered.set()
            await release.wait()
            assert runtime.broker is old
            return quote()

        async def candles(self, *args, **kwargs):
            return [{'timestamp': time.time()-3600, 'open': 100, 'high': 101,
                     'low': 99, 'close': 100, 'volume': 1}]

    monkeypatch.setattr(runtime, 'market_service', lambda: Feed())
    monkeypatch.setattr(runtime_module, 'analyze_strategy', lambda *args:
                        {'valid': False, 'timestamp': time.time()-1})
    scan = asyncio.create_task(runtime.scan({'market': 'forex', 'symbol': 'EURUSD'}))
    await asyncio.wait_for(entered.wait(), 2)
    change = asyncio.create_task(runtime.connect('mt5', {'market_timestamp_basis': 'hfm_server'}))
    try:
        await asyncio.sleep(.01)
        assert not change.done() and len(BrokerFixture.instances) == 1
        release.set()
        await asyncio.wait_for(asyncio.gather(scan, change), 2)
        assert runtime.broker.market_timestamp_basis == 'hfm_server'
        assert old.closed
    finally:
        release.set()
        for task in (scan, change):
            if not task.done(): task.cancel()
        await asyncio.gather(scan, change, return_exceptions=True)


@pytest.mark.asyncio
async def test_monitor_start_cannot_interleave_with_connection_policy_validation(runtime, monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()
    original = BrokerFixture.account

    async def held_account(self):
        entered.set()
        await release.wait()
        return await original(self)

    async def waiting():
        await asyncio.Event().wait()

    monkeypatch.setattr(BrokerFixture, 'account', held_account)
    monkeypatch.setattr(runtime, '_loop', waiting)
    monkeypatch.setattr(runtime, '_account_loop', waiting)
    connection = asyncio.create_task(runtime.connect('mt5', {'market_timestamp_basis': 'hfm_server'}))
    await asyncio.wait_for(entered.wait(), 2)
    start = asyncio.create_task(runtime.start())
    try:
        await asyncio.sleep(.01)
        assert not start.done()
        assert runtime.store.get('monitor_enabled', False) is False
        release.set()
        await asyncio.wait_for(asyncio.gather(connection, start), 2)
        assert runtime.broker.market_timestamp_basis == 'hfm_server'
        assert runtime.store.get('monitor_enabled') is True
    finally:
        release.set()
        for task in (connection, start):
            if not task.done(): task.cancel()
        await asyncio.gather(connection, start, return_exceptions=True)
        await runtime.shutdown()


@pytest.mark.asyncio
async def test_background_mark_discards_quote_from_replaced_connection(runtime, monkeypatch):
    open_position(runtime)
    before = runtime.paper.state()
    entered, release = asyncio.Event(), asyncio.Event()
    runtime.broker = object()

    async def no_sync():
        pass

    class Feed:
        async def quote(self, *args):
            entered.set()
            await release.wait()
            return quote(price=94)  # Would trigger a simulated stop if consumed.

    monkeypatch.setattr(runtime, 'sync_account', no_sync)
    monkeypatch.setattr(runtime, 'sync_phantom', no_sync)
    monkeypatch.setattr(runtime, 'market_service', lambda: Feed())
    monitor = asyncio.create_task(runtime._account_loop())
    try:
        await asyncio.wait_for(entered.wait(), 2)
        runtime.broker = object()
        release.set()
        await asyncio.sleep(.01)
        assert runtime.paper.state() == before
    finally:
        release.set()
        monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)


def test_paper_provenance_survives_restart_and_policy_change_cannot_mark_or_close(runtime, tmp_path):
    open_position(runtime, 'hfm_server')
    restored = Runtime(tmp_path)
    before = restored.paper.state()
    position = before['positions'][0]
    for stage in ('prepared_observation', 'fill_observation', 'last_observation'):
        observation = position['order'][stage]
        assert observation['timestamp_policy'] == 'hfm_server_calendar_v1'
        assert observation['timestamp_basis'] == 'hfm_server'
        assert observation['provider_timestamp_raw'] - observation['timestamp'] == 7200
    for close_id in (None, position['id'], 'all'):
        with pytest.raises(PaperError, match='timestamp policy differs'):
            restored.paper.mark('forex', 'EURUSD', quote('utc', price=94), close_id)
        assert restored.paper.state() == before
    restored.paper.mark('forex', 'EURUSD', quote('hfm_server'), position['id'])
    assert len(restored.paper.state()['history']) == 1


def test_paper_submit_rejects_policy_change_during_consensus(runtime):
    runtime.paper.configure({'enabled': True})
    order = runtime.paper.prepare(
        {'valid': True, 'side': 'buy', 'stop_loss': 95, 'take_profit': 115,
         'setup_id': 'ENGINEERING_SWEEP_ONLY'}, quote(), 'forex', 'EURUSD',
        {'unit_size': 1, 'quote_currency': 'USD', 'unit_step': .01, 'min_units': .01})
    with pytest.raises(PaperError, match='timestamp policy changed'):
        runtime.paper.submit(order, approvals(), quote('hfm_server'))
    assert not runtime.paper.state()['positions']


def test_paper_cannot_open_same_instrument_under_mixed_clock_policies(runtime):
    open_position(runtime)
    order = runtime.paper.prepare(
        {'valid': True, 'side': 'buy', 'stop_loss': 95, 'take_profit': 115,
         'setup_id': 'ENGINEERING_SECOND_SWEEP_ONLY'}, quote('hfm_server'), 'forex', 'EURUSD',
        {'unit_size': 1, 'quote_currency': 'USD', 'unit_step': .01, 'min_units': .01})
    with pytest.raises(PaperError, match='another timestamp policy'):
        runtime.paper.submit(order, approvals(), quote('hfm_server'))
    assert len(runtime.paper.state()['positions']) == 1


def test_legacy_paper_position_is_utc_and_keeps_history_intact(runtime):
    open_position(runtime)
    with runtime.paper.db() as db:
        row = db.execute('SELECT id,order_json FROM final_paper_positions').fetchone()
        legacy = json.loads(row['order_json'])
        for stage in ('prepared_observation', 'fill_observation', 'last_observation'):
            for field in ('timestamp_basis', 'timestamp_policy', 'provider_timestamp_raw', 'timestamp_offset_seconds'):
                legacy[stage].pop(field, None)
        db.execute('UPDATE final_paper_positions SET order_json=? WHERE id=?', (json.dumps(legacy), row['id']))
    with pytest.raises(PaperError, match='timestamp policy differs'):
        runtime.paper.mark('forex', 'EURUSD', quote('hfm_server'))
    runtime.paper.mark('forex', 'EURUSD', quote(), row['id'])
    closed = runtime.paper.state()['history'][0]
    assert closed['id'] == row['id']
    assert closed['order']['fill_observation'] == legacy['fill_observation']


@pytest.mark.parametrize('change', [
    {'timestamp_offset_seconds': 0}, {'provider_timestamp_raw': 1793361097.0},
    {'timestamp_policy': 'invented_v2'}, {'timestamp_basis': 'auto'},
])
def test_inconsistent_paper_timestamp_provenance_is_rejected(runtime, change):
    with pytest.raises(PaperError, match='timestamp'):
        runtime.paper.mark('forex', 'EURUSD', {**quote('hfm_server'), **change})


@pytest.mark.asyncio
async def test_http_rejected_clock_change_preserves_proposals_and_success_invalidates(runtime, monkeypatch):
    import importlib
    import httpx
    from vtcore.execution import _json
    from vtcore.security import totp_code
    monkeypatch.setenv('VT_DATA_DIR', str(runtime.data_dir/'module-data'))
    app = importlib.import_module('final_app').create_app(runtime.data_dir)
    current = app.state.runtime
    monkeypatch.setattr(current, 'ensure_account_monitor', lambda: None)
    password = 'ENGINEERING_PASSWORD_ONLY_2026'
    secret = current.security.setup(password)['secret']
    first = current.security.login(password)['token']
    counter = int(time.time()//30)
    current.security.enable_totp(first, totp_code(secret, counter))
    token = current.security.login(password, totp_code(secret, counter+1))['token']
    headers = {'Authorization': 'Bearer '+token}
    immutable = [{}, [], {}, {}]
    with current.store.db() as db:
        db.execute('''INSERT INTO gate_proposals
            (id,fingerprint,created,expires,order_json,decisions_json,quote_json,
             account_json,integrity,state,updated)
             VALUES('clock-fixture','clock-fixture',?,?,?,?,?,?,?,'pending',?)''',
                   (time.time(), time.time()+300, *map(_json, immutable),
                    current.security.sign(_json(immutable)), time.time()))
        before = dict(db.execute("SELECT * FROM gate_proposals WHERE id='clock-fixture'").fetchone())
    assert current.gateway.status()['proposal_data_valid']
    current.store.set('monitor_enabled', True)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8000') as client:
            for basis, status, code in (('hfm_server', 409, 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'),
                                        ('auto', 422, 'MT5_CLOCK_POLICY_INVALID')):
                response = await client.post('/api/final/accounts/connect', headers=headers,
                                             json={'provider': 'mt5', 'credentials': {'market_timestamp_basis': basis}})
                assert response.status_code == status
                assert response.json()['code'] == code
                with current.store.db() as db:
                    assert dict(db.execute("SELECT * FROM gate_proposals WHERE id='clock-fixture'").fetchone()) == before
                assert not BrokerFixture.instances
            current.store.set('monitor_enabled', False)
            success = await client.post('/api/final/accounts/connect', headers=headers,
                                        json={'provider': 'mt5', 'credentials': {'market_timestamp_basis': 'hfm_server'}})
            assert success.status_code == 200 and success.json()['synchronized']
            assert current.gateway.get_proposal('clock-fixture')['state'] == 'cancelled'
            assert current.gateway.execution_enabled is False
    finally:
        await current.shutdown()
