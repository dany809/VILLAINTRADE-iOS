"""Release-gate rejection tests. All CI reports/binaries here are synthetic.

Passing this suite verifies validation logic, never a Windows/iOS build.
"""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

SPEC=importlib.util.spec_from_file_location('verify_final_release',Path(__file__).with_name('verify_final_release.py'))
gate=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(gate)
REPO='dany809/VILLAINTRADE-iOS';HEAD='a'*40


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value),encoding='utf-8')


def run_fixture():
    run={'id':123,'status':'completed','conclusion':'success','path':'.github/workflows/windows.yml',
         'head_sha':HEAD,'repository':{'full_name':REPO,'private':True},
         'head_repository':{'full_name':REPO,'private':True}}
    jobs={'jobs':[{'name':'windows','run_id':123,'status':'completed','conclusion':'success',
                   'labels':['windows-latest'],'steps':[{'name':name,'status':'completed','conclusion':'success'}
                                                       for name in gate.WINDOWS_STEPS]}]}
    return run,jobs


def check_run(run,jobs):
    return gate.verify_run(run,jobs,REPO,'.github/workflows/windows.yml',
                           {'windows':('windows-latest',gate.WINDOWS_STEPS)})


def test_successful_run_schema_requires_actual_native_job_and_steps():
    run,jobs=run_fixture();assert check_run(run,jobs)==HEAD


@pytest.mark.parametrize('label',['macos-15','macos-15-intel','ubuntu-latest','windows-latest'])
def test_ios_runner_pool_alternatives_still_require_macos(label):
    run,jobs=run_fixture();run['path']='.github/workflows/ios.yml'
    jobs['jobs'][0].update(name='simulator',labels=[label])
    args=(run,jobs,REPO,'.github/workflows/ios.yml',{'simulator':('macos-15',gate.WINDOWS_STEPS)})
    if label.startswith('macos-15'):
        assert gate.verify_run(*args)==HEAD
    else:
        with pytest.raises(ValueError,match='Wrong native runner platform'):gate.verify_run(*args)


@pytest.mark.parametrize('mutation',[
    lambda r,j:r.update(conclusion='failure'), lambda r,j:r.update(status='in_progress'),
    lambda r,j:r.update(path='.github/workflows/fake.yml'),
    lambda r,j:r['repository'].update(private=False),
    lambda r,j:r['head_repository'].update(full_name='other/fork'),
    lambda r,j:j['jobs'][0].update(conclusion='skipped'),
    lambda r,j:j['jobs'][0].update(labels=['ubuntu-latest']),
    lambda r,j:j['jobs'][0].update(run_id=122),
    lambda r,j:j['jobs'][0]['steps'][0].update(conclusion='skipped'),
    lambda r,j:j['jobs'][0]['steps'].pop(),
])
def test_failed_skipped_foreign_or_wrong_platform_runs_are_rejected(mutation):
    run,jobs=run_fixture();mutation(run,jobs)
    with pytest.raises(ValueError):check_run(run,jobs)


def junit(path,count=772,failures=0,errors=0,skipped=0,child=''):
    path.write_text(f'<testsuites><testsuite tests="{count}" failures="{failures}" errors="{errors}" skipped="{skipped}">'+
        ''.join(f'<testcase name="fixture-{i}">{child if i==0 else ""}</testcase>' for i in range(count))+
        '</testsuite></testsuites>')


@pytest.mark.parametrize('change',[{'count':771},{'failures':1},{'errors':1},{'skipped':1},
                                  {'child':'<failure/>'},{'child':'<skipped/>'}])
def test_junit_cannot_hide_insufficient_tests_or_failures(tmp_path,change):
    path=tmp_path/'tests.xml';junit(path,**change)
    with pytest.raises(ValueError):gate.verify_junit(path)


def test_junit_rejects_entities_and_inconsistent_case_totals(tmp_path):
    path=tmp_path/'tests.xml';junit(path)
    assert gate.verify_junit(path)['tests']==772
    path.write_text('<!DOCTYPE testsuites [<!ENTITY e "x">]>'+path.read_text())
    with pytest.raises(ValueError):gate.verify_junit(path)
    junit(path);path.write_text(path.read_text().replace('tests="772"','tests="773"'))
    with pytest.raises(ValueError):gate.verify_junit(path)


