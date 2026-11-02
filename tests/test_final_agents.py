"""Model mocks verify engineering controls; no real AI/provider claim is made."""
import copy
import json
import math
import time

import httpx
import pytest

from vtcore.agents import AgentNetwork, ModelProvider, ModelUnavailable
from vtcore.store import Store


def finding(decision="approve", **overrides):
    return dict(decision=decision, confidence=.8, reason="Reviewed supplied evidence", evidence_keys=["strategy"], **overrides)


def evidence(**overrides):
    return dict(market="forex", symbol="EUR_USD", strategy={"valid": True}, quote={"source": "mock-engineering", "timestamp": time.time(), "timestamp_verified": True},
                historical_research={"edge_established": True, "source": "SYNTHETIC_TEST"},
                execution_ready=True, **overrides)


class ProviderStub:
    def __init__(self, decisions=None, failure=False):
        self.decisions = decisions or ["approve"] * 6
        self.calls = []
        self.failure = failure

    async def infer(self, role, context, *, budget=None):
        self.calls.append((role, copy.deepcopy(context)))
        if self.failure:
            raise ModelUnavailable("Sensitive SDK exception deliberately not journaled")
        from council_fixture import reply
        from vtcore.council_protocol import NAMES
        return reply(context, self.decisions[NAMES.index(context["agent"])])


@pytest.mark.asyncio
async def test_six_distinct_roles_start_independently_and_persist_real_review_memory(tmp_path):
    store = Store(tmp_path / "test.sqlite")
    provider = ProviderStub()
    emitted = []
    async def on_event(event):
        emitted.append(event)
    network = AgentNetwork(store, provider, on_event)
    result = await network.analyze(evidence())
    assert [f["agent_id"] for f in result] == list(range(1, 7))
    assert len({role for role, _ in provider.calls}) == 6
    assert len(provider.calls) == 8
    assert all(c["phase"] == "initial" and c["board"] == [] for _, c in provider.calls[:6])
    assert provider.calls[6][1]["phase"] == "review" and provider.calls[6][1]["board"]
    assert all(f["approved"] for f in result)
    assert all(f["model_generated"] is True for f in result)
    assert not emitted  # Private exchanges are journaled, not spammed as six public replies.
    assert sum(e["kind"] == "council_result" for e in store.events()) == 1
    assert sum(e["kind"] == "council_message" for e in store.events()) >= 7
    assert store.memories("forex", "EUR_USD")[0]["report"]["agents"] == result
    assert store.verify_journal()


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy,ready", [(False, True), (True, False), ("true", True), (True, "true")])
async def test_models_cannot_override_deterministic_prerequisites(tmp_path, strategy, ready):
    network = AgentNetwork(Store(tmp_path / "test.sqlite"), ProviderStub())
    context = evidence()
    context.update(strategy={"valid": strategy}, execution_ready=ready)
    result = await network.analyze(context)
    assert not any(f["approved"] for f in result)
    assert all(f["execution_authorized"] is False for f in result)
    assert network.store.get("council:run:"+result[0]["council_run_id"])["result"]["verdict"] != "BUY"


@pytest.mark.asyncio
async def test_independent_dissent_prevents_final_approval_without_circular_prompting(tmp_path):
    network = AgentNetwork(Store(tmp_path / "test.sqlite"), ProviderStub(["approve", "reject", "approve", "approve", "approve", "approve"]))
    result = await network.analyze(evidence())
    assert not any(f["approved"] for f in result)
    assert network.store.get("council:run:"+result[0]["council_run_id"])["assessments"]["Bravo"]["stance"] == "NO BUY"


@pytest.mark.asyncio
async def test_provider_outage_abstains_all_agents_and_keeps_audit_complete(tmp_path):
    store = Store(tmp_path / "test.sqlite")
    network = AgentNetwork(store, ProviderStub(failure=True))
    result = await network.analyze(evidence())
    assert len(result) == 6 and all(f["decision"] == "abstain" for f in result)
    assert all(f["model_generated"] is False for f in result)
    assert all(s["status"] == "unavailable" for s in network.statuses)
    assert "Sensitive SDK" not in json.dumps(store.events())
    assert store.verify_journal()
    record=store.get("council:run:"+result[0]["council_run_id"])
    assert len(record["failures"]) == 6 and record["result"]["verdict"] == "UNAVAILABLE"


