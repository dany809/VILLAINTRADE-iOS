"""Live gateway boundaries with isolated mock brokers; no actual orders or AI.

Model-generated flags are explicit transport fixtures, not provider evidence.
The controller must bind its stored seven-agent signal before invoking Gateway.
"""
import asyncio
from contextlib import contextmanager
import copy
import json

import pytest

import vtcore.execution as execution
from vtcore.execution import GatewayError
from vtcore.security import _connect
import test_final_execution as execution_fixtures


@pytest.fixture
def case():
    value = execution_fixtures.GatewayTests()
    value.setUp()
    try:
        yield value
    finally:
        value.tearDown()


def claims(case):
    with _connect(case.path) as db:
        return db.execute("SELECT count(*) FROM gate_events WHERE kind='submission_claimed'").fetchone()[0]


def bound_live_proposal(case, **limits):
    """Consistent isolated provider provenance and frozen approval bounds."""
    case.order.update(execution_basis='live-account-v1', source=case.account['source'],
                      account_scope='isolated-account-scope', risk_fraction_limit=.005,
                      max_total_risk_fraction=.03, max_notional_leverage=5., min_net_rr=1.5, max_slippage_bps=1.,
                      unit_size=1., instrument_limits={'unit_step':1., 'min_units':1., 'max_units':1_000_000.})
    case.order.update(limits)
    case.quote.update(source=case.account['source'], market=case.order['market'], timestamp_verified=True)
    case.order['prepared_observation'] = copy.deepcopy(case.quote)
    original = case.broker.preflight
    async def consistent_preflight(order):
        return {**await original(order), 'source': case.account['source'],
                'unit_size':order['unit_size'], 'account_currency':case.account['currency'], **order['instrument_limits'],
                **{key: copy.deepcopy(order[key]) for key in ('quote_to_account_rate','conversion_quote') if key in order}}
    case.broker.preflight = consistent_preflight
    proposal = case.gateway.create_proposal(case.order, case.decisions, case.quote, case.account, positions=[])
    return case.gateway.approve(proposal['id'], case.token)


def position(case, **changes):
    return {'source': case.account['source'], 'currency': case.account['currency'], 'account_id': case.account['account_id'],
            'account_scope': case.order['account_scope'], 'timestamp': case.now,
            'risk_verified': True, 'risk_amount': 1., 'notional_verified': True, 'notional_account': 10., **changes}


