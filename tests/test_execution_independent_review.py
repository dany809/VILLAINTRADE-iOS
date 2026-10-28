"""Independent review: controlled broker fixtures, never real financial orders."""
import asyncio
import pytest
from vtcore.execution import GatewayError


@pytest.fixture
def case():
    import test_final_execution as fixtures
    value=fixtures.GatewayTests();value.setUp()
    try:yield value
    finally:value.tearDown()


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value',[('symbol','USD_JPY'),('side','sell'),('account_id','OTHER-TEST-ACCOUNT')])
async def test_direct_fill_cannot_confirm_another_instrument_side_or_account(case,field,value):
    proposal=case.proposal()
    case.broker.result[field]=value
    result=await case.gateway.execute(proposal['id'],case.token,case.broker)
    assert result['state']=='unknown'
    assert case.broker.calls==1
    assert case.gateway.status()['unreconciled_orders']==1


def history(case,proposal,**changes):
    return {'client_id':proposal['id'],'broker_order_id':'TEST-ONLY-1','symbol':'EUR_USD',
            'side':'buy','status':'filled','filled_units':1000,'filled_price':1.1001,
            'timestamp':case.now,'source':'unit-test mock history',**changes}


@pytest.mark.asyncio
async def test_reconciliation_rejects_event_from_another_account(case):
    proposal=case.proposal();case.broker.timeout=True
    await case.gateway.execute(proposal['id'],case.token,case.broker)
    case.broker.events=[history(case,proposal,account_id='OTHER-TEST-ACCOUNT')]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='unknown'
    assert case.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
async def test_reconciliation_cannot_replace_confirmed_provider_order_identity(case):
    proposal=case.proposal();case.broker.result['filled_units']=400
    await case.gateway.execute(proposal['id'],case.token,case.broker)
    case.broker.events=[history(case,proposal,broker_order_id='DIFFERENT-ORDER')]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='submitted'
    assert result['result']['broker_order_id']=='TEST-ONLY-1'
    assert case.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
async def test_late_timeout_cannot_erase_authoritative_fill_reconciliation(case):
    proposal=case.proposal();started=asyncio.Event();release=asyncio.Event()
    async def uncertain(_):
        case.broker.calls+=1;started.set();await release.wait()
        raise TimeoutError('synthetic delayed timeout')
    case.broker.execute=uncertain
    pending=asyncio.create_task(case.gateway.execute(proposal['id'],case.token,case.broker))
    try:
        await asyncio.wait_for(started.wait(),1)
        case.broker.events=[history(case,proposal)]
        reconciled=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
        assert reconciled['state']=='filled'
        release.set()
        result=await pending
        assert result['state']=='filled'
        assert result['result']['broker_order_id']=='TEST-ONLY-1'
        assert case.gateway.status()['unreconciled_orders']==0
        assert case.broker.calls==1
        assert case.gateway.verify_audit()
    finally:
        release.set()
        if not pending.done():await pending


@pytest.mark.asyncio
async def test_final_claim_rechecks_quote_after_last_authentication_delay(case,monkeypatch):
    proposal=case.proposal();verify=case.security.verify;calls=[0]
    def delayed_check(*args,**kwargs):
        result=verify(*args,**kwargs);calls[0]+=1
        if calls[0]==2:case.now+=16
        return result
    monkeypatch.setattr(case.security,'verify',delayed_check)
    with pytest.raises(GatewayError,match='stale'):
        await case.gateway.execute(proposal['id'],case.token,case.broker)
    assert case.broker.calls==0
    assert case.gateway.get_proposal(proposal['id'])['state']=='approved'


def deal(case,proposal,event_id,units,price=1.1001,**changes):
    return history(case,proposal,event_id=event_id,filled_units=units,
                   filled_price=price,account_id=case.account['account_id'],
                   currency=case.account['currency'],source=case.account['source'],**changes)


async def uncertain_submission(case):
    proposal=case.proposal();case.broker.timeout=True
    await case.gateway.execute(proposal['id'],case.token,case.broker)
    assert case.gateway.get_proposal(proposal['id'])['state']=='unknown'
    return proposal


