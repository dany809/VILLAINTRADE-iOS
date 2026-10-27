"""Stage 14 regressions: mocked Devnet read-only reconciliation + offline market research."""
import asyncio
from datetime import datetime, timezone, timedelta
from math import sin
from pathlib import Path
import sqlite3
import sys

import pytest

import devnet_lab as dl
import strategy_validation as sv
import doctor

TEST_SIGNATURE = '3' * 88
TEST_WALLET = 'TestDevnetSignerAddress'
ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'


def b58(raw: bytes):
    n = int.from_bytes(raw, 'big')
    chars = ''
    while n:
        n, rem = divmod(n, 58)
        chars = ALPHABET[rem] + chars
    return '1' * (len(raw) - len(raw.lstrip(b'\0'))) + chars


def receipt(sig=TEST_SIGNATURE):
    return {
        'slot': 100, 'meta': {'err': None, 'preBalances': [50000, 1],
                              'postBalances': [45000, 1], 'fee': 5000},
        'transaction': {'signatures': [sig], 'message': {
            'accountKeys': [TEST_WALLET, '11111111111111111111111111111111'],
            'instructions': [{'programIdIndex':1, 'accounts':[0,0],
                              'data':b58(b'\x02' + b'\0'*11)}]}}}


class ReadOnlyMockRpc:
    def __init__(self, *, good=True, status='confirmed', cluster=True):
        self.calls=[];self.good=good;self.status=status;self.cluster=cluster
    async def call(self, method, params=None):
        self.calls.append(method)
        if method=='getGenesisHash':return dl.DEVNET_GENESIS if self.cluster else 'wrong'
        if method=='getSignatureStatuses':
            if self.status == 'absent':return {'value':[None]}
            if self.status == 'failed':return {'value':[{'err':{'InstructionError':[0,'Custom']},'confirmationStatus':'confirmed'}]}
            return {'value':[{'err':None,'confirmationStatus':self.status}]}
        if method=='getTransaction':return receipt() if self.good else None
        raise AssertionError(f'Unexpected transaction or RPC method: {method}')


def get_run(tmp_path, *,sig=TEST_SIGNATURE,wallet=TEST_WALLET, rpc=None):
    journal=dl.LaboratoryJournal(tmp_path/'journal.db')
    journal.reserve_broadcast(sig,wallet)
    journal.block('CONFIRMATION_UNCERTAIN')
    return dl.DevnetLaboratory(journal,rpc=rpc or ReadOnlyMockRpc())


@pytest.mark.asyncio
async def test_recover_confirmed_after_restart_without_resending(tmp_path):
    rpc=ReadOnlyMockRpc()
    old=get_run(tmp_path,rpc=rpc)
    new=dl.DevnetLaboratory(dl.LaboratoryJournal(old.journal.path),rpc=rpc)
    result=await new.reconcile_pending()
    assert result['result']=='CONFIRMED_AFTER_RECOVERY' and result['fee_lamports']==5000
    assert result['no_broadcast'] is True and result['still_blocked_until_acknowledged'] is True
    assert new.journal.pending_broadcast() is None
    assert new.journal.unresolved()  # prior block remains until operator's manual review
    assert new.journal.history()[0]['code']=='RECOVERED_DEVNET_SELF_CHECK'
    assert rpc.calls==['getGenesisHash','getSignatureStatuses','getTransaction']
    assert 'sendTransaction' not in rpc.calls
    assert (await new.reconcile_pending())['result']=='NO_PENDING_BROADCAST'


@pytest.mark.asyncio
async def test_unidentified_pending_never_guessed_or_submitted(tmp_path):
    rpc=ReadOnlyMockRpc()
    lab=get_run(tmp_path,sig=None, rpc=rpc)
    result=await lab.reconcile_pending()
    assert result['result']=='MANUAL_REVIEW_REQUIRED'
    assert result['reason']=='MISSING_RECOVERY_IDENTIFIERS'
    assert rpc.calls==[]
    assert lab.journal.pending_broadcast() is not None


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario,expected',[
    ({'status':'absent'},'NOT_CONFIRMED'),
    ({'status':'processed'},'NOT_CONFIRMED'),
    ({'status':'failed'},'ON_CHAIN_FAILURE'),
    ({'good':False},'RECEIPT_UNVERIFIED'),
])
async def test_pending_kept_if_cannot_prove_confirmation(tmp_path,scenario,expected):
    rpc=ReadOnlyMockRpc(**scenario)
    lab=get_run(tmp_path,rpc=rpc)
    res=await lab.reconcile_pending()
    assert res['result']=='MANUAL_REVIEW_REQUIRED' and res['reason']==expected
    assert lab.journal.pending_broadcast() is not None
    assert 'sendTransaction' not in rpc.calls


