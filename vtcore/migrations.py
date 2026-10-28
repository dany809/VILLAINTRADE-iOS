"""Fail closed before schema upgrades; never manufacture a replacement database."""
from contextlib import closing
from pathlib import Path
import sqlite3


def prepare_schema_migration(directory: Path, required_tables: set[str]):
    """Verify and snapshot the entire existing journal/key before adding tables.

    The caller holds the managed backend data lease in production. A new data
    directory needs no backup; an already migrated journal is not rewritten.
    A migration always takes a fresh snapshot, even when an earlier verified
    daily snapshot exists, because that earlier copy may predate today's data.
    Research30 journals are not opened or modified by this guard.
    """
    directory = Path(directory)
    path = directory / 'villaintrade.sqlite'
    if not path.exists(): return {'required': False, 'reason': 'new_data_directory'}
    from backend_host import HostError, backup_data, verify_existing_data
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            present = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except (OSError, sqlite3.Error):
        raise HostError('The existing journal could not be inspected before migration. No data was reset or migrated.') from None
    if required_tables <= present:
        return {'required': False, 'reason': 'schema_already_current'}
    verify_existing_data(directory)
    result = backup_data(directory, force=True)
    if not result.get('verified'):
        raise HostError('A verified pre-migration backup is required. No schema change was performed.')
    return {'required': True, 'verified': True, 'created': bool(result.get('created'))}
