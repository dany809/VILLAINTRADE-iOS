"""Synthetic IPA rejection fixtures; no fixture is an installable iPhone build."""
import hashlib
import importlib.util
import json
from pathlib import Path
import plistlib
import struct
import zipfile

import pytest

spec=importlib.util.spec_from_file_location('assemble_final_release',Path(__file__).with_name('assemble_final_release.py'))
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


def fixture(tmp_path,platform=2,extra=None):
    path=tmp_path/'fixture.ipa'
    command=struct.pack('<IIIIII',0x32,24,platform,0,0,0)
    binary=struct.pack('<IiiIIIII',0xfeedfacf,0x0100000c,0,2,1,len(command),0,0)+command
    info={'CFBundleExecutable':'App','CFBundleIdentifier':'com.example.fixture','DTPlatformName':'iphoneos','CFBundleSupportedPlatforms':['iPhoneOS']}
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('Payload/App.app/Info.plist',plistlib.dumps(info));z.writestr('Payload/App.app/App',binary)
        if extra:z.writestr(extra,b'fixture')
    report={'platform':'iPhoneOS device','architecture':'arm64','signed':False,'ready_to_install_without_signing':False,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size,'bundle_id':'com.example.fixture'}
    report_path=tmp_path/'fixture.json';report_path.write_text(json.dumps(report))
    return path,report_path


def test_unsigned_device_validation_logic_accepts_only_consistent_synthetic_fixture(tmp_path):
    path,report=fixture(tmp_path);assert module.validate_ipa(path,report)['signed'] is False


def test_report_cannot_disguise_simulator_as_a_device_build(tmp_path):
    path,report=fixture(tmp_path,platform=7)
    with pytest.raises(ValueError,match='iOS device platform'):module.validate_ipa(path,report)


def test_changed_bytes_cannot_reuse_successful_build_report(tmp_path):
    path,report=fixture(tmp_path);path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='disagrees'):module.validate_ipa(path,report)


@pytest.mark.parametrize('extra',['Payload/App.app/owner.p12','Payload/App.app/.env','Payload/App.app/_CodeSignature/CodeResources','../outside',
    'Payload/App.app/public/credentials.json', 'Payload/App.app/session.json', 'Payload/App.app/owner.db'])
def test_signing_secrets_signature_or_unsafe_archive_are_refused(tmp_path,extra):
    path,report=fixture(tmp_path,extra=extra)
    with pytest.raises(ValueError):module.validate_ipa(path,report)


def test_signed_report_cannot_be_published_as_unsigned(tmp_path):
    path,report=fixture(tmp_path);value=json.loads(report.read_text());value['signed']=True;report.write_text(json.dumps(value))
    with pytest.raises(ValueError,match='disagrees'):module.validate_ipa(path,report)


def test_version_report_cannot_disguise_other_native_metadata(tmp_path):
    path, report=fixture(tmp_path);value=json.loads(report.read_text());value['app_version']='21.1.0';report.write_text(json.dumps(value))
    with pytest.raises(ValueError,match='native metadata'):module.validate_ipa(path,report)


@pytest.mark.parametrize('changed', [None, 'desktop', 'mobile', 'backend', 'iphone', 'malformed'])
def test_combined_release_version_is_derived_from_all_actual_packages_and_artifacts(tmp_path, changed):
    for app in ('desktop','mobile'):
        path=tmp_path/'apps'/app/'package.json';path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'version':'21.1.0' if changed != app else '21.0.0'}))
    windows={'build_identity':{'application_version':'21.1.0' if changed != 'backend' else '21.0.0'}}
    ipa={'app_version':'21.1.0' if changed != 'iphone' else '21.0.0'}
    if changed=='malformed':ipa['app_version']='v21.1.0;unsafe'
    if changed is None:
        assert module.release_version(tmp_path,windows,ipa)=='21.1.0'
    else:
        with pytest.raises(ValueError,match='versions differ'):module.release_version(tmp_path,windows,ipa)