BACKEND_LOG_MARKER=('##[group]Run python -m pytest -q tests research30/tests warroom/tests '
                    'research30_resilient/tests --junitxml=windows-backend-tests.xml')


def backend_log(path,summary='772 passed, 1 warning, 6 subtests passed in 12.34s (0:00:12)'):
    path.write_text('2026-11-04T15:00:00.0000000Z '+BACKEND_LOG_MARKER+'\n'
        '2026-11-04T15:00:00.1000000Z ##[endgroup]\n'
        '2026-11-04T15:01:00.0000000Z '+summary+'\n'
        '2026-11-04T15:01:01.0000000Z ##[group]Run python scripts/build-backend.py\n'
        '2026-11-04T15:01:02.0000000Z 16 passed, 1 warning in 5.35s\n')


def test_backend_job_log_accepts_exact_stdout_capture_without_weakening_command_identity(tmp_path):
    path=tmp_path/'job.log';backend_log(path)
    original=path.read_text()
    path.write_text(original.replace(BACKEND_LOG_MARKER, BACKEND_LOG_MARKER+' | Tee-Object -FilePath windows-backend-output.txt'))
    assert gate.backend_summary_from_log(path)=={'tests':772,'subtests_passed':6}
    path.write_text(original.replace(BACKEND_LOG_MARKER, BACKEND_LOG_MARKER+' | unknown-wrapper'))
    with pytest.raises(ValueError,match='Missing or ambiguous backend regression'):
        gate.backend_summary_from_log(path)


def subtest_junit(path,count=772,subtests=6,child=''):
    # Matches pytest9.1's compacted unittest.subTest reporting: no successful
    # subtest nodes, only aggregate count plus the individual parent cases.
    junit(path,count=count,child=child)
    path.write_text(path.read_text().replace('<testsuite tests=', '<testsuite name="pytest" tests=').replace(
        f'tests="{count}"',f'tests="{count+subtests}"'))


def test_pytest_compacted_subtests_require_correlated_job_summary(tmp_path):
    path=tmp_path/'tests.xml';log=tmp_path/'job.log'
    subtest_junit(path);backend_log(log)
    with pytest.raises(ValueError,match='inconsistent'):gate.verify_junit(path)
    assert gate.backend_summary_from_log(log)=={'tests':772,'subtests_passed':6}
    assert gate.verify_junit(path,backend_summary=gate.backend_summary_from_log(log))=={
        'tests':772,'reported_tests':778,'subtests_passed':6,'failures':0,'errors':0,'skipped':0}


def test_no_subtest_summary_preserves_the_existing_junit_result_shape(tmp_path):
    path=tmp_path/'tests.xml';log=tmp_path/'job.log'
    subtest_junit(path,subtests=0);backend_log(log,'772 passed in 12.34s')
    assert gate.verify_junit(path,backend_summary=gate.backend_summary_from_log(log))=={
        'tests':772,'failures':0,'errors':0,'skipped':0}


@pytest.mark.parametrize('summary',[
    {'tests':771,'subtests_passed':6}, {'tests':773,'subtests_passed':6},
    {'tests':772,'subtests_passed':5}, {'tests':772,'subtests_passed':7},
    {'tests':772,'subtests_passed':-1}, {'tests':772,'subtests_passed':True},
])
def test_subtest_summary_cannot_explain_arbitrary_aggregate_mismatch(tmp_path,summary):
    path=tmp_path/'tests.xml';subtest_junit(path)
    with pytest.raises(ValueError):gate.verify_junit(path,backend_summary=summary)


def test_subtests_cannot_inflate_required_parent_test_minimum(tmp_path):
    path=tmp_path/'tests.xml';subtest_junit(path,count=771)
    with pytest.raises(ValueError,match='inconsistent'):
        gate.verify_junit(path,backend_summary={'tests':771,'subtests_passed':6})


@pytest.mark.parametrize('child',['<failure/>','<error/>','<skipped/>',
                                 '<subtest><failure/></subtest>'])
