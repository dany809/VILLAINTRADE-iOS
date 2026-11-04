"""Assemble verified CI artifacts without rebuilding or changing their bytes."""
from __future__ import annotations
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import plistlib
import shutil
import subprocess
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[2]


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
        if any(PurePosixPath(n).suffix.lower() in forbidden or PurePosixPath(n).name.lower() in {'master.key','.env','remote-access.json'} or '_CodeSignature' in PurePosixPath(n).parts for n in names):
            raise ValueError('An unsigned release cannot contain signing material or credentials')
        plists=[n for n in names if n.startswith('Payload/') and len(PurePosixPath(n).parts)==3 and n.endswith('/Info.plist')]
        if len(plists)!=1:raise ValueError('Expected exactly one main iPhone application')
        info=plistlib.loads(archive.read(plists[0]));binary=info.get('CFBundleExecutable','')
        if (info.get('DTPlatformName')!='iphoneos' or info.get('CFBundleSupportedPlatforms')!=['iPhoneOS']
                or not isinstance(binary,str) or not binary or PurePosixPath(binary).name!=binary
                or info.get('CFBundleIdentifier')!=report.get('bundle_id')):
            raise ValueError('Expected a compiled iPhone device application')
        data=archive.read(str(PurePosixPath(plists[0]).parent/binary))
        with tempfile.TemporaryDirectory(prefix='vt-ipa-binary-check-') as temp:
            executable=Path(temp)/'App';executable.write_bytes(data);module.device_executable(executable)
    return report


def unique(root,name):
    files=[p for p in Path(root).rglob(name) if p.is_file()]
    if len(files)!=1:raise ValueError('Expected one artifact: '+name)
    return files[0]


