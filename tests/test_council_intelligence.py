"""Offline behavior acceptance. All model messages and market data are synthetic.
No real credentials, broker connection, or order submission is used.
"""
import asyncio
import copy
import json
import time
from pathlib import Path

import httpx
import pytest

from vtcore.agents import AgentNetwork, ModelProvider, ModelUnavailable
from vtcore.council import Council, controls, make_snapshot, read_run
from vtcore.council_protocol import Budget, BudgetExceeded, NAMES, schema, validate
from vtcore.store import Store

NOW=1793484000.0


def context(**kw):
    return {'market':'stocks','symbol':'INTC','user_question':'Analyze INTC',
            'quote':{'symbol':'INTC','price':30.0,'bid':29.99,'ask':30.01,'timestamp':NOW,'timestamp_verified':True,'source':'SYNTHETIC_TEST'},
            'strategy':{'valid':True,'timestamp':NOW,'side':'buy'},
            'historical_research':{'edge_established':True,'source':'SYNTHETIC_TEST'},
            'health':{'audit_integrity':True},'execution_ready':False,
            'recommendation_checks':{'risk_passed':True,'hard_veto':False},**kw}


def model_reply(ctx,stance='BUY'):
    e=next(x for x in ctx['evidence'] if x['availability']=='available')
    if ctx['phase']=='question':return {'answer':'I examine the observations and identify missing evidence.','evidence_refs':[e['evidence_ref']],'limitations':[]}
    if ctx['phase']=='synthesis':
        return {'verdict':stance,'reason':'SYNTHETIC TEST: the observation and checks support this assessment.',
                'strongest_support':'A supplied observation was checked.','counterargument':'Future observations may differ.',
                'changes_needed':[],'limitations':[],'evidence_refs':[e['evidence_ref']],
                'message_refs':[m['message_ref'] for m in ctx['board'] if m['kind'] in ('assessment','revision')][:6]}
    return {'stance':stance,'summary':ctx['agent']+' synthetic specialist assessment.',
            'strongest_support':'Checked supplied evidence.','counterargument':'Uncertainty remains.',
            'changes_needed':[],
            'claims':[{'kind':'observation','text':'Supplied value copied without modification.',
                       'evidence_refs':[e['evidence_ref']],'observed_value':e['value']}],
            'questions':[],
            'responses':[{'message_ref':m['message_ref'],'answer':'The available observation addresses that question.',
                          'disposition':'resolved','evidence_refs':[e['evidence_ref']]} for m in ctx.get('delivered',[])]}


class Model:
    config={'provider':'fixture','model':'offline'}
    def __init__(self,transform=None): self.calls=[];self.transform=transform
    async def infer(self,role,ctx,*,budget=None):
        self.calls.append((role,copy.deepcopy(ctx)))
        if budget:budget.claim(100)
        await asyncio.sleep(0)
        result=model_reply(ctx)
        return self.transform(ctx,result) if self.transform else result


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(time,'time',lambda:NOW)
    ModelProvider._states.clear();ModelProvider._quotas.clear()


@pytest.fixture
def store(tmp_path):return Store(tmp_path/'council.sqlite')


@pytest.mark.asyncio
async def test_six_independent_initials_one_synthesis_no_manufactured_disagreement(store):
    model=Model();result=await Council(store,model).run(context())
    assert result['verdict']=='BUY' and result['status']=='complete'
    assert result['execution_authorized'] is False
    assert len(model.calls)==8
    initial=[ctx for _,ctx in model.calls if ctx['phase']=='initial']
    assert [c['agent'] for c in initial]==list(NAMES)
    assert all(c['board']==[] and c['delivered']==[] for c in initial)
    assert len({role for role,_ in model.calls[:6]})==6
    record=read_run(store,result['run_id'])
    assert len(record['assessments'])==6
    assert not any(m['kind']=='objection' for m in record['messages'])
    assert len({m['snapshot_id'] for m in record['messages']})==1
    assert len({m['message_ref'] for m in record['messages']})==len(record['messages'])
    assert store.verify_journal()


