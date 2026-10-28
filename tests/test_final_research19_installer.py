"""Execute the preservation verifier embedded in the Windows helper.

These are real SQLite backup/content/date/ownership checks. PowerShell and MT5
are not executed in the Linux engineering environment.
"""
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
import json,sqlite3

import pytest
from research30.core import Study
from research30.cli import _single_run_lock
from research.market_data import Evidence

ROOT=Path(__file__).resolve().parents[1]
START=datetime(2026,10,20,16,54,23,tzinfo=timezone.utc)


def verifier():
    script=(ROOT/'Install-Research30-Resilient.ps1').read_text(encoding='utf-8')
    code=script.split("$vtVerifyCode=@'\n",1)[1].split("\n'@",1)[0]
    namespace={'__name__':'verification_test'}
    exec(compile(code,'embedded_research_preservation.py','exec'),namespace)
    return namespace['verify_backup'],namespace['logical_fingerprint']


def study_at(path,start=START):
    study=Study(path);study.start(start)
    stamp=start+timedelta(hours=1)
    study.add_token('A'*32,source='ENGINEERING_FIXTURE',now=stamp)
    evidence=Evidence(mint='A'*32,pair='B'*32,dex='fixture',observed_at=stamp.isoformat(),source_url='FIXTURE_ONLY',price_usd=Decimal('.01'),liquidity_usd=Decimal('100000'),volume_h24_usd=Decimal('200000'),volume_h1_usd=Decimal('50000'),change_h1_pct=Decimal('10'),change_h24_pct=Decimal('12'),buys_h1=60,sells_h1=30,pair_created_ms=None)
    study.insert(evidence,now=stamp)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE extra_preserved(k TEXT PRIMARY KEY,value BLOB) WITHOUT ROWID')
        db.execute('INSERT INTO extra_preserved VALUES(?,?)',('custom',b'private fixture data'))
        db.execute('INSERT INTO extra_preserved VALUES(?,?)',('nonfinite_legacy_value',float('inf')))
    return study


def test_verified_backup_preserves_every_table_and_original_window(tmp_path):
    original=tmp_path/'study.sqlite';backup=tmp_path/'backups'/'study.sqlite'
    study=study_at(original)
    before_meta=study.metadata();before_observations=study.observations()
    verify,fingerprint=verifier();report=verify(original,backup)
    assert report['backup_verified'] is True and report['source_modified'] is False and report['observer_started'] is False
    assert report['row_counts']['observations']==1 and report['row_counts']['extra_preserved']==2
    assert study.metadata()==before_meta and study.observations()==before_observations
    with sqlite3.connect(original) as source,sqlite3.connect(backup) as copied:
        assert fingerprint(source)==fingerprint(copied)
        assert copied.execute("SELECT value FROM extra_preserved WHERE k='custom'").fetchone()[0]==b'private fixture data'
        assert copied.execute("SELECT value FROM extra_preserved WHERE k='nonfinite_legacy_value'").fetchone()[0]==float('inf')
    assert 'private fixture data' not in json.dumps(report)


def test_wrong_experiment_is_not_reset_or_migrated(tmp_path):
    original=tmp_path/'wrong.sqlite';study=study_at(original,START+timedelta(days=1));before=study.metadata()
    verify,_=verifier()
    with pytest.raises(RuntimeError,match='dates differ'):verify(original,tmp_path/'backup.sqlite')
    assert study.metadata()==before and not (tmp_path/'backup.sqlite').exists()


def test_missing_study_is_not_created_and_existing_backup_not_overwritten(tmp_path):
    verify,_=verifier()
    with pytest.raises(RuntimeError,match='not found'):verify(tmp_path/'missing.sqlite',tmp_path/'snapshot.sqlite')
    assert not (tmp_path/'missing.sqlite').exists()
    original=tmp_path/'study.sqlite';study_at(original)
    snapshot=tmp_path/'snapshot.sqlite';snapshot.write_bytes(b'KEEP_EXISTING_BACKUP')
    with pytest.raises(RuntimeError,match='already exists'):verify(original,snapshot)
    assert snapshot.read_bytes()==b'KEEP_EXISTING_BACKUP'


def test_active_collector_ownership_blocks_installation(tmp_path):
    original=tmp_path/'study.sqlite';study_at(original);verify,_=verifier()
    with _single_run_lock(original):
        with pytest.raises(RuntimeError,match='already running'):verify(original,tmp_path/'backup.sqlite')
    assert not (tmp_path/'backup.sqlite').exists()


def test_incompatible_or_corrupt_database_is_never_replaced(tmp_path):
    original=tmp_path/'bad.sqlite';original.write_bytes(b'NOT_SQLITE_ENGINEERING_FIXTURE');before=original.read_bytes();verify,_=verifier()
    with pytest.raises(sqlite3.DatabaseError):verify(original,tmp_path/'backup.sqlite')
    assert original.read_bytes()==before and not (tmp_path/'backup.sqlite').exists()
