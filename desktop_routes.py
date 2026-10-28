"""Desktop integration: read the existing Research30 journal, never initialize it."""
from contextlib import contextmanager, closing
from pathlib import Path
from datetime import datetime, timezone
import os
import sqlite3
from fastapi import APIRouter, Depends, HTTPException
from solana_research_routes import authenticated
from research30.core import Study, parse_time

router = APIRouter(prefix='/desktop', dependencies=[Depends(authenticated)])


def journal_path():
    configured = os.getenv('RESEARCH30_DB_PATH', '').strip()
    if configured:
        return Path(configured).expanduser().resolve()
    local = os.getenv('LOCALAPPDATA', '').strip()
    if local:
        return Path(local) / 'VILLAINTRADE' / 'Research30' / 'study.sqlite'
    return Path(__file__).resolve().parent / 'research30' / 'local_data' / 'study.sqlite'


class SnapshotStudy(Study):
    """Reuse the study's definitions within a single read-only SQLite snapshot."""
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def _db(self):
        yield self.connection


@router.get('/research30')
def research_status():
    path = journal_path()
    if not path.is_file():
        return {'available': False, 'status': 'JOURNAL_NOT_FOUND', 'path': str(path),
                'message': 'No existing study at this location. Your running study may be in another folder.',
                'read_only': True}
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=3)) as connection:
            connection.execute('PRAGMA query_only=ON')
            connection.execute('BEGIN')
            summary = SnapshotStudy(connection).summary()
        last = summary['last_completed_scan_utc']
        age = (datetime.now(timezone.utc) - parse_time(last)).total_seconds() if last else None
        status = ('NOT_STARTED' if not summary['started'] else 'COMPLETE' if summary['completed']
                  else 'NO_COMPLETED_SCAN' if age is None else 'STALE' if age > 1800 else 'RECENT_SCAN')
        return {'available': True, 'status': status, 'path': str(path), 'read_only': True,
                'scan_age_seconds': age, 'summary': summary,
                'collector_running_verified': False}
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        raise HTTPException(503, 'Existing research journal could not be read. Check its format and availability; no reset was attempted.') from None