@pytest.mark.asyncio
async def test_wrong_cluster_never_attempts_confirmation(tmp_path):
    rpc=ReadOnlyMockRpc(cluster=False)
    lab=get_run(tmp_path,rpc=rpc)
    with pytest.raises(dl.DevnetSafetyError) as exc:
        await lab.reconcile_pending()
    assert exc.value.code=='WRONG_CLUSTER'
    assert rpc.calls==['getGenesisHash']


def test_legacy_stage13_journal_migrates_without_loss(tmp_path):
    path=tmp_path/'old.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE devnet_pending_broadcast (id INTEGER PRIMARY KEY CHECK(id=1), at_utc TEXT NOT NULL, signature TEXT)')
        db.execute('INSERT INTO devnet_pending_broadcast VALUES (1, ?, ?)',('2026-01-01T00:00:00+00:00',TEST_SIGNATURE))
    journal=dl.LaboratoryJournal(path)
    data=journal.pending_broadcast()
    assert data['signature']==TEST_SIGNATURE and data['wallet_address'] is None
    assert data['at_utc'].startswith('2026-01')


def test_signature_mismatch_refused_before_confirmation(tmp_path):
    journal=dl.LaboratoryJournal(tmp_path/'journal.db')
    journal.reserve_broadcast(TEST_SIGNATURE,TEST_WALLET)
    with pytest.raises(dl.DevnetSafetyError):
        journal.confirm_broadcast('different',{'fee_lamports':5000})
    assert journal.pending_broadcast()['signature']==TEST_SIGNATURE


def rows(n=240):
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    out=[]
    for i in range(n):
        p=100 + i*0.02 + 3*sin(i/7.0)
        out.append({'timestamp':(start+timedelta(hours=i)).isoformat(),
                    'open':p,'high':p*1.005,'low':p*.995,
                    'close':p*(1+.001*sin(i/11)), 'volume':2000+i})
    return out


def test_reproducible_dataset_hash_and_cost_stress():
    data=rows()
    x=sv.walk_forward(data)
    assert len(x['dataset_sha256'])==64
    assert x['dataset_sha256']==sv.walk_forward(data)['dataset_sha256']
    different=rows();different[5]['volume']+=1
    assert sv.walk_forward(different)['dataset_sha256'] != x['dataset_sha256']
    for fold in x['folds']:
        tests=fold['cost_sensitivity']
        assert [p['scenario'] for p in tests]==['BASE_ASSUMPTIONS','HIGHER_COSTS','SEVERE_COSTS']
        assert tests[0]['net_return_pct']==fold['out_of_sample']['net_return_pct']
        assert tests[1]['net_return_pct'] <= tests[0]['net_return_pct'] + 1e-5
        assert tests[2]['net_return_pct'] <= tests[1]['net_return_pct'] + 1e-5


def test_cost_stress_cannot_reoptimize_using_future_data():
    sample=rows()
    base=sv.walk_forward(sample)
    altered=rows()
    for i in range(193,240):
        altered[i]['open']*=3;altered[i]['high']*=3
        altered[i]['low']*=3;altered[i]['close']*=3
    changed=sv.walk_forward(altered)
    assert base['folds'][0]['cost_sensitivity']==changed['folds'][0]['cost_sensitivity']
    assert base['folds'][1]['selected_parameters']==changed['folds'][1]['selected_parameters']


def test_doctor_is_offline_and_does_not_report_secret_values(tmp_path,monkeypatch):
    fake=tmp_path/'fake project';fake.mkdir()
    (fake/'.env').write_text('API_ACCESS_KEY=EXAMPLE_FAKE_SECRET_MUST_NOT_PRINT')
    monkeypatch.setattr(doctor,'ROOT',fake)
    result=doctor.collect()
    assert result['network_requests_performed'] is False
    assert result['mainnet_auto_trading_setup_performed'] is False
    assert 'EXAMPLE_FAKE_SECRET_MUST_NOT_PRINT' not in str(result)
    assert result['ready_for_fresh_local_setup'] is False


def test_user_interface_stays_synced_and_readonly_recovery_control_exists():
    root=Path(__file__).resolve().parents[1]
    assert (root/'index.html').read_bytes()==(root/'public/index.html').read_bytes()
    for name in ('devnet_lab.js','strategy_lab.js'):
        assert (root/'assets'/name).read_bytes()==(root/'public'/'assets'/name).read_bytes()
    assert 'id="devnet-reconcile"' in (root/'index.html').read_text()
    assert 'fragile_when_costs_increase' in (root/'assets'/'strategy_lab.js').read_text()
    assert "sendTransaction" not in (root/'assets'/'devnet_lab.js').read_text()
    assert 'TRADING_ENABLED=false' in (root/'.env.example').read_text()


def test_installer_never_starts_mainnet_trading():
    root=Path(__file__).resolve().parents[1]
    setup=(root/'Setup-Windows.cmd').read_text()
    assert 'requirements-devnet.txt' in setup
    assert 'doctor.py' in setup
    assert 'TRADING_ENABLED=true' not in setup
    assert 'wallet' not in setup.lower() or 'wallet operation' not in setup.lower()