@pytest.mark.asyncio
async def test_malformed_custom_provider_cannot_inject_approval(tmp_path):
    class Invalid:
        async def infer(self, role, context, *, budget=None):
            return {"decision": "approve", "approved": True}
    result = await AgentNetwork(Store(tmp_path / "test.sqlite"), Invalid()).analyze(evidence())
    assert all(f["decision"] == "abstain" for f in result)
    assert all(f["model_generated"] is False for f in result)


@pytest.mark.asyncio
async def test_provider_uses_fixed_endpoint_and_keeps_secrets_out_of_prompt():
    captured = []
    def handler(request):
        captured.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(finding())}}]})
    provider = ModelProvider({"provider": "groq", "model": "configured-model", "api_key": "HEADER_ONLY_SECRET"}, httpx.MockTransport(handler))
    context = evidence()
    context["account"] = {"equity": 1000, "password": "BROKER_PASSWORD", "nested": {"api_key": "NESTED_KEY", "private_key": "SIGNING_SECRET"}}
    context["credentials"] = {"token": "ACCESS_SECRET"}
    result = await provider.infer("Market Intelligence", context)
    assert result["decision"] == "approve"
    request = captured[0]
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer HEADER_ONLY_SECRET"
    body = request.content.decode()
    assert all(secret not in body for secret in ("HEADER_ONLY_SECRET", "BROKER_PASSWORD", "NESTED_KEY", "SIGNING_SECRET", "ACCESS_SECRET"))
    assert "1000" in body


@pytest.mark.asyncio
async def test_rate_limit_pauses_shared_provider_without_immediate_retry(monkeypatch):
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(429,headers={'Retry-After':'25'})
    transport=httpx.MockTransport(handler)
    config={'provider':'openai','model':'test-quota-policy','api_key':'test'}
    for provider in (ModelProvider(config,transport),ModelProvider(config,transport)):
        with pytest.raises(ModelUnavailable) as error:
            await provider.infer('test',evidence())
        assert error.value.code=='AI_RATE_LIMIT'
    assert len(calls)==1


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", [[], {"decision": "approve"},
                                     {"decision": "approve", "confidence": math.nan, "reason": "x", "evidence_keys": ["strategy"]},
                                     {"decision": "approve", "confidence": True, "reason": "x", "evidence_keys": ["strategy"]},
                                     {"decision": "approve", "confidence": .8, "reason": "x", "evidence_keys": ["invented"]},
                                     {"decision": "approve", "confidence": .8, "reason": "x", "evidence_keys": []}])
async def test_invalid_structured_model_responses_exhaust_bounded_retries(monkeypatch, invalid):
    calls = []
    async def no_sleep(_):
        pass
    monkeypatch.setattr("vtcore.agents.asyncio.sleep", no_sleep)
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(invalid)}}]})
    provider = ModelProvider({"provider": "ollama", "model": "test"}, httpx.MockTransport(handler))
    with pytest.raises(ModelUnavailable):
        await provider.infer("test", evidence())
    assert len(calls) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("context", [{"a": math.nan}, {"a": [0] * 201}, {"a": object()}])
async def test_invalid_or_unbounded_context_is_rejected_before_network(context):
    def no_network(request):
        raise AssertionError("Must not send invalid evidence")
    provider = ModelProvider({"provider": "ollama", "model": "test"}, httpx.MockTransport(no_network))
    with pytest.raises(ModelUnavailable):
        await provider.infer("test", context)


@pytest.mark.parametrize("config", [{}, {"provider": "custom-url", "model": "x", "api_key": "x"}, {"provider": "groq", "model": "x"}])
def test_missing_or_unsupported_provider_configuration(config):
    assert not ModelProvider(config).configured


@pytest.mark.parametrize("header,expected", [("7", 7), ("100000", 10), ("-1", 1), ("NaN", 1), ("invalid", 1)])
def test_rate_limit_retry_after_is_respected_with_bounded_wait(header, expected):
    assert ModelProvider._retry_delay(httpx.Response(429, headers={"Retry-After": header}), 0) == expected
