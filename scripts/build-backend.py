"""Build the backend for the current OS only; no Windows cross-build claim."""
from pathlib import Path
import argparse, hashlib, json, platform, subprocess, sys
ROOT=Path(__file__).resolve().parents[1]


def validate_release_assets(root=ROOT):
    policy=json.loads((ROOT/'packaging/release-input-policy.json').read_text())
    excluded_dirs={name.lower() for name in policy['excluded_reference_directories']}
    for folder in ('public','apps/mobile/dist'):
        for file in (root/folder).rglob('*'):
            if file.is_file() and (file.suffix.lower() in policy['excluded_media_suffixes'] or any(part.lower() in excluded_dirs for part in file.relative_to(root).parts)):
                raise ValueError('Reference media must not enter the frozen application: '+file.relative_to(root).as_posix())


def source_manifest():
    validate_release_assets()

    paths=[ROOT/'backend_host.py',ROOT/'final_app.py',ROOT/'packaging/backend/backend.spec',ROOT/'requirements-final.txt',ROOT/'packaging/backend/requirements-build.txt',ROOT/'scripts/build-backend.py',ROOT/'packaging/release-input-policy.json']
    for name in ('vtcore','research','research30','research30_resilient','warroom'):
        paths.extend((ROOT/name).rglob('*.py'))
    for name in ('public','apps/mobile/dist'):
        paths.extend(p for p in (ROOT/name).rglob('*') if p.is_file())
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths)) if '__pycache__' not in p.parts and 'tests' not in p.parts}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--skip-tests',action='store_true');args=parser.parse_args()
    if not args.skip_tests:
        subprocess.run([sys.executable,'-m','pytest','-q','tests/test_backend_host.py'],cwd=ROOT,check=True)
    before=source_manifest()
    try:
        commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True,stderr=subprocess.DEVNULL,timeout=10).strip()
    except (OSError,subprocess.SubprocessError):commit='unversioned'
    tree=hashlib.sha256(json.dumps(before,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    version=json.loads((ROOT/'apps/desktop/package.json').read_text())['version']
    identity={'application_version':version,'source_commit':commit,'source_tree_sha256':tree}
    identity['build_id']=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:24]
    info=ROOT/'packaging/backend/build-info';info.mkdir(parents=True,exist_ok=True)
    (info/'BUILD-IDENTITY.json').write_text(json.dumps(identity,sort_keys=True),encoding='utf-8')
    if platform.system()=='Windows':
        import MetaTrader5
        if not all(callable(getattr(MetaTrader5,key,None)) for key in ('initialize','shutdown','account_info')):
            raise RuntimeError('Official MetaTrader5 native SDK is not importable in the Windows build environment.')
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--distpath',str(ROOT/'packaging/backend/dist'),'--workpath',str(ROOT/'packaging/backend/build'),str(ROOT/'packaging/backend/backend.spec')],cwd=ROOT,check=True)
    after=source_manifest()
    if before!=after:
        raise RuntimeError('Application sources changed while freezing. The provisional bundle is not a verified release; rerun after edits finish.')
    folder=ROOT/'packaging/backend/dist/villaintrade-backend'
    files={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file() and p.name!='BUILD-MANIFEST.json'}
    report={'build_identity':identity,'platform':platform.system(),'machine':platform.machine(),'python':platform.python_version(),'files':files,'source_inputs':before,'source_unchanged_during_build':True,'windows_compiled':platform.system()=='Windows','signed':False}
    (folder/'BUILD-MANIFEST.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'output':str(folder),'platform':platform.system(),'files':len(files),'source_inputs':len(before),'signed':False}))


if __name__=='__main__':main()
