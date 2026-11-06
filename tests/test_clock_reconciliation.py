"""Reconcile two released clock settings without real accounts or transactions."""
import asyncio
from datetime import datetime, timezone
import time

import pytest

from test_ecosystem_api import app, client, auth
from test_terminal_clock_upgrade import Shifted
from test_mt5_stabilization import SharedTerminal
from vtcore import brokers
from vtcore.brokers import BrokerError, MT5Broker
from vtcore.mt5_time import MT5MarketClock, MT5TimeError, market_timestamp_provenance
from vtcore.paper import PaperEngine, PaperError
from vtcore.runtime import Runtime


def epoch(value):
    return datetime.fromisoformat(value).timestamp()


def test_distinct_opt_in_profiles_are_not_silent_aliases():
    # The legacy archive assumed the conventional EU hour. The released
    # calendar profile deliberately rejects the entire unverified date.
    raw = epoch('2026-03-29T12:00:00+00:00')
    with pytest.raises(MT5TimeError, match='hfm_transition_day_unverified'):
        MT5MarketClock('hfm_server').normalize(raw)
    legacy = MT5MarketClock.from_setting('hfm-server-eu')
    assert legacy.normalize(raw) == raw-10800
    assert legacy.policy == 'hfm_server_eu_legacy_v1'
    assert legacy.policy != MT5MarketClock('hfm_server').policy
    for basis in ('utc', 'hfm_server', 'hfm_server_eu'):
        clock = MT5MarketClock(basis)
        assert MT5MarketClock.from_setting(clock.setting) == clock


@pytest.mark.asyncio
async def test_both_profiles_retain_consistent_paper_and_research_provenance(monkeypatch):
    now = epoch('2026-11-02T12:00:00+00:00')
    monkeypatch.setattr(time, 'time', lambda: now)
    for basis in ('hfm_server', 'hfm_server_eu'):
        broker = MT5Broker(module=Shifted(now-.5), market_timestamp_basis=basis)
        try:
            quote = await broker.quote('forex', 'EURUSD')
            observed = PaperEngine._observation(quote, 'forex', 'EURUSD')
            assert observed['timestamp_basis'] == basis
            assert observed['provider_timestamp_raw'] == quote['raw_provider_timestamp']
            assert observed['timestamp_offset_seconds'] == 7200
            rows = await broker.candles('forex', 'EURUSD', '5m')
            report = market_timestamp_provenance(rows)
            assert report['timestamp_policy'] == MT5MarketClock(basis).policy
            assert report['offsets_seconds'] == [7200]
            assert report['observations'] == len(rows)
            corrupt = dict(quote, timestamp_policy='utc_v1')
            with pytest.raises(PaperError):
                PaperEngine._observation(corrupt, 'forex', 'EURUSD')
        finally:
            await broker.close()


@pytest.mark.asyncio
async def test_inflight_candle_batch_keeps_one_immutable_interpretation(monkeypatch):
    now = epoch('2026-11-02T12:00:00+00:00')
    monkeypatch.setattr(time, 'time', lambda: now)
    broker = MT5Broker(module=Shifted(now-.5), time_policy='hfm-server-eu')
    original = broker._call

    async def changed_during_read(name, *args, **kwargs):
        result = await original(name, *args, **kwargs)
        if name == 'copy_rates_from_pos':
            broker.set_time_policies('utc', 'utc')
        return result

    monkeypatch.setattr(broker, '_call', changed_during_read)
    try:
        rows = await broker.candles('forex', 'EURUSD', '5m', include_forming=True)
        assert broker.market_timestamp_basis == 'utc'
        assert all(row['timestamp_policy'] == 'hfm_server_eu_legacy_v1' for row in rows)
        assert all(row['provider_timestamp_raw']-row['timestamp'] == 7200 for row in rows)
        assert market_timestamp_provenance(rows)['timestamp_basis'] == 'hfm_server_eu'
        with pytest.raises(BrokerError) as caught:
            await broker.quote('forex', 'EURUSD')
        assert caught.value.validation_reason == 'timestamp_in_future'
    finally:
        await broker.close()


def attached_factory(monkeypatch):
    class Attached(MT5Broker):
        def __init__(self, **kwargs):
            super().__init__(module=Shifted(time.time()-.5), **kwargs)
    monkeypatch.setattr(brokers, 'MT5Broker', Attached)
    return Attached


