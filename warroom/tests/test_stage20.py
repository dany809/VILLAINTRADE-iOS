"""All Stage20 checks use fake models and public synthetic snapshots; never cloud inference."""
from pathlib import Path
import asyncio
import json

from fastapi import FastAPI
import httpx
import pytest

from warroom.engine import AGENT_INFO, Journal, WarRoom, compact_snapshot, ProviderError
from warroom.stage20 import InteractiveCouncil, _model_messages, provider_chat, default_local_model
from warroom import routes

MINT = '7LDtJtRJgMej7aLhGEkoX438CJScs3hfVeS5iUV7pump'


def sample():
    e = {name: {'name': name, 'observation': 'Not enough evidence', 'severity': 'UNKNOWN',
                'blockers': ['Unverified'], 'evidence': {}}
         for name in AGENT_INFO}
    e['Alpha']['evidence'] = {'change_h1_pct': '18.2', 'volume_h1_usd': '45000', 'buys_h1': 48, 'sells_h1': 22}
    e['Charlie']['evidence'] = {'change_h24_pct': '-7.3'}
    e['Echo']['evidence'] = {'volume_h24_usd': '310000'}
    e['Delta']['evidence'] = {'pair_created_ms': 1234567890}
    return {'market': {'mint': MINT, 'pair': '2'*33, 'dex': 'raydium',
                       'price_usd': '0.003', 'liquidity_usd': '155000'},
            'observed_at': '2026-10-20T18:37:41+00:00', 'agents': list(e.values())}


def local_room(tmp_path):
    journal = Journal(tmp_path / 'journal.sqlite')
    mid = 'a'*32
    journal.create(mid, MINT, '')
    journal.update(mid, snapshot=compact_snapshot(sample()), state='complete')
    return journal, mid


def test_stage20_data_coverage_passes_real_aggregates_without_faking_candles():
    snap = compact_snapshot(sample())
    assert snap['provider_aggregates']['price_change_h1_pct'] == '18.2'
    assert snap['provider_aggregates']['price_change_h24_pct'] == '-7.3'
    assert snap['provider_aggregates']['volume_h1_usd'] == '45000'
    assert snap['provider_aggregates']['volume_h24_usd'] == '310000'
    assert snap['provider_aggregates']['buys_h1'] == 48
    assert snap['provider_aggregates_are_ohlcv_candles'] is False
    assert snap['security_audit_performed'] is False
    assert 'OHLCV' in snap['unavailable_verification'][0]


def test_legacy_snapshots_without_aggregates_still_work():
    snap = compact_snapshot({'market': {'mint': MINT},'agents': []})
    assert snap['provider_aggregates']['volume_h1_usd'] is None


def test_local_model_allows_ollama_colons_but_rejects_bad_model(monkeypatch):
    monkeypatch.setenv('VT_LOCAL_MODEL', 'llama3.2:3b')
    assert default_local_model() == 'llama3.2:3b'
    monkeypatch.setenv('VT_LOCAL_MODEL', 'a model with spaces')
    assert default_local_model() == 'llama3.2:3b'


@pytest.mark.asyncio
async def test_interactive_chat_persists_and_agents_read_shared_board(tmp_path):
    journal, rid = local_room(tmp_path)
    observed = []
    async def pretend(**kw):
        observed.append(kw)
        return 'Yo, the one-hour provider change is +18.2%, but no candles are verified.'
    council = InteractiveCouncil(journal, pretend)
    first = await council.ask(room_id=rid, agent='Alpha', question='What do we know?', provider='local',
                              share_with_groq=False, groq_key='', groq_model='openai/gpt-oss-120b')
    assert first['model_calls'] == 0
    second = await council.ask(room_id=rid, agent='Bravo', question='Can you challenge Alpha?', provider='local',
                               share_with_groq=False, groq_key='', groq_model='openai/gpt-oss-120b')
    assert second['agent'] == 'Bravo'
    history = InteractiveCouncil(journal).history(rid)
    assert len(history) == 4 and [x['role'] for x in history] == ['user','agent','user','agent']
    assert 'Alpha' in observed[1]['messages'][1]['content']
    assert '18.2' in observed[1]['messages'][1]['content']
    assert b'openai/gpt-oss-120b' not in journal.path.read_bytes()


@pytest.mark.asyncio
async def test_failure_keeps_user_post_but_no_fabricated_ai_reply(tmp_path):
    journal, rid = local_room(tmp_path)
    async def nope(**kw): raise ProviderError('GROQ_RATE_LIMIT')
    council = InteractiveCouncil(journal, nope)
    with pytest.raises(ProviderError) as exc:
        await council.ask(room_id=rid, agent='Delta', question='Any audit?', provider='groq',
                          share_with_groq=True, groq_key='test', groq_model='m1')
    assert exc.value.code == 'GROQ_RATE_LIMIT'
    assert len(council.history(rid)) == 1
    assert council.history(rid)[0]['role'] == 'user'