@pytest.mark.asyncio
async def test_actual_targeted_challenge_delivered_and_revision_records_prior_view(store):
    def transform(ctx,result):
        if ctx['phase']=='initial' and ctx['agent']=='Alpha':
            result['stance']='WAIT'
            result['questions']=[{'to':'Delta','kind':'objection','content':'Does that size fit verified liquidity?',
                                   'material':True,'evidence_refs':[ctx['evidence'][0]['evidence_ref']]}]
        return result
    model=Model(transform);r=await Council(store,model).run(context())
    review=[c for _,c in model.calls if c['phase']=='review']
    review=[c for c in review if c['agent']=='Delta']
    assert review
    assert review[0]['delivered'][0]['content']=='Does that size fit verified liquidity?'
    record=read_run(store,r['run_id'])
    q=next(m for m in record['messages'] if m['kind']=='objection')
    response=next(m for m in record['messages'] if m['kind']=='response')
    assert response['reply_to']==q['message_ref']
    assert any(m['kind']=='revision' and m['payload']['prior_stance']=='BUY' for m in record['messages'])
    assert r['verdict']=='BUY' # Alpha saw the actual answer and explicitly revised its view.
    assert any(m['sender']=='Alpha' and m['kind']=='revision' and m['payload']['prior_stance']=='WAIT' for m in record['messages'])


@pytest.mark.asyncio
async def test_explicit_unresolved_objection_blocks_buy(store):
    def transform(ctx,r):
        if ctx['phase']=='initial' and ctx['agent']=='Echo':
            r['questions']=[{'to':'Charlie','kind':'objection','content':'Where is the sample quality check?',
                              'material':True,'evidence_refs':[]}]
        if ctx['phase']=='review':
            for response in r['responses']:response.update(disposition='unresolved',answer='Not established.',evidence_refs=[])
        return r
    r=await Council(store,Model(transform)).run(context())
    assert r['verdict']=='WAIT' and len(r['unresolved'])==1


@pytest.mark.asyncio
@pytest.mark.parametrize('agent',[None,'Alpha','Charlie','Foxtrot'])
async def test_ordinary_questions_use_one_answer_despite_invalid_strategy(store,agent):
    model=Model();r=await Council(store,model).run(context(user_question='Explain your role',strategy={'valid':False}),agent)
    assert len(model.calls)==1 and model.calls[0][1]['phase']=='question'
    assert r['mode']=='question' and r['status']=='complete'
    assert 'examine' in r['answer'] and not r['execution_authorized']
    assert len([e for e in store.events() if e['kind']=='council_result'])==1


@pytest.mark.asyncio
async def test_role_conversation_memory_scoped_and_persisted(store):
    ctx=context(user_question='Explain your role')
    a=Model();r=await Council(store,a).run(ctx,'Alpha')
    b=Model();await Council(store,b).run({**ctx,'user_question':'Explain that limitation'},'Alpha')
    assert b.calls[0][1]['conversation'][0]['question']=='Explain your role'
    c=Model();await Council(store,c).run(ctx,'Delta')
    assert c.calls[0][1]['conversation']==[]
    d=Model();await Council(store,d).run({**ctx,'symbol':'OTHER'},'Alpha')
    assert d.calls[0][1]['conversation']==[]


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[
    {'quote':None},
    {'quote':{'timestamp':NOW-90,'timestamp_verified':True,'source':'TEST'}},
    {'quote':{'timestamp':NOW+90,'timestamp_verified':True,'source':'TEST'}},
    {'strategy':{'valid':False}},
    {'historical_research':None},
    {'recommendation_checks':{'risk_passed':True,'hard_veto':True}},
    {'recommendation_checks':{}},
    {'health':{'audit_integrity':False}},
    {'asset_resolution':{'state':'unresolved'}},
])
async def test_models_cannot_override_missing_stale_or_risk_evidence(store,change):
    r=await Council(store,Model()).run(context(**change))
    assert r['verdict']!='BUY' and r['execution_authorized'] is False


@pytest.mark.asyncio
async def test_missing_specialist_is_unavailable_not_no_buy(store):
    def transform(ctx,r):
        if ctx['agent']=='Charlie':raise ModelUnavailable('SECRET exception')
        return r
    r=await Council(store,Model(transform)).run(context())
    assert r['verdict']=='UNAVAILABLE'
    assert 'SECRET' not in json.dumps(read_run(store,r['run_id']))
    assert next(x for x in r['agents'] if x['name']=='Charlie')['stance']=='UNAVAILABLE'


@pytest.mark.asyncio
async def test_fabricated_observation_not_accepted(store):
    def transform(ctx,r):
        if ctx['phase']=='initial' and ctx['agent']=='Bravo':r['claims'][0]['observed_value']='999999999999'
        return r
    r=await Council(store,Model(transform)).run(context())
    assert r['verdict']=='UNAVAILABLE'
    assert 'Bravo' in read_run(store,r['run_id'])['failures']


