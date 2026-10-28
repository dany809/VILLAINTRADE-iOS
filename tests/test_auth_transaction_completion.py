"""Privilege checks must survive revoked/expired credentials at commit time."""
import hashlib
from types import SimpleNamespace

import pytest
import vtcore.security as module
from vtcore.security import Security, SecurityError, _connect, totp_code


@pytest.fixture
def admin(tmp_path, monkeypatch):
    clock=[1800000000.]
    monkeypatch.setattr(module, 'time', SimpleNamespace(time=lambda:clock[0]))
    security=Security(tmp_path/'db.sqlite',tmp_path/'protected')
    enrollment=security.setup('isolated-security-fixture-password')
    token=security.login('isolated-security-fixture-password')['token']
    return security,clock,enrollment,token


@pytest.mark.parametrize('operation',['enable_totp','enrollment','enroll_device'])
def test_revoked_issuer_cannot_mutate_security_or_retrieve_enrollment_after_precheck(admin,monkeypatch,operation):
    security,clock,enrollment,token=admin
    original=security.verify
    def authorize_then_revoke(*args,**kwargs):
        result=original(*args,**kwargs)
        security.logout(token)
        return result
    monkeypatch.setattr(security,'verify',authorize_then_revoke)
    with pytest.raises(SecurityError,match='expired or invalid'):
        if operation=='enable_totp':
            security.enable_totp(token,totp_code(enrollment['secret'],int(clock[0]//30)))
        else:
            getattr(security,operation)(token)
    assert security.status()['two_factor_enabled'] is False
    with _connect(security.db_path) as db:
        assert db.execute('SELECT count(*) FROM auth_devices').fetchone()[0]==0


def test_two_factor_confirmation_rechecks_freshness_inside_transaction(admin,monkeypatch):
    security,clock,enrollment,token=admin
    original=security.verify
    def authorize_then_expire(*args,**kwargs):
        result=original(*args,**kwargs);clock[0]+=301;return result
    monkeypatch.setattr(security,'verify',authorize_then_expire)
    with pytest.raises(SecurityError,match='Fresh password'):
        security.enable_totp(token,totp_code(enrollment['secret'],int((clock[0]+301)//30)))
    assert security.status()['two_factor_enabled'] is False


def test_session_inventory_does_not_show_revoked_device_children_as_active(admin):
    security,clock,_,token=admin
    device=security.enroll_device(token)
    first=security.unlock_device(device['device_token'])['token']
    second=security.unlock_device(device['device_token'])['token']
    security.logout(first)
    indexed={row['session_id']:row for row in security.sessions(token)}
    for child in (first,second):
        assert indexed[hashlib.sha256(child.encode()).hexdigest()]['active'] is False
        with pytest.raises(SecurityError):security.verify(child)
    assert indexed[hashlib.sha256(token.encode()).hexdigest()]['active'] is True