@pytest.mark.asyncio
async def test_invalid_chat_and_cloud_consent_rejected_before_provider(tmp_path):
    journal, rid = local_room(tmp_path)
    council = InteractiveCouncil(journal)
    kwargs = dict(room_id=rid, agent='Alpha', question='Hi', provider='groq', share_with_groq=False,
                  groq_key='xyz', groq_model='m1')
    with pytest.raises(ValueError): await council.ask(**kwargs)
    with pytest.raises(ValueError): await council.ask(**{**kwargs, 'agent': 'Fake', 'provider': 'local'})
    with pytest.raises(ValueError): await council.ask(**{**kwargs, 'question': 'x'*451})
    with pytest.raises(ValueError): await council.ask(**{**kwargs, 'room_id': 'bad'})
    assert council.history(rid) == []


@pytest.mark.asyncio
async def test_provider_groq_single_call_429_clean_error(monkeypatch):
    def responder(request):
        assert request.url == httpx.URL('https://api.groq.com/openai/v1/chat/completions')
        return httpx.Response(429, text='secret provider debug body')
    transport=httpx.MockTransport(responder)
    actual=httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda *a, **kw: actual(transport=transport))
    with pytest.raises(ProviderError) as ex:
        await provider_chat(provider='groq', speaker='Alpha', messages=[{'role':'user','content':'test'}],
                            groq_key='dummy-token', groq_model='openai/gpt-oss-120b', local_model='llama3.2:3b')
    assert ex.value.code == 'GROQ_RATE_LIMIT' and 'secret' not in str(ex.value)


@pytest.mark.asyncio
async def test_provider_local_single_real_transport_no_network(monkeypatch):
    def responder(request):
        assert request.url == httpx.URL('http://127.0.0.1:11434/api/chat')
        data=json.loads(request.content)
        assert data['model']=='llama3.2:3b' and data['stream'] is False
        return httpx.Response(200,json={'message':{'content':'Nah, no verified candles here.'}})
    transport=httpx.MockTransport(responder)
    actual=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda *a, **kw: actual(transport=transport))
    answer=await provider_chat(provider='local', speaker='Charlie', messages=[{'role':'user','content':'hi'}],
                               groq_key='', groq_model='', local_model='llama3.2:3b')
    assert 'no verified' in answer


@pytest.mark.asyncio
async def test_stage20_endpoints_protected_and_round_trip(monkeypatch,tmp_path):
    from warroom.stage20 import InteractiveCouncil
    monkeypatch.setenv('API_ACCESS_KEY','test-api')
    monkeypatch.setenv('GROQ_API_KEY','test-groq')
    journal, rid = local_room(tmp_path)
    async def pretend(**kw):return 'Based on saved provider data, no token safety checks were performed.'
    monkeypatch.setattr(routes,'_instance', WarRoom(journal))
    monkeypatch.setattr(routes,'_stage20', InteractiveCouncil(journal, pretend))
    app=FastAPI();app.include_router(routes.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
        assert (await client.get('/war-room/stage20/history/'+rid)).status_code==401
        hdr={'X-API-Key':'test-api'}
        assert (await client.get('/war-room/stage20/history/'+rid,headers=hdr)).status_code==200
        payload={'agent':'Bravo','message':'what is missing?', 'provider':'local'}
        resp=await client.post('/war-room/stage20/chat/'+rid,headers=hdr,json=payload)
        assert resp.status_code==200,resp.text
        assert resp.json()['read_only'] is True
        msgs=await client.get('/war-room/stage20/history/'+rid,headers=hdr)
        assert len(msgs.json()['posts'])==2
        assert (await client.post('/war-room/stage20/chat/'+rid, headers=hdr,json={**payload,'provider':'groq'})).status_code==422


def test_ui_stays_text_only_and_mirrored():
    root=Path(__file__).resolve().parents[2]
    for filename in ['warroom.js','warroom.css']:
        assert (root/'assets'/filename).read_bytes()==(root/'public/assets'/filename).read_bytes()
    assert (root/'index.html').read_bytes()==(root/'public/index.html').read_bytes()
    html=(root/'index.html').read_text(encoding='utf-8')
    assert 'wr-chat-form' in html and 'wr-coverage' in html and 'wr-local-open' in html
    js=(root/'assets/warroom.js').read_text(encoding='utf-8')
    assert 'innerHTML' not in js
    assert 'stage20/chat' in js
    assert 'wallet.sign' not in (root/'warroom/stage20.py').read_text(encoding='utf-8')
