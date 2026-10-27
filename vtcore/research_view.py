"""Read existing Research30 journals without initialization or write access."""
from contextlib import contextmanager,closing
from pathlib import Path
import os,sqlite3
from research30.core import Study

class SnapshotStudy(Study):
    def __init__(self,connection):self.connection=connection
    @contextmanager
    def _db(self):yield self.connection

def snapshot(root):
    configured=os.getenv('VT_RESEARCH30_DB_PATH') or os.getenv('RESEARCH30_DB_PATH')
    paths=[Path(configured).expanduser()] if configured else []
    if os.getenv('LOCALAPPDATA'):paths.append(Path(os.environ['LOCALAPPDATA'])/'VILLAINTRADE'/'Research30'/'study.sqlite')
    if os.getenv('VT_EXISTING_ROOT'):paths.append(Path(os.environ['VT_EXISTING_ROOT'])/'research30'/'local_data'/'study.sqlite')
    paths.append(Path(root)/'research30'/'local_data'/'study.sqlite')
    path=next((p.resolve() for p in paths if p.is_file()),None)
    if path is None:return {'available':False,'read_only':True,'status':'JOURNAL_NOT_FOUND','message':'No existing Research30 journal discovered. No database was created or reset.'}
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
            db.execute('PRAGMA query_only=ON');db.execute('BEGIN');summary=SnapshotStudy(db).summary()
        return {'available':True,'read_only':True,'path':str(path),'summary':summary,'collector_running_verified':False}
    except (sqlite3.Error,ValueError,KeyError,TypeError):return {'available':False,'read_only':True,'status':'JOURNAL_UNREADABLE','message':'Existing file did not match the readable study schema; no reset or repair was attempted.'}