@pytest.fixture
def shared_runtime(tmp_path, monkeypatch):
    """Exercise actual adapter ownership on one isolated native SDK fixture."""
    native = SharedTerminal()
    class Injected(MT5Broker):
        def __init__(self, **kwargs):
            super().__init__(module=native, **kwargs)
    monkeypatch.setattr(brokers, 'MT5Broker', Injected)
    def create():
        rt = Runtime(tmp_path)
        monkeypatch.setattr(rt, 'ensure_account_monitor', lambda: None)
        return rt
    return create, native


@pytest.mark.asyncio
async def test_unrelated_saved_profile_rejection_preserves_active_native_owner(shared_runtime):
    create, native = shared_runtime
    rt = create()
    await rt.connect('mt5', {'market_timestamp_basis':'hfm_server'})
    old = rt.broker
    rt.store.set('mt5_time_policies', {'UNRELATED_FIXTURE_ACCOUNT':{'market':'utc','history':'utc'}})
    rt.store.set('monitor_enabled', True)
    try:
        with pytest.raises(BrokerError) as caught:
            await rt.connect('mt5', {})
        assert caught.value.code == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
        assert rt.broker is old and not old._replaced
        assert native.initializations == 1
        assert (await old.account())['source'] == 'metatrader5-terminal'
    finally:
        await old.close()


@pytest.mark.asyncio
async def test_saved_explicit_history_restores_with_monitoring(shared_runtime):
    create, native = shared_runtime
    rt = create()
    await rt.connect('mt5', {'market_timestamp_basis':'hfm_server','history_time_policy':'hfm-server-eu'})
    credentials = rt.security.credentials.get('broker.mt5')
    rt.store.set('monitor_enabled', True)
    await rt.broker.close()
    restored = create()
    try:
        await restored.connect('mt5', credentials, persist=False)
        assert restored.broker.history_time_policy == 'hfm-server-eu'
        assert restored.broker.market_timestamp_basis == 'hfm_server'
        assert restored.store.get('monitor_enabled') is True
    finally:
        if restored.broker:
            await restored.broker.close()


@pytest.mark.asyncio
async def test_archive_map_only_history_survives_second_monitored_restart(shared_runtime):
    create, native = shared_runtime
    rt = create()
    probe = brokers.MT5Broker()
    await probe.account()
    key = str(probe._account_identity)
    await probe.close()
    profiles = {key:{'market':'hfm-server-eu','history':'hfm-server-eu'}}
    rt.store.set('mt5_time_policies', profiles)
    rt.store.set('monitor_enabled', True)
    await rt.connect('mt5', {}, persist=False)
    await rt.broker.close()
    restored = create()
    try:
        await restored.connect('mt5', {}, persist=False)
        assert restored.broker.history_time_policy == 'hfm-server-eu'
        assert restored.broker.market_timestamp_basis == 'hfm_server_eu'
        assert restored.store.get('mt5_time_policies') == profiles
    finally:
        if restored.broker:
            await restored.broker.close()


@pytest.mark.asyncio
async def test_unknown_target_cannot_retire_active_owner_before_policy_resolution(shared_runtime):
    create, native = shared_runtime
    rt = create()
    await rt.connect('mt5', {})
    old = rt.broker
    rt.store.set('monitor_enabled', True)
    try:
        with pytest.raises(BrokerError) as caught:
            await rt.connect('mt5', {'login':777777})
        assert caught.value.code == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
        assert native.initializations == 1 and not old._replaced
        assert (await old.account())['source'] == 'metatrader5-terminal'
    finally:
        await old.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('login', [41, '41', '0041'])
@pytest.mark.parametrize('server', ['HFM-Real', 'hfm-real'])
async def test_same_account_explicit_credentials_use_verified_profile(shared_runtime, login, server):
    create, native = shared_runtime
    rt = create()
    await rt.connect('mt5', {'market_timestamp_basis':'hfm_server','history_time_policy':'hfm-server-eu'})
    rt.store.set('monitor_enabled', True)
    try:
        await rt.connect('mt5', {'login':login,'server':server})
        assert rt.broker.market_timestamp_basis == 'hfm_server'
        assert rt.broker.history_time_policy == 'hfm-server-eu'
        assert rt.broker._account_identity == ('41', 'HFM-Real')
        assert native.initializations == 2
        assert (await rt.broker.account())['source'] == 'metatrader5-terminal'
    finally:
        await rt.broker.close()


