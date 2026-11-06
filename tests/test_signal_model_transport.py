"""Offline HTTP fixtures exercising the actual AI parser and quota accounting.

Prices, responses and usage here are synthetic engineering evidence. No provider
credential, network request, trading edge or real account acceptance is implied.
"""
import copy
import json
import math
import time
from types import SimpleNamespace

import httpx
import pytest

from vtcore.agents import ModelProvider, ModelUnavailable
from vtcore.council import read_run
from vtcore.runtime import Runtime
from vtcore.signals import SignalError
from vtcore.strategy import analyze_strategy
from test_council_intelligence import model_reply
from test_final_strategy import complete_setup
from test_signals import Broker, WATCH, paper_dump, quote


NOW = 1794000000.0
TEST_KEY = 'gsk_ENGINEERING_TRANSPORT_FIXTURE_ONLY'


@pytest.fixture
def transport_runtime(tmp_path, monkeypatch):
    import vtcore.signals as signals
    monkeypatch.setattr(time, 'time', lambda: NOW)
    ModelProvider._states.clear()
    ModelProvider._quotas.clear()
    runtime = Runtime(tmp_path)
    runtime.broker = Broker()
    runtime.store.set('connected_provider', 'engineering-fixture')
    runtime._account_snapshot({'account_id': 'PRIVATE-IDENTITY',
        'password': 'PRIVATE-FIXTURE-PASSWORD', 'source': 'ENGINEERING_FIXTURE_ONLY',
        'currency': 'USD', 'timestamp': NOW, 'balance': 10000, 'equity': 10000, 'free_margin': 9000}, [])
    runtime.store.set('backtest:stocks:#Intel', {'edge_established': True, 'bars': 1000,
        'source': 'ENGINEERING_FIXTURE_ONLY_NOT_A_PROFITABILITY_CLAIM'})
    config = {'provider': 'groq', 'model': 'openai/gpt-oss-120b', 'api_key': TEST_KEY}
    runtime.ai_config = lambda: dict(config)
    measured = analyze_strategy(*complete_setup())
    measured.update(timestamp=NOW-1, setup_id='actual-transport-full-strategy-fixture',
                    entry=100., stop_loss=95., take_profit=115.)

    async def measure(watch):
        return quote(watch), copy.deepcopy(measured)
    runtime.signals._measure = measure

    def forbidden(*args, **kwargs):
        pytest.fail('Read-only model transport test attempted an order or paper-ledger mutation')
    runtime.paper.submit = runtime.paper.mark = runtime.gateway.create_proposal = forbidden
    requests = []
    behavior = {'usage': True, 'fault': None, 'dissent': None}

    def respond(request):
        assert str(request.url) == ModelProvider.ENDPOINTS['groq']
        assert request.headers['Authorization'] == 'Bearer ' + TEST_KEY
        payload = json.loads(request.content)
        context = json.loads(payload['messages'][1]['content'])
        # Inspect the genuine serialized prompt, not an infer() double.
        encoded = json.dumps(payload)
        assert TEST_KEY not in encoded and 'PRIVATE-FIXTURE' not in encoded
        estimate = math.ceil(sum(len(m['content']) for m in payload['messages'])/4)
        request_row = {'payload': payload, 'context': context,
                       'reserved': estimate + payload.get('max_completion_tokens', 650)}
        requests.append(request_row)
        if behavior['fault'] == '429':
            return httpx.Response(429, headers={'Retry-After': '37'},
                json={'error': {'code': 'rate_limit_exceeded',
                               'message': 'Fixture quota exhausted; api_key=' + TEST_KEY}})
        if context.get('request_kind') == 'council_v1':
            stance = 'WAIT' if context['agent'] == behavior['dissent'] else 'BUY'
            answer = model_reply(context, stance)
        else:
            answer = {'decision': 'approve', 'confidence': .7,
                'reason': 'HTTP FIXTURE ONLY: measured strategy and risk reviewed.',
                'evidence_keys': ['strategy', 'quote', 'preflight']}
            if behavior['fault'] == 'invalid_reference':
                answer['evidence_keys'] = ['invented_evidence']
        content = json.dumps(answer, separators=(',', ':'))
        response = {'choices': [{'finish_reason': 'stop', 'message': {'content': content}}]}
        if behavior['usage']:
            # Plausible fixture usage: serialized input plus short actual output,
            # not the maximum output reservation. This is not live token usage.
            request_row['usage'] = estimate + math.ceil(len(content)/4)
            response['usage'] = {'total_tokens': request_row['usage']}
        return httpx.Response(200, json=response)

    transport = httpx.MockTransport(respond)
    factory = lambda settings: ModelProvider(settings, transport=transport)
    monkeypatch.setattr(signals, 'ModelProvider', factory)
    yield SimpleNamespace(runtime=runtime, scanner=runtime.signals, config=config,
        requests=requests, behavior=behavior, provider=lambda: factory(config), measured=measured)
    ModelProvider._states.clear()
    ModelProvider._quotas.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize('model', ['llama-3.3-70b-versatile', 'openai/gpt-oss-120b'])
