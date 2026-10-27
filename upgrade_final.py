"""Compatibility-aware upgrade. Data/keys/venv are never payload targets."""
import ast,hashlib,json,os,shutil,subprocess,sys,tempfile,time,zipfile,uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parent

def semantic(data,suffix):
    text=data.decode('utf-8-sig').replace('\r\n','\n')
    if suffix=='.py':return ast.dump(ast.parse(text),include_attributes=False)
    return '\n'.join(line.rstrip() for line in text.splitlines()).strip()

def payload(root=ROOT):
    paths=[root/'final_app.py',root/'requirements-final.txt',root/'public/final.html']
    paths+=list((root/'vtcore').glob('*.py'))+list((root/'public/assets').glob('*.js'))+list((root/'public/assets').glob('*.css'))
    paths+=list((root/'tests').glob('test_final_*.py'))+list((root/'research30_resilient').rglob('*.py'))+list((root/'research30').glob('*.py'))+list((root/'research').glob('*.py'))+list((root/'docs').glob('*.md'))
    paths=[p for p in paths if '__pycache__' not in p.parts]
    paths+=[root/n for n in ('Start-Final.ps1','Install-Final.ps1','Diagnose-Final.ps1','README_FINAL.md','COMPLETION_REPORT.md','upgrade_final.py','Upgrade-Final.ps1','verify_public_feeds.py','verify_research19_feeds.py','Install-Research30-Resilient.ps1','Run-Research30-Resilient.cmd') if (root/n).exists()]
    return sorted(set(p.relative_to(root) for p in paths))

def references(root=ROOT):
    archive=root/'backups/completion-inputs/VILLAINTRADE_FINAL_COMPLETE.zip'
    output={}
    if archive.exists():
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if name.startswith('VILLAINTRADE_FINAL_COMPLETE/'):
                    output[Path(name.split('/',1)[1])]=z.read(name)
    return output

def plan(target,root=ROOT):
    target=Path(target).resolve();refs=references(root);changes=[];conflicts=[]
    for rel in payload(root):
        new=(root/rel).read_bytes();dest=target/rel
        if dest.exists():
            old=dest.read_bytes()
            if old==new:continue
            reference=refs.get(rel)
            compatible=old==reference
            if not compatible and reference is not None:
                try:compatible=semantic(old,dest.suffix)==semantic(reference,dest.suffix)
                except (UnicodeError,SyntaxError):compatible=False
            if not compatible:conflicts.append(str(rel));continue
        changes.append(rel)
    return target,changes,conflicts

def apply(target,root=ROOT,validate=None):
    target,changes,conflicts=plan(target,root)
    if conflicts:raise ValueError('Custom source conflicts preserved; no files modified: '+', '.join(conflicts))
    if target==root:raise ValueError('Extract the update into a separate folder from the active installation')
    backup_parent=target/'.upgrade-backups';backup_parent.mkdir(mode=0o700,exist_ok=True)
    backup=backup_parent/('UPGRADE_BACKUP_'+time.strftime('%Y%m%d_%H%M%S')+'_'+str(time.time_ns()%1000000));backup.mkdir(mode=0o700,parents=True)
    written=[]
    snapshot=backup/'complete-installation-snapshot'
    for item in list(target.rglob('*')):
        if not item.is_file():continue
        rel=item.relative_to(target)
        if any(part in ('.venv-final','.venv','node_modules','.git','.upgrade-backups','releases','__pycache__') for part in rel.parts):continue
        dest=snapshot/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        if item.suffix in ('.sqlite','.sqlite3','.db'):
            import sqlite3
            with sqlite3.connect(str(item)) as source_db,sqlite3.connect(str(dest)) as backup_db:source_db.backup(backup_db)
        elif not item.name.endswith(('-wal','-shm')):shutil.copy2(item,dest)
    try:
        for rel in changes:
            p=target/rel
            if p.exists():
                b=backup/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,b)
        for rel in changes:
            p=target/rel;p.parent.mkdir(parents=True,exist_ok=True)
            tmp=p.with_name(p.name+'.upgrade-tmp');tmp.write_bytes((root/rel).read_bytes());os.replace(tmp,p);written.append(rel)
        if validate:validate(target)
        else:
            files=[str(p) for p in (target/'tests').glob('test_final_*.py')]
            if (target/'research30_resilient/tests').is_dir():files.append(str(target/'research30_resilient/tests'))
            result=subprocess.run([sys.executable,'-m','pytest','-q',*files],cwd=target,capture_output=True,text=True,timeout=240,env={**os.environ,'VT_AI_PROVIDER':'ollama','VT_AI_MODEL':'','VT_AI_API_KEY':'','VT_ENABLE_LIVE_EXECUTION':'false','VT_RESEARCH30_DB_PATH':str(Path(tempfile.gettempdir())/('no-live-research-'+uuid.uuid4().hex+'.sqlite'))})
            (backup/'regression-results.txt').write_text(result.stdout+'\n'+result.stderr)
            if result.returncode:raise RuntimeError('Regression checks failed; source restored. See local backup log.')
    except BaseException:
        for rel in reversed(written):
            p=target/rel;b=backup/rel
            if b.exists():shutil.copy2(b,p)
            else:p.unlink(missing_ok=True)
        raise
    manifest={'updated':[str(r) for r in written],'backup':str(backup),'data_modified':False,'venv_replaced':False}
    (backup/'upgrade.json').write_text(json.dumps(manifest,indent=2));return manifest

