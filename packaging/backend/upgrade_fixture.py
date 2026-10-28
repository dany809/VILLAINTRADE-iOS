"""Private, disposable old→new Windows installer fixtures. Never owner data.

No fixture credential, database, key or observation is an uploadable artifact.
Public output contains only integrity digests/counts and explicit fixture labels.
"""
from __future__ import annotations
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
MARKER='Engineering-only encrypted upgrade fixture; no provider permission.'
STABLE_TABLES=('auth_admin','auth_credentials','final_journal','final_research')
STABLE_BACKEND_KEYS=('research19_path','watchlist')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def connect(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
    assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
    return db


def rows(path,table):
    with closing(connect(path)) as db:
        return {str(row[0]):hashlib.sha256(json.dumps([{'type':type(value).__name__,'value':value.hex() if isinstance(value,bytes) else value} for value in row[1:]],separators=(',',':')).encode()).hexdigest()
                for row in db.execute('SELECT rowid,* FROM "'+table+'" ORDER BY rowid')}


def backend_preferences(path):
    with closing(connect(path)) as db:
        return {key:json.loads(value) for key,value in db.execute(
            'SELECT key,value FROM final_state WHERE key IN (?,?)',STABLE_BACKEND_KEYS)}


def initialize_research(workspace):
    from research30.core import Study
    workspace.mkdir(parents=True,exist_ok=True)
    path=workspace/'research30.sqlite'
    assert not path.exists(), 'Refusing to overwrite an existing study'
    study=Study(path);start=datetime(2020,1,1,tzinfo=timezone.utc);study.start(start)
    mint='So11111111111111111111111111111111111111112'
    study.add_token(mint,source='ENGINEERING_FIXTURE',now=start)
    with study._db() as db:
        db.execute("INSERT INTO observations(mint,seen_utc,bucket_utc,price_usd,liquidity_usd,pair,dex,decision,analysis_json) VALUES(?,?,?,?,?,?,?,?,?)",
                   (mint,'2020-01-01T00:05:00+00:00','2020-01-01T00:00:00+00:00',1.0,0.0,'engineering-fixture','NO_PROVIDER','HOLD',json.dumps({'synthetic_fixture':True,'not_market_evidence':True})))
        db.execute("INSERT INTO events(seen_utc,status,detail) VALUES(?,?,?)",('2020-01-01T00:05:00+00:00','ENGINEERING_FIXTURE','Synthetic preservation fixture. No collector or provider invoked.'))
    return {'synthetic_fixture':True,'study_start':'2020-01-01T00:00:00+00:00','provider_observations':0}


def snapshot(workspace):
    from cryptography.fernet import Fernet
    db_path=workspace/'backend/villaintrade.sqlite';key=workspace/'backend/master.key'
    # Insert an explicitly non-provider value into the old app's existing vault
    # format, without constructing a newer Security object or migrating schema.
    preferences={'research19_path':str((workspace/'research30.sqlite').resolve()),
                 'watchlist':[{'market':'crypto','symbol':'ENGINEERING_FIXTURE','timeframe':'5m','source':'engineering_fixture'}]}
    with closing(sqlite3.connect(db_path)) as db:
        db.execute('INSERT INTO auth_credentials(name,ciphertext,updated) VALUES(?,?,?)',
                   ('engineering.upgrade',Fernet(key.read_bytes()).encrypt(json.dumps({'fixture':MARKER}).encode()),time.time()))
        # These user preferences use the existing 20.0.0 schema. No monitor,
        # collector, broker or execution flag is enabled by this fixture.
        db.executemany('INSERT INTO final_state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                       [(name,json.dumps(value)) for name,value in preferences.items()])
        db.commit();db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    files=['backend/villaintrade.sqlite','backend/master.key','research30.sqlite','native/desktop-settings.json']
    files.extend(p.relative_to(workspace).as_posix() for p in (workspace/'native').glob('remembered-device-*.bin'))
    assert len(files)==5, 'Expected exactly one actual DPAPI remembered credential'
    value={'files':{name:digest(workspace/name) for name in files},'rows':{table:rows(db_path,table) for table in STABLE_TABLES},
           'backend_preferences':backend_preferences(db_path),
           'settings':json.loads((workspace/'native/desktop-settings.json').read_text(encoding='utf-8-sig'))}
    (workspace/'preservation-snapshot.json').write_text(json.dumps(value),encoding='utf-8')
    return {'snapshot_verified':True,'file_count':len(files),'preserved_rows':{k:len(v) for k,v in value['rows'].items()},
            'database_sha256':value['files']['backend/villaintrade.sqlite'],'master_key_sha256':value['files']['backend/master.key'],
            'research30_sha256':value['files']['research30.sqlite']}


def verify(workspace,*,recovered=False):
    value=json.loads((workspace/'preservation-snapshot.json').read_text())
    db_path=workspace/'backend/villaintrade.sqlite'
    if not recovered:
        assert all(digest(workspace/name)==expected for name,expected in value['files'].items()), 'Installer changed existing workspace bytes'
    else:
        from cryptography.fernet import Fernet
        for name,expected in value['files'].items():
            if name not in ('backend/villaintrade.sqlite','native/desktop-settings.json'):
                assert digest(workspace/name)==expected, 'Upgrade changed a key, research journal or DPAPI credential'
        for table,expected in value['rows'].items():
            actual=rows(db_path,table)
            assert all(actual.get(key)==digest for key,digest in expected.items()), 'Upgrade lost or rewrote preserved '+table+' rows'
        assert backend_preferences(db_path)==value['backend_preferences'], 'Upgrade lost or changed a backend preference'
        settings=json.loads((workspace/'native/desktop-settings.json').read_text(encoding='utf-8-sig'))
        for name in ('dataDir','port','closeToTray','notifications','launchAtLogin'):
            assert settings[name]==value['settings'][name], 'Upgrade reset a native preference'
        with closing(connect(db_path)) as db:
            ciphertext=db.execute("SELECT ciphertext FROM auth_credentials WHERE name='engineering.upgrade'").fetchone()[0]
            assert json.loads(Fernet((workspace/'backend/master.key').read_bytes()).decrypt(ciphertext))=={'fixture':MARKER}
    return {'passed':True,'phase':'recovered' if recovered else 'installed_before_first_launch','byte_preservation_before_launch':not recovered,
            'original_database_sha256':value['files']['backend/villaintrade.sqlite'],'master_key_sha256':value['files']['backend/master.key'],
            'research30_sha256':value['files']['research30.sqlite'],'existing_table_rows_preserved':{k:len(v) for k,v in value['rows'].items()},
            'backend_preferences_preserved':recovered,'preserved_preference_keys':sorted(value['backend_preferences']),
            'encrypted_fixture_decrypted':recovered,'synthetic_research_only':True,'financial_transactions':0}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('phase',choices=('research','snapshot','before-launch','recovered'));parser.add_argument('--workspace',type=Path,required=True);args=parser.parse_args()
    workspace=args.workspace.resolve();temporary=Path(os.environ.get('RUNNER_TEMP','/nonexistent')).resolve()
    assert os.name=='nt' and os.environ.get('GITHUB_ACTIONS')=='true' and temporary in workspace.parents, 'Restricted to a disposable Windows CI workspace'
    result=initialize_research(workspace) if args.phase=='research' else snapshot(workspace) if args.phase=='snapshot' else verify(workspace,recovered=args.phase=='recovered')
    print(json.dumps(result))


if __name__=='__main__':main()
