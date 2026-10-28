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
    files=subprocess.check_output(['git','diff','--name-only','9257bcf1a7685363966993b92b288867b493e2c9',verification['source']['source_commit']],cwd=ROOT,text=True).splitlines()
    (release/'FILES-MODIFIED.txt').write_text('\n'.join(files)+'\n')
    windows_url=f"https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/{verification['windows_run_id']}"
    ios_url=f"https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/{verification['ios_run_id']}"
    report=f'''# VILLAINTRADE — verified engineering delivery

**Status: packaged evaluation candidate; owner/provider acceptance remains pending. Real-money execution is disabled.**

- Windows runtime/source commit: `{verification['windows_source_commit']}`.
- Complete source/delivery commit: `{verification['source']['source_commit']}`. The gate verifies unchanged runtime source inputs against the frozen build; later differences are delivery tooling/documentation only.
- iPhone build commit: `{verification['ios_source_commit']}`. Mobile source, branding and Plotly bytes match the delivered source.
- Windows CI: {windows_url}
- macOS simulator/XCTest and unsigned arm64 iPhone CI: {ios_url}
- Actual Windows backend suite: **{windows['backend']['tests']} passed, zero failures/errors/skips**. Desktop: **33 unit tests**. Mobile: **49 tests** and production build. macOS: **5 native XCTest methods**. Both complete npm audits: **0 advisories**.
- Actual frozen backend: source/build identity, official MetaTrader5 **5.0.6231** import with NumPy native dependencies, three process cycles, duplicate database-owner rejection, forced crash recovery, parent-exit and verified backups passed.
- Actual Windows Electron: V11 worlds, nine workspaces, isolated/sandboxed renderer, real managed backend crash recovery, DPAPI device credential encryption and restart/logout acceptance passed.
- Actual NSIS: fresh install, actual installed executable and bundled backend launch, same-version reinstall with unchanged database/key/journal/preferences, and uninstall preserving data passed. Authenticode status: **{windows['authenticode_status']}**. This status must not be mistaken for publisher certification.
- The unsigned IPA was checked again for its hash, iPhoneOS platform, arm64 executable, ZIP integrity, absence of signing secrets, and explicit unsigned status. It requires your valid compatible signing certificate/profile before installation. No signed IPA/TestFlight/physical-device acceptance is claimed.

## Root causes and fixes

MT5 adapters shared global SDK state without global lifecycle ownership; the frozen build also omitted NumPy reached through the SDK C API. The repairs serialize native ownership, distinguish safe SDK/terminal errors, bundle the required native dependency, and reject stale executable/source combinations. Broker connection was unnecessarily engaging the persistent emergency stop; it now invalidates pending authorizations while preserving genuine interventions and the independent live lock. AI provider parameter compatibility and generic 4xx diagnostics were repaired with genuine validated output, official model discovery and shared quotas. Phantom now starts in an in-app read-only dialog with an explicit secure official-extension approval handoff. Remembered login uses an opt-in revocable OS-encrypted credential with no password replay or inherited 2FA. Paper fixes cover lot limits, real spread valuation, complete-ledger metrics/open positions, fresh confirmations, recovery and audit-fault vetoes. Device enrollment is serialized against logout/revocation.

The original V11 renderer, six agent roles, custom strategy, Research30 dates/data contracts, original iPhone input-focus CSS and encrypted workspace format are preserved. Existing private databases were not present here or uploaded. Migrations require a fresh verified backup before adding authentication tables. See `docs/PRODUCTION_STABILIZATION.md` in the source for full details and the minimal external checklist; `FILES-MODIFIED.txt` lists every changed path.

## Recorded checks and failures

Local final backend suite: **773 passed**. Actual Chromium desktop acceptance: **28 interactions passed**, including genuine Kraken pricing/candles and truthful unavailable Forex/Gold states. A clean exported source archive was separately installed/built and its final **773-case backend suite passed** after the audit/revocation/native-dependency repairs. Delivery-validator tests use explicitly synthetic reports to test rejection logic; those are not native build evidence.

The first Windows packaged run passed 765 backend tests but failed the frozen SDK import gate. That artifact was rejected; no installer success was claimed. The missing C-API dependency was repaired. Earlier local tests exposed the disconnect deadlock, parameter-picker interception incompatibility, checksum-manifest drift for intentionally changed legacy AI paths, paper audit bypass and credential-enrollment revocation race; these were repaired with regressions. Superseded workflow attempts were cancelled rather than published. One upstream Starlette/httpx deprecation warning remains. No tests were disabled or skipped to obtain an accepted build.

## Installation and external acceptance

1. Download the installer and source from the **private** GitHub release while signed in as the repository owner. Compare the installer SHA-256 to `SHA256SUMS.txt`. The source ZIP is source code, not a preinstalled app.
2. Close VILLAINTRADE, retain an owner-protected backup of the current database **and matching `master.key` together**, plus the separate original Research30 journal. Run `VILLAINTRADE-FINAL-Setup.exe`. Retain the existing data-folder selection; never replace it with a new blank study or a different key. A normal desktop shortcut starts the managed backend. The installer does not include the separately required HFM MT5 terminal.
3. In Desktop settings compare the backend build ID/source commit above. Open the signed-in HFM x64 terminal as the same Windows user. Select MT5 and Browse to its `terminal64.exe`, attach, and run the integrated read-only diagnostic. Compare balance/equity/margin/positions/history/symbols with MT5 and verify polling/restart/reconnection on your PC. **This real HFM acceptance is pending.**
4. Configure your provider privately, load its official models and run Test AI Provider. Require actual valid replies from all six agents, then test individual and council conversations. **Valid provider credentials/quota were unavailable here; live AI acceptance is pending.** Outages abstain and cannot authorize trades.
5. Authorize the Phantom public-address handoff in your official extension. Check SOL/token balances, rejection, refresh, disconnect/revoke and session restoration. **Owner wallet/provider acceptance is pending.** Never enter seed phrases or private keys.
6. Opt in to Remember me and verify a daily restart and privileged fresh-authentication challenge on your PC. Windows Hello is not implemented. CI verified Windows DPAPI, not your particular PC policy.
7. Keep remote access private/authenticated HTTPS (Tailscale/Caddy); the PC must be awake. Sign the unsigned IPA using your own compatible certificate/profile and verify physical iPhone login, original input zoom fix, Keychain/biometrics, keyboard, reconnect and shared state. **Physical iPhone/APNs acceptance remains pending.**
8. Verify existing Research30 study dates/counts/checkpoints before resuming. Configure realistic paper costs/risk, inspect genuine live evidence, test the complete simulated entry/mark/exit/net-PnL journal and restart before unattended evaluation. Currency conversion remains blocked when unverified. **No statistically defensible trading edge or profitability is established.**

Real HFM/AI/Phantom acceptance, physical Windows/iPhone checks, publisher signing, Windows Hello, push delivery, signed automatic updates and failure-injected installer rollback are separate unverified gates. Compilation and fixtures do not establish them. This release submits **zero actual financial transactions** and does not enable live trading.
'''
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
