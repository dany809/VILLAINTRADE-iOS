"""Managed sidecar security/preservation checks; no broker or model credentials."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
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


def test_verified_snapshot_is_reused_when_copy_spans_utc_midnight(tmp_path,monkeypatch):
    """Folder naming must not hide a valid snapshot completed after midnight."""
    import backend_host as host
    from datetime import datetime,timezone
    initialized(tmp_path)
    before_midnight=datetime(2026,10,31,23,59,59,tzinfo=timezone.utc)
    after_midnight=datetime(2026,11,1,0,0,1,tzinfo=timezone.utc)
    moments=iter((before_midnight,after_midnight))
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):
            value=next(moments,after_midnight)
            return value.astimezone(tz) if tz is not None else value.replace(tzinfo=None)
    monkeypatch.setattr(host,'datetime',Clock)
    first=host.backup_data(tmp_path)
    snapshot=Path(first['path'])
    assert snapshot.name.startswith('native_20261031_') and host.verify_snapshot(snapshot)
    assert json.loads((snapshot/'verification.json').read_text())['created_utc'].startswith('2026-11-01')
    again=host.backup_data(tmp_path)
    assert not again['created'] and again['verified']
    assert again['path']==first['path']
    assert len(list((tmp_path/'desktop_backups').glob('native_*')))==1


def test_transient_sqlite_lock_during_reverification_does_not_duplicate_snapshot(tmp_path,monkeypatch):
    """Model the Windows sharing/busy window without treating it as corruption."""
    import backend_host as host
    initialized(tmp_path)
    first=host.backup_data(tmp_path);snapshot=Path(first['path'])
    original=host.ro_database;attempts=[]
    def temporary_lock(path):
        if Path(path)==snapshot/'villaintrade.sqlite':
            attempts.append(1)
            if len(attempts)==1:raise sqlite3.OperationalError('database is locked')
        return original(path)
    monkeypatch.setattr(host,'ro_database',temporary_lock)
    again=host.backup_data(tmp_path)
    assert not again['created'] and again['verified'] and again['path']==first['path']
    assert len(attempts)>=2
    assert len(list((tmp_path/'desktop_backups').glob('native_*')))==1


def test_restricting_existing_backup_keeps_manifest_key_and_database_readable(tmp_path):
    """Run on Windows too: startup hardening must not revoke file read access."""
    import backend_host as host
    initialized(tmp_path)
    first=host.backup_data(tmp_path);snapshot=Path(first['path'])
    original={name:(snapshot/name).read_bytes() for name in ('verification.json','villaintrade.sqlite','master.key')}
    # Simulate both managed startup's whole-data-folder hardening and the
    # backup helper's separate backup-root hardening on subsequent launches.
    host.restrict_directory(tmp_path)
    host.restrict_directory(tmp_path/'desktop_backups')
    assert {name:(snapshot/name).read_bytes() for name in original}==original
    assert host.verify_snapshot(snapshot)
    again=host.backup_data(tmp_path)
    assert not again['created'] and again['verified'] and again['path']==first['path']


def test_windows_acl_uses_protected_exact_grants_and_container_only_inheritance(tmp_path,monkeypatch):
    """The prior icacls command retained explicit public ACEs; exact DACLs must replace them."""
    import backend_host as host
    from types import SimpleNamespace
    folder=tmp_path/'snapshots';folder.mkdir()
    manifest=folder/'verification.json';manifest.write_text('{}')
    key=folder/'master.key';key.write_bytes(b'fixture-key')
    calls=[]
    monkeypatch.setattr(host,'os',SimpleNamespace(name='nt',walk=os.walk))
    monkeypatch.setattr(host,'_restrict_windows_paths',lambda targets:calls.extend(targets))
    host.restrict_directory(tmp_path)
    assert {target for target,_ in calls}=={tmp_path,folder,manifest,key}
    for target,container in calls:
        assert container is target.is_dir()
        flags='OICI' if container else ''
        assert host._windows_private_sddl('S-1-5-21-1-2-3-1001',container)==f'D:P(A;{flags};FA;;;S-1-5-21-1-2-3-1001)(A;{flags};FA;;;SY)'
    assert key.read_bytes()==b'fixture-key' and manifest.read_text()=='{}'


def test_windows_sharing_violation_during_snapshot_read_is_retried(tmp_path,monkeypatch):
    import backend_host as host
    initialized(tmp_path)
    first=host.backup_data(tmp_path);snapshot=Path(first['path'])
    original=Path.read_bytes;attempts=[]
    def sharing_violation(path):
        if path==snapshot/'villaintrade.sqlite':
            attempts.append(1)
            if len(attempts)==1:
                error=PermissionError(13,'Fixture Windows sharing violation')
                error.winerror=32
                raise error
        return original(path)
    monkeypatch.setattr(Path,'read_bytes',sharing_violation)
    assert host.verify_snapshot(snapshot) and len(attempts)==2
    again=host.backup_data(tmp_path)
    assert not again['created'] and again['path']==first['path']


def test_corrupt_logical_snapshot_is_never_reused_even_if_byte_hashes_match(tmp_path):
    import backend_host as host
    initialized(tmp_path)
    first=host.backup_data(tmp_path);snapshot=Path(first['path'])
    manifest_file=snapshot/'verification.json'
    manifest=json.loads(manifest_file.read_text(encoding='utf-8'))
    manifest['logical']['sha256']='0'*64
    manifest_file.write_text(json.dumps(manifest),encoding='utf-8')
    assert not host.verify_snapshot(snapshot)
    again=host.backup_data(tmp_path)
    assert again['created'] and again['path']!=first['path']
    assert host.verify_snapshot(Path(again['path']))


def test_port_preflight_allows_graceful_tcp_restart_after_completed_connection():
    """A real closed HTTP-style connection must not masquerade as a listener."""
    with socket.socket() as server:
        if os.name != 'nt':server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        server.bind(('127.0.0.1',0));port=server.getsockname()[1]
        server.listen(1)
        with socket.create_connection(('127.0.0.1',port),timeout=2) as client:
            peer,_=server.accept()
            peer.close()  # Active close leaves the server-side port in TIME_WAIT.
            assert client.recv(1)==b''
        with pytest.raises(HostError,match='occupied'):port_available(port)
    port_available(port)
