"""Package the complete source and supported native preview; never ship user data."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,tarfile,zipfile
ROOT=Path(__file__).resolve().parent
OUTPUT=ROOT.parent/'VILLAINTRADE_DUAL_PLATFORM.zip'
EXCLUDE_DIRS={'.git','node_modules','__pycache__','.pytest_cache','.security','.venv','.venv-final','.venv-build','data','data-final','desktop_backups','upgrade_backups','.upgrade-backups','releases','DerivedData','xcuserdata','.build','build'}
EXCLUDE_PREFIXES={('apps','desktop','dist'),('packaging','backend','dist')}
EXCLUDE_NAMES={'master.key','remote-access.json','caddyfile.tailnet','package_manifest.json','ecosystem-package-build.txt'}
EXCLUDE_SUFFIXES={'.pyc','.db','.sqlite','.sqlite3','.key','.p8','.p12','.mobileprovision'}


def sources():
    for directory,folders,files in os.walk(ROOT,followlinks=False):
        parent=Path(directory);relative=parent.relative_to(ROOT)
        if {'master.key','villaintrade.sqlite'} & {name.lower() for name in files}:
            if parent==ROOT:raise RuntimeError('Runtime data is in the source root. Move it to protected application storage before packaging.')
            folders[:]=[];continue
        folders[:]=[f for f in folders if f not in EXCLUDE_DIRS and not f.startswith('.venv') and tuple((*relative.parts,f)) not in EXCLUDE_PREFIXES and not (parent/f).is_symlink()]
        for name in files:
            path=parent/name
            if path.is_symlink() or name.lower() in EXCLUDE_NAMES or path.suffix.lower() in EXCLUDE_SUFFIXES or name.endswith(('-wal','-shm')):continue
            if name.lower().startswith('.env') and not name.lower().endswith('.example'):continue
            yield path


def digest_file(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()



def package():
    # Prove the delivered Linux preview contains the same frozen runtime source.
    import importlib.util
    spec=importlib.util.spec_from_file_location('vt_build_input_checker',ROOT/'scripts/build-backend.py')
    build=importlib.util.module_from_spec(spec);spec.loader.exec_module(build)
    expected=build.source_manifest()
    bundle=ROOT/'previews/linux/VILLAINTRADE-Linux-x64.tar.gz'
    with tarfile.open(bundle,'r:gz') as archive:
        manifest=json.load(archive.extractfile('./resources/backend/BUILD-MANIFEST.json'))
        if manifest['platform']!='Linux' or manifest['source_inputs']!=expected:raise RuntimeError('Linux preview is stale or wrong-platform; build and test it before packaging.')
        if any(Path(n).name in ('master.key','villaintrade.sqlite','study.sqlite','.env','.env.final','remote-access.json') for n in archive.getnames()):raise RuntimeError('Private runtime file found in Linux preview')
    files=sorted(sources(),key=lambda p:p.relative_to(ROOT).as_posix())
    manifest={'format':'SHA256','scope':'Every included file except PACKAGE_MANIFEST.json','release':'20.0.0','native_windows_built':False,'native_ios_compiled':False,'signed_ios_ipa':False,'linux_native_preview_built':True,'files':{p.relative_to(ROOT).as_posix():digest_file(p) for p in files}}
    path=ROOT/'PACKAGE_MANIFEST.json';path.write_text(json.dumps(manifest,indent=2),encoding='utf-8');files.append(path)
    with zipfile.ZipFile(OUTPUT,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=7,allowZip64=True) as archive:
        for path in files:
            rel=path.relative_to(ROOT).as_posix();info=zipfile.ZipInfo(ROOT.name+'/'+rel,(2026,10,26,0,0,0));info.external_attr=0o100644<<16
            info.compress_type=zipfile.ZIP_STORED if path.suffix in ('.zip','.gz','.png','.ico') else zipfile.ZIP_DEFLATED
            with path.open('rb') as source,archive.open(info,'w',force_zip64=True) as target:
                for block in iter(lambda:source.read(1024*1024),b''):target.write(block)
    with zipfile.ZipFile(OUTPUT) as archive:
        if archive.testzip() is not None:raise RuntimeError('ZIP CRC failed')
        for name,digest in manifest['files'].items():
            check=hashlib.sha256()
            with archive.open(ROOT.name+'/'+name) as stream:
                for block in iter(lambda:stream.read(1024*1024),b''):check.update(block)
            if check.hexdigest()!=digest:raise RuntimeError('Manifest mismatch: '+name)
    digest=digest_file(OUTPUT);OUTPUT.chmod(0o644)
    OUTPUT.with_suffix('.zip.sha256').write_text(digest+'  '+OUTPUT.name+'\n')
    print(json.dumps({'archive':str(OUTPUT),'files':len(files),'bytes':OUTPUT.stat().st_size,'sha256':digest,'crc_verified':True,'manifest_verified':True,'frozen_source_inputs_verified':True}))


if __name__=='__main__':package()
