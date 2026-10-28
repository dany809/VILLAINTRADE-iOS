"""Revocable remembered-device sessions. Credentials are isolated fixtures."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
import threading
from types import SimpleNamespace

import pytest

import vtcore.security as module
from vtcore.security import Security, SecurityError, _connect, totp_code

PASSWORD='engineering-only-password-2026'


@pytest.fixture
def auth(tmp_path,monkeypatch):
    clock=[1800000000.]
    monkeypatch.setattr(module,'time',SimpleNamespace(time=lambda:clock[0]))
    security=Security(tmp_path/'auth.sqlite',tmp_path/'protected')
    enrollment=security.setup(PASSWORD)
    token=security.login(PASSWORD)['token']
    return security,clock,enrollment,token


def enable_2fa(auth):
    security,clock,enrollment,token=auth
    security.enable_totp(token,totp_code(enrollment['secret'],int(clock[0]//30)))
    clock[0]+=30
    return security.login(PASSWORD,totp_code(enrollment['secret'],int(clock[0]//30)))['token']


def test_device_enrollment_is_explicit_opaque_and_only_hashes_are_persisted(auth):
    security,_,enrollment,token=auth
    with _connect(security.db_path) as db:
        assert db.execute('SELECT count(*) FROM auth_devices').fetchone()[0]==0
    device=security.enroll_device(token)
    secret=device['device_token']
    unlocked=security.unlock_device(secret)
    with _connect(security.db_path) as db:
        device_row=db.execute('SELECT * FROM auth_devices').fetchone()
        session_row=db.execute('SELECT * FROM auth_device_sessions').fetchone()
        assert device_row['hash']==hashlib.sha256(secret.encode()).hexdigest()
        assert session_row['session_hash']==hashlib.sha256(unlocked['token'].encode()).hexdigest()
    contents=security.db_path.read_bytes()
    for private_value in (secret,unlocked['token'],token,PASSWORD,enrollment['secret']):
        assert private_value.encode() not in contents
    assert device['two_factor'] is False
    assert unlocked['fresh_auth'] is False


def test_restored_device_never_grants_fresh_auth_or_two_factor(auth):
    security,_,_,_=auth
    token=enable_2fa(auth)
    device=security.enroll_device(token)
    unlocked=security.unlock_device(device['device_token'])
    verified=security.verify(unlocked['token'])
    assert verified['remembered_device'] is True
    assert verified['two_factor'] is False
    assert verified['fresh_auth'] is False
    with pytest.raises(SecurityError,match='two-factor'):
        security.verify(unlocked['token'],require_2fa=True)
    with pytest.raises(SecurityError,match='Fresh password'):
        security.verify(unlocked['token'],require_fresh=True)
    with pytest.raises(SecurityError,match='Fresh password'):
        security.enroll_device(unlocked['token'])
    with pytest.raises(SecurityError,match='Fresh password'):
        security.enrollment(unlocked['token'])


def test_device_enrollment_requires_recent_password_authentication(auth):
    security,clock,_,token=auth
    clock[0]+=301
    assert security.verify(token)['fresh_auth'] is False
    with pytest.raises(SecurityError,match='Fresh password'):
        security.enroll_device(token)


@pytest.mark.parametrize('kind',['absolute','idle'])
def test_remembered_session_preserves_absolute_and_idle_expiry(auth,kind):
    security,clock,_,token=auth
    device=security.enroll_device(token)
    unlocked=security.unlock_device(device['device_token'])
    clock[0]+=3601 if kind=='absolute' else 1201
    if kind=='absolute':
        with _connect(security.db_path) as db:
            db.execute('UPDATE auth_sessions SET last_used=? WHERE hash=?',
                       (clock[0],hashlib.sha256(unlocked['token'].encode()).hexdigest()))
    with pytest.raises(SecurityError,match='expired or invalid'):
        security.verify(unlocked['token'])


def test_device_expiry_also_bounds_derived_session_and_invalidates_it(auth):
    security,clock,_,token=auth
    device=security.enroll_device(token)
    with _connect(security.db_path) as db:
        db.execute('UPDATE auth_devices SET expires=?',(clock[0]+10,))
    unlocked=security.unlock_device(device['device_token'])
    assert unlocked['expires_at']<=clock[0]+10
    clock[0]+=11
    with pytest.raises(SecurityError):
        security.verify(unlocked['token'])
    with pytest.raises(SecurityError,match='expired or revoked'):
        security.unlock_device(device['device_token'])


def test_server_restart_preserves_valid_device_credential_and_revocation(auth):
    security,_,_,token=auth
    device=security.enroll_device(token)
    restarted=Security(security.db_path,security.data_dir)
    restored=restarted.unlock_device(device['device_token'])
    assert restarted.verify(restored['token'])['remembered_device'] is True
    assert restarted.revoke_device(restored['token'],device['device_token'])=={'revoked':True}
    restarted_again=Security(security.db_path,security.data_dir)
    with pytest.raises(SecurityError):
        restarted_again.verify(restored['token'])
    with pytest.raises(SecurityError,match='expired or revoked'):
        restarted_again.unlock_device(device['device_token'])


def test_logout_revokes_current_device_and_all_sessions_derived_from_it(auth):
    security,_,_,token=auth
    device=security.enroll_device(token)
    first=security.unlock_device(device['device_token'])
    second=security.unlock_device(device['device_token'])
    security.logout(first['token'])
    for unlocked in (first,second):
        with pytest.raises(SecurityError):security.verify(unlocked['token'])
    with pytest.raises(SecurityError):security.unlock_device(device['device_token'])
    assert security.verify(token)['remembered_device'] is False


def test_revoke_one_remembered_session_invalidates_its_device_without_other_devices(auth):
    security,_,_,_=auth
    admin=enable_2fa(auth)
    first_device=security.enroll_device(admin)
    second_device=security.enroll_device(admin)
    first=security.unlock_device(first_device['device_token'])
    other=security.unlock_device(first_device['device_token'])
    keep=security.unlock_device(second_device['device_token'])
    security.revoke_session(admin,security.verify(first['token'])['session_id'])
    for session in (first,other):
        with pytest.raises(SecurityError):security.verify(session['token'])
    with pytest.raises(SecurityError):security.unlock_device(first_device['device_token'])
    assert security.verify(keep['token'])['remembered_device'] is True


def test_revoke_all_and_two_factor_enrollment_revoke_remembered_devices(auth):
    security,clock,enrollment,token=auth
    device=security.enroll_device(token)
    unlocked=security.unlock_device(device['device_token'])
    security.enable_totp(token,totp_code(enrollment['secret'],int(clock[0]//30)))
    with pytest.raises(SecurityError):security.unlock_device(device['device_token'])
    with pytest.raises(SecurityError):security.verify(unlocked['token'])
    clock[0]+=30
    admin=security.login(PASSWORD,totp_code(enrollment['secret'],int(clock[0]//30)))['token']
    next_device=security.enroll_device(admin)
    restored=security.unlock_device(next_device['device_token'])
    with pytest.raises(SecurityError):security.revoke_all(restored['token'])
    security.revoke_all(admin)
    with pytest.raises(SecurityError):security.verify(admin)
    with pytest.raises(SecurityError):security.verify(restored['token'])
    with pytest.raises(SecurityError):security.unlock_device(next_device['device_token'])


def test_invalid_unlock_attempt_quota_persists_and_expires_after_restart(auth):
    security,clock,_,token=auth
    device=security.enroll_device(token)
    for _ in range(20):
        with pytest.raises(SecurityError,match='expired or revoked'):
            security.unlock_device('invalid-device-fixture-'+'x'*40)
    restarted=Security(security.db_path,security.data_dir)
    with pytest.raises(SecurityError,match='rate limit'):
        restarted.unlock_device(device['device_token'])
    with _connect(security.db_path) as db:
        assert db.execute('SELECT count(*) FROM auth_device_attempts').fetchone()[0]==20
    clock[0]+=901
    unlocked=restarted.unlock_device(device['device_token'])
    assert restarted.verify(unlocked['token'])['remembered_device'] is True


@pytest.mark.parametrize('invalid',[None,True,{},'short'])
def test_invalid_device_credentials_are_uniformly_rejected(auth,invalid):
    security,_,_,_=auth
    with pytest.raises(SecurityError,match='expired or revoked'):
        security.unlock_device(invalid)


def test_revoking_all_sessions_cannot_race_into_a_new_remembered_device(auth,monkeypatch):
    security,_,_,_=auth
    admin=enable_2fa(auth)
    entered=threading.Event()
    release=threading.Event()
    real_verify=security.verify
    paused=[False]
    def verify_then_pause(token,*args,**kwargs):
        result=real_verify(token,*args,**kwargs)
        if threading.current_thread().name.startswith('device-enrollment-fixture') and not paused[0]:
            paused[0]=True
            entered.set()
            assert release.wait(timeout=5)
        return result
    monkeypatch.setattr(security,'verify',verify_then_pause)
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='device-enrollment-fixture') as pool:
        enrollment=pool.submit(security.enroll_device,admin)
        try:
            assert entered.wait(timeout=5)
            security.revoke_all(admin)
        finally:
            release.set()
        with pytest.raises(SecurityError):
            enrollment.result(timeout=5)
    with _connect(security.db_path) as db:
        assert db.execute('SELECT count(*) FROM auth_devices WHERE revoked=0').fetchone()[0]==0
