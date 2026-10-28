"""Engineering helper checks, not evidence of an installed Windows upgrade."""
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest
from vtcore.security import Security
from vtcore.store import Store

spec=importlib.util.spec_from_file_location('upgrade_fixture',Path(__file__).resolve().parents[1]/'packaging/backend/upgrade_fixture.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


@pytest.fixture
def workspace(tmp_path):
    (tmp_path/'backend').mkdir();(tmp_path/'native').mkdir()
    path=tmp_path/'backend/villaintrade.sqlite'
    store=Store(path);Security(path,tmp_path/'backend').setup('Engineering-upgrade-unit-password')
    store.event('user_message',{'message':'Engineering-only preservation record'})
    (tmp_path/'native/desktop-settings.json').write_text(json.dumps({'dataDir':str(tmp_path/'backend'),'port':8123,'closeToTray':False,'notifications':False,'launchAtLogin':False}))
    (tmp_path/'native/remembered-device-fixture.bin').write_bytes(b'UNIT-ONLY-NOT-DPAPI')
    fixture.initialize_research(tmp_path);fixture.snapshot(tmp_path)
    return tmp_path


def test_exact_and_recovered_fixtures_preserve_real_schema_dates_encryption_and_rows(workspace):
    assert fixture.verify(workspace)['passed']
    report=fixture.verify(workspace,recovered=True)
    assert report['encrypted_fixture_decrypted']
    assert report['backend_preferences_preserved']
    assert report['preserved_preference_keys']==['research19_path','watchlist']
    store=Store(workspace/'backend/villaintrade.sqlite')
    assert store.get('research19_path')==str((workspace/'research30.sqlite').resolve())
    assert store.get('watchlist')==[{'market':'crypto','symbol':'ENGINEERING_FIXTURE','timeframe':'5m','source':'engineering_fixture'}]
    assert store.get('monitor_enabled') is None
    assert store.get('research19_enabled') is None
    with closing(fixture.connect(workspace/'research30.sqlite')) as db:
        assert db.execute('SELECT start_utc,end_utc FROM study').fetchone()==('2020-01-01T00:00:00+00:00','2020-01-31T00:00:00+00:00')
        assert db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==1
        assert json.loads(db.execute('SELECT analysis_json FROM observations').fetchone()[0])['synthetic_fixture']


@pytest.mark.parametrize('name',['backend/master.key','research30.sqlite','native/remembered-device-fixture.bin','native/desktop-settings.json'])
def test_installer_byte_changes_are_rejected(workspace,name):
    with (workspace/name).open('ab') as out:out.write(b'changed')
    with pytest.raises(AssertionError):fixture.verify(workspace)


def test_new_runtime_events_are_allowed_but_old_journal_rewrites_are_rejected(workspace):
    store=Store(workspace/'backend/villaintrade.sqlite');store.event('system_event',{'fixture':True})
    store.set('last_cycle',123)
    assert fixture.verify(workspace,recovered=True)['passed']
    with store.db() as db:db.execute("UPDATE final_journal SET payload='{}' WHERE id=1")
    with pytest.raises(AssertionError,match='final_journal'):fixture.verify(workspace,recovered=True)


@pytest.mark.parametrize('name',['watchlist','research19_path'])
def test_recovery_cannot_delete_a_backend_preference(workspace,name):
    with closing(sqlite3.connect(workspace/'backend/villaintrade.sqlite')) as db:
        db.execute('DELETE FROM final_state WHERE key=?',(name,));db.commit()
    with pytest.raises(AssertionError,match='backend preference'):fixture.verify(workspace,recovered=True)


@pytest.mark.parametrize('name,value',[('watchlist',[]),('research19_path','changed-study.sqlite')])
def test_recovery_cannot_change_a_backend_preference(workspace,name,value):
    Store(workspace/'backend/villaintrade.sqlite').set(name,value)
    with pytest.raises(AssertionError,match='backend preference'):fixture.verify(workspace,recovered=True)


def test_recovery_cannot_reset_a_native_preference(workspace):
    path=workspace/'native/desktop-settings.json';value=json.loads(path.read_text());value['notifications']=True;path.write_text(json.dumps(value))
    with pytest.raises(AssertionError,match='preference'):fixture.verify(workspace,recovered=True)


def test_fixture_refuses_to_overwrite_existing_research(workspace):
    with pytest.raises(AssertionError,match='overwrite'):fixture.initialize_research(workspace)
