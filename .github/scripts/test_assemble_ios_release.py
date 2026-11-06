"""Native publication-boundary fixtures; never evidence of an actual iOS build."""
import importlib.util
import json
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess
import zipfile

import pytest

spec = importlib.util.spec_from_file_location('assemble_ios_release', Path(__file__).with_name('assemble_ios_release.py'))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def summary():
    return {'result': 'Passed', 'totalTestCount': 5, 'passedTests': 5,
            'failedTests': 0, 'skippedTests': 0, 'expectedFailures': 0}


def test_native_summary_preserves_real_counters():
    assert release.verify_xctest(summary()) == {key: value for key, value in summary().items() if key != 'result'}


@pytest.mark.parametrize('key,value', [('result', 'Failed'), ('totalTestCount', 0), ('totalTestCount', 4),
    ('passedTests', 4), ('passedTests', True), ('failedTests', 1), ('skippedTests', 1),
    ('expectedFailures', 1), ('failedTests', None)])
def test_failed_skipped_missing_or_small_native_suite_blocks_publication(key, value):
    value_set = summary(); value_set[key] = value
    with pytest.raises(ValueError):
        release.verify_xctest(value_set)


def test_audit_must_have_complete_zero_counters():
    value = {'metadata': {'vulnerabilities': {key: 0 for key in ('info', 'low', 'moderate', 'high', 'critical', 'total')}}}
    assert release.verify_audit(value)['total'] == 0
    for key in value['metadata']['vulnerabilities']:
        bad = json.loads(json.dumps(value)); bad['metadata']['vulnerabilities'][key] = 1
        with pytest.raises(ValueError):
            release.verify_audit(bad)
    with pytest.raises(ValueError):
        release.verify_audit({})


def git(checkout, *args):
    return subprocess.check_output(['git', '-C', str(checkout), *args], stderr=subprocess.PIPE).decode().strip()


