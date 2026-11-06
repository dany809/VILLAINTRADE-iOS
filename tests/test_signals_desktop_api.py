"""Desktop Signal Scout boundaries using isolated stores; no live AI or orders."""
import asyncio

import pytest
from test_ecosystem_api import app, client, auth
from test_signals import setup, WATCH


@pytest.mark.asyncio
async def test_all_signal_routes_require_authenticated_session(client):
    async with client:
        for method, path, body in (
            ('GET', 'state', None), ('GET', 'a'*32, None),
            ('PUT', 'config', {'markets': ['stocks']}),
            ('POST', 'start', None), ('POST', 'pause', None), ('POST', 'scan', None),
        ):
            response = await client.request(method, '/api/final/signals/'+path, json=body)
            assert response.status_code == 401


@pytest.mark.asyncio
async def test_signal_parameters_and_configuration_fail_without_changes(client, app):
    async with client:
        headers = await auth(client, False)
        scanner = app.state.runtime.signals
        before = scanner.config()
        for query in ('limit=0', 'limit=101', 'offset=-1', 'offset=1000001',
                      'market=unsupported', 'status=published', 'search='+'x'*81):
            assert (await client.get('/api/final/signals/state?'+query, headers=headers)).status_code == 422
        for body in ({'markets': [['stocks']]}, {'markets': ['stocks', 'stocks']},
                     {'batch_size': True}, {'interval_seconds': 0}, {'max_universe': 1001},
                     {'timeframe': []}, {'api_key': 'PRIVATE-MUST-NOT-ECHO'}):
            response = await client.put('/api/final/signals/config', headers=headers, json=body)
            assert response.status_code == 422 and 'PRIVATE-MUST-NOT-ECHO' not in response.text
            assert scanner.config() == before
        response = await client.put('/api/final/signals/config', headers=headers,
                                    json={'markets': ['stocks', 'forex'], 'timeframe': '15m'})
        assert response.status_code == 200 and scanner.config()['timeframe'] == '15m'
        assert not scanner.summary()['scout']['enabled']
        assert (await client.get('/api/final/signals/not-an-id', headers=headers)).status_code == 404
        assert (await client.get('/api/final/signals/'+'b'*32, headers=headers)).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize('detail', [False, True])
async def test_revoked_session_cannot_receive_a_threaded_signal_snapshot(client, app, monkeypatch, detail):
    async with client:
        headers = await auth(client, False)
        token = headers['Authorization'][7:]
        def revoke_during_read(*args, **kwargs):
            app.state.runtime.security.logout(token)
            return {'private': 'must-not-escape-revoked-session'}
        monkeypatch.setattr(app.state.runtime.signals, 'detail' if detail else 'state', revoke_during_read)
        response = await client.get('/api/final/signals/'+('a'*32 if detail else 'state'), headers=headers)
        assert response.status_code == 401 and 'must-not-escape' not in response.text


@pytest.mark.asyncio
async def test_desktop_controls_share_one_worker_and_pause_without_trading(client, app, monkeypatch):
    scanner = app.state.runtime.signals
    entered, release = asyncio.Event(), asyncio.Event()
    calls = 0
    async def controlled_scan():
        nonlocal calls
        calls += 1
        entered.set()
        await release.wait()
    monkeypatch.setattr(scanner, 'scan_once', controlled_scan)
    try:
        async with client:
            headers = await auth(client, False)
            first = await client.post('/api/final/signals/scan', headers=headers)
            assert first.status_code == 200 and first.json()['accepted']
            await asyncio.wait_for(entered.wait(), 2)
            duplicate = await client.post('/api/final/signals/scan', headers=headers)
            assert duplicate.status_code == 200 and not duplicate.json()['accepted']
            for _ in range(2):
                assert (await client.post('/api/final/signals/start', headers=headers)).json()['accepted']
            assert calls == 1
            assert (await client.post('/api/final/signals/pause', headers=headers)).json()['accepted']
            assert scanner.task is None and not scanner.summary()['scout']['enabled']
            assert app.state.runtime.gateway.list_proposals() == []
            assert app.state.runtime.paper.state()['positions'] == []
            assert app.state.runtime.paper.config()['enabled'] is False
    finally:
        release.set()
        await scanner.shutdown()


@pytest.mark.asyncio
async def test_persisted_seven_vote_record_reaches_api_without_private_binding(client, app, setup):
    runtime, scanner, _ = setup
    app.state.runtime.signals = scanner
    assert (await scanner._evaluate(WATCH))['published'] is True
    async with client:
        headers = await auth(client, False)
        response = await client.get('/api/final/signals/state?market=stocks&status=active&search=Intel', headers=headers)
        assert response.status_code == 200
        state = response.json()
        assert state['total'] == 1 and state['execution_authorized'] is False
        record = state['signals'][0]
        assert record['approval_count'] == 7 and len(record['votes']) == 7
        assert 'binding' not in record and 'PRIVATE-IDENTITY' not in response.text and 'PRIVATE-PASSWORD' not in response.text
        detail = await client.get('/api/final/signals/'+record['id'], headers=headers)
        assert detail.status_code == 200 and detail.json() == record
        assert (await client.get('/api/final/signals/state?market=forex', headers=headers)).json()['total'] == 0
        assert runtime.gateway.list_proposals() == [] and runtime.paper.state()['positions'] == []


@pytest.mark.asyncio
async def test_corrupted_signal_is_a_safe_integrity_error_not_a_missing_record(client, app, setup):
    runtime, scanner, _ = setup
    app.state.runtime.signals = scanner
    assert (await scanner._evaluate(WATCH))['published'] is True
    record = scanner.state()['signals'][0]
    stored = runtime.store.get('signals:record:'+record['id'])
    stored['entry'] = 999
    stored['reason'] = 'PRIVATE-CORRUPTED-TEXT'
    runtime.store.set('signals:record:'+record['id'], stored)
    async with client:
        headers = await auth(client, False)
        for suffix in ('state', record['id']):
            response = await client.get('/api/final/signals/'+suffix, headers=headers)
            assert response.status_code == 409
            assert response.json()['code'] == 'SIGNAL_RECORD_INTEGRITY'
            assert 'PRIVATE-CORRUPTED-TEXT' not in response.text
