"""Isolated simulation regressions; prices/votes are engineering fixtures."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time

import pytest

from vtcore.paper import PaperEngine, PaperError


def quote(price=100, **changes):
    return dict(symbol='FIXTURE', price=price, bid=price-.1, ask=price+.1,
                observed_at=time.time(), source='ENGINEERING_FIXTURE_ONLY', **changes)


def setup(side='buy'):
    return {'valid':True, 'side':side, 'stop_loss':95 if side=='buy' else 105,
            'take_profit':115 if side=='buy' else 85, 'setup_id':'fixture-sweep',
            'timestamp':time.time()}


def approvals():
    return [{'agent_id':i, 'approved':True, 'decision':'approve'} for i in range(1,7)]


def enabled(tmp_path):
    engine=PaperEngine(tmp_path/'simulation.sqlite')
    engine.configure({'enabled':True})
    return engine


@pytest.mark.parametrize('side', ['buy','sell'])
def test_immediate_equity_includes_liquidation_spread_and_entry_fee(tmp_path, side):
    engine=enabled(tmp_path)
    observed=quote()
    order=engine.prepare(setup(side),observed,'crypto','FIXTURE')
    engine.submit(order,approvals(),observed)
    state=engine.state()
    position=state['positions'][0]
    mark=observed['bid'] if side=='buy' else observed['ask']
    direction=1 if side=='buy' else -1
    expected_unrealized=direction*(mark-order['entry'])*order['units']*order['unit_size']
    assert position['mark']==mark
    assert state['equity']==pytest.approx(state['balance']+expected_unrealized)
    assert expected_unrealized<0
    assert state['balance']==pytest.approx(10000-position['entry_fee'])


def test_contract_volume_maximum_grid_and_minimum_are_applied(tmp_path):
    engine=enabled(tmp_path)
    # Contract-size economics represent lots, not single currency units.
    spec={'unit_size':100, 'unit_step':.01, 'min_units':.01,
          'max_units':.03, 'quote_currency':'USD'}
    order=engine.prepare(setup(),quote(),'gold','FIXTURE',spec)
    assert order['units']==pytest.approx(.03)
    assert order['unit_size']==100
    assert order['instrument_limits']=={'unit_step':.01,'min_units':.01,'max_units':.03}
    engine.submit(order,approvals(),quote())
    with pytest.raises(PaperError,match='instrument size range'):
        engine.prepare(setup(),quote(),'gold','FIXTURE',dict(spec,max_units=.005))
    with pytest.raises(PaperError,match='below instrument minimum'):
        engine.prepare(setup(),quote(),'gold','FIXTURE',dict(spec,unit_size=1e12))


@pytest.mark.parametrize('quantity', [.04,.025])
def test_submission_revalidates_contract_cap_and_grid(tmp_path, quantity):
    engine=enabled(tmp_path)
    order=engine.prepare(setup(),quote(),'crypto','FIXTURE',
                         {'unit_step':.01,'min_units':.01,'max_units':.03})
    # Keep risk arithmetic internally consistent so the regression specifically
    # proves the contract-volume guard, rather than another existing guard.
    order['risk_amount']*=quantity/order['units']
    order['units']=quantity
    with pytest.raises(PaperError,match='quantity outside instrument limits'):
        engine.submit(order,approvals(),quote())
    assert engine.state()['positions']==[]
    assert engine.state()['balance']==10000


@pytest.mark.parametrize('missing', ['bid','ask'])
def test_partial_quote_never_silently_replaces_a_provider_side(tmp_path, missing):
    engine=enabled(tmp_path)
    observed=quote()
    observed.pop(missing)
    with pytest.raises(PaperError,match='both sides'):
        engine.prepare(setup(),observed,'crypto','FIXTURE')


def test_old_open_positions_and_all_history_statistics_survive_display_limit(tmp_path):
    engine=enabled(tmp_path)
    order=engine.prepare(setup(),quote(),'crypto','FIXTURE')
    opened=engine.submit(order,approvals(),quote())
    with engine.db() as db:
        db.execute('UPDATE final_paper_positions SET created=1 WHERE id=?',(opened['id'],))
        closed=[]
        for i in range(1002):
            pnl=(1.,-2.,0.)[i%3]
            closed.append((f'fixture-{i}',f'signal-{i}',json.dumps(order),2.+i,
                           pnl,2.5,3.5))
        db.executemany("""INSERT INTO final_paper_positions
            (id,signal_id,state,order_json,entry,units,stop,target,mark,created,
             net_pnl,entry_fee,exit_fee)
            VALUES(?,?,'closed',?,100,1,95,115,100,?,?,?,?)""",closed)
    state=PaperEngine(engine.path).state()
    assert [p['id'] for p in state['positions']]==[opened['id']]
    assert len(state['history'])==1000
    assert state['history_window']=={'limit':1000,'returned':1000,'total':1002,'truncated':True}
    assert state['statistics']['trades']==1002
    assert state['statistics']['realized_net_pnl']==pytest.approx(-334)
    assert state['statistics']['win_rate']==pytest.approx(1/3)
    assert state['statistics']['average_win']==1
    assert state['statistics']['average_loss']==-2
    assert state['statistics']['profit_factor']==.5
    assert state['statistics']['expectancy']==pytest.approx(-1/3)
    assert state['statistics']['fees']==pytest.approx(1002*6+state['positions'][0]['entry_fee'])


def test_concurrent_duplicate_submissions_create_one_entry_and_charge_one_fee(tmp_path):
    engine=enabled(tmp_path)
    order=engine.prepare(setup(),quote(),'crypto','FIXTURE')
    barrier=threading.Barrier(6)
    def submit_once(_):
        other=PaperEngine(engine.path)
        barrier.wait(timeout=10)
        return other.submit(order,approvals(),quote())
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(submit_once,range(6)))
    assert sum(not result.get('duplicate',False) for result in results)==1
    assert len({result['id'] for result in results})==1
    state=PaperEngine(engine.path).state()
    assert len(state['positions'])==1
    assert state['balance']==pytest.approx(10000-state['positions'][0]['entry_fee'])
    with engine.db() as db:
        assert db.execute("SELECT count(*) FROM final_paper_journal WHERE event='simulated_entry'").fetchone()[0]==1


def test_exit_recovery_is_idempotent_and_retains_original_fee_assumptions(tmp_path):
    engine=enabled(tmp_path)
    order=engine.prepare(setup(),quote(),'crypto','FIXTURE')
    entered=engine.submit(order,approvals(),quote())
    original=engine.state()['positions'][0]
    # A later configuration must not rewrite the accepted position's fees.
    engine.configure({'fee_bps':50, 'slippage_bps':20})
    recovered=PaperEngine(engine.path)
    observed=quote(116)
    assert recovered.mark('crypto','FIXTURE',observed)==[entered['id']]
    state=recovered.state()
    result=state['history'][0]
    exit_price=observed['bid']*(1-order['cost_assumptions']['slippage_bps']/10000)
    exit_fee=exit_price*original['units']*original['order']['unit_size']*order['cost_assumptions']['fee_bps']/10000
    expected=(exit_price-original['entry'])*original['units']*original['order']['unit_size']-original['entry_fee']-exit_fee
    assert result['exit_fee']==pytest.approx(exit_fee)
    assert result['net_pnl']==pytest.approx(expected)
    assert state['balance']==pytest.approx(10000+expected)
    assert PaperEngine(engine.path).mark('crypto','FIXTURE',observed)==[]
    assert PaperEngine(engine.path).state()['balance']==state['balance']
    with engine.db() as db:
        assert db.execute("SELECT count(*) FROM final_paper_journal WHERE event='simulated_exit'").fetchone()[0]==1


def test_unverified_currency_conversion_stays_blocked(tmp_path):
    engine=enabled(tmp_path)
    with pytest.raises(PaperError,match='currency conversion unavailable'):
        engine.prepare(setup(),quote(),'forex','EURGBP',{'quote_currency':'GBP'})
    assert engine.state()['positions']==[]