def main():
    release=ROOT/'release';verification=json.loads((release/'VERIFIED-ENGINEERING-REPORT.json').read_text())
    if verification.get('verified') is not True:raise ValueError('Native release verification has not passed')
    windows=verification['windows'];installer=unique(release/'evidence/windows','VILLAINTRADE-FINAL-Setup.exe')
    if digest(installer)!=windows['installer_sha256']:raise ValueError('Installer changed after verification')
    shutil.copy2(installer,release/installer.name)
    ipa=unique(release/'evidence/ios','VILLAINTRADE-iOS-UNSIGNED.ipa')
    ipa_report=validate_ipa(ipa,unique(release/'evidence/ios','VILLAINTRADE-iOS-UNSIGNED.ipa.json'))
    shutil.copy2(ipa,release/ipa.name)
    verification['ios_device_artifact']={**ipa_report,'binary_rechecked':True,'physical_device_verified':False}
    (release/'VERIFIED-ENGINEERING-REPORT.json').write_text(json.dumps(verification,indent=2)+'\n')
    files=subprocess.check_output(['git','diff','--name-only','c0d00fce47a59f9880f14549d037c3a6a9896673',verification['source']['source_commit']],cwd=ROOT,text=True).splitlines()
    (release/'FILES-MODIFIED.txt').write_text('\n'.join(files)+'\n')
    windows_url=f"https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/{verification['windows_run_id']}"
    ios_url=f"https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/{verification['ios_run_id']}"
    report=f'''# VILLAINTRADE 21 — cinematic integrated release

This is the reconciled cinematic release from the newest source available to this session; the owner PC development directory was not accessible. Available native build and installation checks have passed. Owner HFM/AI/wallet/device acceptance remains pending; no real-money submission or profitability claim is made.

| Verification | Evidence | Result |
|---|---|---|
| Windows backend | Actual Windows runner, isolated fixtures | {windows['backend']['tests']} passed plus {windows['backend'].get('subtests_passed',0)} subtests; zero failures/errors/skips |
| Desktop unit | Actual Windows runner JUnit | {windows['desktop_tests']['tests']} passed |
| Mobile web | Actual Windows runner JUnit + production build | {windows['mobile_tests']['tests']} passed |
| Frozen backend | Actual exe/native SDK import, restart/crash, parent exit, writer lock | Passed |
| Native desktop | Real Electron, V11, auth/DPAPI, port recovery, Unicode workspace | Passed |
| Installer | Actual NSIS clean install,20→21 upgrade, reinstall/uninstall; fixture data/key/history/session retained | Passed |
| iPhone | macOS simulator build, native XCTest, arm64 iPhoneOS device build | Passed; IPA unsigned |
| Dependencies | Complete desktop/mobile npm audits | Zero advisories |
| Financial transactions | Every native report | Zero |

Windows run: {windows_url}

iOS run: {ios_url}

The replacement macOS run `41857500225` was canceled before compilation because hosted runners were unavailable. The successful iOS run above is reused only after the strict gate verifies byte-identical mobile/branding/shared-chart source. Its IPA remains unsigned and requires owner signing.

Runtime commit: `{verification['windows_source_commit']}`.
Source commit: `{verification['source']['source_commit']}`.
iOS commit: `{verification['ios_source_commit']}`.
Backend identity: `{windows['build_identity']['build_id']}`.
Installer signing: **{windows['authenticode_status']}**.

The gate independently compares frozen input hashes with delivered source, validates successful native job steps, rejects failed/skipped backend tests, checks installer/IPA bytes and includes all evidence/checksums. Post-build changes, if present, are restricted to delivery tooling/documentation. `FILES-MODIFIED.txt` lists the exact difference from the verified main baseline c0d00fc. `SHA256SUMS.txt` covers every deliverable. `docs/RELEASE_VALIDATION_HISTORY.md` in the source records the earlier rejected Windows candidates and their failures; they are not substituted for the accepted native runs above.

The installed recovery failure in candidate `0b46311` was repaired and the actual installed checks rerun successfully at `e307418`. Publisher `41861336883` subsequently withheld release because pytest 9.1.1 counts successful subtests in its XML aggregate without separate testcase nodes. The delivery-only parser repair validates that exact difference against the original authenticated Windows job log; minimum actual testcase counts and all failure/skip rejection rules remain enforced. No application binary or test assertion was changed for publication.

## Cinematic integration and preserved repairs

The active eight-workspace interface now uses a new dusk interior, translucent glass, floating navigation, responsive phone rail, compact authentic metrics and journal activity. The original V11 planets remain byte-identical. Agents and War Room stay unified with one BUY / NO BUY / WAIT result, authenticated Why evidence and stored specialist objections/revisions. The advanced Plotly terminal retains 21 periods, 40 studies and saved-layout recovery. Reference video, extracted frames and private runtime data are excluded from every deliverable.

Both available source candidates were preserved and compared: verified main c0d00fc and the later reconstructed Council/terminal handoff. Council account scope, shared SDK reconnect preflight and independent history-clock restoration were repaired during reconciliation. Compatible dependency fixes retain the direct framework versions with zero full-graph advisories. Read docs/CINEMATIC_BASELINE_VERIFICATION.md, docs/CINEMATIC_RELEASE_VERIFICATION.md and docs/CINEMATIC_ROLLBACK.md for provenance, design limits, interactive source preview and recovery.

The following existing stabilization improvements are retained:

MT5 observations are pinned to the connected account, native requests cannot accumulate behind cancelled operations, and actual terminal history includes reported fees/currency/net results. Provider caches are labeled; malformed payloads remain unavailable. Paper fills use the confirmed quote with preserved cost assumptions; chronology, source ownership, contract units, exposure, duplicate setup consumption, recovery and backtest entry economics are enforced. Partial/ambiguous execution confirmations remain unresolved, and production live submission remains locked.

Emergency engagement can interrupt slow commands and stale phone revisions without bypassing authentication. Private data is cleared on session changes; delayed HTTP/socket/chart responses cannot overwrite current state. Real native port recovery, shutdown cancellation, workspace serialisation and exact package payload validation improve startup reliability. Backup retention preserves the returned verified copy, matching-key decryption is checked, and Windows ACLs remove pre-existing broad grants. Privileged authorization is rechecked inside its transaction.

AI provider cooldowns and request budgets are shared correctly. Research30 database work no longer blocks the UI event loop, and collector ownership persists until cancelled writes finish. Repeated paper setups avoid repeated six-role inference. The roles use shared evidence, not six independent information sources. Existing study data is never reset or replaced.

Removed obsolete release-transfer workflows, tracked old source/archive copies and tracked generated mobile output. Removed unused mobile push registration dependency/entitlement; foreground local notifications remain. Original V11 visuals, input-focus CSS and useful compatibility/research modules remain. Main README now describes the actual Windows/backend/iPhone product. See `docs/PRODUCT_RELEASE.md` for architecture, audit inventory, measured evidence and recovery instructions.

## Install, recover, and finish owner acceptance

1. While signed into the private repository, download the installer and compare its SHA-256. Close the app; retain a protected backup of the selected workspace **and matching master.key**, plus the separate Research30 journal. Run setup, launch the shortcut, and retain the existing workspace path. The installer does not include the separate HFM MT5 terminal.
2. Open the intended HFM terminal under the same Windows user. Attach through Wallet & Brokers and run read-only diagnostics. Compare account values, positions/history, symbols, quotes and timestamps, then restart/reconnect. This session cannot inspect your PC's installed executable or terminal; actual owner acceptance is pending.
3. Save the provider key privately and Test AI Provider; require six real structured replies and test individual/council conversations. No provider credential/quota was bound to this session. Authorize Phantom public-address access in its official approval surface and compare public balances. No wallet secret/signature is requested.
4. Install the iPhone IPA only after signing with your valid compatible certificate/profile. Use private authenticated HTTPS/Tailscale to the awake backend. Physical device, biometric and keyboard/reconnection checks remain pending; the phone never runs the terminal/collector itself.
5. Compare original Research30 dates/checkpoints/counts before resuming. Configure sourced costs and begin supervised paper evaluation only after real feed/AI checks. The engineering tests establish accounting behavior, not positive expectancy.

For rollback, quit the app and retain a copy of the present workspace before installing the previous verified release. Keep current private data intact when rolling back application code. If data recovery is required, preserve both copies and restore only a **complete matching DB/key snapshot together**, plus the separate study journal if needed. Never overwrite a newer journal with a partial database or delete keys to bypass an error. Do not run two writable backends against the workspace.

Publisher signing, Apple signing, physical owner devices, actual HFM/provider/wallet acceptance, Windows Hello, remote APNs delivery and signed automatic updates remain explicit external or unimplemented capabilities. The app does not advertise them as working. No tests were disabled or weakened to obtain this release. Linux explicitly skips native Windows-only ACL/process-handle checks; the accepted Windows suite requires zero skips.'''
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
