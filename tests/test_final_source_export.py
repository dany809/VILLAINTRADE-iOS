"""Clean release sources come from committed blobs, not private local profiles."""
import importlib.util
import json
from pathlib import Path
import subprocess
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('vt_source_export', ROOT / 'scripts/package_final_source.py')
source = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source)
REQUIRED = ['backend_host.py', 'final_app.py', 'vtcore/runtime.py', 'vtcore/brokers.py',
    'apps/desktop/package.json', 'apps/mobile/ios/App/App.xcodeproj/project.pbxproj',
    'apps/mobile/src/style.css', 'scripts/Build-Windows.ps1', 'tests/test_backend_host.py',
    'tests/test_ecosystem_packaging.py', 'package_ecosystem.py', 'STAGE23_BACKEND_HASHES.txt',
        'packaging/release-input-policy.json']


def repository(tmp_path):
    root = tmp_path / 'source'; root.mkdir()
    subprocess.run(['git', 'init', '--quiet', str(root)], check=True)
    for name in REQUIRED + ['backups/old-release.zip', 'apps/mobile/dist/old.js', 'STAGE15_AUDIT_REPORT.md']:
        file = root / name; file.parent.mkdir(parents=True, exist_ok=True); file.write_text('committed fixture')
    subprocess.run(['git', 'add', '.'], cwd=root, check=True)
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--quiet', '-m', 'fixture'], cwd=root, check=True)
    return root


def commit_file(root, name, value):
    path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(value)
    subprocess.run(['git', 'add', name], cwd=root, check=True)
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--quiet', '-m', 'fixture additional'], cwd=root, check=True)


def test_export_uses_exact_commit_bytes_excluding_untracked_secrets_and_rebuildable_history(tmp_path):
    root = repository(tmp_path)
    (root / 'backend_host.py').write_text('uncommitted modified source')
    (root / '.env').write_text('API_KEY=private-fixture-do-not-copy')
    output = tmp_path / 'VILLAINTRADE-FINAL-SOURCE.zip'
    result = source.export(root, output)
    assert result['crc_verified'] and result['all_included_bytes_verified']
    with zipfile.ZipFile(output) as archive:
        names = set(archive.namelist())
        assert archive.read('VILLAINTRADE/backend_host.py') == b'committed fixture'
        assert 'VILLAINTRADE/.env' not in names
        assert 'VILLAINTRADE/backups/old-release.zip' not in names
        assert 'VILLAINTRADE/apps/mobile/dist/old.js' not in names
        assert 'VILLAINTRADE/STAGE15_AUDIT_REPORT.md' not in names
        assert all('VILLAINTRADE/' + name in names for name in REQUIRED)
        manifest = json.loads(archive.read('VILLAINTRADE/FILES_SHA256.json'))
        assert manifest['source_commit'] == result['source_commit']
        assert all(source.digest(archive.read('VILLAINTRADE/' + name)) == value for name, value in manifest['files'].items())
    original = output.read_bytes()
    source.export(root, output)
    assert output.read_bytes() == original


@pytest.mark.parametrize('name', ['.env', 'master.key', 'profile/session.json', 'signing.P12', 'records.sqlite', 'phone.mobileprovision'])
def test_tracked_sensitive_files_fail_closed(tmp_path, name):
    root = repository(tmp_path)
    commit_file(root, name, 'fixture-private-data')
    with pytest.raises(ValueError, match='sensitive/runtime'):
        source.export(root, tmp_path / 'should-not-exist.zip')
    assert not (tmp_path / 'should-not-exist.zip').exists()


def test_actual_private_signing_material_refused_even_in_innocent_filename(tmp_path):
    root = repository(tmp_path)
    commit_file(root, 'new-notes.txt', '-----BEGIN PRIVATE KEY-----\n' + 'A' * 50 + '\n-----END PRIVATE KEY-----')
    with pytest.raises(ValueError, match='private signing material'):
        source.export(root, tmp_path / 'forbidden.zip')


def test_source_symlinks_are_refused(tmp_path):
    root = repository(tmp_path)
    path = root / 'external-link'
    try: path.symlink_to('/private/outside/should-not-export')
    except (OSError, NotImplementedError):
        # No skip: exercise the same Git symlink mode without OS privileges.
        blob = subprocess.check_output(['git', 'hash-object', '-w', '--stdin'], cwd=root, input=b'/private/outside')
        subprocess.run(['git', 'update-index', '--add', '--cacheinfo', '120000,' + blob.decode().strip() + ',external-link'], cwd=root, check=True)
    else: subprocess.run(['git', 'add', 'external-link'], cwd=root, check=True)
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--quiet', '-m', 'symlink fixture'], cwd=root, check=True)
    with pytest.raises(ValueError, match='symlink/submodule'):
        source.export(root, tmp_path / 'forbidden.zip')


@pytest.mark.parametrize('name', ['public/reference.mp4', 'public/REFERENCE.MOV',
    'reference-frames/frame.png', 'reference-video/clip.dat', 'docs/reference-inputs/original.txt'])
def test_reference_media_is_excluded_from_committed_source_archive(tmp_path, name):
    root = repository(tmp_path)
    commit_file(root, name, 'REFERENCE_INPUT_FIXTURE_DO_NOT_DISTRIBUTE')
    commit_file(root, 'public/assets/penthouse-dusk.webp', 'ORIGINAL_GENERATED_ASSET_FIXTURE')
    output = tmp_path / 'source.zip'
    source.export(root, output)
    with zipfile.ZipFile(output) as archive:
        assert 'VILLAINTRADE/' + name not in archive.namelist()
        assert archive.read('VILLAINTRADE/public/assets/penthouse-dusk.webp') == b'ORIGINAL_GENERATED_ASSET_FIXTURE'


def test_export_omits_generated_browser_evidence_but_keeps_current_written_report(tmp_path):
    root = repository(tmp_path)
    stale = ['docs/COUNCIL_DECISION_BROWSER_ACCEPTANCE.json',
             'docs/TERMINAL_OFFLINE_BROWSER_ACCEPTANCE.json',
             'docs/TERMINAL_CHANGE_MANIFEST.json',
             'docs/PRODUCT_BROWSER_REPORT.json',
             'docs/terminal-upgrade-preview.png']
    for name in stale:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('INHERITED_GENERATED_EVIDENCE_FIXTURE')
    current = 'docs/CINEMATIC_RELEASE_REPORT.md'
    (root / current).write_text('Current written report fixture, with verification boundaries.')
    subprocess.run(['git', 'add', 'docs'], cwd=root, check=True)
    subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                    'commit', '--quiet', '-m', 'browser evidence fixtures'], cwd=root, check=True)
    output = tmp_path / 'source.zip'
    source.export(root, output)
    with zipfile.ZipFile(output) as archive:
        names = set(archive.namelist())
        assert all('VILLAINTRADE/' + name not in names for name in stale)
        assert 'VILLAINTRADE/' + current in names
