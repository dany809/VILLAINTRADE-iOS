"""Database ownership regressions: deterministic close, never a GC workaround.

Connection references deliberately remain alive after context exit. Windows can
then release/rename/delete the database immediately, without changing teardown.
All data, accounts and credentials below are isolated engineering fixtures.
"""
from contextlib import closing
import sqlite3
import pytest
import vtcore.security as security_module
from vtcore.execution import Gateway, GatewayError
from vtcore.security import Security, SecurityError


def assert_closed(connection):
    with pytest.raises(sqlite3.ProgrammingError,match='closed'):
        connection.execute('SELECT 1')


def test_connection_context_commits_closes_and_retains_materialized_row_values(tmp_path):
    path=tmp_path/'commit.sqlite'
    with security_module._connect(path) as connection:
        connection.execute('CREATE TABLE items(id INTEGER PRIMARY KEY,value TEXT)')
        connection.execute('INSERT INTO items VALUES(1,?)',('persisted',))
        row=connection.execute('SELECT id,value FROM items').fetchone()
        assert connection.execute('PRAGMA foreign_keys').fetchone()[0]==1
    assert row['id']==1 and row['value']=='persisted'
    assert_closed(connection)
    with closing(sqlite3.connect(path)) as fresh:
        assert fresh.execute('SELECT value FROM items').fetchone()[0]=='persisted'


def test_connection_context_rolls_back_and_closes_on_body_failure(tmp_path):
    path=tmp_path/'rollback.sqlite'
    with closing(sqlite3.connect(path)) as initial:
        initial.execute('CREATE TABLE items(value TEXT)');initial.commit()
    with pytest.raises(RuntimeError,match='fixture failure'):
        with security_module._connect(path) as connection:
            connection.execute('INSERT INTO items VALUES(?)',('must roll back',))
            raise RuntimeError('fixture failure')
    assert_closed(connection)
    with closing(sqlite3.connect(path)) as fresh:
        assert fresh.execute('SELECT count(*) FROM items').fetchone()[0]==0


def test_explicit_commit_before_failure_remains_durable_and_connection_closes(tmp_path):
    """Failed-login counters intentionally commit before raising SecurityError."""
    path=tmp_path/'explicit-commit.sqlite'
    with closing(sqlite3.connect(path)) as initial:
        initial.execute('CREATE TABLE attempts(value TEXT)');initial.commit()
    with pytest.raises(SecurityError,match='fixture rejected login'):
        with security_module._connect(path) as connection:
            connection.execute('INSERT INTO attempts VALUES(?)',('retained attempt',))
            connection.commit()
            raise SecurityError('fixture rejected login')
    assert_closed(connection)
    with closing(sqlite3.connect(path)) as fresh:
        assert fresh.execute('SELECT value FROM attempts').fetchone()[0]=='retained attempt'


def test_early_return_closes_connection_and_its_cursor(tmp_path):
    retained=[]
    def read_and_return():
        with security_module._connect(tmp_path/'early.sqlite') as connection:
            cursor=connection.execute('SELECT 7 AS value')
            retained.extend((connection,cursor))
            return cursor.fetchone()
    row=read_and_return()
    assert row['value']==7
    assert_closed(retained[0])
    with pytest.raises(sqlite3.ProgrammingError,match='closed'):
        retained[1].fetchone()


def test_connection_is_closed_when_pragma_initialization_fails(tmp_path,monkeypatch):
    original=sqlite3.connect;retained=[]
    class FailingInitialization(sqlite3.Connection):
        def execute(self,sql,*args,**kwargs):
            if sql=='PRAGMA foreign_keys=ON':
                raise sqlite3.OperationalError('fixture pragma initialization failure')
            return super().execute(sql,*args,**kwargs)
    def connect(*args,**kwargs):
        connection=original(*args,**kwargs,factory=FailingInitialization)
        retained.append(connection)
        return connection
    monkeypatch.setattr(security_module.sqlite3,'connect',connect)
    with pytest.raises(sqlite3.OperationalError,match='fixture pragma initialization'):
        with security_module._connect(tmp_path/'configuration.sqlite'):
            pytest.fail('The context body must not run after initialization failed')
    assert len(retained)==1
    assert_closed(retained[0])


def test_security_and_gateway_release_all_owned_handles_before_file_move(tmp_path,monkeypatch):
    original=sqlite3.connect;retained=[]
    def connect(*args,**kwargs):
        connection=original(*args,**kwargs)
        retained.append(connection)
        return connection
    monkeypatch.setattr(security_module.sqlite3,'connect',connect)
    path=tmp_path/'state.db'
    security=Security(path)
    security.setup('Fixture-only-lifecycle-password-87!')
    session=security.login('Fixture-only-lifecycle-password-87!')
    assert security.verify(session['token'])['two_factor'] is False
    assert security.status()['configured']
    security.credentials.set('fixture.provider',{'api_key':'fixture-only-never-live'})
    assert security.credentials.get('fixture.provider')['api_key']=='fixture-only-never-live'
    assert security.credentials.names()==['fixture.provider']
    security.credentials.delete('fixture.provider')
    assert security.credentials.get('fixture.provider') is None
    gateway=Gateway(path,security)
    gateway.emergency_stop(session['token'],True)
    assert gateway.status()['emergency_stop'] is True
    assert gateway.verify_audit() and gateway.events()
    assert gateway.list_proposals()==[]
    with pytest.raises(GatewayError,match='Proposal not found'):
        gateway.get_proposal('fixture-missing-proposal')
    with pytest.raises(SecurityError,match='Invalid password'):
        security.login('fixture-rejected-password')
    security.logout(session['token'])
    with pytest.raises(SecurityError,match='Session expired or invalid'):
        security.verify(session['token'])
    assert len(retained)>=15
    # Retaining the objects makes an accidental reliance on destruction/GC
    # observable on Linux too, before native Windows checks the file handles.
    for connection in retained:
        assert_closed(connection)
    moved=tmp_path/'moved-state.db'
    path.replace(moved)
    with closing(original(moved)) as database:
        assert database.execute('SELECT count(*) FROM gate_events').fetchone()[0]>=1
        assert database.execute('SELECT count(*) FROM auth_attempts').fetchone()[0]==1
    moved.unlink()
    assert not moved.exists()