async def test_actual_http_structured_responses_publish_at_default_budget_with_reported_usage(transport_runtime, model):
    fixture = transport_runtime
    fixture.config['model'] = model
    before = paper_dump(fixture.runtime)
    result = await fixture.scanner._evaluate(WATCH)
    assert result['published'] is True and len(fixture.requests) == 9
    signal = fixture.scanner.detail(result['id'])
    assert signal['approval_count'] == 7 and signal['execution_authorized'] is False
    assert signal['strategy'] == fixture.measured
    assert paper_dump(fixture.runtime) == before
    council = read_run(fixture.runtime.store, signal['council_run_id'])['result']
    assert council['budget']['max_tokens'] == 24000
    assert council['budget']['tokens'] == sum(row['usage'] for row in fixture.requests[1:])
    assert sum(row['usage'] for row in fixture.requests) <= 24000
    assert sum(row['reserved'] for row in fixture.requests) > 24000
    assert sum(n for _, n in fixture.provider()._quota()['tokens']) == sum(row['usage'] for row in fixture.requests)
    initial = {row['context']['agent']: row['context'] for row in fixture.requests
               if row['context'].get('phase') == 'initial'}
    assert set(initial) == {'Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot'}
    assert all(ctx['board'] == [] for ctx in initial.values())
    assert {f'strategy.checks.step_{i}' for i in range(1, 9)} <= {e['path'] for e in initial['Bravo']['evidence']}
    assert {'preflight.entry', 'preflight.stop_loss', 'preflight.take_profit',
            'preflight.expected_cost', 'preflight.risk_amount', 'preflight.net_rr'} <= {
                e['path'] for e in initial['Delta']['evidence']}
    if model.startswith('openai/gpt-oss'):
        assert all(row['payload'].get('response_format', {}).get('type') == 'json_schema'
                   for row in fixture.requests[1:])


@pytest.mark.asyncio
async def test_missing_usage_never_bypasses_conservative_default_quota(transport_runtime):
    fixture = transport_runtime
    fixture.behavior['usage'] = False
    with pytest.raises(SignalError):
        await fixture.scanner._evaluate(WATCH)
    assert 1 < len(fixture.requests) < 9
    assert fixture.provider().cooldown_info()['code'] == 'AI_RATE_LIMIT'
    assert sum(n for _, n in fixture.provider()._quota()['tokens']) <= 24000
    assert fixture.scanner.state()['total'] == 0
    assert fixture.runtime.paper.state()['positions'] == []


@pytest.mark.asyncio
async def test_http_rate_limit_honors_retry_after_and_redacts_provider_secrets(transport_runtime):
    fixture = transport_runtime
    fixture.behavior['fault'] = '429'
    with pytest.raises(ModelUnavailable) as raised:
        await fixture.scanner._evaluate(WATCH)
    diagnostic = raised.value.public()
    assert diagnostic['http_status'] == 429 and diagnostic['code'] == 'AI_RATE_LIMIT'
    assert diagnostic['retry_after_seconds'] == 37
    assert TEST_KEY not in json.dumps(diagnostic)
    with pytest.raises(ModelUnavailable):
        await fixture.scanner._evaluate(WATCH)
    assert len(fixture.requests) == 1 and fixture.scanner.state()['total'] == 0


@pytest.mark.asyncio
async def test_invalid_http_approval_references_retry_boundedly_and_never_reach_council(transport_runtime):
    fixture = transport_runtime
    fixture.behavior['fault'] = 'invalid_reference'
    with pytest.raises(ModelUnavailable) as raised:
        await fixture.scanner._evaluate(WATCH)
    assert raised.value.code == 'AI_INVALID_RESPONSE'
    assert len(fixture.requests) == 3
    assert all(row['context'].get('request_kind') != 'council_v1' for row in fixture.requests)
    assert fixture.scanner.state()['total'] == 0


@pytest.mark.asyncio
async def test_real_http_specialist_dissent_cannot_be_overridden_by_synthesis(transport_runtime):
    fixture = transport_runtime
    fixture.behavior['dissent'] = 'Charlie'
    with pytest.raises(SignalError):
        await fixture.scanner._evaluate(WATCH)
    assert any(row['context'].get('agent') == 'Charlie' for row in fixture.requests)
    assert fixture.scanner.state()['total'] == 0
    assert fixture.runtime.paper.state()['positions'] == []
