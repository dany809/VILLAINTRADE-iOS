"""The actual frozen backend identifies itself and probes native imports read-only."""
import hashlib
import json
import sys
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend_host as host


def identity():
    return {'application_version': '20.0.0', 'source_commit': 'a' * 40,
        'source_tree_sha256': 'b' * 64, 'build_id': 'c' * 24}


def test_frozen_identity_is_embedded_and_missing_or_corrupt_identity_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    with pytest.raises(host.HostError, match='missing'):
        host.build_identity()
    path = tmp_path / 'BUILD-IDENTITY.json'
    path.write_text(json.dumps(identity()))
    assert host.build_identity() == identity()
    for value in ({}, {'build_id': 'wrong'}, {'source_commit': '/private/user/account'}):
        path.write_text(json.dumps(value))
        with pytest.raises(host.HostError, match='invalid'):
            host.build_identity()


def test_health_identity_and_native_diagnostics_use_private_desktop_gate(monkeypatch):
    expected = identity()
    monkeypatch.setattr(host, 'build_identity', lambda: expected)
    calls = []
    monkeypatch.setattr(host, 'native_sdk_diagnostics', lambda: calls.append(1) or {'code': 'MT5_NATIVE_IMPORT_OK'})
    app = FastAPI()
    @app.get('/api/final/health')
    def health(): return {'status': 'running'}
    nonce = 'private-fixture-desktop-nonce' * 2
    host.install_desktop_controls(app, nonce, lambda: None)
    with TestClient(app) as client:
        body = client.get('/api/final/health').json()
        assert body['build_identity'] == expected
        assert body['instance_id'] == hashlib.sha256(nonce.encode()).hexdigest()
        for method, headers in [('GET', {}), ('GET', {'X-VT-Desktop-Nonce': 'wrong'}),
            ('POST', {'X-VT-Desktop-Nonce': nonce}),
            ('GET', {'X-VT-Desktop-Nonce': nonce, 'Origin': 'capacitor://localhost'}),
            ('GET', {'X-VT-Desktop-Nonce': nonce, 'X-Forwarded-Proto': 'https'})]:
            assert client.request(method, '/api/desktop/diagnostics', headers=headers).status_code == 403
        assert calls == []
        result = client.get('/api/desktop/diagnostics', headers={'X-VT-Desktop-Nonce': nonce})
        assert result.status_code == 200 and result.json()['build_identity'] == expected
        assert result.json()['native_sdk']['code'] == 'MT5_NATIVE_IMPORT_OK'
        assert calls == [1]
    with TestClient(app, client=('192.168.1.4', 32)) as remote:
        assert remote.get('/api/desktop/diagnostics', headers={'X-VT-Desktop-Nonce': nonce}).status_code == 403
    assert calls == [1]


def test_sdk_native_probe_imports_without_initializing_or_querying(monkeypatch):
    import importlib
    calls = []
    sdk = SimpleNamespace(__version__='5.0.6231')
    for name in ('initialize', 'shutdown', 'last_error', 'account_info', 'positions_get'):
        setattr(sdk, name, lambda: calls.append('forbidden terminal call'))
    monkeypatch.setattr(host.os, 'name', 'nt')
    monkeypatch.setattr(importlib, 'import_module', lambda name: sdk)
    result = host.native_sdk_diagnostics()
    assert result['code'] == 'MT5_NATIVE_IMPORT_OK' and result['module_available'] is True
    assert result['sdk_version'] == '5.0.6231' and result['financial_transactions'] == 0
    assert result['terminal_initialized'] is False and result['account_queried'] is False
    assert calls == []


@pytest.mark.parametrize('error,code', [
    (ModuleNotFoundError('fixture private credential'), 'MT5_MODULE_MISSING'),
    (ImportError('fixture private credential'), 'MT5_NATIVE_LOAD_FAILED'),
    (OSError('fixture private credential'), 'MT5_NATIVE_LOAD_FAILED'),
    (RuntimeError('fixture private credential'), 'MT5_NATIVE_IMPORT_FAILED')])
def test_native_import_failures_are_distinct_and_sanitized(monkeypatch, error, code):
    import importlib
    def fail(name): raise error
    monkeypatch.setattr(host.os, 'name', 'nt')
    monkeypatch.setattr(importlib, 'import_module', fail)
    result = host.native_sdk_diagnostics()
    assert result['code'] == code and result['module_available'] is False
    assert 'fixture private credential' not in json.dumps(result)
    assert result['terminal_initialized'] is False


def test_transitive_native_dependency_is_distinct_from_missing_sdk(monkeypatch):
    import importlib
    error=ModuleNotFoundError('Untrusted error text contains a credential', name='numpy._core._multiarray_umath')
    def fail(name):raise error
    monkeypatch.setattr(host.os, 'name', 'nt')
    monkeypatch.setattr(importlib, 'import_module', fail)
    result=host.native_sdk_diagnostics()
    assert result['code']=='MT5_NATIVE_LOAD_FAILED'
    assert result['missing_module']=='numpy._core._multiarray_umath'
    assert 'credential' not in json.dumps(result) and not result['module_available']