def test_passing_subtest_summary_never_hides_xml_failure_or_skip(tmp_path,child):
    path=tmp_path/'tests.xml';subtest_junit(path,child=child)
    with pytest.raises(ValueError,match='Hidden failed/skipped'):
        gate.verify_junit(path,backend_summary={'tests':772,'subtests_passed':6})


@pytest.mark.parametrize('summary',[
    '772 passed, 1 failed, 6 subtests passed in 12.34s',
    '772 passed, 1 error, 6 subtests passed in 12.34s',
    '772 passed, 1 skipped, 6 subtests passed in 12.34s',
    '772 passed, 6 subtests failed in 12.34s',
    '772 passed, 6 subtests passed, 6 subtests passed in 12.34s',
    '16 passed in 1.0s\n772 passed, 6 subtests passed in 12.34s',
    '',
])
def test_backend_log_cannot_hide_failed_or_ambiguous_summary(tmp_path,summary):
    path=tmp_path/'job.log';backend_log(path,summary)
    with pytest.raises(ValueError):gate.backend_summary_from_log(path)


def test_backend_log_requires_exact_unique_step_and_ignores_other_test_suites(tmp_path):
    path=tmp_path/'job.log';backend_log(path)
    value=path.read_text()
    assert gate.backend_summary_from_log(path)=={'tests':772,'subtests_passed':6}
    path.write_text(value.replace(BACKEND_LOG_MARKER,'##[group]Run unrelated tests'))
    with pytest.raises(ValueError):gate.backend_summary_from_log(path)
    path.write_text(value+value)
    with pytest.raises(ValueError):gate.backend_summary_from_log(path)


