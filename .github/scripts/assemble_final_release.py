"""Assemble verified CI artifacts without rebuilding or changing their bytes."""
from __future__ import annotations
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import plistlib
import re
import shutil
import subprocess
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[2]
_policy_spec=importlib.util.spec_from_file_location('combined_source_policy', ROOT/'scripts/package_final_source.py')
_policy=importlib.util.module_from_spec(_policy_spec);_policy_spec.loader.exec_module(_policy)


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def validate_ipa(path, report_path):
    path=Path(path);report=json.loads(Path(report_path).read_text())
    if not (report.get('platform')=='iPhoneOS device' and report.get('architecture')=='arm64'
            and report.get('signed') is False and report.get('ready_to_install_without_signing') is False
            and report.get('sha256')==digest(path) and report.get('bytes')==path.stat().st_size):
        raise ValueError('The iPhone build report is missing or disagrees with the actual unsigned IPA')
    spec=importlib.util.spec_from_file_location('device_ipa_gate',ROOT/'apps/mobile/scripts/package-device-ipa.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if (len(names)!=len(set(names)) or sum(i.file_size for i in archive.infolist())>256*1024*1024
                or any(PurePosixPath(n).is_absolute() or '..' in PurePosixPath(n).parts or '\\' in n for n in names)
                or archive.testzip() is not None):raise ValueError('Invalid IPA archive')
        forbidden={'.p8','.p12','.pfx','.pem','.key','.cer','.cert','.mobileprovision','.provisionprofile'}
        if any(_policy.private_path(n) or PurePosixPath(n).suffix.lower() in forbidden or '_CodeSignature' in PurePosixPath(n).parts for n in names):
            raise ValueError('An unsigned release cannot contain signing material or credentials')
        plists=[n for n in names if n.startswith('Payload/') and len(PurePosixPath(n).parts)==3 and n.endswith('/Info.plist')]
        if len(plists)!=1:raise ValueError('Expected exactly one main iPhone application')
        info=plistlib.loads(archive.read(plists[0]));binary=info.get('CFBundleExecutable','')
        if (info.get('DTPlatformName')!='iphoneos' or info.get('CFBundleSupportedPlatforms')!=['iPhoneOS']
                or not isinstance(binary,str) or not binary or PurePosixPath(binary).name!=binary
                or info.get('CFBundleIdentifier')!=report.get('bundle_id')):
            raise ValueError('Expected a compiled iPhone device application')
        if any(key in report and report[key] != info.get(field) for key, field in
               (('app_version', 'CFBundleShortVersionString'), ('build_number', 'CFBundleVersion'))):
            raise ValueError('IPA version report disagrees with its actual native metadata')
        data=archive.read(str(PurePosixPath(plists[0]).parent/binary))
        with tempfile.TemporaryDirectory(prefix='vt-ipa-binary-check-') as temp:
            executable=Path(temp)/'App';executable.write_bytes(data);module.device_executable(executable)
    return report


def unique(root,name):
    files=[p for p in Path(root).rglob(name) if p.is_file()]
    if len(files)!=1:raise ValueError('Expected one artifact: '+name)
    return files[0]


def release_version(checkout, windows, ipa_report):
    versions = [json.loads((Path(checkout) / 'apps' / app / 'package.json').read_text())['version']
                for app in ('desktop', 'mobile')]
    versions += [windows.get('build_identity', {}).get('application_version'), ipa_report.get('app_version')]
    if not all(isinstance(version, str) and re.fullmatch(r'\d+\.\d+\.\d+', version) for version in versions) or len(set(versions)) != 1:
        raise ValueError('Combined release desktop, mobile and native artifact versions differ')
    return versions[0]


