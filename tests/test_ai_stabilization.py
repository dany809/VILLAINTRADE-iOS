"""Isolated HTTP fixtures: these are not evidence of live provider connectivity."""
import asyncio
import json

import httpx
import pytest

from vtcore.agents import AgentNetwork, ModelProvider, ModelUnavailable
from vtcore.ai_protocol import response_diagnostic
from vtcore.store import Store


def result(keys=None):
    return {'decision':'abstain','confidence':.7,'reason':'Only supplied evidence reviewed; no trading authorization.', 'evidence_keys': keys or ['diagnostic']}


def response(value=None):
    return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(value or result())},'finish_reason':'stop'}], 'usage':{'total_tokens':100}})


@pytest.mark.asyncio
@pytest.mark.parametrize('status,code,retryable',[(400,'AI_REQUEST_4XX',False),(401,'AI_AUTH',False),(403,'AI_ACCESS_DENIED',False),(404,'AI_MODEL_NOT_FOUND',False),(422,'AI_UNSUPPORTED_REQUEST',False),(429,'AI_RATE_LIMIT',True),(503,'AI_SERVER',True)])
async def test_exact_provider_status_and_safe_diagnostics(status,code,retryable,monkeypatch):
    async def no_sleep(_):pass
    monkeypatch.setattr('vtcore.agents.asyncio.sleep',no_sleep)
    key='gsk_NEVER_IN_LOGS_TEST_SECRET'
    transport=httpx.MockTransport(lambda r:httpx.Response(status,json={'error':{'type':'invalid_request_error','code':'safe_code','message':f'Invalid configuration, key={key}; Authorization: Bearer {key}'}},headers={'Retry-After':'17'}))
    provider=ModelProvider({'provider':'groq','model':'example','api_key':key},transport)
    with pytest.raises(ModelUnavailable) as err:await provider.infer('Test',{'diagnostic':1})
    diag=err.value.public()
    assert diag['code']==code and diag['http_status']==status
    assert diag['provider']=='groq' and diag['model']=='example' and diag['provider_code']=='safe_code'
    assert diag['retryable'] is retryable and diag['remediation']
    assert key not in json.dumps(diag) and key not in str(err.value)
    if status==429:assert diag['retry_after_seconds']==17


@pytest.mark.asyncio
async def test_json_mode_negotiation_keeps_validation_and_returns_only_real_reply():
    requests=[]
    def handler(r):
        body=json.loads(r.content);requests.append(body)
        if len(requests)==1:return httpx.Response(400,json={'error':{'code':'unsupported_parameter','message':'response_format JSON mode is not supported for this model'}})
        return response()
    provider=ModelProvider({'provider':'openai','model':'format-limited','api_key':'fixture'},httpx.MockTransport(handler))
    value=await provider.infer('Test',{'diagnostic':1})
    assert value==result() and len(requests)==2
    assert 'response_format' in requests[0] and 'response_format' not in requests[1]
    assert 'Return exactly JSON' in requests[1]['messages'][0]['content']
    assert provider.cooldown_info()['structured_output_mode']=='validated_json_prompt'


@pytest.mark.asyncio
async def test_unrelated_bad_request_is_not_silently_retried():
    requests=[]
    def handler(r):
        requests.append(r);return httpx.Response(400,json={'error':{'message':'Invalid unrelated request','code':'invalid_request'}})
    provider=ModelProvider({'provider':'openai','model':'bad','api_key':'fixture'},httpx.MockTransport(handler))
    with pytest.raises(ModelUnavailable):await provider.infer('Test',{'diagnostic':1})
    assert len(requests)==1


