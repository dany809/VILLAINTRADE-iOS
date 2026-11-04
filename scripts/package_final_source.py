"""Export this exact Git commit as clean source, never private local workspaces.

All bytes come from Git blobs, not generated/modified checkout files. Runtime
modules and the complete regression suite remain; legacy release archives and
rebuildable output are omitted. Run after committing the reviewed changes.
"""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RELEASE_INPUT_POLICY = json.loads((ROOT / 'packaging/release-input-policy.json').read_text())
GENERATED_PREFIXES = ('backups/', 'previews/', 'apps/desktop/dist/',
    'packaging/backend/build/', 'packaging/backend/build-info/', 'packaging/backend/dist/',
    'apps/mobile/dist/', 'apps/mobile/build/', 'apps/mobile/public/icons/',
    'apps/mobile/public/vendor/', 'apps/mobile/ios/App/App/public/')
PRIVATE_DIRS = {'data', 'data-final', '.security', 'desktop_backups', 'upgrade_backups',
    '.upgrade-backups', 'node_modules', '__pycache__', '.pytest_cache', 'xcuserdata', 'DerivedData'}
PRIVATE_NAMES = {'master.key', 'remote-access.json', 'caddyfile.tailnet', 'desktop-settings.json',
    'remembered-session.json', 'credentials.json', 'session.json'}
PRIVATE_SUFFIXES = {'.key', '.p8', '.p12', '.pfx', '.mobileprovision', '.provisionprofile', '.cer',
    '.crt', '.pem', '.sqlite', '.sqlite3', '.db', '.pyc'}
# The strict Stage23 preservation test reads this historical hash fixture.
REQUIRED_HISTORICAL = {'STAGE23_BACKEND_HASHES.txt', 'docs/PRE_STABILIZATION_BACKEND_HASHES.txt'}


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def private_path(name: str) -> bool:
    p = PurePosixPath(name)
    lower = [part.lower() for part in p.parts]
    return (p.is_absolute() or '..' in p.parts or any(part in {d.lower() for d in PRIVATE_DIRS} or part.startswith('.venv') for part in lower)
        or p.name.lower() in PRIVATE_NAMES or p.suffix.lower() in PRIVATE_SUFFIXES
        or (p.name.lower().startswith('.env') and not p.name.lower().endswith('.example'))
        or p.name.endswith(('-wal', '-shm')))


def include_path(name: str) -> bool:
    if private_path(name): return False
    p = PurePosixPath(name)
    if p.suffix.lower() in RELEASE_INPUT_POLICY['excluded_media_suffixes']: return False
    if any(part.lower() in {value.lower() for value in RELEASE_INPUT_POLICY['excluded_reference_directories']} for part in p.parts): return False
    if name in REQUIRED_HISTORICAL: return True
    if name.startswith(GENERATED_PREFIXES): return False
    p = PurePosixPath(name)
    if p.suffix.lower() in {'.zip', '.gz', '.tar', '.exe', '.ipa', '.blockmap', '.xcresult'}: return False
    if len(p.parts) == 1:
        if re.match(r'(STAGE\d|AUDIT|SHA256_STAGE|DESKTOP_R1_SHA256|SOLANA_.*(?:AUDIT|STRUCTURE)|README_STAGE|README_START_HERE_STAGE)', p.name): return False
        if p.name in {'COMPLETION_REPORT.md', 'ENGINEERING_REPORT.md', 'SECURITY_AUDIT_REPORT.md',
            'ECOSYSTEM_REPORT.md', 'PACKAGE_MANIFEST.json', 'SOURCE_MANIFEST.json', 'package_final.py',
            'package_ecosystem.py'}:
            # package_ecosystem remains required by its security regression tests.
            return p.name == 'package_ecosystem.py'
    if name.startswith('docs/') and p.suffix.lower() not in {'.md'}: return False
    if name.startswith('apps/desktop/') and p.suffix.lower() in {'.txt', '.json'} and p.name not in {'package.json','package-lock.json'}: return False
    if name == 'tests/STAGE3_TEST_OUTPUT.txt': return False
    if name in {'.github/workflows/export-existing-archives.yml', '.github/workflows/codex-source-export.yml',
        '.github/workflows/windows-backup-baseline.yml'}: return False
    return True


