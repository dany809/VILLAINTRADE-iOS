"""Managed sidecar security/preservation checks; no broker or model credentials."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import time
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend_host import (HostError, data_lease, backup_data, verify_snapshot,
    verify_existing_data, parent_exists, port_available, install_desktop_controls,
    main, load_remote_configuration)
from vtcore.runtime import Runtime


def initialized(path):
    return Runtime(path)


def test_only_one_backend_lease_and_crash_style_release(tmp_path):
    with data_lease(tmp_path):
        with pytest.raises(HostError, match='Another desktop backend'):
            with data_lease(tmp_path): pass
    with data_lease(tmp_path): pass


def test_existing_data_snapshot_preserves_all_tables_key_and_original_bytes(tmp_path):
    runtime = initialized(tmp_path)
    runtime.security.setup('Only-fixture-password-942!')
    runtime.security.credentials.set('test.provider', {'api_key': 'fixture-key-never-logged'})
    with closing(sqlite3.connect(runtime.db_path)) as db:
        db.execute('CREATE TABLE custom_data (id INTEGER PRIMARY KEY, bytes BLOB)')
        db.execute('INSERT INTO custom_data VALUES(1,?)', (b'\x00\xff\x12',)); db.commit()
    key = (tmp_path/'master.key').read_bytes()
    with closing(sqlite3.connect(runtime.db_path)) as db: before=db.execute('SELECT * FROM custom_data').fetchall()
    result = backup_data(tmp_path)
    assert result['created'] and result['verified'] and verify_snapshot(Path(result['path']))
    assert (Path(result['path'])/'master.key').read_bytes() == key
    with closing(sqlite3.connect(runtime.db_path)) as db: assert db.execute('SELECT * FROM custom_data').fetchall() == before
    assert runtime.security.credentials.get('test.provider')['api_key'] == 'fixture-key-never-logged'
    again = backup_data(tmp_path)
    assert not again['created'] and again['verified']
    report=json.loads((Path(result['path'])/'verification.json').read_text())
    assert report['original_database_modified'] is False and report['research_journal_accessed'] is False
    assert 'fixture-key-never-logged' not in json.dumps(report)


def test_tampered_snapshot_is_not_accepted_or_restored(tmp_path):
    initialized(tmp_path)
    result=backup_data(tmp_path); snapshot=Path(result['path'])
    (snapshot/'master.key').write_bytes(b'wrong')
    assert not verify_snapshot(snapshot)
    next_result=backup_data(tmp_path)
    assert next_result['created'] and next_result['path']!=str(snapshot)
    assert verify_snapshot(Path(next_result['path']))


def test_lost_or_wrong_key_never_generates_a_replacement(tmp_path):
    runtime=initialized(tmp_path);runtime.security.setup('Fixture-only-password-B7!')
    key=(tmp_path/'master.key').read_bytes();(tmp_path/'master.key').unlink()
    with pytest.raises(HostError,match='key is missing'):verify_existing_data(tmp_path)
    assert not (tmp_path/'master.key').exists()
    from cryptography.fernet import Fernet
    (tmp_path/'master.key').write_bytes(Fernet.generate_key())
    with pytest.raises(HostError,match='does not match'):verify_existing_data(tmp_path)
    (tmp_path/'master.key').write_bytes(key)
    assert verify_existing_data(tmp_path)['vault_verified']


def test_corrupt_unrelated_and_orphaned_data_are_not_reset(tmp_path):
    (tmp_path/'villaintrade.sqlite').write_bytes(b'corrupt-sqlite')
    with pytest.raises(HostError):verify_existing_data(tmp_path)
    assert (tmp_path/'villaintrade.sqlite').read_bytes()==b'corrupt-sqlite'
    (tmp_path/'villaintrade.sqlite').unlink();(tmp_path/'master.key').write_bytes(b'orphaned')
    with pytest.raises(HostError,match='without its database'):verify_existing_data(tmp_path)
    (tmp_path/'master.key').unlink()
    with closing(sqlite3.connect(tmp_path/'villaintrade.sqlite')) as db:db.execute('CREATE TABLE study(id)')
    with pytest.raises(HostError,match='not the current'):verify_existing_data(tmp_path)


def test_preflight_missing_path_does_not_create_data(tmp_path,capsys):
    missing=tmp_path/'missing'
    assert main(['--data-dir',str(missing),'--parent-pid',str(os.getpid()),'--preflight-only'])==0
    assert not missing.exists() and '"data_initialized": false' in capsys.readouterr().out


def test_parent_and_port_rejection_do_not_attach_to_another_server(tmp_path,monkeypatch):
    assert parent_exists(os.getpid()) and not parent_exists(0)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        with pytest.raises(HostError,match='occupied'):port_available(port)
    assert main(['--data-dir',str(tmp_path/'new'),'--parent-pid','0'])==2
    assert not (tmp_path/'new').exists()


def test_native_shutdown_requires_private_nonce_direct_loopback_no_origin():
    app=FastAPI();stopped=[];nonce=secrets.token_hex(32)
    @app.get('/api/final/health')
    def health():return {'status':'running'}
    install_desktop_controls(app,nonce,lambda:stopped.append(True))
    with TestClient(app) as client:
        identity=client.get('/api/final/health').json()['instance_id']
        assert identity==hashlib.sha256(nonce.encode()).hexdigest() and identity!=nonce
        assert client.post('/api/desktop/shutdown').status_code==403
        assert client.post('/api/desktop/shutdown',headers={'X-VT-Desktop-Nonce':'wrong'}).status_code==403
        for header in ({'Origin':'capacitor://localhost'},{'X-Forwarded-Proto':'https'},{'Forwarded':'proto=https'}):
            assert client.post('/api/desktop/shutdown',headers={**header,'X-VT-Desktop-Nonce':nonce}).status_code==403
        assert client.post('/api/desktop/shutdown',headers={'X-VT-Desktop-Nonce':nonce}).json()=={'stopping':True,'positions_closed':False}
        for _ in range(30):
            if stopped:break
            time.sleep(.01)
        assert stopped==[True]
    with TestClient(app,client=('192.168.1.5',1234)) as remote:
        assert remote.post('/api/desktop/shutdown',headers={'X-VT-Desktop-Nonce':nonce}).status_code==403


def test_remote_configuration_is_explicit_private_and_does_not_log_secret(tmp_path,monkeypatch):
    monkeypatch.setenv('VT_REMOTE_ENABLED','true');monkeypatch.setenv('VT_REMOTE_PROXY_SECRET','inherited-should-not-enable')
    assert load_remote_configuration(tmp_path)=={'enabled':False}
    assert 'VT_REMOTE_ENABLED' not in os.environ
    path=tmp_path/'remote-access.json';secret=secrets.token_hex(32)
    config={'enabled':True,'origins':['capacitor://localhost','https://phone.example.ts.net'],'proxy_secret':secret}
    path.write_text(json.dumps(config));path.chmod(0o600)
    assert load_remote_configuration(tmp_path)=={'enabled':True,'origin_count':2}
    assert os.environ['VT_REMOTE_PROXY_SECRET']==secret
    # Windows PowerShell 5 Set-Content -Encoding UTF8 includes a BOM.
    path.write_text(json.dumps(config),encoding='utf-8-sig')
    assert load_remote_configuration(tmp_path)=={'enabled':True,'origin_count':2}
    for invalid in ('*','http://phone.example.ts.net','https://example.test/path','https://user:pass@example.test'):
        config['origins']=[invalid];path.write_text(json.dumps(config))
        with pytest.raises(HostError):load_remote_configuration(tmp_path)
        assert 'VT_REMOTE_ENABLED' not in os.environ
    if os.name!='nt':
        config['origins']=['capacitor://localhost'];path.write_text(json.dumps(config));path.chmod(0o644)
        with pytest.raises(HostError,match='not private'):load_remote_configuration(tmp_path)
