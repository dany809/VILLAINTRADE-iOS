"""Authenticated API checks; synthetic evidence only, no provider or trades."""
import asyncio
import pytest
from test_final_api import app,client,login
from test_council_intelligence import Model,context
from vtcore.council import Council

@pytest.mark.asyncio
async def test_decision_requires_auth_and_returns_actual_record(client,app):
    async with client:
        headers=await login(client)
        r=await Council(app.state.runtime.store,Model()).run(context())
        path='/api/final/council/decisions/'+r['run_id']
        assert (await client.get(path)).status_code==401
        result=await client.get(path,headers=headers)
        assert result.status_code==200 and len(result.json()['assessments'])==6
        assert result.json()['result']['execution_authorized'] is False
        assert (await client.get('/api/final/council/decisions/not-a-run',headers=headers)).status_code==404
        assert app.state.runtime.gateway.list_proposals()==[]

@pytest.mark.asyncio
async def test_configurable_budgets_are_bounded_and_do_not_touch_execution(client,app):
    async with client:
        assert (await client.get('/api/final/council/limits')).status_code==401
        h=await login(client)
        v=(await client.get('/api/final/council/limits',headers=h)).json()
        assert v['max_calls']==12
        v['max_calls']=10
        assert (await client.put('/api/final/council/limits',headers=h,json=v)).status_code==200
        assert app.state.runtime.store.get('council_limits')['max_calls']==10
        for bad in ({'max_calls':999},{'max_calls':True},{'max_seconds':0},{'unknown':1}):
            assert (await client.put('/api/final/council/limits',headers=h,json=bad)).status_code==422
        assert app.state.runtime.gateway.list_proposals()==[]

@pytest.mark.asyncio
async def test_incomplete_subject_rejected_and_direct_question_is_one_result(client,app,monkeypatch):
    from vtcore.runtime import ModelProvider
    model=Model()
    monkeypatch.setattr('vtcore.runtime.ModelProvider',lambda config:model)
    async with client:
        h=await login(client)
        assert (await client.post('/api/final/warroom/message',headers=h,json={'message':'Explain your role','market':'stocks'})).status_code==422
        response=await client.post('/api/final/warroom/message',headers=h,json={'message':'Explain your role','agent':'Delta'})
        assert response.status_code==200
        if app.state.runtime.message_tasks:await asyncio.gather(*app.state.runtime.message_tasks)
        events=app.state.runtime.store.events(100)
        assert len(model.calls)==1
        assert len([e for e in events if e['kind']=='council_result'])==1
        assert app.state.runtime.gateway.list_proposals()==[]
