"""Completion regression fixtures are engineering-only, never live performance."""
import asyncio,json,time
from pathlib import Path
from types import SimpleNamespace as NS
import httpx,pytest
from vtcore.paper import PaperEngine,PaperError
from vtcore.agents import ModelProvider,ModelUnavailable
from vtcore.brokers import BrokerError,HTTPReader,MT5Broker
from vtcore.market import MarketService

@pytest.mark.asyncio
@pytest.mark.parametrize('status,code',[(401,'AI_AUTH'),(403,'AI_ACCESS_DENIED'),(400,'AI_REQUEST_4XX'),(429,'AI_RATE_LIMIT')])
async def test_provider_failure_is_classified_shared_and_not_retried(status,code):
    calls=[]
    def handler(r):calls.append(r);return httpx.Response(status,json={'secret':'MUST_NOT_ECHO'},headers={'Retry-After':'120'})
    transport=httpx.MockTransport(handler);cfg={'provider':'groq','model':'failure-'+str(status),'api_key':'fixture'}
    for _ in range(2):
        with pytest.raises(ModelUnavailable) as error:await ModelProvider(cfg,transport).infer('Test',{'execution_ready':False})
        assert error.value.code==code and 'MUST_NOT_ECHO' not in str(error.value)
    assert len(calls)==1

@pytest.mark.asyncio
@pytest.mark.parametrize('symbol',['SOL/USD','SOL-USD','solusd',' sol_usd '])
async def test_crypto_aliases_request_one_canonical_instrument(symbol):
    calls=[]
    def handler(r):calls.append(r);return httpx.Response(200,json={'error':[],'result':{'SOLUSD':{'a':['101'],'b':['100'],'c':['100.5']}}})
    service=MarketService(transport=httpx.MockTransport(handler))
    q=await service.quote('crypto',symbol)
    assert q['symbol']=='SOLUSD' and not q['executable'] and calls[0].url.params['pair']=='SOLUSD'

@pytest.mark.asyncio
async def test_public_quote_requests_coalesce_and_cache():
    calls=[]
    async def handler(r):calls.append(r);await asyncio.sleep(.001);return httpx.Response(200,json={'error':[],'result':{'SOLUSD':{'a':['101'],'b':['100'],'c':['100.5']}}})
    service=MarketService(transport=httpx.MockTransport(handler))
    values=await asyncio.gather(*[service.quote('crypto','SOLUSD') for _ in range(8)])
    assert len(calls)==1 and len(values)==8
    values[0]['price']=0
    assert (await service.quote('crypto','SOLUSD'))['price']==100.5

@pytest.mark.asyncio
async def test_safe_errors_include_codes_never_provider_secret(monkeypatch):
    async def no_sleep(_):pass
    monkeypatch.setattr(asyncio,'sleep',no_sleep)
    for status,code in [(401,'PROVIDER_AUTH_FAILED'),(429,'PROVIDER_RATE_LIMITED'),(503,'PROVIDER_UNAVAILABLE')]:
        reader=HTTPReader(transport=httpx.MockTransport(lambda r:httpx.Response(status,json={'error':'SECRET'})))
        with pytest.raises(BrokerError) as e:await reader.request('GET','https://api.kraken.com/test')
        assert e.value.public()[1]['code']==code and 'SECRET' not in str(e.value.public())

# VT_COMPLETION_QUOTE_CLOCK_V1_BEGIN
_completion_last_quote_time = None

@pytest.fixture(autouse=True)
def _reset_completion_quote_clock():
    """Reset only this test module's synthetic observation sequence."""
    global _completion_last_quote_time
    _completion_last_quote_time = None
    yield
    _completion_last_quote_time = None


def quote(price=100, *, stamp=None):
    """Different synthetic events need distinct times, even on a coarse clock.

    Explicit stamps are preserved for duplicate/out-of-order rejection tests.
    Never apply this test-data sequencing to real provider observations.
    """
    global _completion_last_quote_time
    if stamp is None:
        now = time.time()
        stamp = now if _completion_last_quote_time is None else max(
            now, _completion_last_quote_time + 0.0001
        )
        _completion_last_quote_time = stamp
    return {'symbol':'SOLUSD','price':price,'bid':price-.01,'ask':price+.01,
            'observed_at':stamp,'source':'MOCK_ENGINEERING_ONLY'}
