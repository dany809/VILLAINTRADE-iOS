"""Authenticated mobile Signals bridge. Controlled scanner fixtures; no provider calls/orders."""
import uuid

import pytest
from test_ecosystem_api import app, client, auth, command


class Scanner:
    def __init__(self):
        self.calls = []
    def state(self, limit=25, offset=0):
        self.calls.append(('state', limit, offset))
        return {'signals': [], 'scout': {'status': 'paused'}, 'total': 0, 'limit': limit, 'offset': offset}
    def detail(self, signal_id):
        self.calls.append(('detail', signal_id))
        return {'id': signal_id, 'status': 'expired', 'fixture': True} if signal_id == 'a' * 32 else None
    async def start(self):
        self.calls.append(('start',))
        return {'accepted': True, 'enabled': True}
    async def pause(self):
        self.calls.append(('pause',))
        return {'accepted': True, 'enabled': False}
    def request_scan(self):
        self.calls.append(('scan',))
        return {'accepted': True}
    def summary(self):
        return {'scout': {'status': 'paused'}, 'coverage': {}, 'config': {}}


@pytest.mark.asyncio
async def test_mobile_signal_reads_require_two_factor_and_bound_pagination(client, app):
    scanner = Scanner()
    app.state.runtime.signals = scanner
    async with client:
        assert (await client.get('/api/v1/signals/state')).status_code == 401
        headers = await auth(client)
        result = await client.get('/api/v1/signals/state?limit=10&offset=20', headers=headers)
        assert result.status_code == 200
        assert result.json()['signals'] == []
        assert ('state', 10, 20) in scanner.calls
        for query in ('limit=0', 'limit=101', 'offset=-1', 'offset=1000001'):
            assert (await client.get('/api/v1/signals/state?' + query, headers=headers)).status_code == 422
        assert (await client.get('/api/v1/signals/' + 'a' * 32, headers=headers)).json()['status'] == 'expired'
        assert (await client.get('/api/v1/signals/' + 'b' * 32, headers=headers)).status_code == 404
        assert (await client.get('/api/v1/signals/not-a-signal', headers=headers)).status_code == 422
        assert app.state.runtime.gateway.list_proposals() == []
        assert app.state.runtime.paper.state()['positions'] == []


@pytest.mark.asyncio
async def test_mobile_signal_controls_reuse_existing_idempotency_and_conflict_gates(client, app):
    scanner = Scanner()
    app.state.runtime.signals = scanner
    async with client:
        headers = await auth(client)
        version = app.state.ecosystem.version()
        key = str(uuid.uuid4())
        first = await command(client, headers, 'signals.start', version=version, key=key)
        repeated = await command(client, headers, 'signals.start', version=version, key=key)
        assert first.status_code == repeated.status_code == 200
        assert repeated.json()['replayed'] is True
        assert scanner.calls.count(('start',)) == 1
        conflict = await command(client, headers, 'signals.scan', version=version)
        assert conflict.status_code == 409 and conflict.json()['detail']['code'] == 'STATE_CONFLICT'
        assert ('scan',) not in scanner.calls
        for operation in ('signals.pause', 'signals.scan'):
            assert (await command(client, headers, operation)).status_code == 200
        assert scanner.calls.count(('pause',)) == scanner.calls.count(('scan',)) == 1
        for operation in ('signals.start', 'signals.pause', 'signals.scan'):
            assert (await command(client, headers, operation, {'submit_order': True})).status_code == 422
        assert (await command(client, headers, 'signals.publish', {'votes': []})).status_code == 422
        assert app.state.runtime.gateway.list_proposals() == []
        assert app.state.runtime.paper.state()['positions'] == []


@pytest.mark.asyncio
async def test_mobile_signal_reads_recheck_auth_after_threaded_snapshot(client, app):
    scanner = Scanner()
    app.state.runtime.signals = scanner
    async with client:
        headers = await auth(client)
        token = headers['Authorization'][7:]
        def revoked_state(**kwargs):
            app.state.runtime.security.logout(token)
            return {'signals': [{'private': 'must not escape revoked session'}]}
        scanner.state = revoked_state
        result = await client.get('/api/v1/signals/state', headers=headers)
        assert result.status_code == 401
        assert 'must not escape' not in result.text


@pytest.mark.asyncio
async def test_signal_publication_notification_uses_real_journal_and_preferences(client, app):
    async with client:
        headers = await auth(client)
        app.state.runtime.store.event('signal_published', {'id': 'a' * 32, 'market': 'forex', 'symbol': 'FIXTURE', 'required_approvals': 7})
        result = (await client.get('/api/v1/notifications', headers=headers)).json()
        signals = [item for item in result['items'] if item['kind'] == 'signal_published']
        assert len(signals) == 1 and signals[0]['category'] == 'signals'
        assert result['push_delivery'] == 'not_configured'
        assert (await command(client, headers, 'notifications.configure', {'preferences': {'signals': False}})).status_code == 200
        assert not any(item['kind'] == 'signal_published' for item in (await client.get('/api/v1/notifications', headers=headers)).json()['items'])