def stage(target,root=ROOT,validate=None):
    """Parallel release for customized installations; original source stays intact."""
    import re
    target=Path(target).resolve()
    destination=target/'releases'/('integrated_'+time.strftime('%Y%m%d_%H%M%S')+'_'+str(time.time_ns()%1000000))
    destination.mkdir(mode=0o700,parents=True)
    data=target/'data-final'
    envtext=(target/'.env.final').read_text(encoding='utf-8-sig') if (target/'.env.final').exists() else ''
    match=re.search(r'^VT_DATA_DIR\s*=\s*(.+)$',envtext,re.M)
    if match:
        configured=Path(match.group(1).strip().strip('"').strip("'"))
        data=configured if configured.is_absolute() else (target/configured).resolve()
    elif not data.exists() and (target/'data').exists():data=target/'data'
    python=target/'.venv-final'/'Scripts'/'python.exe'
    try:
        for rel in payload(root):
            dest=destination/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/rel,dest)
        for name in ('START.cmd','INSTALL.cmd','.env.final.example'):
            if (root/name).exists():shutil.copy2(root/name,destination/name)
        config='\n'.join(line for line in envtext.splitlines() if not re.match(r'^VT_(DATA_DIR|PYTHON_PATH|ENABLE_LIVE_EXECUTION)\s*=',line))
        config+='\nVT_EXISTING_ROOT='+str(target)+'\nVT_DATA_DIR='+str(data)+'\nVT_PYTHON_PATH='+str(python)+'\nVT_ENABLE_LIVE_EXECUTION=false\n'
        (destination/'.env.final').write_text(config,encoding='utf-8');os.chmod(destination/'.env.final',0o600)
        if validate:validate(destination)
        else:
            files=[str(p) for p in (destination/'tests').glob('test_final_*.py')]
            if (destination/'research30_resilient/tests').is_dir():files.append(str(destination/'research30_resilient/tests'))
            result=subprocess.run([sys.executable,'-m','pytest','-q',*files],cwd=destination,capture_output=True,text=True,timeout=240,env={**os.environ,'VT_AI_PROVIDER':'ollama','VT_AI_MODEL':'','VT_AI_API_KEY':'','VT_ENABLE_LIVE_EXECUTION':'false','VT_RESEARCH30_DB_PATH':str(Path(tempfile.gettempdir())/('no-live-research-'+uuid.uuid4().hex+'.sqlite'))})
            (destination/'staging-tests.txt').write_text(result.stdout+'\n'+result.stderr)
            if result.returncode:raise RuntimeError('Staged regression checks failed; existing installation remains unchanged')
    except BaseException:
        (destination/'STAGING_FAILED.txt').write_text('Do not start this release. The original source and data were not changed.')
        raise
    return {'staged_release':str(destination),'start_script':str(destination/'Start-Final.ps1'),'existing_data_directory':str(data),'old_source_modified':False,'live_execution_enabled':False}

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--target',required=True);parser.add_argument('--check',action='store_true');parser.add_argument('--side-by-side',action='store_true');args=parser.parse_args()
    try:
        if args.side_by_side and not args.check:
            print(json.dumps(stage(args.target),indent=2));sys.exit(0)
        if args.check:
            target,changes,conflicts=plan(args.target);print(json.dumps({'changes':[str(p) for p in changes],'conflicts':conflicts,'modified':False},indent=2));sys.exit(bool(conflicts))
        print(json.dumps(apply(args.target),indent=2))
    except Exception as exc:print(str(exc),file=sys.stderr);sys.exit(1)
