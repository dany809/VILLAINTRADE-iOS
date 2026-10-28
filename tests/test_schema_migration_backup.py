"""Schema changes preserve exact old data and key before any new tables exist."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest
from backend_host import HostError, backup_data, verify_snapshot
from vtcore.migrations import prepare_schema_migration
from vtcore.runtime import Runtime


def test_new_directory_not_created_by_migration_preflight(tmp_path):
    target = tmp_path / 'missing'
    assert prepare_schema_migration(target, {'future_table'})['required'] is False
    assert not target.exists()


def test_migration_takes_fresh_verified_copy_even_after_daily_snapshot(tmp_path):
    runtime = Runtime(tmp_path)
    runtime.security.setup('Fixture-password-before-migration91!')
    runtime.security.credentials.set('provider', {'api_key': 'fixture-never-logged'})
    first = backup_data(tmp_path)
    with closing(sqlite3.connect(runtime.db_path)) as db:
        db.execute('CREATE TABLE preserved_records(id INTEGER, note TEXT, raw BLOB)')
        db.execute('INSERT INTO preserved_records VALUES(1,?,?)', ('original study', b'\x00\xff')); db.commit()
    database = tmp_path / 'villaintrade.sqlite'
    before = hashlib.sha256(database.read_bytes()).hexdigest()
    key = (tmp_path / 'master.key').read_bytes()
    result = prepare_schema_migration(tmp_path, {'future_table'})
    assert result == {'required': True, 'verified': True, 'created': True}
    snapshots = list((tmp_path / 'desktop_backups').glob('native_*'))
    assert len(snapshots) == 2
    latest = next(p for p in snapshots if str(p) != first['path'])
    assert verify_snapshot(latest)
    with closing(sqlite3.connect(latest / 'villaintrade.sqlite')) as db:
        assert db.execute('SELECT * FROM preserved_records').fetchone() == (1, 'original study', b'\x00\xff')
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='future_table'").fetchone()[0] == 0
    assert (latest / 'master.key').read_bytes() == key == (tmp_path / 'master.key').read_bytes()
    assert hashlib.sha256(database.read_bytes()).hexdigest() == before
    manifest = json.loads((latest / 'verification.json').read_text())
    assert manifest['original_database_modified'] is False and manifest['research_journal_accessed'] is False
    assert 'fixture-never-logged' not in json.dumps(manifest)


def test_current_schema_does_not_generate_another_snapshot(tmp_path):
    Runtime(tmp_path)
    assert prepare_schema_migration(tmp_path, {'auth_admin', 'auth_credentials'}) == {
        'required': False, 'reason': 'schema_already_current'}
    assert not (tmp_path / 'desktop_backups').exists()


def test_corrupt_existing_data_never_migrated_or_replaced(tmp_path):
    database = tmp_path / 'villaintrade.sqlite'
    original = b'corrupt existing private data'
    database.write_bytes(original)
    with pytest.raises(HostError): prepare_schema_migration(tmp_path, {'future_table'})
    assert database.read_bytes() == original
    assert not (tmp_path / 'master.key').exists()
