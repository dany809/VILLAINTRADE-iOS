"""Consistent SQLite migration / verification; standard library only.

For safe offline usage AFTER the user stops the research collector.
Source journal is never deleted, truncated, overwritten, or reset.
"""
from __future__ import annotations
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3


def inspect(dbpath:Path):
    with closing(sqlite3.connect(str(dbpath),timeout=30)) as db:
        integrity=db.execute('PRAGMA quick_check').fetchone()[0]
        if integrity!='ok':
            raise RuntimeError('SQLite integrity check failed: '+str(integrity))
        row=db.execute('SELECT start_utc,end_utc,mode FROM study WHERE id=1').fetchone()
        if row is None or row[2]!='READ_ONLY':
            raise RuntimeError('No existing READ_ONLY study; refusing to invent new study dates')
        # Unlike counts alone, this checksum detects conflicting same-size journals.
        digest=hashlib.sha256()
        for table,order in [('study','id'),('tokens','mint'),('observations','id'),('events','id')]:
            digest.update(table.encode('ascii'))
            for record in db.execute(f'SELECT * FROM {table} ORDER BY {order}'):
                digest.update(json.dumps(record,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
                digest.update(b'\n')
        return {'start':row[0],'end':row[1],'mode':row[2],
                'row_digest_sha256':digest.hexdigest(),
                'tokens':db.execute('SELECT COUNT(*) FROM tokens').fetchone()[0],
                'observations':db.execute('SELECT COUNT(*) FROM observations').fetchone()[0],
                'events':db.execute('SELECT COUNT(*) FROM events').fetchone()[0],
                'integrity':integrity}


def copy_offline(source:Path,target:Path):
    source=source.resolve()
    target=target.resolve()
    if source==target:
        raise RuntimeError('Source and target must be different paths')
    if not source.is_file():
        raise RuntimeError('Original research database not found; refusing to start a new study')
    original=inspect(source)
    if target.exists():
        existing=inspect(target)
        if existing != original:
            raise RuntimeError('Destination already exists with different observations or study dates; manual reconciliation required')
        return {'action':'already_identical','source':original,'destination':existing}
    target.parent.mkdir(parents=True,exist_ok=True)
    temp=target.with_suffix('.migration-tmp.sqlite')
    if temp.exists():
        raise RuntimeError('Old migration temp file present; inspect before retrying')
    try:
        with closing(sqlite3.connect(str(source),timeout=30)) as src, \
             closing(sqlite3.connect(str(temp),timeout=30)) as dst:
            src.backup(dst,pages=100,sleep=0.05)
            dst.commit()
        # Both SQLite handles MUST be closed before rename/delete on Windows.
        copied=inspect(temp)
        if copied!=original:
            raise RuntimeError('SQLite snapshot contents failed source equality verification')
        os.replace(temp,target)
        return {'action':'copied_and_verified','source':original,'destination':copied}
    finally:
        if temp.exists():
            temp.unlink()


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',required=True)
    p.add_argument('--destination',required=True)
    a=p.parse_args()
    print(json.dumps(copy_offline(Path(a.source),Path(a.destination)),indent=2))

if __name__=='__main__':
    main()
