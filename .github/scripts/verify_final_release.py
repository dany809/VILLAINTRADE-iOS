"""Read-only release gate for authenticated CI metadata and downloaded artifacts.

This does not run a build, initialize MT5, authenticate providers, publish files,
or alter an application/data directory. The caller must obtain run/job metadata
and artifacts through the authenticated GitHub API; local JSON alone is not an
independent attestation that GitHub produced it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile

INSTALLER = 'VILLAINTRADE-FINAL-Setup.exe'
RELEASE_INPUT_POLICY = json.loads((Path(__file__).resolve().parents[2] / 'packaging/release-input-policy.json').read_text())
SHA = re.compile(r'[0-9a-f]{64}')
COMMIT = re.compile(r'[0-9a-f]{40}')
SOURCE_REQUIRED = {'backend_host.py','final_app.py','vtcore/runtime.py','vtcore/brokers.py',
    'vtcore/security.py','vtcore/execution.py','vtcore/paper.py','vtcore/agents.py','vtcore/research19.py',
    'research30/core.py','research30_resilient/service.py','warroom/engine.py',
    'public/final.html','public/assets/v11-worlds.js','apps/desktop/src/main.cjs',
    'apps/desktop/package.json','apps/mobile/package.json','apps/mobile/package-lock.json',
    'apps/mobile/ios/App/App.xcodeproj/project.pbxproj','apps/mobile/src/style.css',
    'scripts/Build-Windows.ps1','scripts/build-backend.py','requirements-final.txt','packaging/release-input-policy.json',
    'tests/test_backend_host.py','tests/test_final_strategy.py','tests/test_ecosystem_api.py'}
WINDOWS_STEPS = (
    'Install pinned backend and official Windows MT5 SDK',
    'Build and test dedicated mobile web assets for bundled preview',
    'Terminal indicator regression tests',
    'Backend regression suite', 'Audit complete mobile dependency graph',
    'Freeze Windows backend', 'Exercise actual frozen Windows backend and restart',
    'Desktop shell regression tests', 'Audit complete desktop dependency graph',
    'Native desktop window and managed backend acceptance', 'Package NSIS installer',
    'Record package checksums and build dependencies',
    'Fetch previous verified installer for upgrade acceptance',
    'Install, launch, reinstall and uninstall actual NSIS artifact with isolated data',
)
IOS_STEPS = {
    'simulator': ('Web unit tests', 'Build native simulator app',
                  'Run native origin-policy XCTest', 'Collect unsigned simulator application'),
    'Build unsigned arm64 iPhone IPA for owner signing': (
        'Build and verify updated web assets', 'Build unsigned device binary (not simulator)',
        'Validate iPhone binary and package unsigned IPA'),
}


def require(condition, message):
    if not condition: raise ValueError(message)


def sha256(value): return hashlib.sha256(value).hexdigest()


def file_sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_json(path):
    require(Path(path).stat().st_size <= 16*1024*1024, 'Oversized verification JSON')
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def safe_relative(name):
    return (isinstance(name,str) and bool(name) and '\\' not in name
            and not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts
            and ':' not in name and '\x00' not in name)


def reference_media_path(name):
    p=PurePosixPath(name)
    return (p.suffix.lower() in RELEASE_INPUT_POLICY['excluded_media_suffixes'] or
            any(part.lower() in {d.lower() for d in RELEASE_INPUT_POLICY['excluded_reference_directories']} for part in p.parts))


def private_source_path(name):
    p=PurePosixPath(name);parts={part.lower() for part in p.parts};filename=p.name.lower()
    return (bool(parts & {'data','data-final','.security','desktop_backups','upgrade_backups',
                         'node_modules','xcuserdata','.git','deriveddata'})
            or filename in {'master.key','remote-access.json','caddyfile.tailnet','desktop-settings.json',
                            'credentials.json','session.json','remembered-session.json'}
            or filename.startswith('remembered-device-')
            or (filename.startswith('.env') and not filename.endswith('.example'))
            or p.suffix.lower() in {'.sqlite','.sqlite3','.db','.key','.p8','.p12','.pfx','.pem',
                                   '.cer','.crt','.mobileprovision','.provisionprofile'}
            or filename.endswith(('-wal','-shm')))


def unique(root, name):
    root=Path(root).resolve()
    paths=[p for p in root.rglob(name) if p.is_file()]
    require(len(paths)==1, 'Missing or ambiguous artifact: '+name)
    path=paths[0]
    require(not path.is_symlink() and root in path.resolve().parents, 'Unsafe artifact path')
    return path


def git(root,*args):
    result=subprocess.run(['git','-C',str(root),*args],capture_output=True)
    require(result.returncode==0, 'Cannot verify Git source: '+args[0])
    return result.stdout


def verify_run(run, jobs, repository, workflow, required_jobs):
    require(run.get('status')=='completed' and run.get('conclusion')=='success', 'Workflow did not complete successfully')
    require(run.get('path')==workflow, 'Unexpected workflow path')
    require(type(run.get('id')) is int and run['id']>0, 'Invalid workflow run ID')
    require(COMMIT.fullmatch(run.get('head_sha','')), 'Invalid workflow source commit')
    for key in ('repository','head_repository'):
        require(run.get(key,{}).get('full_name')==repository and run[key].get('private') is True,
                'Run must originate in the expected private repository')
    require(isinstance(jobs.get('jobs'),list), 'Missing GitHub job metadata')
    for name,(runner,required_steps) in required_jobs.items():
        found=[j for j in jobs['jobs'] if j.get('name')==name]
        require(len(found)==1, 'Missing or ambiguous actual runner job: '+name)
        job=found[0]
        require(job.get('run_id')==run['id'] and job.get('status')=='completed'
                and job.get('conclusion')=='success', 'Required native job was not successful: '+name)
        allowed_runners=('macos-15','macos-15-intel') if runner=='macos-15' else (runner,)
        require(any(label in job.get('labels',[]) for label in allowed_runners), 'Wrong native runner platform: '+name)
        for step_name in required_steps:
            steps=[s for s in job.get('steps',[]) if s.get('name')==step_name]
            require(len(steps)==1 and steps[0].get('status')=='completed'
                    and steps[0].get('conclusion')=='success', 'Required build/test step did not succeed: '+step_name)
    return run['head_sha']


def backend_summary_from_log(path):
    """Corroborate pytest's compacted subtests with the authenticated job log.

    pytest 9.1 counts successful unittest.subTest calls in testsuite.tests but
    emits only their parent testcase. The XML alone cannot explain that excess.
    The publisher fetches this log from the verified Windows job; no log content
    is copied into the public report, only the validated numeric summary.
    """
    require(Path(path).stat().st_size <= 32*1024*1024, 'Oversized Windows job log')
    lines=[]
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        line=re.sub(r'\x1b\[[0-9;]*m', '', line)
        lines.append(re.sub(r'^\d{4}-\d{2}-\d{2}T\S+\s+', '', line).strip())
    marker=('##[group]Run python -m pytest -q tests research30/tests warroom/tests '
            'research30_resilient/tests --junitxml=windows-backend-tests.xml')
    # Direct same-runner publication retains pytest stdout with Tee-Object.
    # Both exact commands run the identical full regression suite; arbitrary
    # wrappers or other commands are still rejected by this job-log parser.
    markers={marker, marker+' | Tee-Object -FilePath windows-backend-output.txt'}
    starts=[i for i,line in enumerate(lines) if line in markers]
    require(len(starts)==1, 'Missing or ambiguous backend regression job-log step')
    start=starts[0]+1
    end=next((i for i in range(start,len(lines)) if lines[i].startswith('##[group]Run ')),len(lines))
    summaries=[]
    for line in lines[start:end]:
        match=re.fullmatch(r'(\d+ passed(?:, \d+ (?:warnings?|subtests passed))*) in \d+(?:\.\d+)?s(?: \([^\r\n]+\))?',line)
        if not match:continue
        counts={}
        for part in match[1].split(', '):
            count,name=part.split(' ',1)
            name='warnings' if name in ('warning','warnings') else name
            require(name not in counts, 'Repeated backend summary counter')
            counts[name]=int(count)
        summaries.append({'tests':counts['passed'],'subtests_passed':counts.get('subtests passed',0)})
    require(len(summaries)==1, 'Missing or ambiguous passing backend regression summary')
    return summaries[0]


def verify_junit(path, minimum=772, allow_direct_cases=False, backend_summary=None):
    raw=Path(path).read_bytes()
    require(b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(), 'JUnit DTD/entity not allowed')
    root=ET.fromstring(raw)
    suites=[s for s in root.iter('testsuite') if not list(s.iterfind('testsuite'))]
    if not suites and allow_direct_cases:
        # Node22's official JUnit reporter writes direct testcase children,
        # without synthetic testsuite totals. Inspect every actual case.
        cases=list(root)
        require(root.tag=='testsuites' and len(cases)>=minimum and all(c.tag=='testcase' and c.get('name') for c in cases), 'Invalid direct JUnit cases')
        require(not any(c.tag in ('failure','error','skipped') for case in cases for c in case), 'Unit failure/error/skip blocks release')
        return {'tests':len(cases),'failures':0,'errors':0,'skipped':0}
    require(bool(suites), 'No backend JUnit suites')
    summary={k:sum(int(s.attrib[k]) for s in suites) for k in ('tests','failures','errors','skipped')}
    cases=list(root.iter('testcase'))
    # Count actual parent cases for the required regression minimum. Subtests
    # must never inflate that floor, and unexplained mismatches still fail.
    require(len(cases)>=minimum, 'Backend test count is missing or inconsistent')
    require(all(summary[k]==0 for k in ('failures','errors','skipped')), 'Backend failure/error/skip blocks release')
    require(not any(c.tag in ('failure','error','skipped') for case in cases for c in case.iter()), 'Hidden failed/skipped backend case')
    if backend_summary is not None:
        require(type(backend_summary.get('tests')) is int and backend_summary['tests']==len(cases)
                and type(backend_summary.get('subtests_passed')) is int and backend_summary['subtests_passed']>=0,
                'Backend job-log parent/subtest count disagrees with JUnit')
        require(len(suites)==1 and suites[0].get('name')=='pytest'
                and summary['tests']==len(cases)+backend_summary['subtests_passed'],
                'Backend aggregate is not the verified pytest parent/subtest total')
        if backend_summary['subtests_passed']:
            summary['reported_tests']=summary['tests']
            summary['tests']=len(cases)
            summary['subtests_passed']=backend_summary['subtests_passed']
    else:
        require(len(cases)==summary['tests'], 'Backend test count is missing or inconsistent')
    return summary


def verify_checksum(path, checksum):
    lines=[s.strip() for s in Path(checksum).read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    match=re.fullmatch(r'([0-9a-fA-F]{64})[ \t]+\*?'+re.escape(Path(path).name),lines[0]) if len(lines)==1 else None
    require(match and match[1].lower()==file_sha(path), 'Artifact checksum mismatch: '+Path(path).name)


def verify_native(report, *, installed):
    require(report.get('platform')=='win32' and report.get('native_windows_verified') is True
            and report.get('packaged') is installed, 'Native report is not the actual requested Windows app')
    require(report.get('user_data_isolated') is True and report.get('chromium_no_sandbox_test_override') is False,
            'Native Windows isolation or sandbox not verified')
    require(type(report.get('passed')) is int and report['passed']>0
            and report.get('passed')==len(report.get('checks',[])) and report.get('page_errors')==[],
            'Native checks failed or inconsistent')
    require(report.get('provider_credentials_used') is False, 'Native acceptance used real provider credentials')
    for name in ('villaintrade.sqlite','master.key'):
        require(SHA.fullmatch(report.get('backend_files_sha256',{}).get(name,'')), 'Missing preserved native fixture hash')
    require(report.get('version')=='21.2.0' and report.get('metrics',{}).get('crash_recovery_instance_changed') is True, 'Native version or proven crash identity missing')
    required=('Actual native port setting rejects an occupied port', 'Actual Windows safeStorage/DPAPI encrypts', 'A real Windows application restart restores',
              'Explicit native logout revokes/removes', 'An actual backend process crash recovers')
    require(all(any(check.startswith(prefix) for check in report['checks']) for prefix in required),
            'Native secure-session/crash recovery acceptance missing')


def verify_windows_payload(root, windows_commit, checkout, minimum=1655, final_commit=None, backend_summary=None):
    root=Path(root)
    exes=[p for p in root.rglob('*') if p.is_file() and p.suffix.lower()=='.exe']
    require(len(exes)==1 and exes[0].name==INSTALLER, 'Expected exactly one final Windows installer')
    installer=unique(root,INSTALLER)
    with installer.open('rb') as binary:
        header=binary.read(64)
        require(len(header)==64 and header[:2]==b'MZ', 'Installer is not a native executable')
        offset=struct.unpack('<I',header[60:64])[0]
        require(64<=offset<=installer.stat().st_size-4, 'Invalid native PE offset')
        binary.seek(offset)
        require(binary.read(4)==b'PE\0\0', 'Installer has no Windows PE signature')
    verify_checksum(installer,unique(root,'SHA256SUMS.txt'))
    junit=verify_junit(unique(root,'windows-backend-tests.xml'),minimum,backend_summary=backend_summary)
    manifests={name:read_json(unique(root,name)) for name in (
        'BUILD-MANIFEST.json','WINDOWS_SIDECAR_SMOKE.json','DESKTOP_NATIVE_E2E.json',
        'WINDOWS_INSTALLED_E2E.json','WINDOWS_INSTALLER_ACCEPTANCE.json')}
    build=manifests['BUILD-MANIFEST.json'];identity=build.get('build_identity',{})
    require(identity.get('application_version')=='21.2.0', 'Unexpected application version')
    require(build.get('platform')=='Windows' and build.get('windows_compiled') is True
            and build.get('source_unchanged_during_build') is True, 'Actual stable Windows freeze was not verified')
    require(identity.get('source_commit')==windows_commit, 'Frozen backend commit differs from successful Windows run')
    inputs=build.get('source_inputs')
    require(isinstance(inputs,dict) and {'backend_host.py','final_app.py','vtcore/runtime.py','vtcore/brokers.py'}<=inputs.keys(),
            'Frozen backend source inputs missing')
    for name,digest in inputs.items():
        require(safe_relative(name) and SHA.fullmatch(digest), 'Invalid frozen source input')
        path=Path(checkout)/name
        require(path.is_file() and not path.is_symlink() and Path(checkout).resolve() in path.resolve().parents and file_sha(path)==digest,
                'Final checkout differs from tested frozen source: '+name)
        if final_commit is not None and not name.startswith('apps/mobile/dist/'):
            require(sha256(git(checkout,'show',final_commit+':'+name))==digest,
                    'Frozen non-generated source differs from the final Git commit: '+name)
    tree=sha256(json.dumps(inputs,sort_keys=True,separators=(',',':')).encode())
    require(identity.get('source_tree_sha256')==tree, 'Backend input manifest hash mismatch')
    basis={k:identity[k] for k in ('application_version','source_commit','source_tree_sha256')}
    require(identity.get('build_id')==sha256(json.dumps(basis,sort_keys=True,separators=(',',':')).encode())[:24],
            'Backend build identity checksum mismatch')
    require(SHA.fullmatch(build.get('files',{}).get('villaintrade-backend.exe','')), 'Frozen executable hash missing')
    sidecar=manifests['WINDOWS_SIDECAR_SMOKE.json']
    require(sidecar.get('passed') is True and sidecar.get('build_identity')==identity
            and sidecar.get('verified_backup_after_restart') is True
            and sidecar.get('crash_recovery_verified') is True, 'Frozen restart/crash/build evidence incomplete')
    require(str(sidecar.get('binary','')).lower().endswith('.exe'), 'Frozen executable was not Windows')
    sdk=sidecar.get('native_sdk',{})
    require(sdk.get('module_available') is True and sdk.get('code')=='MT5_NATIVE_IMPORT_OK'
            and sdk.get('sdk_version')=='5.0.6231' and sdk.get('terminal_initialized') is False
            and sdk.get('account_queried') is False and sdk.get('frozen') is True
            and sdk.get('platform')=='Windows' and sdk.get('python_architecture_bits')==64
            and type(sdk.get('financial_transactions')) is int and sdk['financial_transactions']==0,
            'Official MT5 native import inside frozen backend not verified')
    cycles=[c for c in sidecar.get('checks',[]) if 'cycle' in c]
    require(len(cycles)==3 and {c['cycle'] for c in cycles}=={1,2,3}, 'Frozen lifecycle requires three real process cycles')
    for cycle in cycles:
        require(all(cycle.get(k) is True for k in ('booted','instance_verified','build_identity_verified',
            'duplicate_database_owner_rejected','incorrect_shutdown_rejected','live_execution_disabled','matching_key_preserved'))
            and cycle.get('original_study_created') is False, 'Frozen lifecycle/isolation check missing')
        require(cycle.get('forced_crash') is (cycle['cycle']==2)
                and cycle.get('graceful_shutdown') is (cycle['cycle']!=2), 'Crash/graceful cycle mismatch')
    require(any(c.get('backend_stopped_serving') is True and c.get('passed') is True for c in sidecar['checks']),
            'Frozen parent-exit check missing')
    for name,report in manifests.items():
        if name=='BUILD-MANIFEST.json':continue
        require(type(report.get('financial_transactions')) is int and report['financial_transactions']==0,
                'Financial transaction evidence is not zero: '+name)
    for name in ('WINDOWS_SIDECAR_SMOKE.json','WINDOWS_INSTALLER_ACCEPTANCE.json'):
        require(manifests[name].get('real_broker_authentication') is False
                and manifests[name].get('private_model_credentials_used') is False, 'Unexpected real-provider acceptance credentials')
    verify_native(manifests['DESKTOP_NATIVE_E2E.json'],installed=False)
    installed=manifests['WINDOWS_INSTALLED_E2E.json'];verify_native(installed,installed=True)
    acceptance=manifests['WINDOWS_INSTALLER_ACCEPTANCE.json']
    require(all(acceptance.get(k) is True for k in ('passed','isolated_runner','windows_installer_verified','data_preservation_verified'))
            and type(acceptance.get('preexisting_installations_found')) is int and acceptance['preexisting_installations_found']==0,
            'Actual install/reinstall/uninstall data preservation not verified')
    require(SHA.fullmatch(installed.get('journal_fixture_sha256',''))
            and acceptance.get('preserved_database_sha256')==installed['backend_files_sha256']['villaintrade.sqlite']
            and acceptance.get('journal_fixture_sha256')==installed.get('journal_fixture_sha256'), 'Installed preservation hashes disagree')
    require(acceptance.get('authenticode_status') in ('Valid','NotSigned')
            and acceptance.get('publisher_signed') is (acceptance['authenticode_status']=='Valid'), 'Invalid installer signing evidence')
    require(type(acceptance.get('shortcut_start_to_backend_ms')) in (int,float) and acceptance['shortcut_start_to_backend_ms']>0,
            'Actual installed shortcut startup timing missing')
    for prefix in ('Actual installer shortcut starts its window', 'Closing the shortcut-launched window leaves no orphaned'):
        require(any(check.startswith(prefix) for check in acceptance.get('checks',[])), 'Installed shortcut/orphan acceptance missing')
    upgrade=acceptance.get('version_upgrade',{})
    require(upgrade.get('performed') is True and upgrade.get('from_version')=='20.0.0' and upgrade.get('to_version')=='21.2.0'
            and upgrade.get('previous_installer_sha256')=='42c6761c22a525b5f1f8834fa495fca55e40b2d175989fa1839c317c69037092'
            and upgrade.get('private_fixture_data_uploaded') is False, 'Actual previous-version upgrade is not verified')
    for key,version,commit in (('old_application','20.0.0','3bb38979b3213430f6accdc2f721f0bcdf250974'),('new_application','21.2.0',windows_commit)):
        report=upgrade.get(key,{})
        require(all(report.get(k) is True for k in ('passed','packaged','real_windows','original_journal_verified','remembered_credential_saved','private_workspace','graceful_shutdown_verified','backend_process_exited','live_execution_disabled'))
                and report.get('remembered_session_preserved') is (key=='new_application')
                and report.get('application_version')==version and report.get('source_commit')==commit
                and report.get('page_errors')==[] and report.get('provider_credentials_used') is False
                and type(report.get('financial_transactions')) is int and report['financial_transactions']==0,
                'Installed old/new upgrade application proof missing: '+key)
    require(upgrade['new_application'].get('build_identity')==identity, 'Upgraded backend differs from tested frozen identity')
    before=upgrade.get('before_launch',{});recovered=upgrade.get('recovered',{})
    require(before.get('passed') is True and before.get('byte_preservation_before_launch') is True
            and recovered.get('passed') is True and recovered.get('encrypted_fixture_decrypted') is True
            and recovered.get('synthetic_research_only') is True, 'Upgrade workspace preservation was not verified')
    require(recovered.get('backend_preferences_preserved') is True
            and recovered.get('preserved_preference_keys')==['research19_path','watchlist'],
            'Upgrade lost or did not verify original backend preferences')
    for key in ('original_database_sha256','master_key_sha256','research30_sha256'):
        require(SHA.fullmatch(before.get(key,'')) and recovered.get(key)==before[key], 'Upgrade preservation digest mismatch: '+key)
    audits={}
    for name in ('WINDOWS_MOBILE_NPM_AUDIT.json','WINDOWS_DESKTOP_NPM_AUDIT.json'):
        audit=read_json(unique(root,name));counts=audit.get('metadata',{}).get('vulnerabilities',{})
        require(counts and all(type(counts.get(k)) is int and counts[k]==0 for k in ('info','low','moderate','high','critical','total')),
                'Dependency audit has advisories or is incomplete: '+name)
        require(audit.get('vulnerabilities')=={}, 'Dependency audit findings disagree with zero totals')
        audits[name]=counts
    return {'installer':installer.name,'installer_sha256':file_sha(installer),'installer_bytes':installer.stat().st_size,
            'backend':junit,'desktop_tests':verify_junit(unique(root,'desktop-unit-tests.xml'),minimum=50,allow_direct_cases=True),
            'mobile_tests':verify_junit(unique(root,'mobile-unit-tests.xml'),minimum=111),'build_identity':identity,'authenticode_status':acceptance['authenticode_status'],
            'native_sdk':sdk,'npm_audits':audits,'version_upgrade':upgrade,'financial_transactions':0}


def verify_source(archive, checkout):
    archive=Path(archive)
    require(archive.stat().st_size<=128*1024*1024, 'Source archive unexpectedly large')
    with zipfile.ZipFile(archive) as source:
        names=source.namelist()
        require(len(names)==len(set(names)) and len(names)==len({s.casefold() for s in names}), 'Duplicate/ambiguous source ZIP paths')
        require(all(s.startswith('VILLAINTRADE/') and safe_relative(s) for s in names), 'Unsafe source archive path')
        require(not any(stat.S_ISLNK(i.external_attr>>16) for i in source.infolist()), 'Source archive symlink not allowed')
        require(sum(i.file_size for i in source.infolist())<=256*1024*1024, 'Expanded source archive unexpectedly large')
        require(source.testzip() is None, 'Source ZIP CRC failure')
        manifest=json.loads(source.read('VILLAINTRADE/FILES_SHA256.json'))
        commit=manifest.get('source_commit','')
        require(COMMIT.fullmatch(commit) and source.read('VILLAINTRADE/SOURCE-COMMIT.txt').decode().strip()==commit,
                'Source archive commit is missing or inconsistent')
        require(manifest.get('source_only') is True and manifest.get('private_runtime_data_included') is False, 'Source archive is not clean source')
        files=manifest.get('files',{})
        require(isinstance(files,dict) and SOURCE_REQUIRED<=files.keys(), 'Essential source files missing')
        expected={'VILLAINTRADE/'+n for n in files}|{'VILLAINTRADE/FILES_SHA256.json',
            'VILLAINTRADE/SOURCE-COMMIT.txt','VILLAINTRADE/SOURCE_EXPORT_NOTES.txt'}
        require(set(names)==expected, 'Source ZIP contains unmanifested or missing files')
        for name,digest in files.items():
            require(safe_relative(name) and not private_source_path(name) and SHA.fullmatch(digest), 'Invalid or private source manifest entry')
            require(not reference_media_path(name), 'Reference media is forbidden in source release')
            value=source.read('VILLAINTRADE/'+name)
            require(sha256(value)==digest and git(checkout,'show',commit+':'+name)==value, 'Source ZIP differs from committed Git bytes: '+name)
    return {'source_commit':commit,'archive':archive.name,'sha256':file_sha(archive),'bytes':archive.stat().st_size,'files':len(files)}


def verify_source_compatibility(checkout, windows_commit, final_commit, ios_commit):
    changes=git(checkout,'diff','--name-only',windows_commit,final_commit).decode().splitlines()
    permitted=lambda name: name.startswith(('docs/','.github/scripts/')) or bool(re.fullmatch(r'\.github/workflows/publish-[^/]+\.ya?ml',name))
    require(all(permitted(name) for name in changes), 'Final source contains untested application changes after Windows build')
    changed_ios=git(checkout,'diff','--name-only',ios_commit,final_commit,'--','apps/mobile','assets/branding','public/assets/plotly-vt.bundle.min.js','public/assets/cinematic').decode().splitlines()
    require(not changed_ios, 'Final mobile/branding source differs from the successful iOS build')
    return {'windows_runtime_unchanged':True,'ios_source_unchanged':True,'post_build_delivery_only_paths':changes}


def verify(args):
    windows=read_json(args.windows_run);ios=read_json(args.ios_run)
    windows_commit=verify_run(windows,read_json(args.windows_jobs),args.repository,'.github/workflows/windows.yml',
                              {'windows':('windows-latest',WINDOWS_STEPS)})
    ios_commit=verify_run(ios,read_json(args.ios_jobs),args.repository,'.github/workflows/ios.yml',
                          {name:('macos-15',steps) for name,steps in IOS_STEPS.items()})
    source=verify_source(args.source_zip,args.git_root)
    compatibility=verify_source_compatibility(args.git_root,windows_commit,source['source_commit'],ios_commit)
    backend_log=getattr(args,'windows_backend_log',None)
    backend_summary=backend_summary_from_log(backend_log) if backend_log else None
    payload=verify_windows_payload(args.windows_artifacts,windows_commit,args.git_root,args.minimum_backend_tests,
                                   final_commit=source['source_commit'],backend_summary=backend_summary)
    return {'verified':True,'repository':args.repository,'source':source,'windows':payload,
            'windows_run_id':windows['id'],'windows_source_commit':windows_commit,
            'ios_run_id':ios['id'],'ios_source_commit':ios_commit,'compatibility':compatibility,
            'external_provider_authentication_verified':False,'physical_windows_hfm_verified':False,
            'physical_iphone_verified':False,'strategy_profitability_established':False,
            'limitations':['Caller must fetch run/job metadata and artifacts through the authenticated GitHub API.',
                'Native CI fixture acceptance does not verify the owner\'s HFM terminal or live AI/wallet credentials.',
                'An unsigned iPhone app still requires owner-controlled signing and physical-device acceptance.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('windows-run','windows-jobs','windows-artifacts','ios-run','ios-jobs','source-zip','git-root'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--repository',default='dany809/VILLAINTRADE-iOS')
    parser.add_argument('--windows-backend-log',type=Path)
    parser.add_argument('--minimum-backend-tests',type=int,default=1655)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    require(args.minimum_backend_tests>=1655, 'Release gate cannot lower the required backend test count')
    report=verify(args)
    encoded=json.dumps(report,indent=2)+'\n'
    if args.output:args.output.write_text(encoded,encoding='utf-8')
    print(encoded,end='')


if __name__=='__main__':main()