def test_actual_pytest_unittest_subtest_xml_is_verified_without_inflating_cases(tmp_path):
    source=tmp_path/'test_actual_subtest_fixture.py'
    source.write_text('import unittest\nclass Counts(unittest.TestCase):\n'
        ' def test_values(self):\n  for value in range(3):\n'
        '   with self.subTest(value=value): self.assertGreaterEqual(value,0)\n')
    report=tmp_path/'actual.xml'
    result=subprocess.run([sys.executable,'-m','pytest','-q',str(source),'--junitxml='+str(report)],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stdout+result.stderr
    log=tmp_path/'actual.log'
    log.write_text(BACKEND_LOG_MARKER+'\n'+result.stdout)
    summary=gate.backend_summary_from_log(log)
    assert summary=={'tests':1,'subtests_passed':3}
    assert gate.verify_junit(report,minimum=1,backend_summary=summary)=={
        'tests':1,'reported_tests':4,'subtests_passed':3,'failures':0,'errors':0,'skipped':0}


@pytest.fixture
def payload(tmp_path):
    checkout=tmp_path/'source';root=tmp_path/'downloaded-fixtures'
    checkout.mkdir();root.mkdir()
    inputs={}
    for name in ('backend_host.py','final_app.py','vtcore/runtime.py','vtcore/brokers.py'):
        path=checkout/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('# engineering fixture only\n')
        inputs[name]=gate.file_sha(path)
    identity={'application_version':'21.2.0','source_commit':HEAD,
              'source_tree_sha256':gate.sha256(json.dumps(inputs,sort_keys=True,separators=(',',':')).encode())}
    identity['build_id']=gate.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode())[:24]
    build={'platform':'Windows','windows_compiled':True,'source_unchanged_during_build':True,
           'build_identity':identity,'source_inputs':inputs,'files':{'villaintrade-backend.exe':'f'*64}}
    sdk={'module_available':True,'code':'MT5_NATIVE_IMPORT_OK','sdk_version':'5.0.6231',
         'terminal_initialized':False,'account_queried':False,'frozen':True,
         'platform':'Windows','python_architecture_bits':64,'financial_transactions':0}
    cycles=[dict(cycle=i,booted=True,instance_verified=True,build_identity_verified=True,
                 duplicate_database_owner_rejected=True,incorrect_shutdown_rejected=True,
                 live_execution_disabled=True,matching_key_preserved=True,original_study_created=False,
                 forced_crash=i==2,graceful_shutdown=i!=2) for i in (1,2,3)]
    sidecar={'passed':True,'build_identity':identity,'binary':'fixture.exe','native_sdk':sdk,
             'verified_backup_after_restart':True,'crash_recovery_verified':True,
             'checks':cycles+[{'backend_stopped_serving':True,'passed':True}],
             'financial_transactions':0,'real_broker_authentication':False,'private_model_credentials_used':False}
    native={'version':'21.2.0','metrics':{'crash_recovery_instance_changed':True},'platform':'win32','native_windows_verified':True,'packaged':False,
            'user_data_isolated':True,'chromium_no_sandbox_test_override':False,
            'provider_credentials_used':False,'financial_transactions':0,'page_errors':[],
            'backend_files_sha256':{'villaintrade.sqlite':'b'*64,'master.key':'c'*64},
            'journal_fixture_sha256':'d'*64,'checks':[
                'Actual Windows safeStorage/DPAPI encrypts fixture',
                'A real Windows application restart restores fixture',
                'Explicit native logout revokes/removes fixture',
                'An actual backend process crash recovers fixture','Actual native port setting rejects an occupied port fixture'],'passed':5}
    installed=copy.deepcopy(native);installed['packaged']=True
    acceptance={'shortcut_start_to_backend_ms':100,'checks':['Actual installer shortcut starts its window fixture','Closing the shortcut-launched window leaves no orphaned fixture'],'passed':True,'isolated_runner':True,'windows_installer_verified':True,
                'data_preservation_verified':True,'preexisting_installations_found':0,
                'preserved_database_sha256':'b'*64,'journal_fixture_sha256':'d'*64,
                'authenticode_status':'NotSigned','publisher_signed':False,'financial_transactions':0,
                'real_broker_authentication':False,'private_model_credentials_used':False}
    upgraded_apps={key:{'passed':True,'packaged':True,'real_windows':True,'original_journal_verified':True,'remembered_session_preserved':key=='new_application','remembered_credential_saved':True,'private_workspace':True,'graceful_shutdown_verified':True,'backend_process_exited':True,'live_execution_disabled':True,
                       'application_version':version,'source_commit':commit,'page_errors':[],'provider_credentials_used':False,'financial_transactions':0,'build_identity':identity}
                   for key,version,commit in [('old_application','20.0.0','3bb38979b3213430f6accdc2f721f0bcdf250974'),('new_application','21.2.0',HEAD)]}
    preserved={'passed':True,'byte_preservation_before_launch':True,'encrypted_fixture_decrypted':True,'synthetic_research_only':True,
               'backend_preferences_preserved':True,'preserved_preference_keys':['research19_path','watchlist'],
               'original_database_sha256':'b'*64,'master_key_sha256':'c'*64,'research30_sha256':'e'*64}
    acceptance['version_upgrade']={'performed':True,'from_version':'20.0.0','to_version':'21.2.0',
        'previous_installer_sha256':'42c6761c22a525b5f1f8834fa495fca55e40b2d175989fa1839c317c69037092','private_fixture_data_uploaded':False,
        **upgraded_apps,'before_launch':dict(preserved),'recovered':dict(preserved)}
    for name,value in [('BUILD-MANIFEST.json',build),('WINDOWS_SIDECAR_SMOKE.json',sidecar),
                       ('DESKTOP_NATIVE_E2E.json',native),('WINDOWS_INSTALLED_E2E.json',installed),
                       ('WINDOWS_INSTALLER_ACCEPTANCE.json',acceptance)]:write(root/name,value)
    for name in ('WINDOWS_MOBILE_NPM_AUDIT.json','WINDOWS_DESKTOP_NPM_AUDIT.json'):
        write(root/name,{'vulnerabilities':{},'metadata':{'vulnerabilities':{k:0 for k in ('info','low','moderate','high','critical','total')}}})
    # A tiny PE-header fixture exercises parsing only. It cannot launch and is
    # never described as a built installer outside this validation unit test.
    header=bytearray(68);header[:2]=b'MZ';struct.pack_into('<I',header,60,64);header[64:]=b'PE\0\0'
    (root/gate.INSTALLER).write_bytes(header)
    (root/'SHA256SUMS.txt').write_text(gate.file_sha(root/gate.INSTALLER)+'  '+gate.INSTALLER+'\n')
    junit(root/'windows-backend-tests.xml',count=1655)
    junit(root/'desktop-unit-tests.xml',count=50)
    junit(root/'mobile-unit-tests.xml',count=111)
    return root,checkout


