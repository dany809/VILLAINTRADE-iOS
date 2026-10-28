"""Stage13: deterministic, historical-only and Devnet receipt tests."""
import asyncio
from datetime import datetime, timezone, timedelta
from math import sin
from pathlib import Path
import pytest

from strategy_validation import walk_forward, simulate_fold, parse_bars, StrategyDataError
from devnet_lab import (verify_devnet_self_check_receipt, LaboratoryJournal,
                        DevnetLaboratory, DevnetSafetyError, DEVNET_GENESIS)


def rows(n=240):
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    result=[]
    for i in range(n):
        p=100 + i*0.03 + 3*sin(i/7.0)
        result.append({'timestamp':(start+timedelta(hours=i)).isoformat(),
                       'open':p,'high':p*1.005,'low':p*.995,
                       'close':p*(1+.001*sin(i/11)), 'volume':1000+i})
    return result


def test_walkforward_oos_and_costs():
    result=walk_forward(rows())
    assert result['bars']==240 and result['mode']=='OFFLINE_HISTORICAL_RESEARCH_ONLY'
    assert result['execution_enabled'] is False
    assert result['dataset_provenance']=='USER_SUPPLIED_UNVERIFIED'
    assert len(result['folds'])==2
    a,b=result['folds']
    assert a['train_rows']==144 and b['train_rows']==192
    assert a['out_of_sample_rows']==48 and b['out_of_sample_rows']==48
    assert result['assumptions']['fee_bps_per_side']>0
    assert result['assumptions']['slippage_bps_per_side']>0
    assert all(x['out_of_sample']['completed_trades']>=0 for x in result['folds'])


def test_future_candles_do_not_change_earlier_fills():
    bars=parse_bars(rows())
    older=simulate_fold(bars,120,180,5,20)
    mutated=rows()
    for i in range(180,240):
        mutated[i]['open']*=2
        mutated[i]['high']*=2
        mutated[i]['low']*=2
        mutated[i]['close']*=2
    revised=simulate_fold(parse_bars(mutated),120,180,5,20)
    assert older==revised


def test_training_choice_cannot_see_later_folds():
    sample=rows()
    base=walk_forward(sample)
    for i in range(193,240):
        p=float(sample[i]['open'])*5
        sample[i].update(open=p,high=p*1.01,low=p*.99,close=p,volume=100)
    future=walk_forward(sample)
    assert base['folds'][0]==future['folds'][0]
    assert base['folds'][1]['selected_parameters']==future['folds'][1]['selected_parameters']


def test_nonfinite_duplicates_missing_bars_rejected():
    orig=rows()
    for mutation in ('nan','gap','duplicate','negative'):
        items=[dict(x) for x in orig]
        if mutation=='nan':items[3]['close']=float('nan')
        if mutation=='gap':items[100]['timestamp']=(datetime.fromisoformat(items[100]['timestamp'])+timedelta(hours=5)).isoformat()
        if mutation=='duplicate':items[100]['timestamp']=items[99]['timestamp']
        if mutation=='negative':items[80]['volume']=-1
        with pytest.raises(StrategyDataError):walk_forward(items)
    with pytest.raises(StrategyDataError):walk_forward(rows(60))


def test_fee_and_slippage_not_free():
    b=parse_bars(rows())
    free=simulate_fold(b,70,210,5,20,fee_bps=0,slippage_bps=0)
    friction=simulate_fold(b,70,210,5,20,fee_bps=10,slippage_bps=20)
    assert friction['net_return_pct']<=free['net_return_pct']+.0001


def test_no_trades_no_fabricated_win_rate():
    sample=rows()
    for r in sample:
        r.update(open=100,high=100,low=100,close=100)
    result=walk_forward(sample)
    for fold in result['folds']:
        assert fold['selected_parameters'] is None
        assert fold['out_of_sample']['completed_trades']==0
        assert fold['out_of_sample']['win_rate_pct'] is None


ALPHABET='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
def encode58(raw):
    n=int.from_bytes(raw,'big')
    out=''
    while n:
        n,rem=divmod(n,58)
        out=ALPHABET[rem]+out
    return '1'*(len(raw)-len(raw.lstrip(b'\0')))+out

ADDR='TestDevnetSignerAddress'
SIG='3'*88

def receipt():
    return {'slot':100,'meta':{'err':None,'preBalances':[100000,1],
                              'postBalances':[95000,1],'fee':5000},
            'transaction':{'signatures':[SIG], 'message':{
                'accountKeys':[ADDR,'11111111111111111111111111111111'],
                'instructions':[{'programIdIndex':1,'accounts':[0,0],
                                 'data':encode58(b'\x02'+b'\0'*11)}]}}}


