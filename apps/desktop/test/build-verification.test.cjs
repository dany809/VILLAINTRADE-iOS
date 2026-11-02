'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto');
const {verifyBackendManifest}=require('../src/build-verification.cjs');
const hash=value=>crypto.createHash('sha256').update(value).digest('hex');
function fixture(){const root=fs.mkdtempSync(path.join(os.tmpdir(),'vt-build-test-')),backend=path.join(root,'backend'),sourceRoot=path.join(root,'source');fs.mkdirSync(backend);fs.mkdirSync(sourceRoot);fs.writeFileSync(path.join(backend,'villaintrade-backend.exe'),'MZengineering-only-PE-fixture');fs.writeFileSync(path.join(sourceRoot,'backend.py'),'print("engineering fixture")');const identity={build_id:'engineering-build-id',source_commit:'abc123',source_tree_sha256:hash('source-fixture'),application_version:'20.0.0'};return {root,backend,sourceRoot,windowsBuild:true,manifest:{platform:'Windows',windows_compiled:true,source_unchanged_during_build:true,build_identity:identity,files:{'villaintrade-backend.exe':hash('MZengineering-only-PE-fixture')},source_inputs:{'backend.py':hash('print("engineering fixture")')}},clean(){fs.rmSync(root,{recursive:true,force:true});}};}
test('packaging accepts only unchanged frozen payload and current source identity',()=>{const f=fixture();try{assert.deepEqual(verifyBackendManifest(f),f.manifest.build_identity);}finally{f.clean();}});
test('a newer repaired source cannot silently ship an old backend binary',()=>{const f=fixture();try{fs.writeFileSync(path.join(f.sourceRoot,'backend.py'),'print("new repaired source")');assert.throws(()=>verifyBackendManifest(f),/source integrity/);}finally{f.clean();}});
test('changed native payload cannot be packaged under an old valid manifest',()=>{const f=fixture();try{fs.appendFileSync(path.join(f.backend,'villaintrade-backend.exe'),'changed');assert.throws(()=>verifyBackendManifest(f),/payload integrity/);}finally{f.clean();}});
test('missing identity, empty sources, unsafe paths, and non-Windows build are refused',()=>{
  for(const mutate of [f=>{delete f.manifest.build_identity;},f=>{f.manifest.source_inputs={};},f=>{f.manifest.files={'../outside':'0'.repeat(64)};},f=>{f.manifest.platform='Linux';}]){const f=fixture();try{mutate(f);assert.throws(()=>verifyBackendManifest(f));}finally{f.clean();}}
});
test('an unlisted DLL cannot enter the packaged backend even when every listed hash is valid',()=>{
  const f=fixture();try{fs.writeFileSync(path.join(f.backend,'injected.dll'),'unverified');assert.throws(()=>verifyBackendManifest(f),/absent from its verified manifest/);}finally{f.clean();}
});
test('backend binary must have its own verified digest, not only other payload files',()=>{
  const f=fixture();try{fs.writeFileSync(path.join(f.backend,'data.bin'),'fixture');f.manifest.files={'data.bin':hash('fixture')};assert.throws(()=>verifyBackendManifest(f),/absent from its verified manifest/);}finally{f.clean();}
});
test('a manifest cannot accept a file reached through an escaping directory link',()=>{
  const f=fixture();try{
    const outside=path.join(f.root,'outside');fs.mkdirSync(outside);fs.writeFileSync(path.join(outside,'escape.dll'),'fixture');
    fs.symlinkSync(outside,path.join(f.backend,'linked'),process.platform==='win32'?'junction':'dir');
    f.manifest.files['linked/escape.dll']=hash('fixture');assert.throws(()=>verifyBackendManifest(f),/link outside/);
  }finally{f.clean();}
});
test('even hash-verified reference video or reference frames cannot enter installer payload',()=>{
  for(const name of ['_internal/public/assets/REFERENCE.MP4','_internal/public/reference-frames/frame.png']){
    const f=fixture();try{
      const file=path.join(f.backend,name);fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,'reference input fixture');f.manifest.files[name]=hash('reference input fixture');
      assert.throws(()=>verifyBackendManifest(f),/Reference media is forbidden/);
    }finally{f.clean();}
  }
});
test('original generated product imagery remains eligible for verified packaging',()=>{
  const f=fixture();try{
    const name='_internal/public/assets/penthouse-dusk.webp',file=path.join(f.backend,name);fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,'original generated fixture');f.manifest.files[name]=hash('original generated fixture');
    assert.deepEqual(verifyBackendManifest(f),f.manifest.build_identity);
  }finally{f.clean();}
});