def test_payload_schema_accepts_consistent_isolated_fixtures_without_claiming_real_providers(payload):
    root,checkout=payload
    result=gate.verify_windows_payload(root,HEAD,checkout)
    assert result['backend']['tests']==1655 and result['financial_transactions']==0
    assert result['authenticode_status']=='NotSigned'


@pytest.mark.parametrize('name,mutate',[
    ('BUILD-MANIFEST.json',lambda v:v['build_identity'].update(source_commit='0'*40)),
    ('BUILD-MANIFEST.json',lambda v:v.update(source_unchanged_during_build=False)),
    ('BUILD-MANIFEST.json',lambda v:v.update(windows_compiled=False)),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v['native_sdk'].update(code='MT5_MODULE_MISSING')),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v['native_sdk'].update(sdk_version='0.0')),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v['native_sdk'].update(account_queried=True)),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v['native_sdk'].update(frozen=False)),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v['native_sdk'].update(python_architecture_bits=32)),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v['checks'][1].update(forced_crash=False)),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v.update(financial_transactions=1)),
    ('WINDOWS_SIDECAR_SMOKE.json',lambda v:v.update(real_broker_authentication=True)),
    ('DESKTOP_NATIVE_E2E.json',lambda v:v.update(platform='linux')),
    ('DESKTOP_NATIVE_E2E.json',lambda v:v.update(chromium_no_sandbox_test_override=True)),
    ('WINDOWS_INSTALLED_E2E.json',lambda v:v.update(packaged=False)),
    ('WINDOWS_INSTALLED_E2E.json',lambda v:v.update(checks=[],passed=0)),
    ('WINDOWS_INSTALLER_ACCEPTANCE.json',lambda v:v.update(data_preservation_verified=False)),
    ('WINDOWS_INSTALLER_ACCEPTANCE.json',lambda v:v.update(preserved_database_sha256='0'*64)),
    ('WINDOWS_INSTALLER_ACCEPTANCE.json',lambda v:v.update(authenticode_status='HashMismatch')),
    ('WINDOWS_INSTALLER_ACCEPTANCE.json',lambda v:v.update(publisher_signed=True)),
    ('WINDOWS_DESKTOP_NPM_AUDIT.json',lambda v:v['metadata']['vulnerabilities'].update(critical=1)),
    ('WINDOWS_MOBILE_NPM_AUDIT.json',lambda v:v.update(vulnerabilities={'fixture':{'severity':'critical'}})),
])
def test_payload_rejects_unverified_native_security_or_financial_evidence(payload,name,mutate):
    root,checkout=payload;path=root/name;value=gate.read_json(path);mutate(value);write(path,value)
    with pytest.raises(ValueError):gate.verify_windows_payload(root,HEAD,checkout)


def test_installer_corruption_duplicate_evidence_and_source_mismatch_are_rejected(payload):
    root,checkout=payload
    original=(root/gate.INSTALLER).read_bytes()
    (root/gate.INSTALLER).write_bytes(original+b'tampered')
    with pytest.raises(ValueError,match='checksum'):gate.verify_windows_payload(root,HEAD,checkout)
    (root/gate.INSTALLER).write_bytes(original)
    (root/'nested').mkdir();(root/'nested/BUILD-MANIFEST.json').write_bytes((root/'BUILD-MANIFEST.json').read_bytes())
    with pytest.raises(ValueError,match='ambiguous'):gate.verify_windows_payload(root,HEAD,checkout)
    (root/'nested/BUILD-MANIFEST.json').unlink()
    (checkout/'vtcore/brokers.py').write_text('# edited after tested build')
    with pytest.raises(ValueError,match='differs from tested'):gate.verify_windows_payload(root,HEAD,checkout)