@pytest.mark.asyncio
async def test_unique_partial_deals_reconcile_cumulatively_with_weighted_price_and_exact_fees(case):
    proposal=await uncertain_submission(case)
    case.broker.events=[deal(case,proposal,'deal-a',400,1.1001,fees=.4),
                        deal(case,proposal,'deal-b',300,1.1002,fees=.3)]
    partial=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert partial['state']=='submitted' and partial['result']['partial_fill']
    assert partial['result']['filled_units']==700
    assert partial['result']['fees']==pytest.approx(.7)
    assert partial['result']['fill_event_ids']==['deal-a','deal-b']
    assert case.gateway.status()['unreconciled_orders']==1
    case.broker.events.append(deal(case,proposal,'deal-c',300,1.1003,fees=.3))
    completed=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert completed['state']=='filled'
    assert completed['result']['filled_units']==1000
    assert completed['result']['filled_price']==pytest.approx((400*1.1001+300*1.1002+300*1.1003)/1000)
    assert completed['result']['fees']==pytest.approx(1.)
    assert completed['result']['fill_event_ids']==['deal-a','deal-b','deal-c']
    assert 'realized_pnl' not in completed['result']
    assert case.gateway.status()['unreconciled_orders']==0
    assert case.broker.calls==1 and case.gateway.verify_audit()


