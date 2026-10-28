"""Uncertain confirmation/account ownership regressions; isolated mock broker only."""
import copy
import pytest

from vtcore.execution import Gateway, GatewayError
from vtcore.security import SecurityError


@pytest.fixture
def fixture():
    import test_final_execution as existing
    case=existing.GatewayTests()
    case.setUp()
    try:yield case
    finally:case.tearDown()


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[
    {'filled_units':None},{'filled_units':0},{'filled_units':1001},{'filled_units':True},
    {'filled_price':None},{'filled_price':float('nan')},{'filled_price':-1},
    {'timestamp':None},{'timestamp':1800001000.},{'source':''},
    {'broker_order_id':False},{'broker_order_id':'0'},{'client_id':'another-order'},
])
async def test_malformed_confirmations_stay_unknown_and_never_retry(fixture,change):
    case=fixture;proposal=case.proposal()
    case.broker.result.update(change)
    result=await case.gateway.execute(proposal['id'],case.token,case.broker)
    assert result['state']=='unknown'
    restarted=Gateway(case.path,case.security)
    assert restarted.status()['unreconciled_orders']==1
    with pytest.raises(GatewayError):await restarted.execute(proposal['id'],case.token,case.broker)
    assert case.broker.calls==1


@pytest.mark.asyncio
@pytest.mark.parametrize('stage',['execute','reconcile'])
@pytest.mark.parametrize('field,value',[('source','other-provider-fixture'),('currency','EUR')])
async def test_account_number_collision_cannot_cross_provider_or_currency(fixture,stage,field,value):
    case=fixture;proposal=case.proposal()
    if stage=='reconcile':
        case.broker.timeout=True
        await case.gateway.execute(proposal['id'],case.token,case.broker)
    case.broker.info=copy.deepcopy(case.account)
    case.broker.info[field]=value
    with pytest.raises(GatewayError,match='account changed'):
        await getattr(case.gateway,stage)(proposal['id'],case.token,case.broker)
    assert case.broker.calls==(1 if stage=='reconcile' else 0)


@pytest.mark.asyncio
async def test_partial_fill_never_unlocks_exposure_before_complete_reconciliation(fixture):
    case=fixture;proposal=case.proposal()
    case.broker.result['filled_units']=400
    result=await case.gateway.execute(proposal['id'],case.token,case.broker)
    assert result['state']=='submitted' and result['result']['partial_fill'] is True
    assert result['result']['filled_units']==400
    assert case.gateway.status()['unreconciled_orders']==1
    case.order['signal_id']='different-mock-signal'
    other=case.proposal()
    with pytest.raises(GatewayError):await case.gateway.execute(other['id'],case.token,case.broker)
    assert case.broker.calls==1
    case.broker.events=[{'client_id':proposal['id'],'broker_order_id':'TEST-ONLY-1',
        'symbol':'EUR_USD','side':'buy','status':'filled','filled_units':400,
        'filled_price':1.1001,'timestamp':case.now,'source':'unit-test mock history'}]
    partial=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert partial['state']=='submitted' and partial['result']['partial_fill'] is True
    assert case.gateway.status()['unreconciled_orders']==1
    case.broker.events[0]['filled_units']=1000
    complete=await case.gateway.reconcile(proposal['id'],case.token,case.broker)
    assert complete['state']=='filled'
    assert not complete['result'].get('partial_fill')
    assert case.gateway.status()['unreconciled_orders']==0


@pytest.mark.parametrize('operation',['approve','resume'])
def test_revocation_between_initial_auth_and_privileged_commit_is_enforced(fixture,monkeypatch,operation):
    case=fixture;proposal=case.proposal(False)
    if operation=='resume':case.gateway.emergency_stop(case.token,True)
    real_verify=case.security.verify
    def revoke_after_check(*args,**kwargs):
        result=real_verify(*args,**kwargs)
        case.security.logout(case.token)
        return result
    monkeypatch.setattr(case.security,'verify',revoke_after_check)
    with pytest.raises(SecurityError):
        if operation=='approve':case.gateway.approve(proposal['id'],case.token)
        else:case.gateway.emergency_stop(case.token,False)
    if operation=='approve':assert case.gateway.get_proposal(proposal['id'])['state']=='pending'
    else:assert case.gateway.status()['emergency_engaged'] is True


def test_proposal_audit_records_hashed_account_scope_without_raw_account_identifier(fixture):
    case=fixture;case.proposal(False)
    event=next(item for item in case.gateway.events() if item['kind']=='proposal_created')
    assert 'account_id' not in event['payload']
    assert len(event['payload']['account_fingerprint'])==64
