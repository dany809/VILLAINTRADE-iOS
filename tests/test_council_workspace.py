"""Offline council regression tests. No broker orders or live provider calls."""
import json
from pathlib import Path

import httpx
import pytest

from vtcore.agents import ModelProvider, AgentNetwork
from vtcore.runtime import Runtime
from vtcore.council_research import build_context, token_observations, answer_question

ROOT=Path(__file__).resolve().parents[1]
MINT='8e7rkycmmQLyAvULWA3x37N18RHo1kdQSTpPxnuhpump'
POOL='So11111111111111111111111111111111111111112'

class Market:
    def __init__(self, match=True):self.calls=[];self.match=match
    async def discover(self,symbol):
        self.calls.append(('discover',symbol))
        return [{'pool':POOL,'base_mint':MINT if self.match else POOL,'liquidity_usd':1000,'symbol':'FIXTURE ONLY','source':'test'}]
    async def quote(self,market,symbol):
        self.calls.append(('quote',market,symbol))
        return {'pool':POOL,'price':2,'source':'test','timestamp':None,'timestamp_verified':False,'executable':False}
    async def candles(self,market,symbol,tf,count):
        self.calls.append(('candles',market,symbol,tf,count))
        return [{'timestamp':100+i*300,'open':1,'high':3,'low':.5,'close':1+i*.1,'complete':True,'source':'test'} for i in range(4)]

class RPC:
    def __init__(self):self.calls=[]
    async def token_risk(self,mint):
        self.calls.append(mint);return {'mint':mint,'mint_authority':None,'freeze_authority':None,'source':'test-rpc','timestamp':123}

@pytest.mark.asyncio
async def test_question_uses_separate_prompt_and_strict_schema():
    captured=[]
    def handle(r):
        body=json.loads(r.content);captured.append(body)
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps({'decision':'abstain','confidence':.5,'reason':'Evidence is unavailable; research does not require approval.','evidence_keys':['user_question']})}}]})
    p=ModelProvider({'provider':'groq','model':'openai/gpt-oss-120b','api_key':'fixture'},httpx.MockTransport(handle))
    await p.infer('Market Intelligence',{'request_kind':'research_question','user_question':'Explain your role','strategy':{'valid':False},'execution_ready':False})
    schema=captured[0]['response_format']['json_schema']
    assert schema['strict'] is True
    assert schema['schema']['properties']['decision']['enum']==['abstain']
    assert schema['schema']['properties']['evidence_keys']['items']['enum']==['request_kind','user_question','strategy','execution_ready']
    assert 'do NOT prevent analysis' in captured[0]['messages'][0]['content']
    assert p.cooldown_info()['structured_output_mode']=='json_schema'

@pytest.mark.asyncio
async def test_trade_prompt_and_deterministic_veto_are_kept(tmp_path):
    class Provider:
        async def infer(self,role,context,*,budget=None):
            from council_fixture import reply
            return reply(context)
    runtime=Runtime(tmp_path)
    result=await AgentNetwork(runtime.store,Provider()).analyze({'market':'forex','symbol':'EURUSD','strategy':{'valid':False},'execution_ready':False})
    assert all(r['decision']=='reject' and not r['approved'] for r in result)

@pytest.mark.asyncio
async def test_token_snapshot_requires_exact_base_mint_and_never_authorizes():
    service=Market();rpc=RPC()
    result=await token_observations(service,MINT,rpc=rpc)
    assert result['quote']['executable'] is False
    assert result['quote']['research_subject']==MINT
    assert result['candles']['completed_bars']==4
    assert result['authority_metadata']['safety_verified'] is False
    assert service.calls[1][2]=='pool:'+POOL and rpc.calls==[MINT]

@pytest.mark.asyncio
async def test_no_matching_base_mint_does_not_borrow_other_token():
    service=Market(match=False)
    result=await token_observations(service,MINT,rpc=RPC())
    assert result['quote'] is None
    assert service.calls==[('discover',MINT)]
    assert result['errors'][0]['code']=='NO_VERIFIED_BASE_MINT_POOL'

@pytest.mark.asyncio
async def test_pool_address_does_not_get_treated_as_mint():
    service=Market();rpc=RPC()
    result=await token_observations(service,'pool:'+POOL,rpc=rpc)
    assert result['quote'] and not rpc.calls
    assert not any(c[0]=='discover' for c in service.calls)

@pytest.mark.asyncio
async def test_bad_address_never_contacts_providers():
    service=Market();rpc=RPC()
    r=await token_observations(service,'1'*33,rpc=rpc)
    assert r['errors'][0]['code']=='INVALID_SOLANA_ADDRESS' and not service.calls and not rpc.calls

