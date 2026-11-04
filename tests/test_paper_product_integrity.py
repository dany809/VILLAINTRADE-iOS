"""Controlled paper-ledger failures. Every quote/vote here is a synthetic fixture."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time

import pytest

from vtcore.paper import PaperEngine, PaperError


_fixture_clock = threading.local()

@pytest.fixture(autouse=True)
def isolated_observation_clock():
    _fixture_clock.last = 0.
    yield
    _fixture_clock.last = 0.

def observed(price=100., stamp=None, **changes):
    # Windows clock reads can repeat; distinct synthetic observations advance.
    # An explicit stamp is kept exactly, including deliberate conflict fixtures.
    if stamp is None:
        now = time.time()
        previous = getattr(_fixture_clock, 'last', 0.)
        stamp = max(now, previous + 0.0001) if abs(now - previous) < 1 else now
        _fixture_clock.last = stamp
    return dict(price=price,bid=price-.1,ask=price+.1,
                observed_at=stamp,
                source='SYNTHETIC_TEST_ONLY',symbol='FIXTURE',**changes)


def signal(side='buy', identity='fixture'):
    return {'valid':True,'side':side,'stop_loss':95 if side=='buy' else 105,
            'take_profit':115 if side=='buy' else 85,'setup_id':identity,'timestamp':time.time()}


def votes():
    return [{'agent_id':i,'approved':True,'decision':'approve'} for i in range(1,7)]


def ledger(tmp_path, **configuration):
    engine=PaperEngine(tmp_path/'paper.sqlite')
    engine.configure({'enabled':True,**configuration})
    return engine


@pytest.mark.parametrize('side,price',[('buy',99.98),('sell',100.02)])
def test_fill_uses_fresh_observed_side_not_stale_approved_entry(tmp_path,side,price):
    engine=ledger(tmp_path)
    prepared=engine.prepare(signal(side),observed(),'crypto','FIXTURE')
    fresh=observed(price)
    result=engine.submit(prepared,votes(),fresh)
    position,=engine.state()['positions']
    direction=1 if side=='buy' else -1
    actual=(fresh['ask'] if direction==1 else fresh['bid'])*(1+direction*.0005)
    assert position['id']==result['id']
    assert position['entry']==pytest.approx(actual)
    assert position['entry']!=prepared['entry']
    assert position['order']['approved_entry']==prepared['entry']
    assert position['order']['entry']==position['entry']
    assert position['order']['fill_observation']['timestamp']==fresh['observed_at']
    assert prepared['entry']!=actual  # Caller/approval evidence was not mutated.


@pytest.mark.parametrize('side,price',[('buy',100.02),('sell',99.98)])
def test_repriced_fill_cannot_exceed_approved_risk_budget(tmp_path,side,price):
    engine=ledger(tmp_path)
    prepared=engine.prepare(signal(side),observed(),'crypto','FIXTURE')
    with pytest.raises(PaperError,match='exposure limit'):
        engine.submit(prepared,votes(),observed(price))
    assert engine.state()['positions']==[]
    assert engine.state()['balance']==10000


def test_cost_change_during_council_requires_new_assessments(tmp_path):
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    engine.configure({'fee_bps':11})
    with pytest.raises(PaperError,match='cost assumptions changed'):
        engine.submit(order,votes(),observed())
    assert engine.state()['positions']==[]


@pytest.mark.parametrize('side',['buy','sell'])
def test_paper_risk_reward_accounts_for_actual_stop_and_target_exit_slippage(tmp_path,side):
    engine=ledger(tmp_path,fee_bps=20,slippage_bps=50)
    order=engine.prepare(signal(side),observed(),'crypto','FIXTURE')
    direction=1 if side=='buy' else -1
    stopped=order['stop_loss']*(1-direction*.005)
    target=order['take_profit']*(1-direction*.005)
    loss=(direction*(order['entry']-stopped)+(order['entry']+stopped)*.002)*order['units']
    reward=(direction*(target-order['entry'])-(order['entry']+target)*.002)*order['units']
    assert order['risk_amount']==pytest.approx(loss)
    assert order['net_rr']==pytest.approx(reward/loss)


def test_mark_rejects_older_tick_after_restart_without_changing_ledger(tmp_path):
    engine=ledger(tmp_path)
    now=time.time()
    order=engine.prepare(signal(),observed(stamp=now-10),'crypto','FIXTURE')
    engine.submit(order,votes(),observed(stamp=now-9))
    engine.mark('crypto','FIXTURE',observed(101,stamp=now-5))
    recovered=PaperEngine(engine.path)
    prior=recovered.state()
    with pytest.raises(PaperError,match='out of order'):
        recovered.mark('crypto','FIXTURE',observed(94,stamp=now-7))
    assert recovered.state()==prior


def test_repeated_cached_tick_does_not_duplicate_equity_or_exit_events(tmp_path):
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    engine.submit(order,votes(),observed())
    tick=observed(101)
    engine.mark('crypto','FIXTURE',tick)
    baseline=engine.state()
    for _ in range(10):PaperEngine(engine.path).mark('crypto','FIXTURE',tick)
    assert engine.state()==baseline
    # A deliberate user close can use this still-fresh same observation once.
    pid=baseline['positions'][0]['id']
    assert engine.mark('crypto','FIXTURE',tick,close_id=pid)==[pid]
    assert engine.mark('crypto','FIXTURE',tick,close_id=pid)==[]
    assert engine.state()['statistics']['trades']==1


def test_conflicting_price_at_same_observation_time_is_rejected(tmp_path):
    engine=ledger(tmp_path)
    tick=observed()
    order=engine.prepare(signal(),tick,'crypto','FIXTURE')
    engine.submit(order,votes(),tick)
    with pytest.raises(PaperError,match='already processed timestamp'):
        engine.mark('crypto','FIXTURE',observed(116,stamp=tick['observed_at']))
    assert len(engine.state()['positions'])==1


def test_open_position_uses_its_original_synthetic_spread_assumption(tmp_path):
    engine=ledger(tmp_path,spread_bps=20)
    tick={k:v for k,v in observed().items() if k not in ('bid','ask')}
    order=engine.prepare(signal(),tick,'crypto','FIXTURE')
    engine.submit(order,votes(),tick)
    engine.configure({'spread_bps':100})
    fresh={**tick,'price':101,'observed_at':time.time()}
    engine.mark('crypto','FIXTURE',fresh)
    assert engine.state()['positions'][0]['mark']==pytest.approx(101*(1-20/20000))


@pytest.mark.parametrize('operation',['prepare','submit','mark'])
def test_wrong_symbol_cannot_supply_price_to_another_paper_instrument(tmp_path,operation):
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    tick={**observed(),'symbol':'ANOTHER'}
    with pytest.raises(PaperError,match='another instrument'):
        if operation=='prepare':engine.prepare(signal(),tick,'crypto','FIXTURE')
        elif operation=='submit':engine.submit(order,votes(),tick)
        else:engine.mark('crypto','FIXTURE',tick)


def test_separator_aliases_are_accepted_but_solana_addresses_remain_case_sensitive(tmp_path):
    engine=ledger(tmp_path)
    tick={**observed(),'symbol':'SOLUSD'}
    assert engine.prepare(signal(),tick,'crypto','SOL/USD')['symbol']=='SOL/USD'
    mint='So11111111111111111111111111111111111111112'
    with pytest.raises(PaperError,match='another instrument'):
        engine.prepare(signal(),{**observed(),'symbol':mint.lower()},'crypto',mint)


@pytest.mark.parametrize('market',['forex','gold'])
def test_contract_economics_cannot_default_to_unit_spot_for_noncrypto(tmp_path,market):
    engine=ledger(tmp_path)
    with pytest.raises(PaperError,match='contract economics required'):
        engine.prepare(signal(),observed(),market,'FIXTURE')


def test_invalid_zero_event_time_cannot_fall_back_to_fresh_retrieval(tmp_path):
    engine=ledger(tmp_path)
    with pytest.raises(PaperError,match='observation timestamp'):
        engine.prepare(signal(),observed(timestamp=0),'crypto','FIXTURE')


def test_configuration_edits_merge_after_obtaining_write_reservation(tmp_path,monkeypatch):
    engine=ledger(tmp_path)
    original=engine.config
    barrier=threading.Barrier(2)
    def simultaneous_reads():
        value=original()
        barrier.wait(timeout=3)
        return value
    monkeypatch.setattr(engine,'config',simultaneous_reads)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(engine.configure,{'fee_bps':11})
        b=pool.submit(engine.configure,{'slippage_bps':21})
        a.result(timeout=10);b.result(timeout=10)
    c=original()
    assert c['fee_bps']==11 and c['slippage_bps']==21


def test_first_next_day_mark_records_daily_baseline_before_loss(tmp_path,monkeypatch):
    import vtcore.paper as module
    clock=[1782691190.]  # Ten seconds before a fixed UTC midnight.
    monkeypatch.setattr(module.time,'time',lambda:clock[0])
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    engine.submit(order,votes(),observed())
    prior_equity=engine.state()['equity']
    clock[0]+=20
    engine.mark('crypto','FIXTURE',observed(96))
    with engine.db() as db:
        account=db.execute('SELECT * FROM final_paper_account WHERE id=1').fetchone()
        assert account['day']==time.strftime('%Y-%m-%d',time.gmtime(clock[0]))
        assert account['day_equity']==pytest.approx(prior_equity)
    assert engine.state()['equity']<prior_equity


def test_exit_journal_contains_traceable_observation_and_costs(tmp_path):
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    engine.submit(order,votes(),observed())
    tick=observed(116)
    engine.mark('crypto','FIXTURE',tick)
    with engine.db() as db:
        event=json.loads(db.execute("SELECT payload FROM final_paper_journal WHERE event='simulated_exit'").fetchone()[0])
    assert event['observation']['source']=='SYNTHETIC_TEST_ONLY'
    assert event['observation']['timestamp']==tick['observed_at']
    assert event['net_pnl']==pytest.approx(event['gross_pnl']-event['entry_fee']-event['exit_fee'])


def test_aliases_consume_one_setup_and_mark_the_same_position(tmp_path):
    engine=ledger(tmp_path)
    tick={**observed(),'symbol':'SOLUSD'}
    order=engine.prepare(signal(),tick,'crypto','SOL/USD')
    entered=engine.submit(order,votes(),tick)
    alias=engine.prepare(signal(),tick,'crypto','SOLUSD')
    assert engine.recorded_signal(alias)==entered['id']
    assert engine.submit(alias,votes(),tick)['duplicate']
    exit_tick={**observed(116),'symbol':'SOLUSD'}
    assert engine.mark('crypto','SOLUSD',exit_tick)==[entered['id']]
    assert engine.state()['statistics']['trades']==1


def test_legacy_raw_alias_hash_still_prevents_reentry_after_upgrade(tmp_path):
    import hashlib
    engine=ledger(tmp_path)
    tick={**observed(),'symbol':'SOLUSD'}
    order=engine.prepare(signal(),tick,'crypto','SOL/USD')
    entered=engine.submit(order,votes(),tick)
    old_hash=hashlib.sha256(json.dumps(['crypto','SOL/USD','buy',order['signal_id']]).encode()).hexdigest()
    with engine.db() as db:db.execute('UPDATE final_paper_positions SET signal_id=? WHERE id=?',(old_hash,entered['id']))
    alias=engine.prepare(signal(),tick,'crypto','SOLUSD')
    recovered=PaperEngine(engine.path)
    assert recovered.recorded_signal(alias)==entered['id']
    assert recovered.submit(alias,votes(),tick)['duplicate']
    assert len(recovered.state()['positions'])==1


def test_stale_other_position_valuation_blocks_new_risk_and_is_visible(tmp_path,monkeypatch):
    import vtcore.paper as module
    clock=[time.time()]
    monkeypatch.setattr(module.time,'time',lambda:clock[0])
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    engine.submit(order,votes(),observed())
    clock[0]+=31
    state=engine.state()
    assert state['valuation_state']=='stale_or_unverified'
    assert state['positions'][0]['valuation_state']=='stale'
    second=engine.prepare(signal(identity='second'),observed(),'crypto','FIXTURE')
    with pytest.raises(PaperError,match='valuation is stale'):
        engine.submit(second,votes(),observed())
    assert len(engine.state()['positions'])==1
    engine.mark('crypto','FIXTURE',observed())
    assert engine.state()['valuation_state']=='current'
    assert engine.submit(second,votes(),observed())['state']=='open'


@pytest.mark.parametrize('side',['buy','sell'])
def test_authoritative_open_pnl_uses_contract_multiplier_and_charged_fee(tmp_path,side):
    engine=ledger(tmp_path)
    spec={'unit_size':100,'unit_step':.01,'min_units':.01,'max_units':.03,'quote_currency':'USD'}
    order=engine.prepare(signal(side),observed(),'gold','FIXTURE',spec)
    engine.submit(order,votes(),observed())
    engine.mark('gold','FIXTURE',observed(101 if side=='buy' else 99))
    state=engine.state();position,=state['positions']
    direction=1 if side=='buy' else -1
    gross=direction*(position['mark']-position['entry'])*position['units']*100
    assert position['unrealized_gross_pnl']==pytest.approx(gross)
    assert position['unrealized_net_pnl']==pytest.approx(gross-position['entry_fee'])
    assert state['statistics']['unrealized_gross_pnl']==pytest.approx(gross)
    assert state['equity']==pytest.approx(10000+position['unrealized_net_pnl'])


@pytest.mark.parametrize('phase',['submit','mark'])
def test_another_provider_cannot_replace_the_approved_position_feed(tmp_path,phase):
    engine=ledger(tmp_path)
    order=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    if phase=='mark':engine.submit(order,votes(),observed())
    changed={**observed(116 if phase=='mark' else 100),'source':'DIFFERENT_SYNTHETIC_PROVIDER'}
    baseline=engine.state()
    with pytest.raises(PaperError,match='source'):
        if phase=='submit':engine.submit(order,votes(),changed)
        else:engine.mark('crypto','FIXTURE',changed)
    assert engine.state()==baseline


def test_notional_limit_uses_current_open_position_value(tmp_path):
    engine=ledger(tmp_path,max_leverage=.1)
    spec={'unit_step':.01,'min_units':.01,'max_units':4.9}
    short=engine.prepare(signal('sell'),observed(),'crypto','FIXTURE',spec)
    engine.submit(short,votes(),observed())
    engine.mark('crypto','FIXTURE',observed(104))
    candidate=engine.prepare(signal('buy',identity='second'),observed(),'crypto','FIXTURE',spec)
    state=engine.state();position,=state['positions']
    old_notional=position['entry']*position['units']+candidate['entry']*candidate['units']
    marked_notional=position['mark']*position['units']+candidate['entry']*candidate['units']
    assert old_notional<state['equity']*.1<marked_notional
    with pytest.raises(PaperError,match='notional leverage'):
        engine.submit(candidate,votes(),observed())
    assert len(engine.state()['positions'])==1


def test_new_position_cannot_mix_provider_ownership_for_same_instrument(tmp_path):
    engine=ledger(tmp_path)
    first=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    engine.submit(first,votes(),observed())
    different={**observed(),'source':'ANOTHER_FIXTURE_PROVIDER'}
    second=engine.prepare(signal(identity='second'),different,'crypto','FIXTURE')
    with pytest.raises(PaperError,match='uses another source'):
        engine.submit(second,votes(),different)
    assert len(engine.state()['positions'])==1


def test_legacy_mixed_provider_positions_are_marked_only_by_their_own_source(tmp_path):
    engine=ledger(tmp_path)
    first=engine.prepare(signal(),observed(),'crypto','FIXTURE')
    a=engine.submit(first,votes(),observed())
    second=engine.prepare(signal(identity='second'),observed(),'crypto','FIXTURE')
    b=engine.submit(second,votes(),observed())
    # Reproduce a prior release's mixed-provider ledger without private data.
    with engine.db() as db:
        old=json.loads(db.execute('SELECT order_json FROM final_paper_positions WHERE id=?',(b['id'],)).fetchone()[0])
        old['source']='ANOTHER_FIXTURE_PROVIDER'
        db.execute('UPDATE final_paper_positions SET order_json=? WHERE id=?',(json.dumps(old),b['id']))
    tick=observed(116)
    assert engine.mark('crypto','FIXTURE',tick,close_id=a['id'])==[a['id']]
    state=engine.state()
    assert [p['id'] for p in state['positions']]==[b['id']]
    with pytest.raises(PaperError,match='source'):
        engine.mark('crypto','FIXTURE',tick,close_id=b['id'])
    assert engine.mark('crypto','FIXTURE',{**tick,'source':'ANOTHER_FIXTURE_PROVIDER'},close_id=b['id'])==[b['id']]
    assert engine.state()['statistics']['trades']==2
