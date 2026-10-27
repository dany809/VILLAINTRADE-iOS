from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import hashlib
import sqlite3
import pytest
from fastapi import HTTPException
from research30.core import Study
from desktop_routes import research_status


def test_missing_journal_is_not_created(tmp_path, monkeypatch):
    p=tmp_path/'missing'/'study.sqlite'
    monkeypatch.setenv('RESEARCH30_DB_PATH',str(p))
    assert research_status()['status']=='JOURNAL_NOT_FOUND'
    assert not p.parent.exists()


def test_summary_matches_study_and_does_not_write(tmp_path, monkeypatch):
    p=tmp_path/'study.sqlite';s=Study(p)
    s.start(datetime.now(timezone.utc)-timedelta(days=4))
    s.log('SCAN_OK','test fixture');s.log('FETCH_UNAVAILABLE','test fixture')
    before=hashlib.sha256(p.read_bytes()).hexdigest()
    monkeypatch.setenv('RESEARCH30_DB_PATH',str(p))
    result=research_status()
    assert result['status']=='RECENT_SCAN'
    assert result['collector_running_verified'] is False
    assert result['summary']['fetch_errors']==1
    assert result['summary']['logged_events']==2
    assert result['summary']['start_utc']==s.metadata()['start_utc']
    assert hashlib.sha256(p.read_bytes()).hexdigest()==before
    with sqlite3.connect(p) as db:
        db.execute('INSERT INTO events(seen_utc,status,detail) VALUES(?,?,?)',('2026-01-01','TEST','unlocked'))


def test_corrupt_database_is_not_replaced(tmp_path, monkeypatch):
    p=tmp_path/'study.sqlite';p.write_bytes(b'not a database')
    monkeypatch.setenv('RESEARCH30_DB_PATH',str(p))
    with pytest.raises(HTTPException) as e:research_status()
    assert e.value.status_code==503
    assert p.read_bytes()==b'not a database'


def test_stale_scan_does_not_claim_running(tmp_path, monkeypatch):
    p=tmp_path/'study.sqlite';s=Study(p)
    now=datetime.now(timezone.utc);s.start(now-timedelta(days=2));s.log('SCAN_OK','old',now-timedelta(hours=2))
    monkeypatch.setenv('RESEARCH30_DB_PATH',str(p))
    assert research_status()['status']=='STALE'


def test_configured_path_wins_over_localappdata(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'other'))
    monkeypatch.setenv('RESEARCH30_DB_PATH',str(tmp_path/'chosen.sqlite'))
    assert research_status()['path']==str(tmp_path/'chosen.sqlite')


def test_import_preserves_source_and_refuses_overwrite(tmp_path):
    from import_existing_state import import_state
    source=tmp_path/'old';target=tmp_path/'new';source.mkdir();target.mkdir()
    (source/'main.py').write_text('');(source/'.env').write_text('EXAMPLE=value')
    with sqlite3.connect(source/'villaintrade.db') as db:
        db.execute('create table example(value integer)');db.execute('insert into example values(7)')
    assert import_state(source,target)==2
    assert (source/'.env').read_text()=='EXAMPLE=value'
    with sqlite3.connect(target/'villaintrade.db') as db:assert db.execute('select value from example').fetchone()[0]==7
    with pytest.raises(ValueError):import_state(source,target)
    assert (target/'.env').read_text()=='EXAMPLE=value'
