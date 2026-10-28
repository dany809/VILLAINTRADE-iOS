"""Private ACL and verified-snapshot recovery regressions. No owner data."""
from pathlib import Path
from types import SimpleNamespace
import base64
import hashlib
import json
import os
import shutil
import subprocess

import pytest

import backend_host as host
from vtcore.runtime import Runtime


def test_forced_snapshot_retention_never_deletes_the_snapshot_it_returns(tmp_path, monkeypatch):
    Runtime(tmp_path)
    identifiers = iter(('f'*32, '0'*32, '1'*32))
    monkeypatch.setattr(host.uuid, 'uuid4', lambda: SimpleNamespace(hex=next(identifiers)))
    first = host.backup_data(tmp_path, retain=1, force=True)
    second = host.backup_data(tmp_path, retain=1, force=True)
    assert second['created'] and second['verified']
    assert host.verify_snapshot(Path(second['path']))
    assert not Path(first['path']).exists()
    third = host.backup_data(tmp_path, retain=2, force=True)
    assert host.verify_snapshot(Path(third['path']))
    assert host.verify_snapshot(Path(second['path']))
    assert len(list((tmp_path/'desktop_backups').glob('native_*'))) == 2


@pytest.mark.parametrize('change', ['missing_key', 'key_not_in_manifest', 'different_key'])
def test_snapshot_requires_a_complete_matching_key_even_with_consistent_manifest_hashes(tmp_path, change):
    runtime = Runtime(tmp_path)
    runtime.security.setup('isolated-backup-fixture-password')
    runtime.security.credentials.set('provider.fixture', {'api_key': 'fixture-not-a-credential'})
    snapshot = Path(host.backup_data(tmp_path)['path'])
    manifest_file = snapshot/'verification.json'
    manifest = json.loads(manifest_file.read_text())
    if change == 'missing_key':
        (snapshot/'master.key').unlink()
        del manifest['files']['master.key']
    elif change == 'key_not_in_manifest':
        del manifest['files']['master.key']
    else:
        from cryptography.fernet import Fernet
        key = Fernet.generate_key()
        (snapshot/'master.key').write_bytes(key)
        manifest['files']['master.key'] = hashlib.sha256(key).hexdigest()
    manifest_file.write_text(json.dumps(manifest))
    assert not host.verify_snapshot(snapshot)
    assert runtime.security.credentials.get('provider.fixture') == {'api_key': 'fixture-not-a-credential'}


def test_windows_permission_plan_does_not_follow_symlinks(tmp_path, monkeypatch):
    outside = tmp_path/'outside';outside.mkdir()
    secret = outside/'unchanged';secret.write_bytes(b'outside-fixture')
    inside = tmp_path/'inside';inside.mkdir()
    try:
        (inside/'directory-link').symlink_to(outside, target_is_directory=True)
        (inside/'file-link').symlink_to(secret)
    except OSError as exc:
        # Standard Windows CI may lack Developer Mode symlink permission.
        # No symlink was created: verify the exact-DACL primitive instead.
        if os.name == 'nt' and getattr(exc, 'winerror', None) == 1314:
            assert host._windows_private_sddl('S-1-5-18', False).startswith('D:P(')
            return
        raise
    calls=[]
    monkeypatch.setattr(host, 'os', SimpleNamespace(name='nt', walk=os.walk))
    monkeypatch.setattr(host, '_restrict_windows_paths', lambda targets: calls.extend(targets))
    host.restrict_directory(inside)
    assert calls == [(inside, True)]
    assert secret.read_bytes() == b'outside-fixture'


@pytest.mark.skipif(os.name != 'nt', reason='Actual Windows DACL enforcement requires Windows')
def test_actual_windows_dacl_removes_explicit_everyone_grants_and_preserves_bytes(tmp_path):
    folder=tmp_path/'private workspace Ω';folder.mkdir()
    key=folder/'master.key';key.write_bytes(b'isolated-fixture-key')
    for path, rights in ((folder,'(OI)(CI)F'),(key,'F')):
        result=subprocess.run(['icacls',str(path),'/grant','*S-1-1-0:'+rights],capture_output=True)
        assert result.returncode == 0
    host.restrict_directory(folder)
    # Independently inspect actual kernel-created ACLs via .NET/Powershell;
    # assertions check the effective configured principal set and protection.
    script=r'''
    $ErrorActionPreference='Stop'
    try {
    Import-Module Microsoft.PowerShell.Security -ErrorAction Stop
    $current=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $targets=@($env:VT_ACL_FIXTURE_PATH,(Join-Path $env:VT_ACL_FIXTURE_PATH 'master.key'))
    $result=@(foreach($path in $targets) {
      $acl=Get-Acl -LiteralPath $path
      $ids=@($acl.Access | ForEach-Object { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value })
      [PSCustomObject]@{protected=$acl.AreAccessRulesProtected;identities=$ids;current=$current}
    })
    ConvertTo-Json -InputObject $result -Compress
    } catch {
      [Console]::Error.WriteLine('Independent ACL inspection failed: '+$_.FullyQualifiedErrorId)
      exit 1
    }
    '''
    command=base64.b64encode(script.encode('utf-16-le')).decode()
    # Hosted CI invokes Python from PowerShell 7. Launching Windows PowerShell
    # 5 with its inherited PSModulePath can prevent Get-Acl's built-in module
    # from loading. Prefer the available modern host and let either host derive
    # its own matching default module paths; this does not change ACL checks.
    powershell=shutil.which('pwsh') or shutil.which('powershell.exe')
    assert powershell, 'Independent native ACL inspection requires a Windows PowerShell host.'
    environment={key:value for key,value in os.environ.items() if key.lower()!='psmodulepath'}
    environment['VT_ACL_FIXTURE_PATH']=str(folder)
    result=subprocess.run([powershell,'-NoLogo','-NoProfile','-NonInteractive','-EncodedCommand',command],
                          env=environment,capture_output=True,text=True,timeout=30)
    assert result.returncode == 0, result.stderr[-1500:]
    for acl in json.loads(result.stdout):
        assert acl['protected'] is True
        assert set(acl['identities']) == {acl['current'],'S-1-5-18'}
    assert key.read_bytes() == b'isolated-fixture-key'