# VT_COMPLETION_QUOTE_CLOCK_V1_END
def votes():return [dict(agent_id=i,decision='approve',approved=True) for i in range(1,7)]
def setup():return {'valid':True,'side':'buy','entry':100,'stop_loss':95,'take_profit':112,'setup_id':'engineering-sweep-one','timestamp':time.time()}

def test_complete_paper_lifecycle_restart_costs_and_dedup(tmp_path):
    path=tmp_path/'ledger.sqlite';engine=PaperEngine(path)
    engine.configure({'enabled':True})
    order=engine.prepare(setup(),quote(),'crypto','SOLUSD')
    trade=engine.submit(order,votes(),quote());assert trade['simulated'] and len(engine.state()['positions'])==1
    assert PaperEngine(path).submit(order,votes(),quote())['duplicate']
    assert PaperEngine(path).mark('crypto','SOLUSD',quote(113))==[trade['id']]
    state=PaperEngine(path).state();assert not state['positions'] and len(state['history'])==1
    record=state['history'][0]
    expected=(record['exit']-record['entry'])*record['units']-record['entry_fee']-record['exit_fee']
    assert record['net_pnl']==pytest.approx(expected)
    assert state['balance']==pytest.approx(10000+expected)
    assert state['statistics']['fees']>0
    assert engine.submit(order,votes(),quote())['duplicate']

def test_paper_disabled_dissent_stale_and_spread_guards(tmp_path):
    e=PaperEngine(tmp_path/'paper.sqlite');o=e.prepare(setup(),quote(),'crypto','SOLUSD')
    with pytest.raises(PaperError):e.submit(o,votes(),quote())
    e.configure({'enabled':True});bad=votes();bad[-1]['approved']=False
    with pytest.raises(PaperError):e.submit(o,bad,quote())
    with pytest.raises(PaperError):e.prepare(setup(),dict(quote(),observed_at=time.time()-100),'crypto','SOLUSD')
    with pytest.raises(PaperError):e.prepare(setup(),dict(quote(),bid=90,ask=110),'crypto','SOLUSD')
    assert e.state()['balance']==10000

def test_paper_stops_and_manual_close_remain_simulated(tmp_path):
    e=PaperEngine(tmp_path/'p.sqlite');e.configure({'enabled':True});o=e.prepare(setup(),quote(),'crypto','SOLUSD');t=e.submit(o,votes(),quote())
    e.mark('crypto','SOLUSD',quote(94))
    assert e.state()['history'][0]['reason']=='stop_loss'
    assert e.state()['history'][0]['net_pnl']<0
    assert 'order_send' not in Path('vtcore/paper.py').read_text() and 'OandaBroker' not in Path('vtcore/paper.py').read_text()

@pytest.mark.asyncio
async def test_exact_hfm_symbols_and_ambiguous_gold_do_not_guess(monkeypatch):
    async def inline(fn,*a,**k):return fn(*a,**k)
    monkeypatch.setattr(asyncio,'to_thread',inline)
    names=['EURUSD','XAUUSDr','XAUUSD247r','#SOLUSDr']
    class Terminal:
        def initialize(self,**kwargs):return True
        def account_info(self):return NS(login=12,server='fixture')
        def symbol_info(self,s):return NS(name=s) if s in names else None
        def symbols_get(self):return [NS(name=n) for n in names]
    b=MT5Broker(module=Terminal())
    assert await b.resolve_symbol('EUR_USD')=='EURUSD'
    assert await b.resolve_symbol('#SOLUSDr')=='#SOLUSDr'
    assert await b.resolve_symbol('XAUUSDr')=='XAUUSDr'
    with pytest.raises(BrokerError) as error:await b.resolve_symbol('XAU_USD')
    assert error.value.code=='AMBIGUOUS_SYMBOL'