def export(root: Path, output: Path, ref: str = 'HEAD'):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.PIPE)
    commit = git('rev-parse', '--verify', ref + '^{commit}').decode().strip()
    tree = git('ls-tree', '-r', '-z', commit)
    records = []
    excluded = []
    for record in tree.split(b'\0'):
        if not record: continue
        metadata, raw_name = record.split(b'\t', 1)
        mode, kind, oid = metadata.decode().split(' ')
        name = raw_name.decode('utf-8')
        if private_path(name):
            # Refuse to export a commit that accidentally tracks secrets. This
            # gives a safe path only, never the value of a private file.
            if not name.startswith(GENERATED_PREFIXES):
                raise ValueError('Refusing tracked sensitive/runtime file: ' + name)
        if not include_path(name): excluded.append(name); continue
        if mode not in {'100644', '100755'} or kind != 'blob':
            raise ValueError('Source export refuses symlink/submodule: ' + name)
        value = git('cat-file', 'blob', oid)
        if b'-----BEGIN PRIVATE KEY-----' in value or b'-----BEGIN RSA PRIVATE KEY-----' in value or b'-----BEGIN EC PRIVATE KEY-----' in value:
            # Tests may contain PEM labels as code; actual PEM bodies are
            # recognizable by their newline-delimited opening armor.
            if re.search(br'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]{20,}', value):
                raise ValueError('Refusing private signing material in: ' + name)
        records.append((name, value, mode))
    required = {'backend_host.py', 'final_app.py', 'vtcore/runtime.py', 'vtcore/brokers.py',
        'apps/desktop/package.json', 'apps/mobile/ios/App/App.xcodeproj/project.pbxproj',
        'apps/mobile/src/style.css', 'scripts/Build-Windows.ps1', 'tests/test_backend_host.py',
        'tests/test_ecosystem_packaging.py', 'package_ecosystem.py', 'STAGE23_BACKEND_HASHES.txt',
        'packaging/release-input-policy.json'}
    # Native source checksums are retained; no simulated regeneration.
    present = {name for name, _, _ in records}
    if not required <= present:
        raise ValueError('Required application source omitted: ' + ', '.join(sorted(required - present)))
    manifest = {'format': 'VILLAINTRADE clean source SHA256 v1', 'source_commit': commit,
        'source_only': True, 'private_runtime_data_included': False,
        'files': {name: digest(value) for name, value, _ in records}}
    records += [
        ('SOURCE-COMMIT.txt', (commit + '\n').encode(), '100644'),
        ('FILES_SHA256.json', json.dumps(manifest, indent=2, sort_keys=True).encode(), '100644'),
        ('SOURCE_EXPORT_NOTES.txt', ('This archive is source at commit ' + commit + '.\n'
            'No private runtime data, keys, broker accounts, reference video/frames or signed installation artifacts are included.\n'
            'Existing runtime modules, historical preservation hash fixture and ALL regression test sources remain.\n'
            'Generated mobile output must be rebuilt with npm ci and npm run build; iOS uses npm run ios:sync.\n'
            'Excluded generated/history paths: ' + str(len(excluded)) + '\n').encode(), '100644')]
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
        for name, value, mode in sorted(records):
            info = zipfile.ZipInfo('VILLAINTRADE/' + name, (2026, 10, 28, 0, 0, 0))
            info.external_attr = int(mode, 8) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, value)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None: raise ValueError('Source ZIP failed CRC verification')
        for name, value, _ in records:
            if digest(archive.read('VILLAINTRADE/' + name)) != digest(value):
                raise ValueError('Source ZIP failed content verification: ' + name)
    sha = digest(output.read_bytes())
    output.with_suffix('.zip.sha256').write_text(sha + '  ' + output.name + '\n')
    return {'source_commit': commit, 'archive': output.name, 'files': len(records),
        'excluded_paths': len(excluded), 'sha256': sha, 'bytes': output.stat().st_size,
        'crc_verified': True, 'all_included_bytes_verified': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT.parent / 'VILLAINTRADE-FINAL-SOURCE.zip')
    parser.add_argument('--ref', default='HEAD')
    args = parser.parse_args()
    print(json.dumps(export(ROOT, args.output, args.ref), indent=2))


if __name__ == '__main__': main()