@pytest.mark.asyncio
async def test_capability_fallback_does_not_accept_malformed_or_invented_evidence(monkeypatch):
    async def no_sleep(_):pass
    monkeypatch.setattr('vtcore.agents.asyncio.sleep',no_sleep)
    requests=[]
    def handler(r):
        requests.append(r)
        if len(requests)==1:return httpx.Response(422,json={'error':{'message':'response_format is unsupported'}})
        return response(result(['invented']))
    provider=ModelProvider({'provider':'openai','model':'bad-json','api_key':'fixture'},httpx.MockTransport(handler))
    with pytest.raises(ModelUnavailable) as err:await provider.infer('Test',{'diagnostic':1})
    assert err.value.code=='AI_INVALID_RESPONSE' and len(requests)==3


@pytest.mark.asyncio
@pytest.mark.parametrize('provider,model,token_field,temperature,reasoning',[
    ('groq','openai/gpt-oss-120b','max_completion_tokens',True,True),
    ('openai','o3-mini','max_completion_tokens',False,False),
    ('openai','gpt-5','max_completion_tokens',False,False),
    ('openai','gpt-4o-mini','max_tokens',True,False),
    ('ollama','llama3.2:3b','max_tokens',True,False)])
async def test_official_reasoning_model_parameters_avoid_unsupported_fields(provider,model,token_field,temperature,reasoning):
    seen=[]
    def handler(r):seen.append(json.loads(r.content));return response()
    p=ModelProvider({'provider':provider,'model':model,'api_key':'fixture'},httpx.MockTransport(handler))
    await p.infer('Test',{'diagnostic':1})
    payload=seen[0]
    assert token_field in payload and ('temperature' in payload)==temperature
    assert ('reasoning_effort' in payload)==reasoning
    if reasoning:assert payload['reasoning_effort']=='low' and payload[token_field]>=1024


@pytest.mark.asyncio
async def test_discovery_and_all_six_real_structured_fixture_responses_are_validated():
    captured=[]
    def handler(r):
        captured.append(r)
        if r.method=='GET':return httpx.Response(200,json={'data':[{'id':'available-model'}]})
        assert r.headers['authorization']=='Bearer fixture'
        return response()
    provider=ModelProvider({'provider':'groq','model':'available-model','api_key':'fixture'},httpx.MockTransport(handler))
    report=await provider.test_connection(all_agents=True)
    assert report['ok'] and report['model_access_verified'] and report['structured_output_valid']
    assert report['all_six_models_responded'] and len(report['findings'])==6
    assert len(captured)==7 and captured[0].url.path=='/openai/v1/models'
    assert len({json.loads(r.content)['messages'][0]['content'] for r in captured[1:]})==6
    assert [len(json.loads(json.loads(r.content)['messages'][1]['content'])['preceding_agents']) for r in captured[1:]]==list(range(6))
    assert all(f['model_generated'] and not f['execution_authorized'] for f in report['findings'])
    assert not report['execution_authorized']


@pytest.mark.asyncio
async def test_model_missing_from_accessible_list_sends_no_inference():
    captured=[]
    def handler(r):captured.append(r);return httpx.Response(200,json={'data':[{'id':'another-model'}]})
    p=ModelProvider({'provider':'groq','model':'retired','api_key':'fixture'},httpx.MockTransport(handler))
    with pytest.raises(ModelUnavailable) as err:await p.test_connection()
    assert err.value.code=='AI_MODEL_NOT_FOUND' and err.value.public()['provider_code']=='MODEL_NOT_IN_LIST'
    assert len(captured)==1


@pytest.mark.asyncio
async def test_quota_and_request_serialization_shared_across_models_and_provider_instances():
    requests=[];active=0;maximum=0
    async def handler(r):
        nonlocal active,maximum
        active+=1;maximum=max(maximum,active);requests.append(r)
        await asyncio.sleep(.005);active-=1
        return response()
    transport=httpx.MockTransport(handler)
    providers=[ModelProvider({'provider':'groq','model':str(i),'api_key':'same-key','requests_per_minute':2},transport) for i in range(3)]
    outcomes=await asyncio.gather(*(p.infer('Test',{'diagnostic':1}) for p in providers),return_exceptions=True)
    assert maximum==1 and len(requests)==2
    assert sum(isinstance(x,ModelUnavailable) and x.code=='AI_RATE_LIMIT' for x in outcomes)==1