@pytest.mark.asyncio
async def test_archived_simulation_strategy_six_votes_exit_and_restart(tmp_path,monkeypatch):
    import runpy
    import vtcore.runtime as module
    from vtcore.runtime import Runtime
    fixture=runpy.run_path('tests/test_final_strategy.py')['complete_setup']
    high,low=fixture();end=int(time.time()//300)*300-300;start=end-37200
    for i,r in enumerate(high):r['timestamp']=start+i*3600
    for i,r in enumerate(low):r['timestamp']=start+21000+i*300
    class Feed:
        async def quote(self,market,symbol):return {**quote(102.8),'timestamp':time.time(),'timestamp_verified':True}
        async def candles(self,market,symbol,timeframe,count):return high if timeframe=='1h' else low
    class Model:
        configured=True
        calls=0
        def __init__(self,config):pass
        async def infer(self,role,context,*,budget=None):
            from council_fixture import reply
            Model.calls+=1
            assert context['execution_mode']=='PAPER_SIMULATION'
            return reply(context)
    runtime=Runtime(tmp_path/'runtime');runtime.store.set('backtest:crypto:SOLUSD',{'edge_established':True,'source':'SYNTHETIC_TEST'});runtime.paper.configure({'enabled':True});monkeypatch.setattr(runtime,'market_service',lambda:Feed());monkeypatch.setattr(module,'ModelProvider',Model)
    async def no_live(*a,**k):raise AssertionError('Paper simulation must never call a live gateway')
    monkeypatch.setattr(runtime.gateway,'execute',no_live)
    from vtcore.strategy import analyze_strategy, configuration
    cfg=configuration({'market':'crypto','higher_interval_seconds':3600,'lower_interval_seconds':300})
    report=await runtime.paper_scan({'market':'crypto','symbol':'SOLUSD','timeframe':'5m'},await Feed().quote('crypto','SOLUSD'),analyze_strategy(high,low,cfg),Feed(),cfg)
    assert report['strategy']['valid'] and len(report['agents'])==6 and Model.calls==8
    state=runtime.paper.state();assert len(state['positions'])==1
    position=state['positions'][0];runtime.paper.mark('crypto','SOLUSD',quote(position['target']+1))
    recovered=Runtime(tmp_path/'runtime').paper.state()
    assert not recovered['positions'] and len(recovered['history'])==1 and recovered['statistics']['realized_net_pnl']>0
    assert len(runtime.store.events(100))>=7


def test_upgrade_rejects_custom_changes_and_rolls_back_failure(tmp_path):
    import zipfile
    import upgrade_final as upgrade
    source=tmp_path/'release';target=tmp_path/'installed'
    for root in (source,target):
        (root/'public').mkdir(parents=True);(root/'vtcore').mkdir();(root/'tests').mkdir()
        (root/'requirements-final.txt').write_text('');(root/'public/final.html').write_text('<html></html>')
    (source/'final_app.py').write_text('version = 2\n');(target/'final_app.py').write_text('version = 1\r\n')
    baseline=source/'backups/completion-inputs';baseline.mkdir(parents=True)
    with zipfile.ZipFile(baseline/'VILLAINTRADE_FINAL_COMPLETE.zip','w') as z:
        z.writestr('VILLAINTRADE_FINAL_COMPLETE/final_app.py','version = 1\n')
    original=(target/'final_app.py').read_bytes()
    def fail(_):raise RuntimeError('Injected regression failure')
    with pytest.raises(RuntimeError):upgrade.apply(target,source,validate=fail)
    assert (target/'final_app.py').read_bytes()==original
    (target/'final_app.py').write_text('version = 100 # custom\n')
    with pytest.raises(ValueError,match='conflicts'):upgrade.apply(target,source,validate=lambda _:None)
    assert '100' in (target/'final_app.py').read_text()

def test_staged_upgrade_preserves_custom_source_and_reuses_private_data_path(tmp_path):
    import upgrade_final as upgrade
    source=tmp_path/'release';target=tmp_path/'custom'
    for root in (source,target):
        (root/'public').mkdir(parents=True);(root/'vtcore').mkdir();(root/'tests').mkdir()
        (root/'requirements-final.txt').write_text('');(root/'public/final.html').write_text('<html></html>')
    (source/'final_app.py').write_text('version=2');(target/'final_app.py').write_text('version=999 # custom')
    (target/'data-final').mkdir();(target/'.env.final').write_text('VT_DATA_DIR=./data-final\nVT_AI_PROVIDER=groq\nVT_AI_API_KEY=PRIVATE_FIXTURE\n')
    result=upgrade.stage(target,source,validate=lambda _:None)
    assert (target/'final_app.py').read_text()=='version=999 # custom'
    config=(Path(result['staged_release'])/'.env.final').read_text()
    assert 'PRIVATE_FIXTURE' in config and str(target/'data-final') in config
    assert 'PRIVATE_FIXTURE' not in json.dumps(result) and 'VT_ENABLE_LIVE_EXECUTION=false' in config

def test_research_view_never_initializes_missing_or_unrelated_databases(tmp_path,monkeypatch):
    from vtcore.research_view import snapshot
    monkeypatch.delenv('LOCALAPPDATA',raising=False);monkeypatch.delenv('VT_EXISTING_ROOT',raising=False)
    monkeypatch.setenv('VT_RESEARCH30_DB_PATH',str(tmp_path/'missing.sqlite'))
    assert snapshot(tmp_path)['status']=='JOURNAL_NOT_FOUND' and not (tmp_path/'missing.sqlite').exists()
    import sqlite3
    path=tmp_path/'unrelated.sqlite'
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE private_data(value TEXT)');db.execute("INSERT INTO private_data VALUES('SENSITIVE_FIXTURE')")
    before=path.read_bytes();monkeypatch.setenv('VT_RESEARCH30_DB_PATH',str(path))
    r=snapshot(tmp_path);assert r['status']=='JOURNAL_UNREADABLE' and 'SENSITIVE_FIXTURE' not in json.dumps(r)
    assert before==path.read_bytes()

# VT_COMPLETION_QUOTE_REGRESSIONS_V1_BEGIN

def test_completion_quote_sequence_when_clock_does_not_advance(monkeypatch):
    import sys
    fixed = time.time()
    # Replace this module's reference, not the process-wide time.time function.
    monkeypatch.setattr(sys.modules[__name__], 'time', NS(time=lambda: fixed))
    samples = [quote(100 + i / 100) for i in range(100)]
    stamps = [q['observed_at'] for q in samples]
    assert stamps[0] == fixed
    assert all(a < b for a, b in zip(stamps, stamps[1:]))
    assert stamps[-1] - fixed < 0.02
    assert quote(101, stamp=fixed)['observed_at'] == fixed
    assert quote(99, stamp=fixed - 1)['observed_at'] == fixed - 1


def test_completion_stop_loss_with_frozen_clock(tmp_path, monkeypatch):
    import sys
    import vtcore.paper as paper_module
    real_time = time
    fixed = real_time.time()
    class FrozenClock:
        def time(self): return fixed
        def __getattr__(self, name): return getattr(real_time, name)
    clock = FrozenClock()
    monkeypatch.setattr(sys.modules[__name__], 'time', clock)
    monkeypatch.setattr(paper_module, 'time', clock)
    # Run the original test and all its assertions with repeating clock reads.
    test_paper_stops_and_manual_close_remain_simulated(tmp_path)


def test_completion_same_stamp_different_price_still_rejected(tmp_path):
    engine = PaperEngine(tmp_path / 'duplicate-check.sqlite')
    engine.configure({'enabled': True})
    tick = quote()
    order = engine.prepare(setup(), tick, 'crypto', 'SOLUSD')
    trade = engine.submit(order, votes(), tick)
    before = engine.state()
    conflicting = quote(94, stamp=tick['observed_at'])
    with pytest.raises(PaperError, match='Paper quote changed at an already processed timestamp'):
        engine.mark('crypto', 'SOLUSD', conflicting)
    after = engine.state()
    assert after['positions'] == before['positions']
    assert after['history'] == before['history']
    assert after['balance'] == before['balance']
    assert after['equity_curve'] == before['equity_curve']
    # A genuinely newer observation may close the same simulated position.
    assert engine.mark('crypto', 'SOLUSD', quote(94)) == [trade['id']]
    assert engine.state()['history'][0]['reason'] == 'stop_loss'
# VT_COMPLETION_QUOTE_REGRESSIONS_V1_END