@pytest.mark.asyncio
async def test_map_restoration_cannot_override_established_history_marker(shared_runtime):
    create, native = shared_runtime
    rt = create()
    await rt.connect('mt5', {})
    key = str(rt.broker._account_identity)
    rt.store.set('mt5_time_policies', {key:{'market':'utc','history':'hfm-server-eu'}})
    rt.store.set('monitor_enabled', True)
    await rt.broker.close()
    restored = create()
    with pytest.raises(BrokerError) as caught:
        await restored.connect('mt5', {}, persist=False)
    assert caught.value.code == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
    assert restored.broker is None
    assert restored.store.get('mt5_history_time_policy') == 'utc'


@pytest.mark.asyncio
async def test_legacy_encrypted_clock_shape_restores_before_history_marker_exists(shared_runtime):
    create, native = shared_runtime
    rt = create()
    legacy = {'time_policy':'hfm-server-eu','history_time_policy':'hfm-server-eu'}
    rt.security.credentials.set('broker.mt5', legacy)
    rt.store.set('monitor_enabled', True)
    try:
        await rt.connect('mt5', legacy, persist=False)
        assert rt.broker.market_timestamp_basis == 'hfm_server_eu'
        assert rt.broker.history_time_policy == 'hfm-server-eu'
        assert rt.security.credentials.get('broker.mt5') == legacy
    finally:
        if rt.broker:
            await rt.broker.close()


@pytest.mark.asyncio
async def test_conflicting_saved_shapes_do_not_choose_or_rewrite(app, monkeypatch):
    Attached = attached_factory(monkeypatch)
    rt = app.state.runtime
    monkeypatch.setattr(rt, 'ensure_account_monitor', lambda: None)
    probe = Attached()
    await probe.account()
    key = str(probe._account_identity)
    await probe.close()
    old = {'market_timestamp_basis':'hfm_server'}
    profiles = {key:{'market':'hfm-server-eu', 'history':'utc'}}
    rt.security.credentials.set('broker.mt5', old)
    rt.store.set('mt5_time_policies', profiles)
    rt.store.set('preserved-research-fixture', {'original':True})
    with pytest.raises(BrokerError) as caught:
        await rt.connect('mt5', old, persist=False)
    assert caught.value.code == 'MT5_CLOCK_POLICY_CONFLICT'
    assert rt.security.credentials.get('broker.mt5') == old
    assert rt.store.get('mt5_time_policies') == profiles
    assert rt.store.get('preserved-research-fixture') == {'original':True}
    assert rt.broker is None


@pytest.mark.asyncio
async def test_archive_map_only_restores_original_profile_with_saved_monitoring(app, monkeypatch):
    Attached = attached_factory(monkeypatch)
    rt = app.state.runtime
    monkeypatch.setattr(rt, 'ensure_account_monitor', lambda: None)
    probe = Attached()
    await probe.account()
    key = str(probe._account_identity)
    await probe.close()
    rt.store.set('mt5_time_policies', {key:{'market':'hfm-server-eu','history':'utc'}})
    rt.store.set('monitor_enabled', True)
    assert rt.store.get('mt5_market_timestamp_basis') is None
    await rt.connect('mt5', {}, persist=False)
    try:
        assert rt.broker.market_timestamp_basis == 'hfm_server_eu'
        assert rt.mt5_timestamp_basis() == 'hfm_server_eu'
    finally:
        await rt.broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('active', ['monitoring','broker_position','uncertain_order'])