@pytest.mark.asyncio
async def test_token_budget_rejects_before_second_network_request():
    requests=[]
    def handler(r):requests.append(r);return response()
    p=ModelProvider({'provider':'groq','model':'quota','api_key':'fixture','tokens_per_minute':1000},httpx.MockTransport(handler))
    # Request reservation includes output allowance; a single over-budget request
    # must not be sent to exhaust a limited account's quota.
    with pytest.raises(ModelUnavailable) as err:await p.infer('Test',{'diagnostic':'x'*1000})
    assert err.value.code=='AI_RATE_LIMIT' and requests==[]


@pytest.mark.asyncio
async def test_failed_council_preserves_detailed_diagnostic_without_fake_message(tmp_path):
    def handler(r):return httpx.Response(404,json={'error':{'code':'model_not_found','message':'Requested model was retired'}})
    p=ModelProvider({'provider':'groq','model':'retired','api_key':'fixture'},httpx.MockTransport(handler))
    findings=await AgentNetwork(Store(tmp_path/'journal.sqlite'),p).analyze({'market':'forex','symbol':'EUR_USD','strategy':{'valid':False},'execution_ready':False})
    assert len(findings)==6 and all(not f['model_generated'] and not f['approved'] for f in findings)
    assert all(f['diagnostic']['http_status']==404 and f['diagnostic']['provider_code']=='model_not_found' for f in findings)


def test_arbitrary_provider_body_and_headers_are_never_exposed():
    r=httpx.Response(400,json={'secret':'PRIVATE_NOT_ERROR_MESSAGE'},headers={'Authorization':'SECRET_HEADER'})
    diag=response_diagnostic(r,'groq','safe-model')
    assert 'PRIVATE_NOT_ERROR_MESSAGE' not in json.dumps(diag) and 'SECRET_HEADER' not in json.dumps(diag)

@pytest.mark.asyncio
async def test_private_account_identity_and_text_credentials_removed_but_risk_evidence_kept():
    captured=[]
    def handler(r):captured.append(json.loads(r.content));return response()
    p=ModelProvider({'provider':'groq','model':'private','api_key':'HEADER_SECRET'},httpx.MockTransport(handler))
    await p.infer('Test',{'diagnostic':1,'account':{'account_id':'PRIVATE_ACCOUNT','login':809123,'server':'PRIVATE_SERVER','equity':1234.5,'free_margin':1111.0},'positions':[{'id':'PRIVATE_POSITION','ticket':999891,'units':2,'unrealized_pnl':-5}],'notes':'api_key=gsk_abcdefghijklmnop password=PRIVATE_PASSWORD account_number=809123'})
    text=json.dumps(captured)
    assert all(secret not in text for secret in ('HEADER_SECRET','PRIVATE_ACCOUNT','809123','PRIVATE_SERVER','PRIVATE_POSITION','999891','gsk_abcdefghijklmnop','PRIVATE_PASSWORD'))
    assert all(number in text for number in ('1234.5','1111.0','-5'))


def test_provider_password_and_bearer_echo_sanitized():
    diag=response_diagnostic(httpx.Response(401,json={'error':{'message':'password=SUPER_PRIVATE; Authorization: Bearer ABCPRIVATE; api_key=MY_SECRET', 'code':'bad_auth'}}),'groq','model','MY_SECRET')
    assert all(s not in json.dumps(diag) for s in ('SUPER_PRIVATE','ABCPRIVATE','MY_SECRET'))


@pytest.mark.asyncio
async def test_huge_context_does_not_send_any_request():
    seen=[]
    p=ModelProvider({'provider':'groq','model':'context','api_key':'fixture','max_context_chars':2000},httpx.MockTransport(lambda r:seen.append(r)))
    with pytest.raises(ModelUnavailable) as e:await p.infer('Test',{'diagnostic':'x'*12000})
    assert e.value.code=='AI_EVIDENCE_TOO_LARGE' and not seen