@pytest.mark.asyncio
async def test_nonexistent_reference_and_fake_reply_rejected(store):
    c=Council(store,Model());c.question='test';c.snapshot=make_snapshot(context());c.run_id='a'*32
    ctx=c.view('Alpha','initial');r=model_reply(ctx)
    r['claims'][0]['evidence_refs']=['invented']
    with pytest.raises(ValueError):validate(r,ctx)
    r=model_reply(ctx);r['responses']=[{'message_ref':'fabricated','answer':'yes','disposition':'resolved','evidence_refs':[]}]
    with pytest.raises(ValueError):validate(r,ctx)


@pytest.mark.asyncio
async def test_cached_decision_is_not_duplicate_discussion_after_new_coordinator(store):
    a=Model();one=await Council(store,a).run(context())
    before=len(store.events(1000));b=Model();two=await Council(store,b).run(context())
    assert two['run_id']==one['run_id'] and two['cached'] and not b.calls
    assert len(store.events(1000))==before
    c=Model();three=await Council(store,c).run(context(quote={**context()['quote'],'price':32.0}))
    assert three['run_id']!=one['run_id'] and c.calls


@pytest.mark.asyncio
async def test_interrupted_run_does_not_replay_calls_silently(store):
    c=Council(store,Model())
    async def interrupted(*a,**kw):raise asyncio.CancelledError()
    c.provider.infer=interrupted
    with pytest.raises(asyncio.CancelledError):await c.run(context())
    m=Model();r=await Council(store,m).run(context())
    assert r['verdict']=='UNAVAILABLE' and r['status']=='interrupted' and not m.calls


@pytest.mark.asyncio
async def test_budget_exhaustion_is_explicit_and_limits_calls(store):
    def transform(ctx,r):
        if ctx['phase']=='initial':r['questions']=[{'to':'Alpha' if ctx['agent']!='Alpha' else 'Delta','kind':'question','content':'Check this risk.', 'material':True,'evidence_refs':[]}]
        return r
    m=Model(transform);r=await Council(store,m,limits={'max_calls':7}).run(context())
    assert len(m.calls)<=7 and r['verdict']!='BUY'
    record=read_run(store,r['run_id']);assert len(record['messages'])>6


@pytest.mark.asyncio
async def test_publish_freshness_rechecked_after_deliberation(store,monkeypatch):
    def transform(ctx,r):
        if ctx['phase']=='synthesis':monkeypatch.setattr(time,'time',lambda:NOW+45)
        return r
    r=await Council(store,Model(transform)).run(context())
    assert r['verdict']=='WAIT' and r['valid_until']<r['created_at']


@pytest.mark.asyncio
@pytest.mark.parametrize('stance',['HOLD','EXIT'])
async def test_hold_exit_require_verified_position(store,stance):
    def transform(ctx,r):
        if ctx['phase']=='synthesis':r['verdict']=stance
        return r
    r=await Council(store,Model(transform)).run(context())
    assert r['verdict']=='WAIT'


@pytest.mark.asyncio
async def test_actual_provider_requests_use_new_schema_and_validate_refs(store):
    sent=[]
    def handle(request):
        body=json.loads(request.content);ctx=json.loads(body['messages'][1]['content']);sent.append(body)
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(model_reply(ctx))}}], 'usage':{'total_tokens':180}})
    p=ModelProvider({'provider':'groq','model':'openai/gpt-oss-120b','api_key':'TEST'},httpx.MockTransport(handle))
    r=await Council(store,p).run(context())
    assert r['status']=='complete' and len(sent)==8
    assert all(x['response_format']['json_schema']['strict'] for x in sent)
    assert sent[0]['response_format']['json_schema']['schema']['required']==list(schema(json.loads(sent[0]['messages'][1]['content']))['properties'])
    assert r['budget']['calls']==8 and r['budget']['tokens']==1440


@pytest.mark.asyncio
async def test_actual_provider_retries_count_against_shared_council_budget(store,monkeypatch):
    async def no_sleep(_):pass
    monkeypatch.setattr('vtcore.agents.asyncio.sleep',no_sleep)
    requests=[]
    def handle(request):
        requests.append(request);return httpx.Response(200,json={'choices':[{'message':{'content':'invalid'}}]})
    p=ModelProvider({'provider':'groq','model':'openai/gpt-oss-120b','api_key':'TEST'},httpx.MockTransport(handle))
    r=await Council(store,p,limits={'max_calls':7}).run(context())
    assert len(requests)<=7 and r['verdict']=='UNAVAILABLE'