@pytest.mark.asyncio
async def test_named_token_does_not_reuse_forex_or_change_watchlist(tmp_path,monkeypatch):
    import vtcore.council_research as module
    runtime=Runtime(tmp_path)
    watch=[{'market':'forex','symbol':'EURUSD'}]
    runtime.store.set('watchlist',watch)
    runtime.store.set('desk:forex',{'symbol':'EURUSD','quote':{'price':12345},'strategy':{'valid':True}})
    calls=[]
    async def snapshot(service,address):
        calls.append(address);return {'subject':address,'quote':None,'errors':[{'code':'OFFLINE_FIXTURE'}]}
    monkeypatch.setattr(module,'token_observations',snapshot)
    ctx=await build_context(runtime,'analyze this token '+MINT)
    assert calls==[MINT] and ctx['symbol']==MINT and ctx['market']=='crypto'
    assert ctx['quote'] is None and ctx['strategy']['valid'] is False
    assert runtime.store.get('watchlist')==watch

@pytest.mark.asyncio
async def test_multiple_addresses_not_guessed_and_generic_question_no_fetch(tmp_path,monkeypatch):
    import vtcore.council_research as module
    runtime=Runtime(tmp_path)
    async def fail(*args,**kw):pytest.fail('Network lookup was not requested')
    monkeypatch.setattr(module,'token_observations',fail)
    ctx=await build_context(runtime,'Explain your role')
    assert ctx['request_kind']=='research_question'
    ctx=await build_context(runtime,'compare '+MINT+' '+POOL)
    assert ctx['asset_research']['available'] is False

@pytest.mark.asyncio
async def test_research_six_roles_never_reuses_trade_analyze_or_creates_vote_state(tmp_path,monkeypatch):
    runtime=Runtime(tmp_path);before=[dict(s) for s in runtime.network.statuses]
    class Provider:
        def __init__(self):self.calls=[]
        async def infer(self,role,ctx):
            self.calls.append((role,ctx));return {'decision':'approve','confidence':1,'reason':'Fixture answer','evidence_keys':['strategy']}
    async def fail(*args,**kwargs):pytest.fail('Trade council was called for research')
    monkeypatch.setattr(AgentNetwork,'analyze',fail)
    p=Provider();ctx=await build_context(runtime,'Explain roles')
    result=await answer_question(runtime,p,ctx)
    assert len(result)==len(p.calls)==6
    assert all(x['decision']=='abstain' and not x['approved'] and not x['execution_authorized'] and x['research_only'] for x in result)
    assert runtime.network.statuses==before
    assert all('preceding_agents' not in c for _,c in p.calls)
    assert runtime.store.verify_journal()

@pytest.mark.asyncio
async def test_schema_diagnostics_do_not_expose_raw_answer(monkeypatch):
    async def sleep(_):pass
    monkeypatch.setattr('vtcore.agents.asyncio.sleep',sleep)
    from vtcore.agents import ModelUnavailable
    def handle(r):return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'SECRET-RAW-RESPONSE'}}]})
    p=ModelProvider({'provider':'groq','model':'openai/gpt-oss-120b','api_key':'fixture'},httpx.MockTransport(handle))
    with pytest.raises(ModelUnavailable) as error:await p.infer('role',{'diagnostic':1})
    assert error.value.public()['validation_error']=='INVALID_JSON_OR_ENVELOPE'
    assert 'SECRET-RAW-RESPONSE' not in json.dumps(error.value.public())


def test_merged_workspace_has_unique_ids_and_preserves_v11():
    from html.parser import HTMLParser
    class Parse(HTMLParser):
        def __init__(self):super().__init__();self.ids=[];self.pages=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if 'id' in a:self.ids.append(a['id'])
            if tag=='button' and 'nav' in a.get('class','').split():self.pages.append(a.get('data-page'))
    html=(ROOT/'public/final.html').read_text();parsed=Parse();parsed.feed(html)
    assert len(parsed.ids)==len(set(parsed.ids))
    assert parsed.pages.count('agents')==1 and 'warroom' not in parsed.pages
    assert len(parsed.pages)==9
    assert set(parsed.pages)=={'command','agents','markets','signals','accounts','strategy','performance','research','security'}
    for id in ['v11-agent-canvas','warroom-message-form','warroom-feed','agent-details','warroom-agent','stop-agents','motion','page-warroom']:
        assert id in parsed.ids
    assert html.count('data-member=')==6


@pytest.mark.asyncio
async def test_labelled_secret_is_redacted_before_address_lookup(tmp_path,monkeypatch):
    import vtcore.council_research as module
    runtime=Runtime(tmp_path)
    async def fail(*args,**kw):pytest.fail('A credential was sent to a public data provider')
    monkeypatch.setattr(module,'token_observations',fail)
    context=await build_context(runtime,'My password='+MINT+' Explain your role')
    assert MINT not in json.dumps(context) and 'asset_research' not in context
