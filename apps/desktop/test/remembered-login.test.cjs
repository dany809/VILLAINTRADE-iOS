'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto');
const {RememberedLogin}=require('../src/remembered-login.cjs');
function fixture(){
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'vt-device-test-')),key=crypto.randomBytes(32);let available=true;
  const storage={isEncryptionAvailable:()=>available,getSelectedStorageBackend:()=> 'secret_service',encryptString(value){const iv=crypto.randomBytes(12),cipher=crypto.createCipheriv('aes-256-gcm',key,iv);const encrypted=Buffer.concat([cipher.update(value),cipher.final()]);return Buffer.concat([iv,cipher.getAuthTag(),encrypted]);},decryptString(value){const decipher=crypto.createDecipheriv('aes-256-gcm',key,value.subarray(0,12));decipher.setAuthTag(value.subarray(12,28));return Buffer.concat([decipher.update(value.subarray(28)),decipher.final()]).toString();}};
  const device=new RememberedLogin({directory:root,workspace:()=>root,secureStorage:storage,clock:()=>1000});
  return {root,device,storage,disable:()=>{available=false;},clean:()=>fs.rmSync(root,{recursive:true,force:true})};
}
const credential={device_token:'engineering_fixture_opaque_revocable_device_token_123456',expires_at:2000};
test('opt-in stores encrypted opaque device credential, bound to this workspace; no raw password accepted',()=>{
  const f=fixture();try{
    assert.equal(f.device.status().saved,false);assert.equal(f.device.status().windowsHello,false);
    f.device.save(credential);const file=f.device.filename(),bytes=fs.readFileSync(file);
    assert.ok(!bytes.includes(Buffer.from(credential.device_token)));assert.deepEqual(f.device.read(),credential);
    assert.throws(()=>f.device.save({...credential,password:'must_never_store_password'}),/Invalid/);
    assert.throws(()=>f.device.save({...credential,expires_at:1000}),/Invalid/);
    if(process.platform!=='win32')assert.equal(fs.statSync(file).mode&0o777,0o600);
    f.device.forget();assert.equal(fs.existsSync(file),false);assert.equal(f.device.read(),null);
  }finally{f.clean();}
});
test('unavailable operating-system encryption refuses write without plaintext fallback',()=>{
  const f=fixture();try{f.disable();assert.equal(f.device.available(),false);assert.throws(()=>f.device.save(credential),/unavailable/);assert.deepEqual(fs.readdirSync(f.root),[]);}finally{f.clean();}
});
test('Linux basic_text fallback is explicitly refused',()=>{
  const f=fixture();try{f.storage.getSelectedStorageBackend=()=> 'basic_text';const device=new RememberedLogin({directory:f.root,workspace:()=>f.root,secureStorage:f.storage,platform:'linux'});assert.equal(device.available(),false);assert.throws(()=>device.save(credential),/unavailable/);}finally{f.clean();}
});
test('credential survives app object recreation and expires locally without extending backend validity',()=>{
  const f=fixture();try{f.device.save(credential);const recovered=new RememberedLogin({directory:f.root,workspace:()=>f.root,secureStorage:f.storage,clock:()=>1500});assert.deepEqual(recovered.read(),credential);recovered.clock=()=>2000;assert.equal(recovered.read(),null);assert.equal(fs.existsSync(recovered.filename()),false);}finally{f.clean();}
});
test('corrupt or different-user encrypted credential fails visibly and removes only remembered access',()=>{
  const f=fixture();try{const db=path.join(f.root,'villaintrade.sqlite'),key=path.join(f.root,'master.key');fs.writeFileSync(db,'preserved-db-fixture');fs.writeFileSync(key,'preserved-key-fixture');f.device.save(credential);fs.writeFileSync(f.device.filename(),crypto.randomBytes(60));assert.throws(()=>f.device.read(),/cannot be unlocked/);assert.equal(fs.readFileSync(db,'utf8'),'preserved-db-fixture');assert.equal(fs.readFileSync(key,'utf8'),'preserved-key-fixture');assert.equal(f.device.status().saved,false);}finally{f.clean();}
});
test('switching workspace cannot restore another database device credential',()=>{
  const f=fixture();try{f.device.save(credential);const other=path.join(f.root,'other');fs.mkdirSync(other);const device=new RememberedLogin({directory:f.root,workspace:()=>other,secureStorage:f.storage,clock:()=>1000});assert.notEqual(device.filename(),f.device.filename());assert.equal(device.read(),null);assert.deepEqual(f.device.read(),credential);}finally{f.clean();}
});