def test_receipt_requires_verified_self_transfer_and_fee():
    assert verify_devnet_self_check_receipt(receipt(),ADDR,SIG)=={'slot':100,'fee_lamports':5000}
    bad=receipt();bad['meta']['fee']=250
    with pytest.raises(DevnetSafetyError):verify_devnet_self_check_receipt(bad,ADDR,SIG)
    bad=receipt();bad['transaction']['message']['instructions'][0]['accounts']=[0,1]
    with pytest.raises(DevnetSafetyError):verify_devnet_self_check_receipt(bad,ADDR,SIG)
    bad=receipt();bad['transaction']['message']['instructions'][0]['data']=encode58(b'\x02'+b'\0'*10+b'\x01')
    with pytest.raises(DevnetSafetyError):verify_devnet_self_check_receipt(bad,ADDR,SIG)
    with pytest.raises(DevnetSafetyError):verify_devnet_self_check_receipt(None,ADDR,SIG)


class Signer:
    address=ADDR
    def sign_self_check(self, blockhash):return 'TX_BASE64_ONLY_FOR_FAKE_RPC'

class FakeRpc:
    def __init__(self, *, receipt_ok=True, send_fail=False):
        self.calls=[];self.receipt_ok=receipt_ok;self.send_fail=send_fail
    async def call(self,method,params=None):
        self.calls.append(method)
        if method=='getGenesisHash':return DEVNET_GENESIS
        if method=='getBalance':return {'value':100000}
        if method=='getLatestBlockhash':return {'value':{'blockhash':'TEST_BLOCK_HASH'}}
        if method=='simulateTransaction':return {'value':{'err':None}}
        if method=='sendTransaction':
            if self.send_fail:raise DevnetSafetyError('RPC_UNAVAILABLE')
            return SIG
        if method=='getSignatureStatuses':return {'value':[{'err':None,'confirmationStatus':'confirmed'}]}
        if method=='getTransaction':return receipt() if self.receipt_ok else None
        raise ValueError(method)

@pytest.mark.asyncio
async def test_devnet_lifecycle_verified_mock_only(tmp_path,monkeypatch):
    async def immediate(_):return None
    monkeypatch.setattr('devnet_lab.asyncio.sleep',immediate)
    rpc=FakeRpc()
    lab=DevnetLaboratory(LaboratoryJournal(tmp_path/'journal.db'),rpc=rpc,signer_factory=Signer)
    result=await lab.run_one()
    assert result['result']=='CONFIRMED' and result['fee_lamports']==5000
    assert lab.status()['confirmed_this_session']==1
    assert 'getTransaction' in rpc.calls
    assert lab.journal.history()[0]['event']=='CONFIRMED'

@pytest.mark.asyncio
async def test_devnet_uncertain_not_retried(tmp_path,monkeypatch):
    async def immediate(_):return None
    monkeypatch.setattr('devnet_lab.asyncio.sleep',immediate)
    rpc=FakeRpc(receipt_ok=False)
    lab=DevnetLaboratory(LaboratoryJournal(tmp_path/'journal.db'),rpc=rpc,signer_factory=Signer)
    with pytest.raises(DevnetSafetyError) as e:await lab.run_one()
    assert e.value.code=='CONFIRMATION_UNCERTAIN'
    assert rpc.calls.count('sendTransaction')==1
    assert lab.journal.unresolved()
    assert any(x['event']=='UNKNOWN' and x['signature']==SIG for x in lab.journal.history())
    with pytest.raises(DevnetSafetyError):await lab.run_one()
    assert rpc.calls.count('sendTransaction')==1

@pytest.mark.asyncio
async def test_submission_timeout_blocks_future_tests(tmp_path):
    rpc=FakeRpc(send_fail=True)
    lab=DevnetLaboratory(LaboratoryJournal(tmp_path/'journal.db'),rpc=rpc,signer_factory=Signer)
    with pytest.raises(DevnetSafetyError) as e:await lab.run_one()
    assert e.value.code=='SUBMISSION_UNCERTAIN'
    with pytest.raises(DevnetSafetyError):await lab.run_one()
    assert rpc.calls.count('sendTransaction')==1

@pytest.mark.asyncio
async def test_crash_restart_preserves_pending_submission(tmp_path,monkeypatch):
    async def immediate(_):return None
    monkeypatch.setattr('devnet_lab.asyncio.sleep',immediate)
    path=tmp_path/'journal.db'
    rpc=FakeRpc(receipt_ok=False)
    old=DevnetLaboratory(LaboratoryJournal(path),rpc=rpc,signer_factory=Signer)
    with pytest.raises(DevnetSafetyError):await old.run_one()
    new_journal=LaboratoryJournal(path)
    assert new_journal.pending_broadcast()['signature']==SIG
    new=DevnetLaboratory(new_journal,rpc=rpc,signer_factory=Signer)
    with pytest.raises(DevnetSafetyError) as exc:await new.start()
    assert exc.value.code=='BLOCKED_UNRESOLVED_FAILURE'
    assert rpc.calls.count('sendTransaction')==1
    new_journal.clear_blocks()  # manual acknowledgement, not automatic
    assert new_journal.pending_broadcast() is None
    assert any(x['code']=='HUMAN_REVIEW_ACKNOWLEDGED_UNCERTAIN_BROADCAST' for x in new_journal.history())