@pytest.mark.asyncio
async def test_duplicate_history_delivery_never_double_counts_same_deal(case):
    proposal=await uncertain_submission(case)
    a=deal(case,proposal,'deal-a',400)
    case.broker.events=[a,dict(a),deal(case,proposal,'deal-b',600)]
    completed=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert completed['state']=='filled'
    assert completed['result']['filled_units']==1000
    assert completed['result']['fill_event_ids']==['deal-a','deal-b']
    assert completed['result']['fees'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('failure',['missing_ids','conflicting_id','different_order','different_source','different_account','excess_units','mixed_terminal_status'])
async def test_ambiguous_partial_deals_never_resolve_full_exposure(case,failure):
    proposal=await uncertain_submission(case)
    a=deal(case,proposal,'deal-a',400)
    b=deal(case,proposal,'deal-b',600)
    case.broker.events=[a,b]
    if failure=='missing_ids':a.pop('event_id');b.pop('event_id')
    elif failure=='conflicting_id':b['event_id']=a['event_id']
    elif failure=='different_order':b['broker_order_id']='OTHER-ORDER'
    elif failure=='different_source':b['source']='OTHER-SYNTHETIC-PROVIDER'
    elif failure=='different_account':b['account_id']='OTHER-ACCOUNT'
    elif failure=='excess_units':b['filled_units']=700
    else:b['status']='cancelled'
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state'] in ('unknown','submitted')
    assert case.gateway.status()['unreconciled_orders']==1
    with pytest.raises(GatewayError):await case.gateway.execute(proposal['id'],case.token,case.broker)
    assert case.broker.calls==1


@pytest.mark.asyncio
async def test_conflicting_fee_observation_for_same_deal_never_double_counts_or_selects_one(case):
    proposal=await uncertain_submission(case)
    a=deal(case,proposal,'deal-a',400,fees=.4)
    case.broker.events=[a,{**a,'fees':.7},deal(case,proposal,'deal-b',600,fees=.6)]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='unknown'
    assert case.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
async def test_unbounded_multi_deal_response_stays_unresolved(case):
    proposal=await uncertain_submission(case)
    case.broker.events=[deal(case,proposal,f'deal-{i}',1000/5001) for i in range(5001)]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='unknown'
    assert case.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
async def test_previous_immutable_deal_cannot_change_when_later_partial_fills_arrive(case):
    proposal=await uncertain_submission(case)
    case.broker.events=[deal(case,proposal,'deal-a',400,1.1001,fees=.4)]
    partial=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert partial['state']=='submitted'
    case.broker.events=[deal(case,proposal,'deal-a',400,1.1002,fees=.4),
                        deal(case,proposal,'deal-b',600,1.1003,fees=.6)]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='submitted'
    assert result['result']['filled_units']==400
    assert case.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
async def test_provider_retrieval_window_metadata_can_advance_without_changing_deal_facts(case):
    proposal=await uncertain_submission(case)
    first=deal(case,proposal,'deal-a',400,1.1001,fees=.4,history_window_end=case.now)
    case.broker.events=[first]
    partial=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert partial['state']=='submitted'
    case.broker.events=[{**first,'history_window_end':case.now+1},
                        deal(case,proposal,'deal-b',600,1.1002,fees=.6,history_window_end=case.now+1)]
    completed=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert completed['state']=='filled'
    assert completed['result']['filled_units']==1000
    assert completed['result']['fees']==pytest.approx(1.)


@pytest.mark.asyncio
async def test_later_partial_history_cannot_forget_previous_verified_deal(case):
    proposal=await uncertain_submission(case)
    case.broker.events=[deal(case,proposal,'deal-a',400,fees=.4)]
    await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    case.broker.events=[deal(case,proposal,'deal-b',600,fees=.6)]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='submitted'
    assert result['result']['filled_units']==400
    assert result['result']['fill_event_ids']==['deal-a']
    assert case.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
@pytest.mark.parametrize('reconciled_status,late_status',[('cancelled','filled'),('filled','rejected')])
async def test_conflicting_terminal_responses_leave_execution_unresolved(case,reconciled_status,late_status):
    proposal=case.proposal();started=asyncio.Event();release=asyncio.Event()
    async def delayed(_):
        case.broker.calls+=1;started.set();await release.wait()
        return {**case.broker.result,'status':late_status}
    case.broker.execute=delayed
    pending=asyncio.create_task(case.gateway.execute(proposal['id'],case.token,case.broker))
    try:
        await asyncio.wait_for(started.wait(),1)
        case.broker.events=[history(case,proposal,status=reconciled_status)]
        confirmed=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
        assert confirmed['state']==reconciled_status
        release.set();result=await pending
        assert result['state']=='unknown'
        assert case.gateway.status()['unreconciled_orders']==1
        assert case.gateway.status()['system_fault']
        # A cancellation alone cannot erase the known conflicting fill.
        case.broker.events=[history(case,proposal,status='cancelled')]
        try:await case.gateway.reconcile(proposal['id'],case.token,case.broker)
        except GatewayError:pass
        assert case.gateway.get_proposal(proposal['id'])['state']=='unknown'
        # Fresh full matching fill evidence can resolve the recorded conflict.
        case.broker.events=[history(case,proposal)]
        verified=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
        assert verified['state']=='filled'
        assert case.broker.calls==1 and case.gateway.verify_audit()
    finally:
        release.set()
        if not pending.done():await pending


@pytest.mark.asyncio
async def test_idless_cancellation_does_not_erase_already_confirmed_partial_fill(case):
    proposal=case.proposal();case.broker.result['filled_units']=400
    await case.gateway.execute(proposal['id'],case.token,case.broker)
    case.broker.events=[history(case,proposal,status='cancelled')]
    result=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert result['state']=='submitted'
    assert result['result']['filled_units']==400
    assert result['result']['partial_fill']
    assert case.gateway.status()['unreconciled_orders']==1


def test_identical_order_for_different_account_has_independent_proposal_identity(case):
    import copy
    first=case.proposal(False)
    account=copy.deepcopy(case.account)
    account['account_id']='SECOND-ISOLATED-TEST-ACCOUNT'
    second=case.gateway.create_proposal(case.order,case.decisions,case.quote,account)
    assert second['id']!=first['id']
    assert second['account']['account_id']==account['account_id']
    assert first['account']['account_id']==case.account['account_id']
    assert case.gateway.create_proposal(case.order,case.decisions,case.quote,account)['id']==second['id']
    assert len(case.gateway.list_proposals())==2
    assert case.gateway.verify_audit()


def test_legacy_order_only_fingerprint_is_reused_only_for_matching_account(case):
    import copy
    import hashlib
    from vtcore.execution import _json
    from vtcore.security import _connect
    first=case.proposal(False)
    legacy_hash=hashlib.sha256(_json(case.order).encode()).hexdigest()
    with _connect(case.path) as db:
        db.execute('UPDATE gate_proposals SET fingerprint=? WHERE id=?',(legacy_hash,first['id']))
    restored=type(case.gateway)(case.path,case.security)
    assert restored.create_proposal(case.order,case.decisions,case.quote,case.account)['id']==first['id']
    other=copy.deepcopy(case.account);other['account_id']='SECOND-ISOLATED-TEST-ACCOUNT'
    replacement=restored.create_proposal(case.order,case.decisions,case.quote,other)
    assert replacement['id']!=first['id']
    assert restored.create_proposal(case.order,case.decisions,case.quote,other)['id']==replacement['id']
    assert restored.get_proposal(first['id'])['account']==case.account
    assert len(restored.list_proposals())==2
    assert restored.verify_audit()