@pytest.mark.asyncio
async def test_credentials_never_enter_model_context_or_trace(store):
    c=context(account={'equity':100,'password':'SUPER_SECRET','account_id':'PRIVATE_ID'})
    m=Model();r=await Council(store,m).run(c)
    data=json.dumps(m.calls)+json.dumps(read_run(store,r['run_id']))
    assert 'SUPER_SECRET' not in data and 'PRIVATE_ID' not in data


@pytest.mark.asyncio
async def test_production_votes_adapter_does_not_authorize_execution(store):
    n=AgentNetwork(store,Model());r=await n.analyze(context(execution_ready=False))
    assert len(r)==6 and not any(v['approved'] for v in r)
    assert all(v['execution_authorized'] is False for v in r)
    assert store.verify_journal()


@pytest.mark.asyncio
async def test_runtime_discussion_uses_new_engine_not_legacy_sequential_answers(tmp_path,monkeypatch):
    from vtcore.runtime import Runtime
    import vtcore.council_research as research
    async def ctx(*a,**kw):return context(user_question='Explain your role')
    async def fail(*a,**kw):pytest.fail('Legacy sequential research must not be called')
    monkeypatch.setattr(research,'build_context',ctx);monkeypatch.setattr(research,'answer_question',fail)
    monkeypatch.setattr('vtcore.runtime.ModelProvider',lambda *a:Model())
    runtime=Runtime(tmp_path)
    await runtime.discuss('Explain your role')
    assert any(e['kind']=='council_result' and e['payload']['mode']=='question' for e in runtime.store.events())
    assert not runtime.gateway.list_proposals()


def test_snapshot_has_source_ids_and_does_not_treat_memory_as_observations():
    snap=make_snapshot(context(memory=[{'secret':'not current evidence'}]))
    assert len({e['evidence_ref'] for e in snap['evidence']})==len(snap['evidence'])
    assert not any(e['path'].startswith('memory') for e in snap['evidence'])
    assert all('source' in e and 'availability' in e for e in snap['evidence'])


def test_new_api_and_ui_do_not_call_order_submission():
    root=Path(__file__).resolve().parents[1]
    ui=(root/'public/assets/council-decisions.js').read_text()
    assert '/council/decisions/' in ui and 'aria-expanded' in ui
    assert '/orders' not in ui and 'innerHTML' not in ui
    runtime=(root/'vtcore/runtime.py').read_text()
    assert runtime.count('await self.network.analyze(context)')==2
    agents=(root/'vtcore/agents.py').read_text()
    assert 'await council.run(ctx)' in agents

@pytest.mark.asyncio
async def test_different_asset_quote_never_supports_buy(store):
    ctx=context();ctx['quote']['symbol']='TSLA'
    r=await Council(store,Model()).run(ctx)
    assert r['verdict']=='WAIT' and any('identity' in b for b in r['blockers'])

@pytest.mark.asyncio
async def test_malformed_snapshot_is_explicitly_unavailable_before_any_call(store):
    model=Model();ctx=context();ctx['quote']['price']=float('nan')
    r=await Council(store,model).run(ctx)
    assert r['verdict']=='UNAVAILABLE' and not model.calls
    assert read_run(store,r['run_id'])['failures']['evidence']['code']=='COUNCIL_INVALID_EVIDENCE'

@pytest.mark.asyncio
async def test_responder_cannot_close_material_objection_without_challenger_ack(store):
    def transform(ctx,r):
        if ctx['phase']=='initial' and ctx['agent']=='Alpha':
            r['questions']=[{'to':'Delta','kind':'objection','content':'Verify the risk conclusion.', 'material':True,'evidence_refs':[]}]
        return r
    result=await Council(store,Model(transform),limits={'max_rounds':1}).run(context())
    assert result['verdict']=='WAIT' and result['unresolved']

@pytest.mark.asyncio
async def test_retrieval_timestamp_only_change_uses_cached_evidence(store):
    ctx=context();ctx['quote']['observed_at']=NOW
    await Council(store,Model()).run(ctx)
    ctx['quote']['observed_at']=NOW+1;model=Model()
    result=await Council(store,model).run(ctx)
    assert result['cached'] and not model.calls

@pytest.mark.asyncio
async def test_changed_readonly_snapshot_never_mixes_with_prior_votes(store):
    def transform(ctx,r):
        if ctx['agent']=='Alpha' and ctx['phase']=='initial':
            r['questions']=[{'to':'Delta','kind':'evidence_request','content':'Can you check the latest spread?', 'material':True,'evidence_refs':[]}]
        for response in r.get('responses',[]):response.update(disposition='unresolved',evidence_refs=[])
        return r
    calls=[]
    async def refresh(ctx):
        calls.append(ctx);fresh=copy.deepcopy(ctx);fresh['quote']['price']=31;return fresh
    result=await Council(store,Model(transform),tool=refresh).run(context())
    assert len(calls)==1 and result['verdict']=='UNAVAILABLE'
    assert read_run(store,result['run_id'])['failures']['evidence']['code']=='SNAPSHOT_CHANGED'

