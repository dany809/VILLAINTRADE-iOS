"""Next-open research acceptance using synthetic OHLC and forced strategy fixtures."""
import copy
import importlib
import pytest

bt=importlib.import_module('vtcore.backtest')


@pytest.mark.parametrize('side,opening',[('buy',101.5),('sell',98.5)])
def test_gap_inside_structure_still_rejects_insufficient_net_reward_risk(monkeypatch,side,opening):
    bars=[{'timestamp':1700000100+i*60,'open':100.,'high':100.3,'low':99.7,'close':100.,'volume':10.} for i in range(200)]
    def analyze(high,low,config):
        if low[-1]['timestamp']==bars[74]['timestamp']:
            return {'valid':True,'side':side,'entry':100.,'stop_loss':99. if side=='buy' else 101.,
                    'take_profit':103. if side=='buy' else 97.,'setup_id':'fixture-gap','timestamp':low[-1]['timestamp']+60}
        return {'valid':False}
    monkeypatch.setattr(bt,'analyze_strategy',analyze)
    baseline=bt.backtest(bars,{'strategy':{'min_rr':1.5}})
    assert baseline['training']['statistics']['completed_trades']==1
    changed=copy.deepcopy(bars)
    changed[75].update(open=opening,high=opening+.1,low=opening-.1,close=opening)
    result=bt.backtest(changed,{'strategy':{'min_rr':1.5}})
    assert result['training']['statistics']['completed_trades']==0
    assert result['training']['setups_skipped_at_next_open']==1
    assert result['training']['statistics']['final_equity_units']==10000
    assert result['edge_established'] is False