def commit(checkout):
    git(checkout, 'init'); git(checkout, 'add', '.')
    git(checkout, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-m', 'synthetic source')
    return git(checkout, 'rev-parse', 'HEAD')


def test_manual_macos_identity_and_unchanged_inputs_are_required(tmp_path):
    for name in ('apps/mobile/src/main.ts', 'apps/mobile/package-lock.json', 'apps/mobile/src/signals.ts',
                 'apps/mobile/src/signals.css', 'apps/mobile/tests/signals.test.ts',
                 'apps/mobile/src/signal-diagnostics.ts', 'apps/mobile/tests/signal-diagnostics.test.ts',
                 'apps/mobile/tests/browser-signal-diagnostics.py'):
        p = tmp_path / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text('ENGINEERING_FIXTURE')
    head = commit(tmp_path)
    env = {'GITHUB_ACTIONS': 'true', 'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REPOSITORY': release.REPOSITORY,
           'RUNNER_OS': 'macOS', 'GITHUB_SHA': head, 'GITHUB_RUN_ID': '7'}
    assert release.ci_identity(env, tmp_path) == (head, 7)
    assert len(release.source_inputs(tmp_path, head)) == 8
    for key, value in [('GITHUB_ACTIONS', 'false'), ('GITHUB_EVENT_NAME', 'push'), ('RUNNER_OS', 'Linux'),
                       ('GITHUB_REPOSITORY', 'foreign/repo'), ('GITHUB_SHA', 'b' * 40), ('GITHUB_RUN_ID', '0')]:
        with pytest.raises(ValueError):
            release.ci_identity({**env, key: value}, tmp_path)
    (tmp_path / 'apps/mobile/src/main.ts').write_text('MODIFIED_AFTER_CHECKOUT')
    with pytest.raises(ValueError, match='changed after checkout'):
        release.source_inputs(tmp_path, head)


@pytest.mark.parametrize('name', ['apps/mobile/public/credentials.json', 'apps/mobile/ios/App/App/session.json',
                                'apps/mobile/public/owner.db'])
def test_tracked_private_native_inputs_are_rejected_before_export_filtering(tmp_path, name):
    path=tmp_path/name;path.parent.mkdir(parents=True);path.write_text('EXPLICIT_FAKE_PRIVATE_DATA')
    head=commit(tmp_path)
    with pytest.raises(ValueError,match='Private or runtime iOS source'):
        release.source_inputs(tmp_path,head)


def binary(platform, cpu=0x0100000C):
    return struct.pack('<IiiIIIII', 0xFEEDFACF, cpu, 0, 2, 1, 24, 0, 0) + struct.pack('<IIIIII', 0x32, 24, platform, 0, 0, 0)


@pytest.mark.parametrize('platform,cpu', [(2, 0x0100000C), (1, 0x01000007), (7, 7)])
def test_simulator_rejects_device_macos_or_wrong_architecture(tmp_path, platform, cpu):
    app = tmp_path / 'App.app'; app.mkdir()
    (app / 'Info.plist').write_bytes(plistlib.dumps({'DTPlatformName': 'iphonesimulator',
        'CFBundleSupportedPlatforms': ['iPhoneSimulator'], 'CFBundleExecutable': 'App'}))
    (app / 'App').write_bytes(binary(platform, cpu))
    with pytest.raises(ValueError):
        release.verify_simulator(app)


def junit(path, count):
    path.write_text('<testsuites><testsuite name="engineering fixture" tests="' + str(count) + '" failures="0" errors="0" skipped="0">'
                   + ''.join('<testcase name="fixture-' + str(i) + '"/>' for i in range(count)) + '</testsuite></testsuites>')


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path / 'checkout'; root.mkdir()
    mobile = root / 'apps/mobile'; build = mobile / 'build'; build.mkdir(parents=True)
    source = mobile / 'src/main.ts'; source.parent.mkdir(); source.write_text('EXPLICIT_SYNTHETIC_SOURCE')
    for name in ('src/signals.ts', 'src/signals.css', 'tests/signals.test.ts',
                 'src/signal-diagnostics.ts', 'tests/signal-diagnostics.test.ts',
                 'tests/browser-signal-diagnostics.py'):
        path = mobile / name; path.parent.mkdir(exist_ok=True); path.write_text('EXPLICIT_SYNTHETIC_SOURCE')
    for package in (mobile, root / 'apps/desktop'):
        package.mkdir(parents=True, exist_ok=True)
        (package / 'package.json').write_text(json.dumps({'version': release.VERSION}))
    (mobile / 'package-lock.json').write_text('{}')
    project = mobile / 'ios/App/App.xcodeproj/project.pbxproj'; project.parent.mkdir(parents=True)
    project.write_text('CURRENT_PROJECT_VERSION = 26;')
    dist = mobile / 'dist'; (dist / 'assets').mkdir(parents=True); (dist / 'cinematic').mkdir()
    (dist / 'index.html').write_text('<link rel="stylesheet" href="./assets/ui.css"><script type="module" src="./assets/app.js"></script>')
    (dist / 'assets/ui.css').write_text('.cinematic-mobile{background:url(/cinematic/penthouse-dusk.webp)}')
    (dist / 'assets/app.js').write_text('document.body.classList.add("cinematic-mobile");')
    scene = root / 'public/assets/cinematic/penthouse-dusk.webp'; scene.parent.mkdir(parents=True)
    scene.write_bytes(b'EXPLICIT_SYNTHETIC_SCENE'); shutil.copy2(scene, dist / 'cinematic/penthouse-dusk.webp')
    monkeypatch.setattr(release.device, 'MOBILE_ROOT', mobile)
    monkeypatch.setattr(release.device, 'CANONICAL_SCENE', scene)
    for folder, platform, dt, supported in (
        ('Debug-iphonesimulator', 7, 'iphonesimulator', 'iPhoneSimulator'),
        ('Release-iphoneos', 2, 'iphoneos', 'iPhoneOS')):
        app = build / 'DerivedData/Build/Products' / folder / 'App.app'; app.mkdir(parents=True)
        info = {'CFBundlePackageType': 'APPL', 'DTPlatformName': dt, 'CFBundleSupportedPlatforms': [supported],
                'CFBundleExecutable': 'App', 'CFBundleIdentifier': 'com.villaintrade.fixture',
                'CFBundleVersion': '26', 'CFBundleShortVersionString': release.VERSION}
        (app / 'Info.plist').write_bytes(plistlib.dumps(info)); (app / 'App').write_bytes(binary(platform))
        shutil.copytree(dist, app / 'public')
    ipa = build / 'VILLAINTRADE-iOS-UNSIGNED.ipa'
    release.device.package(build / 'DerivedData/Build/Products/Release-iphoneos/App.app', ipa)
    with zipfile.ZipFile(build / 'VILLAINTRADE-iOS-Simulator.zip', 'w') as archive:
        simulator = build / 'DerivedData/Build/Products/Debug-iphonesimulator/App.app'
        for path in simulator.rglob('*'):
            if path.is_file(): archive.write(path, 'App.app/' + path.relative_to(simulator).as_posix())
    junit(build / 'ios-mobile-unit-tests.xml', 102); junit(build / 'ios-release-gates.xml', 329)
    (build / 'ios-npm-audit.json').write_text(json.dumps({'metadata': {'vulnerabilities': {key: 0 for key in ('info', 'low', 'moderate', 'high', 'critical', 'total')}}}))
    (build / 'ios-xctest-summary.json').write_text(json.dumps(summary()))
    for name in ('ios-simulator-build.log', 'ios-device-build.log'):
        (build / name).write_text('EXPLICIT_ENGINEERING_FIXTURE\n** BUILD SUCCEEDED **\n')
    names = release.re.findall(r'func (test\w+)\(', (release.ROOT / 'apps/mobile/ios/App/AppTests/SessionOriginTests.swift').read_text())
    (build / 'ios-native-test.log').write_text('** TEST SUCCEEDED **\n' + '\n'.join(name + ' passed' for name in names))
    (root / 'docs').mkdir(); (root / 'docs/IOS_NATIVE_VERIFICATION.json').write_text('{"native_compile_verified":false}')
    # Generated artifacts are deliberately not committed; source verification
    # must compare actual source paths and ignore rebuildable dist/build files.
    (root / '.gitignore').write_text('apps/mobile/build/\napps/mobile/dist/\n')
    head = commit(root)
    return root, head


def test_complete_fixture_assembles_unsigned_artifacts_without_private_data(checkout):
    root, head = checkout
    private = root / 'owner-profile/master.key'; private.parent.mkdir(); private.write_text('NOT_A_REAL_KEY')
    report = release.assemble(root, root / 'release/new', head, 7)
    assert report['source_commit'] == head and report['verified'] is True
    assert report['device']['signed'] is False and report['physical_iphone_verified'] is False
    assert report['native_xctest']['passedTests'] == 5
    assert report['web_tests']['tests'] == 102
    names = {path.name for path in (root / 'release/new').iterdir()}
    assert names == {'VILLAINTRADE-iOS-UNSIGNED.ipa', 'VILLAINTRADE-iOS-UNSIGNED.ipa.json',
                     'VILLAINTRADE-iOS-Simulator.zip', 'IOS-VERIFICATION.json', 'VILLAINTRADE-IOS-VERIFICATION.zip',
                     'IOS-RELEASE.md', 'SHA256SUMS.txt'}
    with zipfile.ZipFile(root / 'release/new/VILLAINTRADE-IOS-VERIFICATION.zip') as archive:
        assert set(archive.namelist()) == {'evidence/' + name for name in release.EVIDENCE} | {'IOS-VERIFICATION.json'}


def test_ditto_metadata_is_accepted_only_for_compiled_files_and_directories(checkout):
    root, head=checkout; build=root/release.BUILD; simulator=build/'VILLAINTRADE-iOS-Simulator.zip'
    with zipfile.ZipFile(simulator,'a') as archive:
        for name in ('__MACOSX/._App.app','__MACOSX/App.app/._Info.plist','__MACOSX/App.app/._public'):
            archive.writestr(name,b'EXPLICIT_METADATA_FIXTURE')
    assert release.assemble(root,root/'release/metadata',head,7)['verified'] is True
    with zipfile.ZipFile(simulator,'a') as archive:
        archive.writestr('__MACOSX/App.app/._Unknown',b'NO_SUCH_COMPILED_FILE')
    with pytest.raises(ValueError,match='metadata has no compiled file'):
        release.assemble(root,root/'release/refused-metadata',head,7)


@pytest.mark.parametrize('mutation', ['failed_test', 'old_version', 'source_changed', 'bad_audit', 'missing_log', 'device_assets', 'simulator_export', 'simulator_private_data', 'simulator_symlink', 'unexpected_resource', 'changed_native_resource'])
def test_incomplete_or_mismatched_native_evidence_cannot_be_released(checkout, mutation):
    root, head = checkout; build = root / release.BUILD
    if mutation == 'failed_test':
        (build / 'ios-xctest-summary.json').write_text(json.dumps({**summary(), 'failedTests': 1}))
    elif mutation == 'old_version':
        (root / 'apps/mobile/package.json').write_text('{"version":"21.0.3"}')
    elif mutation == 'source_changed':
        (root / 'apps/mobile/src/main.ts').write_text('AFTER_BUILD_CHANGE')
    elif mutation == 'bad_audit':
        (build / 'ios-npm-audit.json').write_text('{}')
    elif mutation == 'missing_log':
        (build / 'ios-device-build.log').unlink()
    elif mutation == 'device_assets':
        (build / 'DerivedData/Build/Products/Release-iphoneos/App.app/public/assets/app.js').write_text('STALE')
    elif mutation == 'simulator_private_data':
        with zipfile.ZipFile(build / 'VILLAINTRADE-iOS-Simulator.zip', 'a') as archive:
            archive.writestr('App.app/master.key', 'ENGINEERING_FIXTURE_NOT_A_REAL_KEY')
    elif mutation == 'simulator_symlink':
        with zipfile.ZipFile(build / 'VILLAINTRADE-iOS-Simulator.zip', 'a') as archive:
            link = zipfile.ZipInfo('App.app/external'); link.create_system = 3; link.external_attr = 0o120777 << 16
            archive.writestr(link, '../../../private-owner-folder')
    elif mutation == 'unexpected_resource':
        with zipfile.ZipFile(build / 'VILLAINTRADE-iOS-Simulator.zip', 'a') as archive:
            archive.writestr('App.app/Frameworks/Unverified.framework/Unverified', 'NOT_COMPILED_HERE')
    elif mutation == 'changed_native_resource':
        app = build / 'DerivedData/Build/Products/Debug-iphonesimulator/App.app'
        (app / 'NativeAsset.car').write_bytes(b'CHANGED_AFTER_EXPORT')
    else:
        with zipfile.ZipFile(build / 'VILLAINTRADE-iOS-Simulator.zip', 'w') as archive:
            archive.writestr('App.app/Info.plist', b'INVALID')
    with pytest.raises((ValueError, KeyError)):
        release.assemble(root, root / 'release/refused', head, 7)
    assert not (root / 'release/refused/IOS-VERIFICATION.json').exists()


def test_existing_release_or_external_destination_never_overwritten(checkout, tmp_path):
    root, head = checkout; output = root / 'release/keep'; output.mkdir(parents=True)
    (output / 'owner.txt').write_text('preserve')
    for destination in (output, tmp_path / 'outside'):
        with pytest.raises(ValueError, match='Release destination'):
            release.assemble(root, destination, head, 7)
    assert (output / 'owner.txt').read_text() == 'preserve'

