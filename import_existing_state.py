"""One-time import into a clean release folder. Never alters the source project."""
import sys, shutil, sqlite3, tempfile, os
from pathlib import Path
from contextlib import closing


def import_state(source, target):
    source=Path(source).expanduser().resolve();target=Path(target).resolve()
    if source==target or not (source/'main.py').is_file():
        raise ValueError('Choose the original project folder containing main.py.')
    # Explicit allowlist. The shared LOCALAPPDATA journals stay in place.
    relative=['.env','.security_auth.json','villaintrade.db','devnet_lab.db','research30/local_data/study.sqlite']
    if not (source/'.env').exists() and (source/'.env.py').is_file():relative[0]='.env.py'
    pairs=[(source/r,target/('.env' if r=='.env.py' else r)) for r in relative if (source/r).is_file()]
    if not pairs:raise ValueError('No supported local configuration or journals found.')
    for src,dest in pairs:
        if src.is_symlink():raise ValueError('Symbolic links are not imported.')
        if dest.exists():raise ValueError('Destination already contains local state. Use a freshly extracted release folder.')
    with tempfile.TemporaryDirectory(prefix='.import-',dir=target) as temp:
        staged=[]
        for i,(src,dest) in enumerate(pairs):
            stage=Path(temp)/str(i)
            if src.suffix in ('.db','.sqlite'):
                with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True,timeout=5)) as old:
                    with closing(sqlite3.connect(stage)) as new:
                        old.backup(new)
                        if new.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Journal snapshot failed integrity check.')
            else:shutil.copy2(src,stage)
            if os.name!='nt':stage.chmod(0o600)
            staged.append((stage,dest))
        installed=[]
        try:
            for stage,dest in staged:
                dest.parent.mkdir(parents=True,exist_ok=True)
                with dest.open('xb') as out,stage.open('rb') as inp:
                    installed.append(dest);shutil.copyfileobj(inp,out)
                if os.name!='nt':dest.chmod(0o600)
        except Exception:
            for dest in installed:dest.unlink(missing_ok=True)
            raise
    return len(pairs)

if __name__=='__main__':
    try:
        count=import_state(sys.argv[1],Path(__file__).resolve().parent)
        print(f'Imported {count} local files. Original files remain unchanged as your backup.')
        print('Shared LOCALAPPDATA Research30 and WarRoom journals were not moved or reset.')
        print('If your old .env uses custom database paths, they are retained. Review them before starting.')
    except (ValueError,OSError,sqlite3.Error,IndexError) as e:
        sys.exit('Import stopped: '+str(e))