@pytest.mark.asyncio
async def test_paper_experiment_does_not_require_already_established_live_edge(store):
    result=await Council(store,Model()).run(context(execution_mode='PAPER_SIMULATION',historical_research=None))
    assert result['verdict']=='BUY' and result['scope']=='paper'
    assert result['execution_authorized'] is False

@pytest.mark.asyncio
async def test_hard_token_budget_stops_without_unbounded_model_calls(store):
    class Expensive(Model):
        async def infer(self,role,ctx,*,budget=None):
            budget.claim(2500)
            return model_reply(ctx)
    result=await Council(store,Expensive(),limits={'max_tokens':4000}).run(context())
    assert result['verdict']=='UNAVAILABLE' and result['budget']['calls']==1

@pytest.mark.asyncio
async def test_exact_selected_broker_symbol_not_unrelated_watchlist(tmp_path):
    from vtcore.runtime import Runtime
    from vtcore.council_research import build_context
    runtime=Runtime(tmp_path);runtime.store.set('watchlist',[{'market':'forex','symbol':'EURUSD'}])
    calls=[]
    class Feed:
        async def quote(self,market,symbol):
            calls.append((market,symbol));return {'symbol':symbol,'timestamp':NOW,'timestamp_verified':True,'source':'fixture','price':30}
    runtime.market_service=lambda:Feed()
    ctx=await build_context(runtime,'Analyze INTC',{'market':'stocks','symbol':'INTC'})
    assert ctx['symbol']=='INTC' and ctx['asset_resolution']['state']=='verified'
    assert calls==[('stocks','INTC')]

@pytest.mark.asyncio
async def test_wrong_returned_broker_symbol_clears_quote(tmp_path):
    from vtcore.runtime import Runtime
    from vtcore.council_research import build_context
    runtime=Runtime(tmp_path)
    class Feed:
        async def quote(self,market,symbol):return {'symbol':'TSLA','timestamp':NOW,'timestamp_verified':True,'price':50}
    runtime.market_service=lambda:Feed()
    ctx=await build_context(runtime,'Analyze INTC',{'market':'stocks','symbol':'INTC'})
    assert ctx['quote'] is None and ctx['asset_resolution']['state']=='unresolved'

@pytest.mark.asyncio
async def test_native_client_gets_one_actual_result_projection_not_six_new_answers(store):
    model=Model();r=await Council(store,model).run(context())
    projections=[e['payload'] for e in store.events() if e['kind']=='agent_message']
    assert len(projections)==1 and projections[0]['source_kind']=='council_result'
    assert projections[0]['council_run_id']==r['run_id'] and r['reason'] in projections[0]['reason']
    assert len(model.calls)==8 and projections[0]['execution_authorized'] is False
    await Council(store,Model()).run(context())
    assert len([e for e in store.events() if e['kind']=='agent_message'])==1


@pytest.mark.asyncio
@pytest.mark.parametrize('question',[
    'Explain your role and what evidence you need before approving a trade.',
    'What evidence do you need to buy?',
    'How do your trade risk checks work?',
    'Why did you reject that trade?',
])
async def test_meta_questions_do_not_trigger_redundant_six_agent_trade_debate(store,question):
    model=Model();r=await Council(store,model).run(context(user_question=question))
    assert r['mode']=='question' and len(model.calls)==1 and r['verdict'] is None


@pytest.mark.asyncio
async def test_same_balances_on_different_accounts_do_not_reuse_votes_or_memory(store):
    ctx=context(account={'account_id':'ACCOUNT-A-PRIVATE','source':'FIXTURE','currency':'USD','equity':100})
    first=await Council(store,Model()).run(ctx)
    ctx['account']['account_id']='ACCOUNT-B-PRIVATE'
    second_model=Model();second=await Council(store,second_model).run(ctx)
    assert first['run_id']!=second['run_id'] and len(second_model.calls)==8
    assert all(not c['prior_memory_not_current_evidence'] for _,c in second_model.calls[:6])
    assert 'ACCOUNT-B-PRIVATE' not in json.dumps(second_model.calls)
    assert 'ACCOUNT-B-PRIVATE' not in json.dumps(read_run(store,second['run_id']))