@pytest.mark.asyncio
async def test_live_order_rechecks_lower_strategy_risk_fraction_after_account_equity_changes(case):
    proposal = bound_live_proposal(case, risk_fraction_limit=.00113)
    # 1% drawdown remains below global loss limits, but consumes the smaller
    # strategy risk budget previously approved against the larger balance.
    case.broker.info['equity'] = 9900
    with pytest.raises(GatewayError, match='Per-order risk'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
async def test_live_order_rechecks_aggregate_notional_from_fresh_broker_positions(case):
    proposal = bound_live_proposal(case)
    case.broker.open_positions = [position(case, notional_account=49900.)]
    with pytest.raises(GatewayError, match='Aggregate account notional'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
async def test_live_order_retains_lower_approved_aggregate_risk_limit(case):
    proposal = bound_live_proposal(case, max_total_risk_fraction=.0015)
    case.broker.open_positions = [position(case, risk_amount=10.)]
    with pytest.raises(GatewayError, match='Aggregate account exposure'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [
    {'notional_verified': False}, {'notional_account': None}, {'currency': 'EUR'},
    {'source': 'another-provider'}, {'account_id': 'another-account'},
    {'account_scope': 'another-scope'}, {'timestamp': 1.},
])
async def test_live_order_rejects_unverified_or_wrong_account_position_notional(case, changes):
    proposal = bound_live_proposal(case)
    case.broker.open_positions = [position(case, **changes)]
    with pytest.raises(GatewayError):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
async def test_live_order_rechecks_net_reward_risk_with_fresh_broker_economics_before_claim(case):
    proposal = bound_live_proposal(case, min_net_rr=1.6)
    original = case.broker.preflight
    async def lower_provider_reward(order):
        return {**await original(order), 'gross_stop_loss_account': 10.1, 'gross_target_profit_account': 18.5,
                'profit_calculation_source': 'isolated-provider-calculation'}
    case.broker.preflight = lower_provider_reward
    with pytest.raises(GatewayError, match='minimum net reward/risk'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
async def test_live_order_uses_fresh_broker_stop_calculation_when_larger_than_unit_math(case):
    proposal = bound_live_proposal(case)
    original = case.broker.preflight
    async def worse_stop_path(order):
        return {**await original(order), 'gross_stop_loss_account': 51., 'gross_target_profit_account': 60.,
                'profit_calculation_source': 'isolated-provider-calculation'}
    case.broker.preflight = worse_stop_path
    with pytest.raises(GatewayError, match='Per-order risk'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
async def test_consistent_live_bounds_and_fresh_positions_allow_single_fixture_submission(case):
    proposal = bound_live_proposal(case)
    case.broker.open_positions = [position(case)]
    result = await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert result['state'] == 'filled' and case.broker.calls == 1 and claims(case) == 1
    assert case.gateway.verify_audit()


@pytest.mark.asyncio
@pytest.mark.parametrize('field', ['commission_verified', 'financing_verified'])
async def test_live_order_rejects_fresh_explicit_unverified_costs(case, field):
    proposal = bound_live_proposal(case)
    original = case.broker.preflight
    async def unverified(order): return {**await original(order), field: False}
    case.broker.preflight = unverified
    with pytest.raises(GatewayError, match='explicitly unverified'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [
    {'unit_step':2.}, {'max_units':200.}, {'account_currency':'EUR'},
    {'gross_stop_loss_account':10.}, {'source':'different-provider'},
])
async def test_live_order_rejects_changed_contract_or_incomplete_calculator_response(case, changes):
    proposal = bound_live_proposal(case)
    original = case.broker.preflight
    async def changed(order): return {**await original(order), **changes}
    case.broker.preflight = changed
    with pytest.raises(GatewayError):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [
    {'timestamp_verified': False}, {'from_currency': 'GBP'}, {'to_currency': 'JPY'},
    {'source': ''}, {'rate': .8}, {'timestamp': 1.},
])
async def test_live_order_rejects_changed_currency_conversion_provenance(case, changes):
    case.account['currency'] = 'EUR'
    case.order.update(quote_to_account_rate=.9, conversion_quote={'from_currency':'USD','to_currency':'EUR',
        'source':case.account['source'],'timestamp':case.now,'timestamp_verified':True,'rate':.9})
    proposal = bound_live_proposal(case)
    original = case.broker.preflight
    async def changed_conversion(order):
        value = await original(order)
        value['conversion_quote'].update(changes)
        return value
    case.broker.preflight = changed_conversion
    with pytest.raises(GatewayError):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [
    {'timestamp_basis':'hfm_server_eu'}, {'timestamp_policy':'invented_clock'},
    {'timestamp_offset_seconds':7200, 'provider_timestamp_raw':1800000031.},
])
async def test_live_order_rejects_changed_market_clock_provenance(case, changes):
    proposal = bound_live_proposal(case)
    case.broker.tick.update(changes)
    with pytest.raises(GatewayError, match='timestamp|clock'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


def test_distinct_scoped_accounts_keep_separate_equity_baselines_without_rewriting_legacy(case):
    legacy = copy.deepcopy(case.account)
    first = {**legacy, 'account_scope':'a'*64}
    second = {**legacy, 'account_scope':'b'*64, 'equity':1000.}
    assert case.gateway._drawdown(legacy,10000.)['observed_drawdown_fraction'] == 0
    assert case.gateway._drawdown(first,10000.)['observed_drawdown_fraction'] == 0
    assert case.gateway._drawdown(second,1000.)['observed_drawdown_fraction'] == 0
    with _connect(case.path) as db:
        assert db.execute('SELECT count(*) FROM gate_account_equity').fetchone()[0] == 3
    assert len(case.gateway._account_identity(legacy)) == 3
    assert len(case.gateway._account_identity(first)) == 4


@pytest.mark.asyncio
async def test_same_login_on_different_provider_server_cannot_reuse_or_execute_other_scope_proposal(case):
    case.account['account_scope'] = 'a'*64
    first = case.proposal()
    case.account['account_scope'] = 'b'*64
    second = case.proposal()
    assert first['id'] != second['id']
    with pytest.raises(GatewayError, match='account changed'):
        await case.gateway.execute(first['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 0 and claims(case) == 0


@pytest.mark.asyncio
async def test_mt5_account_scope_binds_server_without_exposing_its_private_name():
    from vtcore.brokers import MT5Broker
    from test_final_brokers import FakeMT5
    accounts = []
    for server in ('PRIVATE-SERVER-ONE', 'PRIVATE-SERVER-TWO'):
        module = FakeMT5()
        original = module.account_info
        def scoped_account(original=original, server=server):
            value = original()
            value.server = server
            return value
        module.account_info = scoped_account
        broker = MT5Broker(module=module)
        try:
            accounts.append(await broker.account())
        finally:
            await broker.close()
    assert accounts[0]['account_id'] == accounts[1]['account_id']
    assert accounts[0]['account_scope'] != accounts[1]['account_scope']
    assert all(len(account['account_scope'])==64 and 'PRIVATE-SERVER' not in json.dumps(account) for account in accounts)


@pytest.mark.parametrize('patch', [
    {'approved': False, 'decision': 'approve'},
    {'approved': None, 'decision': 'approve'},
    {'approved': True, 'decision': None},
    {'model_generated': False}, {'model_generated': None},
    {'evidence_keys': []}, {'evidence_keys': 'quote'},
    {'evidence_keys': ['invented_evidence']}, {'evidence_keys': ['quote', 'quote']},
    {'evidence_keys': [{}]}, {'agent_id': '1'}, {'agent_id': True},
    {'reason': ''}, {'reason': None},
])
def test_contradictory_or_unproven_specialist_approval_cannot_create_proposal(case, patch):
    decisions = copy.deepcopy(case.decisions)
    decisions[0].update(patch)
    with pytest.raises(GatewayError):
        case.gateway.create_proposal(case.order, decisions, case.quote, case.account)
    assert case.gateway.list_proposals() == [] and case.broker.calls == 0


@pytest.mark.parametrize('mutation', ['different', 'missing', 'malformed'])
def test_supplied_source_council_binding_must_agree_across_specialists(case, mutation):
    decisions = [{**vote, 'council_run_id': 'a'*32} for vote in case.decisions]
    if mutation == 'different': decisions[0]['council_run_id'] = 'b'*32
    elif mutation == 'missing': decisions[0].pop('council_run_id')
    else: decisions[0]['council_run_id'] = '../not-a-council'
    with pytest.raises(GatewayError, match='council'):
        case.gateway.create_proposal(case.order, decisions, case.quote, case.account)
    assert case.gateway.list_proposals() == []


@pytest.mark.asyncio
async def test_stock_order_keeps_existing_economics_and_explicit_approval_gates(case):
    case.order.update(market='stocks', symbol='#SyntheticStock')
    case.quote['symbol'] = case.order['symbol']
    case.broker.tick = case.quote
    proposal = case.proposal()
    result = await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert result['state'] == 'filled' and case.broker.calls == 1
    assert case.broker.last_order['symbol'] == '#SyntheticStock'
    assert case.gateway.verify_audit()


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['quote', 'account', 'positions', 'preflight'])
@pytest.mark.parametrize('revocation', ['execution_lock', 'controller_grant'])
async def test_stop_or_expired_grant_during_each_readonly_broker_await_prevents_submission(case, stage, revocation):
    proposal = case.proposal()
    entered, release = asyncio.Event(), asyncio.Event()
    grant = {'active': True}
    original = getattr(case.broker, stage)
    async def pending(*args, **kwargs):
        entered.set()
        await release.wait()
        return await original(*args, **kwargs)
    setattr(case.broker, stage, pending)
    task = asyncio.create_task(case.gateway.execute(proposal['id'], case.token, case.broker,
                                                    authorization_check=lambda: grant['active']))
    await entered.wait()
    if revocation == 'execution_lock': case.gateway.execution_enabled = False
    else: grant['active'] = False
    release.set()
    with pytest.raises(GatewayError):
        await task
    assert case.broker.calls == 0 and claims(case) == 0
    assert case.gateway.get_proposal(proposal['id'])['state'] == 'approved'


@pytest.mark.asyncio
@pytest.mark.parametrize('intervention', ['session_revocation', 'emergency_stop'])
async def test_authentication_and_emergency_are_rechecked_inside_adapter_before_send(case, intervention):
    proposal = case.proposal()
    entered, release = asyncio.Event(), asyncio.Event()
    sends = []
    async def delayed_adapter(order, *, authorization_check=None):
        entered.set()
        await release.wait()
        authorization_check()
        sends.append(order)
        raise AssertionError('Revoked authorization must never reach the provider send')
    case.broker.execute = delayed_adapter
    task = asyncio.create_task(case.gateway.execute(proposal['id'], case.token, case.broker,
                                                    authorization_check=lambda: True))
    await entered.wait()
    assert claims(case) == 1
    # Intentionally leave the in-memory live flag true: persisted session and
    # emergency controls are independent of the controller's Stop button.
    if intervention == 'session_revocation':
        case.security.logout(case.token)
    else:
        case.gateway.emergency_stop(case.token, True)
    release.set()
    result = await task
    assert sends == []
    # Gateway cannot infer adapter-specific dispatch status from an exception.
    # Preserve its conservative durable UNKNOWN until provider reconciliation.
    assert result['state'] == 'unknown'
    assert case.gateway.verify_audit()


@pytest.mark.asyncio
async def test_lock_is_rechecked_after_waiting_for_submission_write_reservation(case, monkeypatch):
    proposal = case.proposal()
    original_risk = case.gateway._risk
    ready_for_claim = {'value': False}
    def checked_risk(*args, **kwargs):
        value = original_risk(*args, **kwargs)
        ready_for_claim['value'] = True
        return value
    monkeypatch.setattr(case.gateway, '_risk', checked_risk)
    original_connect = execution._connect
    class WaitingConnection:
        def __init__(self, connection): self.connection = connection
        def execute(self, sql, *args):
            result = self.connection.execute(sql, *args)
            if sql == 'BEGIN IMMEDIATE' and ready_for_claim['value']:
                # Controlled equivalent of Stop arriving while this connection
                # waited for the reservation. No broker call has been dispatched.
                ready_for_claim['value'] = False
                case.gateway.execution_enabled = False
            return result
        def __getattr__(self, name): return getattr(self.connection, name)
    @contextmanager
    def waiting_connect(path):
        with original_connect(path) as connection:
            yield WaitingConnection(connection)
    monkeypatch.setattr(execution, '_connect', waiting_connect)
    with pytest.raises(GatewayError, match='locked'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert claims(case) == 0 and case.broker.calls == 0


@pytest.mark.asyncio
async def test_revocation_after_durable_claim_before_invocation_is_cancelled_not_unknown(case):
    proposal = case.proposal()
    def authorization_check():
        with _connect(case.path) as db:
            return db.execute('SELECT state FROM gate_proposals WHERE id=?', (proposal['id'],)).fetchone()[0] != 'submitting'
    with pytest.raises(GatewayError, match='authorization'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=authorization_check)
    result = case.gateway.get_proposal(proposal['id'])
    assert case.broker.calls == 0 and claims(case) == 1
    assert result['state'] == 'cancelled' and 'no order request was sent' in result['result']['reason']
    assert case.gateway.status()['unreconciled_orders'] == 0 and case.gateway.verify_audit()


@pytest.mark.asyncio
@pytest.mark.parametrize('result', [None, False, 1, 'true'])
async def test_authorization_callback_requires_explicit_true(case, result):
    proposal = case.proposal()
    with pytest.raises(GatewayError, match='authorization'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: result)
    assert claims(case) == 0 and case.broker.calls == 0


@pytest.mark.asyncio
async def test_awaitable_authorization_callback_is_rejected_without_unawaited_coroutine(case):
    proposal = case.proposal()
    async def unsupported(): return True
    with pytest.raises(GatewayError, match='synchronous'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=unsupported)
    assert claims(case) == 0 and case.broker.calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('timeout', [False, True])
async def test_stop_after_adapter_invocation_preserves_confirmed_or_unknown_outcome(case, timeout):
    proposal = case.proposal()
    entered, release = asyncio.Event(), asyncio.Event()
    async def delayed(order, *, authorization_check=None):
        assert authorization_check() is True
        # The simulated provider request is dispatched before it waits for a
        # response; Stop cannot retroactively undo that request.
        case.broker.calls += 1
        case.broker.last_order = order
        entered.set()
        await release.wait()
        if timeout: raise TimeoutError('Synthetic provider response outage')
        return copy.deepcopy(case.broker.result)
    case.broker.execute = delayed
    case.broker.timeout = timeout
    task = asyncio.create_task(case.gateway.execute(proposal['id'], case.token, case.broker,
                                                    authorization_check=lambda: True))
    await entered.wait()
    case.gateway.execution_enabled = False
    release.set()
    result = await task
    assert result['state'] == ('unknown' if timeout else 'filled')
    assert case.broker.calls == 1
    with pytest.raises(GatewayError):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert case.broker.calls == 1


@pytest.mark.asyncio
async def test_proposal_tamper_during_provider_await_is_rechecked_under_claim(case):
    proposal = case.proposal()
    original = case.broker.preflight
    async def tamper(order):
        with _connect(case.path) as db:
            db.execute('UPDATE gate_proposals SET decisions_json=? WHERE id=?', (json.dumps([]), proposal['id']))
        return await original(order)
    case.broker.preflight = tamper
    with pytest.raises(GatewayError, match='integrity'):
        await case.gateway.execute(proposal['id'], case.token, case.broker)
    assert claims(case) == 0 and case.broker.calls == 0


@pytest.mark.asyncio
async def test_adapter_without_authorization_capability_fails_before_durable_claim(case):
    proposal = case.proposal()
    async def old_adapter(order):
        pytest.fail('Unsupported adapter must not receive an order')
    case.broker.execute = old_adapter
    with pytest.raises(GatewayError, match='authorization boundary'):
        await case.gateway.execute(proposal['id'], case.token, case.broker, authorization_check=lambda: True)
    assert claims(case) == 0 and case.gateway.get_proposal(proposal['id'])['state'] == 'approved'


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['quote', 'instrument'])
async def test_oanda_revoked_grant_during_internal_reads_never_posts_order(stage):
    import httpx
    from vtcore.brokers import OandaBroker
    requests = []
    def request_handler(request):
        requests.append(request)
        pytest.fail('Revoked OANDA grant reached provider submission')
    broker = OandaBroker('ENGINEERING_FIXTURE_ONLY', '000-000-0000000-000', transport=httpx.MockTransport(request_handler))
    entered, release = asyncio.Event(), asyncio.Event()
    grant = {'active': True}
    async def observed(market, symbol):
        if stage == 'quote':
            entered.set()
            await release.wait()
        import time
        return {'bid': 1.1, 'ask': 1.1002, 'timestamp': time.time(), 'symbol': symbol}
    async def instrument(symbol):
        if stage == 'instrument':
            entered.set()
            await release.wait()
        return {'unit_step': 1, 'min_units': 1, 'max_units': 1000000, 'digits': 5}
    broker.quote, broker.instrument = observed, instrument
    order = {'symbol': 'EUR_USD', 'market': 'forex', 'side': 'buy', 'units': 10,
             'entry': 1.1002, 'stop_loss': 1.09, 'take_profit': 1.12, 'idempotency_key': 'ENGINEERING_ONLY'}
    task = asyncio.create_task(broker.execute(order, authorization_check=lambda: grant['active']))
    await entered.wait()
    grant['active'] = False
    release.set()
    with pytest.raises(GatewayError, match='authorization'):
        await task
    assert requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize('cancel_python_waiter', [False, True])
async def test_mt5_queued_send_rechecks_grant_on_native_worker_before_order_send(cancel_python_waiter):
    import threading
    import vtcore.brokers as adapters
    from test_final_brokers import FakeMT5
    module = FakeMT5()
    broker = adapters.MT5Broker(module=module)
    spec = await broker.instrument('EURUSD')
    observed = await broker.quote('forex', 'EURUSD')
    async def instrument(symbol): return spec
    async def quote_again(market, symbol): return observed
    broker.instrument, broker.quote = instrument, quote_again
    entered, release = threading.Event(), threading.Event()
    grant = {'active': True}
    callback_threads = []
    loop_thread = threading.get_ident()
    def authorization_check():
        callback_threads.append(threading.get_ident())
        return grant['active']
    def occupy_native_worker():
        entered.set()
        assert release.wait(5), 'Controlled native queue fixture was not released'
    blocker = asyncio.create_task(adapters._mt5_sdk_call(occupy_native_worker))
    assert await asyncio.to_thread(entered.wait, 2)
    previous = broker._inflight
    order = {'symbol': 'EURUSD', 'market': 'forex', 'side': 'buy', 'units': .01,
             'entry': 1.1002, 'stop_loss': 1.09, 'take_profit': 1.12, 'idempotency_key': 'ENGINEERING_ONLY'}
    task = asyncio.create_task(broker.execute(order, authorization_check=authorization_check))
    try:
        for _ in range(100):
            if broker._inflight is not previous: break
            await asyncio.sleep(0)
        assert broker._inflight is not previous and not broker._inflight.done()
        grant['active'] = False
        if cancel_python_waiter:
            task.cancel()
            with pytest.raises(asyncio.CancelledError): await task
        release.set()
        await blocker
        if not cancel_python_waiter:
            with pytest.raises(GatewayError, match='authorization'): await task
        await asyncio.gather(broker._inflight, return_exceptions=True)
        assert not hasattr(module, 'request')
        assert callback_threads[-1] != loop_thread
    finally:
        grant['active'] = False
        release.set()
        await asyncio.gather(blocker, task, return_exceptions=True)
        if broker._inflight: await asyncio.gather(broker._inflight, return_exceptions=True)
        await broker.close()