def test_matching_checkout_cannot_hide_uncommitted_runtime_from_source_zip(payload):
    root,checkout=payload
    git(checkout,'init');head=commit(checkout,'Fixture committed source')
    changed=checkout/'vtcore/runtime.py';changed.write_text('# uncommitted runtime fixture')
    manifest=gate.read_json(root/'BUILD-MANIFEST.json')
    manifest['source_inputs']['vtcore/runtime.py']=gate.file_sha(changed)
    write(root/'BUILD-MANIFEST.json',manifest)
    # Even if local files and the frozen source-input map agree, the final
    # source commit must contain those exact non-generated runtime bytes.
    with pytest.raises(ValueError,match='non-generated source differs'):
        gate.verify_windows_payload(root,HEAD,checkout,final_commit=head)


def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()


def commit(repo,message):
    git(repo,'add','.')
    git(repo,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m',message)
    return git(repo,'rev-parse','HEAD')


@pytest.fixture
def source_repo(tmp_path):
    repo=tmp_path/'git-fixture';repo.mkdir();git(repo,'init')
    for name in gate.SOURCE_REQUIRED:
        path=repo/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('Engineering-only source fixture: '+name+'\n')
    first=commit(repo,'Fixture application source')
    return repo,first


def source_zip(repo,head,path,extra=None):
    names=git(repo,'ls-tree','-r','--name-only',head).splitlines()
    files={name:subprocess.check_output(['git','-C',str(repo),'show',head+':'+name]) for name in names}
    manifest={'source_commit':head,'source_only':True,'private_runtime_data_included':False,
              'files':{name:gate.sha256(value) for name,value in files.items()}}
    with zipfile.ZipFile(path,'w') as archive:
        for name,value in files.items():archive.writestr('VILLAINTRADE/'+name,value)
        archive.writestr('VILLAINTRADE/FILES_SHA256.json',json.dumps(manifest))
        archive.writestr('VILLAINTRADE/SOURCE-COMMIT.txt',head+'\n')
        archive.writestr('VILLAINTRADE/SOURCE_EXPORT_NOTES.txt','Engineering fixture only')
        if extra:archive.writestr(*extra)
    return path


def test_source_archive_matches_exact_git_bytes_and_all_manifest_entries(source_repo,tmp_path):
    repo,head=source_repo;path=source_zip(repo,head,tmp_path/'source.zip')
    result=gate.verify_source(path,repo)
    assert result['source_commit']==head and result['files']==len(gate.SOURCE_REQUIRED)
    with zipfile.ZipFile(path,'a') as archive:archive.writestr('VILLAINTRADE/unmanifested.txt','fixture')
    with pytest.raises(ValueError,match='unmanifested'):gate.verify_source(path,repo)


@pytest.mark.parametrize('name',['../outside.txt','VILLAINTRADE/../../outside.txt','VILLAINTRADE\\outside.txt',
                                'VILLAINTRADE/FINAL_APP.PY'])
def test_source_archive_rejects_traversal_or_windows_case_ambiguity(source_repo,tmp_path,name):
    repo,head=source_repo;path=source_zip(repo,head,tmp_path/'source.zip',(name,'fixture'))
    with pytest.raises(ValueError):gate.verify_source(path,repo)


def test_private_source_file_is_rejected_even_if_manifest_and_git_agree(source_repo,tmp_path):
    repo,head=source_repo
    (repo/'master.key').write_text('NOT_A_REAL_KEY_ENGINEERING_FIXTURE')
    head=commit(repo,'Fixture private-path rejection')
    path=source_zip(repo,head,tmp_path/'source.zip')
    with pytest.raises(ValueError,match='private source'):gate.verify_source(path,repo)


@pytest.mark.parametrize('name', ['public/reference.mp4', 'public/REFERENCE.MOV',
                                'public/reference-frames/frame.png'])
def test_reference_media_is_rejected_even_if_manifest_and_git_agree(source_repo,tmp_path,name):
    repo,head=source_repo
    reference=repo/name;reference.parent.mkdir(parents=True,exist_ok=True)
    reference.write_text('REFERENCE_INPUT_FIXTURE_DO_NOT_DISTRIBUTE')
    head=commit(repo,'Fixture reference-input rejection')
    path=source_zip(repo,head,tmp_path/'source.zip')
    with pytest.raises(ValueError,match='Reference media'):gate.verify_source(path,repo)


def test_only_delivery_changes_can_postdate_tested_windows_and_mobile_commits(source_repo):
    repo,first=source_repo
    (repo/'docs').mkdir();(repo/'docs/FINAL.md').write_text('Fixture delivery notes')
    final=commit(repo,'Fixture documentation')
    assert gate.verify_source_compatibility(repo,first,final,first)['ios_source_unchanged']
    (repo/'apps/desktop/src/main.cjs').write_text('untested fixture desktop change')
    changed=commit(repo,'Fixture desktop change')
    with pytest.raises(ValueError,match='untested application changes'):
        gate.verify_source_compatibility(repo,first,changed,first)


def test_ios_older_build_cannot_cover_different_mobile_source(source_repo):
    repo,first=source_repo
    (repo/'apps/mobile/src/style.css').write_text('fixture changed mobile source')
    changed=commit(repo,'Fixture changed mobile source')
    with pytest.raises(ValueError,match='mobile/branding source differs'):
        gate.verify_source_compatibility(repo,changed,changed,first)



@pytest.mark.parametrize('name', ['public/assets/cinematic/penthouse-dusk.webp',
                                'public/assets/cinematic/future-scene.webp'])
def test_ios_older_build_cannot_cover_changed_shared_cinematic_asset(source_repo,name):
    repo,first=source_repo
    path=repo/name;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(b'changed canonical scene fixture')
    changed=commit(repo,'Fixture changed shared mobile scene')
    with pytest.raises(ValueError,match='mobile/branding source differs'):
        gate.verify_source_compatibility(repo,changed,changed,first)


def test_node_official_direct_junit_format_checks_actual_cases(tmp_path):
    path=tmp_path/'node.xml'
    path.write_text('<testsuites><testcase name="actual_node_test"/></testsuites>')
    assert gate.verify_junit(path,minimum=1,allow_direct_cases=True)['tests']==1
    with pytest.raises(ValueError):gate.verify_junit(path,minimum=1)


@pytest.mark.parametrize('content',['<failure/>','<error/>','<skipped/>'])
def test_node_direct_junit_refuses_failed_or_skipped_cases(tmp_path,content):
    path=tmp_path/'node.xml'
    path.write_text('<testsuites><testcase name="actual_node_test">'+content+'</testcase></testsuites>')
    with pytest.raises(ValueError):gate.verify_junit(path,minimum=1,allow_direct_cases=True)


@pytest.mark.parametrize('file,field',[('DESKTOP_NATIVE_E2E.json','metrics'),('WINDOWS_INSTALLED_E2E.json','metrics'),('WINDOWS_INSTALLER_ACCEPTANCE.json','shortcut_start_to_backend_ms'),('WINDOWS_INSTALLER_ACCEPTANCE.json','checks')])
def test_old_weaker_native_evidence_is_rejected(payload,file,field):
    root,checkout=payload
    value=gate.read_json(root/file);value.pop(field);write(root/file,value)
    with pytest.raises(ValueError):gate.verify_windows_payload(root,HEAD,checkout)


@pytest.mark.parametrize('section,field,value',[
 ('root','performed',False),('root','previous_installer_sha256','0'*64),('root','private_fixture_data_uploaded',True),
 ('old_application','source_commit','0'*40),('new_application','source_commit','0'*40),('new_application','passed',False),
 ('new_application','remembered_session_preserved',False),('new_application','graceful_shutdown_verified',False),('new_application','backend_process_exited',False),('old_application','live_execution_disabled',False),('old_application','remembered_credential_saved',False),
 ('before_launch','byte_preservation_before_launch',False),('recovered','encrypted_fixture_decrypted',False),('recovered','master_key_sha256','0'*64),
 ('recovered','backend_preferences_preserved',False),('recovered','preserved_preference_keys',['watchlist']),
])
def test_previous_version_upgrade_cannot_be_claimed_from_incomplete_evidence(payload,section,field,value):
    root,checkout=payload;report=gate.read_json(root/'WINDOWS_INSTALLER_ACCEPTANCE.json')
    target=report['version_upgrade'] if section=='root' else report['version_upgrade'][section]
    target[field]=value;write(root/'WINDOWS_INSTALLER_ACCEPTANCE.json',report)
    with pytest.raises(ValueError):gate.verify_windows_payload(root,HEAD,checkout)
