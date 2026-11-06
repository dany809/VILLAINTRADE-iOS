"""Assemble this macOS runner's tested unsigned iPhone build for private delivery.

No signing, native compilation or publication is performed here. Every input is
an explicit build/test artifact from the same checked-out commit and runner.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = 'dany809/VILLAINTRADE-iOS'
VERSION = '21.2.0'
BUILD = 'apps/mobile/build'
EVIDENCE = (
    BUILD + '/ios-mobile-unit-tests.xml', BUILD + '/ios-npm-audit.json',
    BUILD + '/ios-xctest-summary.json', BUILD + '/ios-release-gates.xml',
    BUILD + '/VILLAINTRADE-iOS-UNSIGNED.ipa.json',
    BUILD + '/VILLAINTRADE-iOS-UNSIGNED.ipa.sha256',
    'docs/IOS_NATIVE_VERIFICATION.json',
)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


gate = module('ios_final_gate', ROOT / '.github/scripts/verify_final_release.py')
ipa_gate = module('ios_ipa_gate', ROOT / '.github/scripts/assemble_final_release.py')
device = module('ios_device_package', ROOT / 'apps/mobile/scripts/package-device-ipa.py')
exporter = module('ios_source_policy', ROOT / 'scripts/package_final_source.py')


def ci_identity(environment, checkout):
    gate.require(environment.get('GITHUB_ACTIONS') == 'true'
                 and environment.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
                 and environment.get('GITHUB_REPOSITORY') == REPOSITORY
                 and environment.get('RUNNER_OS') == 'macOS',
                 'iOS publication requires the explicit private-repository macOS workflow')
    commit, run_id = environment.get('GITHUB_SHA', ''), environment.get('GITHUB_RUN_ID', '')
    gate.require(gate.COMMIT.fullmatch(commit) and re.fullmatch('[1-9][0-9]*', run_id), 'Invalid iOS CI identity')
    gate.require(gate.git(checkout, 'rev-parse', 'HEAD').decode().strip() == commit,
                 'Checkout differs from the dispatched iOS source')
    return commit, int(run_id)


def verify_xctest(summary):
    # xcresulttool's current test-results summary uses unwrapped numeric fields.
    # An unsupported/missing format fails instead of inferring successful tests.
    keys = ('totalTestCount', 'passedTests', 'failedTests', 'skippedTests', 'expectedFailures')
    gate.require(all(type(summary.get(key)) is int for key in keys), 'Missing native XCTest counters')
    gate.require(summary.get('result') == 'Passed' and summary['totalTestCount'] >= 5
                 and summary['passedTests'] == summary['totalTestCount']
                 and not any(summary[key] for key in ('failedTests', 'skippedTests', 'expectedFailures')),
                 'Native XCTest failure, skip or insufficient coverage blocks publication')
    return {key: summary[key] for key in keys}


def verify_audit(value):
    vulnerabilities = value.get('metadata', {}).get('vulnerabilities', {})
    gate.require(set(('info', 'low', 'moderate', 'high', 'critical', 'total')) <= vulnerabilities.keys()
                 and all(type(vulnerabilities[key]) is int and vulnerabilities[key] == 0
                         for key in ('info', 'low', 'moderate', 'high', 'critical', 'total')),
                 'Dependency audit is missing or contains vulnerabilities')
    return vulnerabilities


def verify_simulator(app):
    info = plistlib.loads((app / 'Info.plist').read_bytes())
    gate.require(info.get('DTPlatformName') == 'iphonesimulator'
                 and info.get('CFBundleSupportedPlatforms') == ['iPhoneSimulator'],
                 'Expected the actual compiled simulator application')
    binary = info.get('CFBundleExecutable')
    gate.require(isinstance(binary, str) and Path(binary).name == binary and bool(binary), 'Invalid simulator executable')
    with (app / binary).open('rb') as stream:
        header = stream.read(32)
        gate.require(len(header) == 32 and header[:4] == b'\xcf\xfa\xed\xfe', 'Missing simulator Mach-O executable')
        _, cpu, _, filetype, count, size, _, _ = struct.unpack('<IiiIIIII', header)
        gate.require(cpu in (0x01000007, 0x0100000C) and filetype == 2 and 0 < count < 4096
                     and 8 <= size <= 4_194_304, 'Invalid simulator Mach-O header')
        commands = stream.read(size)
    gate.require(len(commands) == size, 'Truncated simulator executable')
    offset, platforms = 0, []
    for _ in range(count):
        gate.require(offset + 8 <= len(commands), 'Invalid simulator load commands')
        command, length = struct.unpack_from('<II', commands, offset)
        gate.require(length >= 8 and offset + length <= len(commands), 'Invalid simulator command size')
        if command == 0x32:
            gate.require(length >= 24, 'Invalid simulator build command')
            platforms.append(struct.unpack_from('<I', commands, offset + 8)[0])
        offset += length
    gate.require(platforms == [7], 'Simulator executable targets another platform')
    visual = device.cinematic_bundle(app, info)
    return {'platform': 'iPhoneSimulator', 'app_version': info['CFBundleShortVersionString'],
            'build_number': info['CFBundleVersion'], 'executable_sha256': gate.file_sha(app / binary),
            'web_assets_sha256': visual['web_assets_sha256']}


def verify_build_log(path, marker, *, tests=False):
    gate.require(path.is_file() and path.stat().st_size <= 128 * 1024 * 1024, 'Missing native build log')
    value = path.read_text(errors='replace')
    gate.require(marker in value and '** TEST FAILED **' not in value and '** BUILD FAILED **' not in value,
                 'Native build or test completion is not corroborated')
    if tests:
        source = (ROOT / 'apps/mobile/ios/App/AppTests/SessionOriginTests.swift').read_text()
        names = re.findall(r'func (test\w+)\(', source)
        gate.require(len(names) >= 5 and all(any(name in line and 'passed' in line.lower()
                                               for line in value.splitlines()) for name in names),
                     'Native origin-policy tests were not all reported passed')
    return gate.file_sha(path)


def verify_bundle_export(archive, app, prefix, *, resource_forks=False):
    """Compare every compiled file, including frameworks/resources, to its export."""
    expected, directories = {}, {''}
    for path in app.rglob('*'):
        gate.require(not path.is_symlink(), 'Native bundle symlinks cannot be exported')
        if path.is_file():
            name = path.relative_to(app).as_posix()
            gate.require(not exporter.private_path(name), 'Private file in compiled native bundle')
            expected[name] = gate.file_sha(path)
        elif path.is_dir():
            directories.add(path.relative_to(app).as_posix())
    actual = {}
    for item in archive.infolist():
        gate.require((item.external_attr >> 16) & 0o170000 != 0o120000, 'Native export contains a symlink')
        if item.is_dir():
            continue
        name = item.filename
        if resource_forks and name.startswith('__MACOSX/'):
            # ditto's AppleDouble metadata is not executable application content.
            # Accept only metadata corresponding to a real exported file.
            owner = name.removeprefix('__MACOSX/')
            path = Path(owner)
            gate.require(path.name.startswith('._'), 'Unexpected simulator resource metadata')
            owner = (path.parent / path.name[2:]).as_posix()
            relative = '' if owner == prefix.rstrip('/') else owner[len(prefix):] if owner.startswith(prefix) else None
            gate.require(relative in expected or relative in directories,
                         'Simulator metadata has no compiled file')
            continue
        gate.require(name.startswith(prefix), 'Native export contains unexpected files outside its app')
        relative = name[len(prefix):]
        gate.require(relative in expected and relative not in actual, 'Native export contains unexpected or duplicate app files')
        with archive.open(item) as stream:
            actual[relative] = hashlib.file_digest(stream, 'sha256').hexdigest()
    gate.require(actual == expected, 'Native export differs from its compiled application files')
    return expected


def source_inputs(checkout, commit):
    paths = gate.git(checkout, 'ls-tree', '-r', '--name-only', commit).decode().splitlines()
    inputs = {}
    for name in paths:
        if not (name.startswith(('apps/mobile/', 'assets/branding/', 'public/assets/cinematic/'))
                or name in ('apps/desktop/package.json', 'public/assets/plotly-vt.bundle.min.js', '.github/workflows/ios.yml',
                            '.github/scripts/assemble_ios_release.py', '.github/scripts/assemble_final_release.py',
                            '.github/scripts/verify_final_release.py', 'scripts/package_final_source.py',
                            'packaging/release-input-policy.json')):
            continue
        gate.require(not exporter.private_path(name), 'Private or runtime iOS source cannot be published: ' + name)
        if not exporter.include_path(name):
            continue
        path = checkout / name
        gate.require(path.is_file() and not path.is_symlink(), 'Missing or unsafe iOS build input: ' + name)
        value = path.read_bytes()
        gate.require(value == gate.git(checkout, 'show', commit + ':' + name), 'iOS build input changed after checkout: ' + name)
        inputs[name] = gate.sha256(value)
    gate.require({'apps/mobile/src/main.ts', 'apps/mobile/src/signals.ts', 'apps/mobile/src/signals.css',
                  'apps/mobile/tests/signals.test.ts', 'apps/mobile/package-lock.json',
                  'apps/mobile/src/signal-diagnostics.ts', 'apps/mobile/tests/signal-diagnostics.test.ts',
                  'apps/mobile/tests/browser-signal-diagnostics.py'} <= inputs.keys(),
                 'Essential iOS build input hashes missing')
    return inputs


def assemble(checkout, output, commit, run_id):
    checkout, output = Path(checkout).resolve(), Path(output).resolve()
    gate.require(checkout in output.parents and not output.exists(), 'Release destination must be a new checkout directory')
    gate.require(gate.COMMIT.fullmatch(commit) and type(run_id) is int and run_id > 0, 'Invalid release identity')
    package = gate.read_json(checkout / 'apps/mobile/package.json')
    desktop = gate.read_json(checkout / 'apps/desktop/package.json')
    gate.require(package['version'] == VERSION == desktop['version'], 'Desktop/mobile release versions differ')
    inputs = source_inputs(checkout, commit)
    web_tests = gate.verify_junit(checkout / BUILD / 'ios-mobile-unit-tests.xml', minimum=111)
    release_tests = gate.verify_junit(checkout / BUILD / 'ios-release-gates.xml', minimum=374)
    audit = verify_audit(gate.read_json(checkout / BUILD / 'ios-npm-audit.json'))
    native_tests = verify_xctest(gate.read_json(checkout / BUILD / 'ios-xctest-summary.json'))
    build_logs = {name: verify_build_log(checkout / BUILD / name, marker, tests=test)
                  for name, marker, test in (
                      ('ios-simulator-build.log', '** BUILD SUCCEEDED **', False),
                      ('ios-native-test.log', '** TEST SUCCEEDED **', True),
                      ('ios-device-build.log', '** BUILD SUCCEEDED **', False))}
    app = checkout / BUILD / 'DerivedData/Build/Products/Release-iphoneos/App.app'
    simulator = verify_simulator(checkout / BUILD / 'DerivedData/Build/Products/Debug-iphonesimulator/App.app')
    ipa = checkout / BUILD / 'VILLAINTRADE-iOS-UNSIGNED.ipa'
    ipa_report = ipa_gate.validate_ipa(ipa, ipa.with_suffix('.ipa.json'))
    gate.verify_checksum(ipa, ipa.with_suffix('.ipa.sha256'))
    # Recheck the actual compiled application against the current web build,
    # including every bundled asset, instead of trusting a report's booleans.
    native_info = plistlib.loads((app / 'Info.plist').read_bytes())
    visual = device.cinematic_bundle(app, native_info)
    gate.require(ipa_report['app_version'] == VERSION and simulator['app_version'] == VERSION
                 and ipa_report['web_assets_sha256'] == visual['web_assets_sha256'] == simulator['web_assets_sha256'],
                 'Native bundles contain different or outdated application assets')
    with zipfile.ZipFile(ipa) as archive:
        device_files = verify_bundle_export(archive, app, 'Payload/App.app/')
        gate.require(archive.read('Payload/App.app/Info.plist') == (app / 'Info.plist').read_bytes(),
                     'IPA metadata differs from verified device app')
        gate.require(archive.read('Payload/App.app/' + native_info['CFBundleExecutable']) == (app / native_info['CFBundleExecutable']).read_bytes(),
                     'IPA executable differs from verified device app')
        for name, digest in visual['web_assets_sha256'].items():
            gate.require(gate.sha256(archive.read('Payload/App.app/public/' + name)) == digest,
                         'IPA contains stale web assets: ' + name)
    simulator_zip = checkout / BUILD / 'VILLAINTRADE-iOS-Simulator.zip'
    gate.require(simulator_zip.is_file() and not simulator_zip.is_symlink(), 'Simulator export is missing')
    with zipfile.ZipFile(simulator_zip) as archive:
        names = archive.namelist()
        gate.require(len(names) == len(set(names)) and all(gate.safe_relative(name) and not exporter.private_path(name) for name in names)
                     and sum(item.file_size for item in archive.infolist()) <= 512 * 1024 * 1024
                     and all((item.external_attr >> 16) & 0o170000 != 0o120000 for item in archive.infolist()),
                     'Unsafe simulator archive or private/signing material')
        gate.require(archive.testzip() is None, 'Simulator ZIP integrity failure')
        gate.require(archive.read('App.app/Info.plist') == (checkout / BUILD / 'DerivedData/Build/Products/Debug-iphonesimulator/App.app/Info.plist').read_bytes(), 'Simulator export differs from verified app')
        simulator_app = checkout / BUILD / 'DerivedData/Build/Products/Debug-iphonesimulator/App.app'
        simulator_files = verify_bundle_export(archive, simulator_app, 'App.app/', resource_forks=True)
        simulator_info = plistlib.loads((simulator_app / 'Info.plist').read_bytes())
        gate.require(gate.sha256(archive.read('App.app/' + simulator_info['CFBundleExecutable'])) == simulator['executable_sha256'],
                     'Simulator export contains another executable')
        for name, digest in simulator['web_assets_sha256'].items():
            gate.require(gate.sha256(archive.read('App.app/public/' + name)) == digest,
                         'Simulator export contains stale web assets: ' + name)
    report = {'verified': True, 'scope': 'Unsigned iOS CI evaluation build', 'source_commit': commit,
              'application_version': VERSION, 'workflow_run_id': run_id,
              'workflow_run': f'https://github.com/{REPOSITORY}/actions/runs/{run_id}',
              'release_tag': 'ios-' + VERSION + '-' + commit[:7], 'web_tests': web_tests,
              'release_gate_tests': release_tests, 'native_xctest': native_tests, 'npm_audit': audit,
              'simulator': simulator, 'device': ipa_report, 'native_build_log_sha256': build_logs,
              'source_inputs_sha256': inputs,
              'native_app_files_sha256': {'device': device_files, 'simulator': simulator_files},
              'physical_iphone_verified': False, 'signed_device_build': False,
              'provider_authentication_verified': False, 'financial_transactions': 0,
              'limitations': ['An unsigned IPA requires valid owner-controlled signing and provisioning before installation.',
                             'Simulator XCTest covers native origin policy, not physical-device Face ID/Keychain behavior.',
                             'A configured authenticated HTTPS backend must be reachable; the phone does not run the trading backend.',
                             'No owner broker account, live AI credential or real-money order was used.']}
    output.mkdir(parents=True)
    for source in (ipa, ipa.with_suffix('.ipa.json'), simulator_zip):
        shutil.copy2(source, output / source.name)
    (output / 'IOS-VERIFICATION.json').write_text(json.dumps(report, indent=2) + '\n')
    with zipfile.ZipFile(output / 'VILLAINTRADE-IOS-VERIFICATION.zip', 'x', zipfile.ZIP_DEFLATED) as archive:
        for relative in EVIDENCE:
            source = checkout / relative
            gate.require(source.is_file() and not source.is_symlink(), 'Missing or unsafe iOS evidence')
            archive.write(source, 'evidence/' + relative)
        archive.write(output / 'IOS-VERIFICATION.json', 'IOS-VERIFICATION.json')
    notes = f'''# VILLAINTRADE iPhone {VERSION} — build {commit[:7]}

Source: `{commit}`. [Actual macOS native build and tests]({report['workflow_run']}).

This is a compiled arm64 iPhoneOS connected-workspace build containing the current mobile interface and Signals workspace. It is **unsigned** and cannot be installed until you sign it with a compatible valid certificate/provisioning profile. The separate Simulator ZIP is for Xcode Simulator and cannot be installed on a physical iPhone.

Mobile web tests: {web_tests['tests']} passed. Native origin-policy XCTest: {native_tests['passedTests']} passed, zero failures/skips. Simulator and device builds passed; both contain the same current web assets. The complete dependency audit reports zero vulnerabilities. Exact binary/asset checksums and test results are included in IOS-VERIFICATION.json and VILLAINTRADE-IOS-VERIFICATION.zip.

The mobile interface shares the current instrument with Council and Signals, displays actual backend account/position/history information and keeps source, stale and unavailable states explicit. Active paper controls and simulated performance are removed; archived backend records and Research30 are preserved. Candidate-specific data gaps remain separate from scanner-wide failures, with grouped exact diagnostics.

Signal publication requires seven genuine recorded approvals plus deterministic evidence and account-risk checks. Signals are live-account research with execution disabled; chart inspection is read-only. Unverified broker economics block eligibility. Estimated costs are preflight estimates, not actual fills or a profitability claim.

The phone observes the desktop's bounded live authorization and can request Stop after confirmation. It cannot Start a session or submit an order. Stop prevents new submissions; it does not close positions or reverse an in-flight request. Grants expire within five minutes of desktop fresh password/2FA authentication and never resume automatically. Current MT5/OANDA account-cost verification is incomplete, so live Start remains blocked for those adapters. MT5 Market/Exchange execution modes are additionally unsupported for bounded-price submission.

Install the matching Windows/backend release from the same source commit, configure your private authenticated HTTPS connection, then use Signals in the phone's More menu. The phone requires the backend to be awake and reachable. This build does not establish real HFM or model-provider connectivity.

Retain your existing backend workspace, encryption key and original Research30 journal. No runtime database, credentials, wallet material or signing identity is included here. Physical iPhone, biometric unlock, real HFM/AI-provider and remote-network acceptance remain owner-device checks. The backend must remain awake and reachable.

IPA SHA-256: `{ipa_report['sha256']}`. Verify SHA256SUMS.txt before owner signing. Signing changes the IPA bytes; retain the original unsigned artifact separately. No TestFlight or signed-device delivery is claimed.
'''
    (output / 'IOS-RELEASE.md').write_text(notes)
    assets = sorted(path for path in output.iterdir() if path.is_file())
    (output / 'SHA256SUMS.txt').write_text(''.join(gate.file_sha(path) + '  ' + path.name + '\n' for path in assets))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    commit, run = ci_identity(dict(os.environ), ROOT)
    result = assemble(ROOT, args.output, commit, run)
    print(json.dumps({key: result[key] for key in ('release_tag', 'source_commit', 'application_version', 'native_xctest')}))


if __name__ == '__main__':
    main()