def main():
    release=ROOT/'release';verification=json.loads((release/'VERIFIED-ENGINEERING-REPORT.json').read_text())
    if verification.get('verified') is not True:raise ValueError('Native release verification has not passed')
    windows=verification['windows'];installer=unique(release/'evidence/windows','VILLAINTRADE-FINAL-Setup.exe')
    if digest(installer)!=windows['installer_sha256']:raise ValueError('Installer changed after verification')
    shutil.copy2(installer,release/installer.name)
    ipa=unique(release/'evidence/ios','VILLAINTRADE-iOS-UNSIGNED.ipa')
    ipa_report=validate_ipa(ipa,unique(release/'evidence/ios','VILLAINTRADE-iOS-UNSIGNED.ipa.json'))
    version = release_version(ROOT, windows, ipa_report)
    spec = importlib.util.spec_from_file_location('combined_windows_scope', ROOT / '.github/scripts/assemble_windows_release.py')
    scope = importlib.util.module_from_spec(spec); spec.loader.exec_module(scope)
    native = json.loads(unique(release / 'evidence/windows', 'DESKTOP_NATIVE_E2E.json').read_text())
    installed = json.loads(unique(release / 'evidence/windows', 'WINDOWS_INSTALLED_E2E.json').read_text())
    verification['release_ui_acceptance'] = scope.verify_ui_scope(native, installed)
    scope.verify_ui_source(release / 'VILLAINTRADE-FINAL-SOURCE.zip')
    verification['application_version'] = version
    shutil.copy2(ipa,release/ipa.name)
    verification['ios_device_artifact']={**ipa_report,'binary_rechecked':True,'physical_device_verified':False}
    (release/'VERIFIED-ENGINEERING-REPORT.json').write_text(json.dumps(verification,indent=2)+'\n')
    baseline = 'a676cc9e445eecbe3b0a0a66dde57c65f0fdfd86'
    files=subprocess.check_output(['git','diff','--name-only',baseline,verification['source']['source_commit']],cwd=ROOT,text=True).splitlines()
    (release/'FILES-MODIFIED.txt').write_text('\n'.join(files)+'\n')
    windows_url=f"https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/{verification['windows_run_id']}"
    ios_url=f"https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/{verification['ios_run_id']}"
    report=f'''# VILLAINTRADE {version} — verified combined CI artifacts

Windows build: {windows_url}. iOS build: {ios_url}.

Runtime commit: `{verification['windows_source_commit']}`. Source commit: `{verification['source']['source_commit']}`. iOS commit: `{verification['ios_source_commit']}`. Frozen backend identity: `{windows['build_identity']['build_id']}`.

This combined delivery reuses only the successful native runs identified above. The verifier checks each required job and test step, frozen source hashes, source compatibility, artifact checksums, zero skipped/failed backend tests and all current native UI acceptance requirements. If native source commits differ, the source-compatibility gate requires byte-identical mobile/branding inputs and permits only reviewed delivery/documentation changes after the Windows build. No particular prior iOS run is presumed reusable.

| Verification | Evidence | Result |
|---|---|---|
| Backend | Actual Windows runner, isolated fixtures | {windows['backend']['tests']} parent tests; {windows['backend'].get('subtests_passed',0)} subtests; zero failures/errors/skips |
| Desktop / mobile web | Actual Windows runner JUnit | {windows['desktop_tests']['tests']} / {windows['mobile_tests']['tests']} passed |
| Frozen backend | Actual executable, official MT5 SDK import, restart/crash, writer lock | Passed |
| Desktop UI | Real development and installed Electron windows, controlled provider fixtures | {native['passed']} / {installed['passed']} checks passed |
| Installer | Native clean install, 20.0.0 to {version} upgrade, reinstall/uninstall | Fixture database/key/research/session retained |
| iPhone | Actual macOS simulator build, native XCTest and arm64 iPhoneOS compilation | Passed; unsigned IPA requires owner signing |
| Dependencies | Complete desktop/mobile npm audits | Zero vulnerabilities |
| Windows publisher signature | Actual installer inspection | {windows['authenticode_status']} |
| Owner account/provider/device verification | Not performed by these CI fixtures | Pending |
| Financial transactions | No real-money submission | Zero |

## Implemented scope

The chart, Council, Strategy Lab and Signals share the exact instrument/timeframe. Strategy drafts remain unsaved until explicitly applied, and historical testing retains its subject and separate held-out results. Broker execution history replaces active simulated controls; archived paper tables, Research30 dates and historical observations are preserved without relabeling them as live results.

Signal Scout and all six council roles must record genuine model approvals against shared evidence. Deterministic strategy, timestamp, exposure and broker-cost checks remain authoritative. Published live-research signals have execution disabled. Chart inspection is read-only and preserves candles, drawings, scale preferences and studies. Current-account, exact-symbol and provider boundaries exclude unrelated positions. Scoped scanner diagnostics preserve readable summaries and exact records.

Desktop live Start requires fresh password/2FA, a current server-bound readiness revision and explicit consent for one instrument/timeframe. It allows at most one order attempt within five minutes of authentication, with fresh seven-role approval and risk validation. Stop invalidates queued Start requests and blocks new submissions without liquidating positions or undoing an in-flight request. Expiration, restart, logout and account/settings changes cannot silently resume execution. Mobile can observe and Stop but cannot Start or order.

Current MT5 and OANDA adapters lack verified account-specific commission, financing and total costs, so their Start remains blocked. MT5 Market/Exchange execution modes cannot provide the supported bounded-price submission. Real owner account/provider acceptance remains pending; fixtures do not remove these restrictions or establish profitability.

The black chart workstation, broker clock review, efficient workspace polling, preserved V11 identities and unified Agents/War Room remain. No reference video or private runtime workspace is included. `FILES-MODIFIED.txt` records the source delta from `{baseline}`. See `docs/LIVE_WORKSPACE_RELEASE.md` for current scope; direct native publication avoids Actions artifact-storage dependence, while this combined workflow requires normal jobs' downloadable artifacts.

## Install and verify

1. Download while signed into the private repository and verify SHA256SUMS.txt. Close VILLAINTRADE. Protect a complete backup of its backend workspace and matching encryption key, preferences and original Research30 journal.
2. Install over the current Windows app while retaining its workspace path. The HFM MT5 terminal remains a separate prerequisite. Verify the source/build identifier and use read-only account/feed diagnostics on the intended terminal. Actual owner account and timestamp acceptance remains pending.
3. Configure and test the AI provider privately. Validate real structured responses before using the scanner. Controlled CI responses do not establish valid owner quota, keys or live agent recommendations.
4. The iPhone IPA is unsigned. Sign only with your compatible valid owner-controlled certificate/profile before installation. Connect over configured private authenticated HTTPS to the same awake backend. The phone does not run MT5 or collection. Physical-device biometric, reconnection and keyboard checks remain pending.
5. Preserve original Research30 dates, archived simulation records and matching encryption key. Check market data, research and readiness without pressing live Start. Missing economics remains a blocker; never guess costs to enable execution. These tests establish neither profitable expectancy nor owner-account acceptance.

## Recovery and limits

Close the app and preserve the current workspace before rolling back application code. Do not overwrite newer research history or pair a database with another encryption key. Restore only a complete matching database/key snapshot if data recovery is necessary, keeping both copies. Never run two writable backends against the same workspace.

The owner PC/iPhone, real HFM account, real AI provider and wallet approvals were unavailable to these acceptance fixtures. Apple signing is owner controlled. The desktop installer signing status is shown above. This is an evaluation release with explicit external acceptance still pending, not a production or profitability claim.'''
    (release/'ENGINEERING-REPORT.md').write_text(report,encoding='utf-8')
    with zipfile.ZipFile(release/'VILLAINTRADE-VERIFICATION.zip','x',zipfile.ZIP_DEFLATED) as archive:
        for path in sorted((release/'evidence').rglob('*')):
            if path.is_file() and path.suffix.lower() in {'.json','.xml','.txt'} and not path.is_symlink():
                archive.write(path,'evidence/'+path.relative_to(release/'evidence').as_posix())
        for name in ('ENGINEERING-REPORT.md','VERIFIED-ENGINEERING-REPORT.json','FILES-MODIFIED.txt'):
            archive.write(release/name,name)
    assets=[release/name for name in ('VILLAINTRADE-FINAL-Setup.exe','VILLAINTRADE-FINAL-SOURCE.zip','VILLAINTRADE-iOS-UNSIGNED.ipa','VILLAINTRADE-VERIFICATION.zip','ENGINEERING-REPORT.md','VERIFIED-ENGINEERING-REPORT.json','FILES-MODIFIED.txt')]
    (release/'SHA256SUMS.txt').write_text(''.join(digest(path)+'  '+path.name+'\n' for path in assets))
    print(json.dumps({'source_commit':verification['source']['source_commit'],'windows_source_commit':verification['windows_source_commit'],'files':[{'name':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in assets]},indent=2))


if __name__=='__main__':main()
