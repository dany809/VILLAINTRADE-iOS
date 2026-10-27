"""Build the backend for the current OS only; no Windows cross-build claim."""
from pathlib import Path
import argparse, hashlib, json, platform, subprocess, sys
ROOT=Path(__file__).resolve().parents[1]


def source_manifest():
    paths=[ROOT/'backend_host.py',ROOT/'final_app.py',ROOT/'packaging/backend/backend.spec',ROOT/'requirements-final.txt',ROOT/'packaging/backend/requirements-build.txt']
    for name in ('vtcore','research','research30','research30_resilient'):
        paths.extend((ROOT/name).rglob('*.py'))
    for name in ('public','apps/mobile/dist'):
        paths.extend(p for p in (ROOT/name).rglob('*') if p.is_file())
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths)) if '__pycache__' not in p.parts}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--skip-tests',action='store_true');args=parser.parse_args()
    if not args.skip_tests:
        subprocess.run([sys.executable,'-m','pytest','-q','tests/test_backend_host.py'],cwd=ROOT,check=True)
    before=source_manifest()
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--distpath',str(ROOT/'packaging/backend/dist'),'--workpath',str(ROOT/'packaging/backend/build'),str(ROOT/'packaging/backend/backend.spec')],cwd=ROOT,check=True)
    after=source_manifest()
    if before!=after:
        raise RuntimeError('Application sources changed while freezing. The provisional bundle is not a verified release; rerun after edits finish.')
    folder=ROOT/'packaging/backend/dist/villaintrade-backend'
    files={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file() and p.name!='BUILD-MANIFEST.json'}
    report={'platform':platform.system(),'machine':platform.machine(),'python':platform.python_version(),'files':files,'source_inputs':before,'source_unchanged_during_build':True,'windows_compiled':platform.system()=='Windows','signed':False}
    (folder/'BUILD-MANIFEST.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'output':str(folder),'platform':platform.system(),'files':len(files),'source_inputs':len(before),'signed':False}))


if __name__=='__main__':main()