@pytest.mark.parametrize('payload', [
    {'market':'hfm-server-calendar','history':'utc','measured_shift_confirmed':True},
    {'market':'hfm-server-eu','history':'utc','measured_shift_confirmed':True},
    {'market':'utc','history':'hfm-server-eu','measured_shift_confirmed':True},
])
async def test_both_settings_paths_cannot_change_policy_with_active_evidence(client, app, payload, active, monkeypatch):
    rt = app.state.runtime
    broker = MT5Broker(module=Shifted(time.time()-.5, 'utc'))
    rt.broker = broker
    if active == 'monitoring':
        rt.store.set('monitor_enabled', True)
    elif active == 'broker_position':
        rt.store.set('positions',[{'broker_position_id':'CONTROLLED-OPEN-POSITION','symbol':'EURUSD'}])
    else:
        original = rt.gateway.status
        monkeypatch.setattr(rt.gateway,'status',lambda:{**original(),'unreconciled_orders':1})
    before = rt.store.get('mt5_time_policies')
    paper_before = rt.paper.state()
    try:
        async with client:
            headers = await auth(client)
            response = await client.put('/api/final/settings/mt5-time', headers=headers, json=payload)
        assert response.status_code == 409
        assert response.json()['code'] == 'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED'
        assert rt.store.get('mt5_time_policies') == before
        assert rt.paper.state() == paper_before
        assert broker.time_policy == 'utc' and broker.history_time_policy == 'utc'
        assert not broker._ready  # Guard precedes native initialization.
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_authenticated_selection_keeps_both_storage_shapes_consistent(client, app, monkeypatch):
    Attached = attached_factory(monkeypatch)
    rt = app.state.runtime
    monkeypatch.setattr(rt, 'ensure_account_monitor', lambda: None)
    await rt.connect('mt5', {'market_timestamp_basis':'hfm_server'})
    rt.store.set('original-research-fixture', {'observations':[1,2,3]})
    try:
        async with client:
            headers = await auth(client)
            response = await client.put('/api/final/settings/mt5-time', headers=headers,
                                        json={'market':'hfm-server-eu','history':'utc','measured_shift_confirmed':True})
        assert response.status_code == 200, response.text
        credentials = rt.security.credentials.get('broker.mt5')
        assert credentials['market_timestamp_basis'] == 'hfm_server_eu'
        assert credentials['history_time_policy'] == 'utc'
        profiles = rt.store.get('mt5_time_policies')
        assert profiles[str(rt.broker._account_identity)]['market'] == 'hfm-server-eu'
        await rt.broker.close()
        restored = Runtime(rt.data_dir)
        monkeypatch.setattr(restored, 'ensure_account_monitor', lambda: None)
        await restored.connect('mt5', credentials, persist=False)
        try:
            assert restored.broker.market_timestamp_basis == 'hfm_server_eu'
            assert restored.broker.history_time_policy == 'utc'
            assert restored.store.get('original-research-fixture') == {'observations':[1,2,3]}
            assert restored.store.get('mt5_time_policies') == profiles
            assert restored.gateway.execution_enabled is False
        finally:
            await restored.broker.close()
    finally:
        await rt.broker.close()


@pytest.mark.asyncio
async def test_direct_setting_operation_rechecks_authorization_before_mutation(app):
    from vtcore.security import SecurityError
    rt=app.state.runtime
    broker=MT5Broker(module=Shifted(time.time()-.5,'utc'))
    rt.broker=broker
    try:
        with pytest.raises(SecurityError):
            await rt.set_mt5_time_policies('hfm-server-eu','utc','invalid-engineering-token')
        assert rt.store.get('mt5_time_policies') is None
        assert broker.time_policy=='utc' and not broker._ready
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_history_selection_is_independent_and_retains_raw_evidence(monkeypatch):
    from types import SimpleNamespace
    from vtcore.mt5_clock import to_provider
    from test_mt5_market_clock_adapter import terminal_at, OBSERVED
    terminal=terminal_at(monkeypatch)
    raw=to_provider(OBSERVED-60,'hfm-server-eu')
    queried=[]
    def deals(start,end):
        queried.append((start.timestamp(),end.timestamp()))
        return [SimpleNamespace(type=2,time=raw,time_msc=0,ticket=17,order=0,comment='engineering-only',profit=100.)]
    terminal.history_deals_get=deals
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls,tz=None):return cls.fromtimestamp(OBSERVED,tz)
    monkeypatch.setattr(brokers,'datetime',FrozenDatetime)
    broker=MT5Broker(module=terminal,market_timestamp_basis='utc',history_time_policy='hfm-server-eu')
    try:
        rows=await broker.history()
        assert broker.market_timestamp_basis=='utc'
        assert rows[0]['timestamp']==OBSERVED-60
        assert rows[0]['raw_provider_timestamp']==raw
        assert rows[0]['history_timestamp_policy']=='hfm-server-eu'
        assert queried==[(to_provider(OBSERVED-30*86400,'hfm-server-eu'),to_provider(OBSERVED,'hfm-server-eu'))]
        assert rows[0]['pnl_excluded'] is True
    finally:
        await broker.close()
