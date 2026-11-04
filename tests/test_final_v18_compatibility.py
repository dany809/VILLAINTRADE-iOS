"""V18 local-only regression checks; external AI and HFM are deliberately mocked."""
from pathlib import Path
import json

import httpx
import pytest

from vtcore.agents import ModelProvider, ModelUnavailable

ROOT = Path(__file__).resolve().parents[1]


def test_classic_warroom_ui_replaces_plain_audit_cards_without_disturbing_v11():
    html = (ROOT / 'public' / 'final.html').read_text(encoding='utf-8')
    script = (ROOT / 'public' / 'assets' / 'final.js').read_text(encoding='utf-8')
    css = (ROOT / 'public' / 'assets' / 'vt-warroom-v18.css').read_text(encoding='utf-8')
    assert 'AI AGENTS / WAR ROOM' in html
    assert 'data-page="warroom"' not in html
    assert 'council-workspace.css' in html
    assert 'SHARED COUNCIL BOARD' in html and 'vt-council-roster' in html
    assert 'data-wr-view="discussion"' in html and 'data-wr-view="audit"' in html
    assert 'wrGroup(' in script and 'cooldown' in script
    assert '#page-warroom .vt-council' in css
    assert 'v11-worlds.js' in html and 'plotly-vt.bundle.min.js' in html
    assert 'warroom-message-form' in html


def test_429_cooldown_from_rate_reset_duration():
    response = httpx.Response(429, headers={'x-ratelimit-reset-requests': '1m30s'})
    assert ModelProvider._rate_limit_seconds(response) == 90
    assert ModelProvider._rate_limit_seconds(httpx.Response(429, headers={'Retry-After': '7'})) == 7
    assert ModelProvider._rate_limit_seconds(httpx.Response(429)) == 90


@pytest.mark.asyncio
async def test_fail_closed_quota_conserving_with_same_provider_identity():
    seen = []
    def handler(request):
        seen.append(1)
        return httpx.Response(429, headers={'Retry-After':'25'})
    transport = httpx.MockTransport(handler)
    config = {'provider':'groq','model':'test-quota','api_key':'UNUSED_TEST_KEY'}
    a = ModelProvider(config, transport)
    b = ModelProvider(config, transport)
    ctx = {'strategy': {'valid': False}, 'execution_ready': False}
    with pytest.raises(ModelUnavailable, match='quota'):
        await a.infer('Diagnostic', ctx)
    with pytest.raises(ModelUnavailable) as err:
        await b.infer('Diagnostic', ctx)
    assert err.value.code == 'AI_RATE_LIMIT'
    assert len(seen)==1


def test_status_and_chat_do_not_reference_legacy_cookie_session():
    code=(ROOT/'public'/'assets'/'final.js').read_text()
    assert "api('/warroom/message'" in code
    assert 'credentials:\'same-origin\'' not in code[code.index('// V18: Stage19-style'):code.index('function brokerFields()',code.index('// V18: Stage19-style'))]

@pytest.mark.asyncio
async def test_single_agent_research_uses_one_model_call_and_never_approves(tmp_path, monkeypatch):
    from vtcore.runtime import Runtime
    import vtcore.runtime as module
    class CountingProvider:
        def __init__(self, config):
            self.calls = []
            CountingProvider.last = self
        def cooldown_info(self):
            return {'active': False, 'remaining_seconds':0}
        async def infer(self, prompt, context, *, budget=None):
            self.calls.append((prompt, context))
            return {'answer':'Provider proposal is only research','evidence_refs':[], 'limitations':[]}
    monkeypatch.setattr(module, 'ModelProvider', CountingProvider)
    runtime=Runtime(tmp_path)
    await runtime.discuss('Do we have evidence?', agent='Bravo')
    assert len(CountingProvider.last.calls) == 1
    events=[e for e in runtime.store.events(20) if e['kind']=='council_result']
    assert len(events)==1
    result=events[0]['payload']
    assert result['agent']=='Bravo'
    assert result['execution_authorized'] is False and result['verdict'] is None
    assert runtime.store.verify_journal()
