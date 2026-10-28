'use strict';
// Only an opaque, revocable backend device credential is persisted. Electron's
// safeStorage uses DPAPI for the current Windows user; a password never enters
// this component. Backend expiration, revocation and fresh-2FA checks still apply.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
class RememberedLogin {
  constructor({directory,secureStorage,workspace,platform=process.platform,clock=()=>Date.now()/1000}){Object.assign(this,{directory,secureStorage,workspace,platform,clock});}
  available(){
    try{return !!this.secureStorage.isEncryptionAvailable() && !(this.platform==='linux' && this.secureStorage.getSelectedStorageBackend?.()==='basic_text');}catch{return false;}
  }
  workspaceId(){
    let directory=path.resolve(this.workspace());
    try{directory=fs.realpathSync(directory);}catch{}
    if(this.platform==='win32')directory=directory.toLowerCase();
    return crypto.createHash('sha256').update(directory).digest('hex');
  }
  filename(){return path.join(this.directory,'remembered-device-'+this.workspaceId()+'.bin');}
  status(){return {available:this.available(),saved:fs.existsSync(this.filename()),windowsHello:false,reason:this.available()?'Protected by the operating system. Revocable device access restores monitoring only; sensitive actions require fresh authentication.':'OS-protected storage is unavailable. Sign in normally; no credential will be saved.'};}
  save(value){
    if(!this.available())throw new Error('OS-protected credential storage is unavailable. No credential was saved.');
    const expires=value?.expires_at;
    if(!value || Object.keys(value).some(k=>!['device_token','expires_at'].includes(k)) || typeof value.device_token!=='string' || !/^[A-Za-z0-9_-]{32,256}$/.test(value.device_token) || !Number.isFinite(expires) || expires<=this.clock() || expires>this.clock()+90*86400)throw new Error('Invalid revocable device credential.');
    const payload=JSON.stringify({version:1,workspace:this.workspaceId(),device_token:value.device_token,expires_at:expires});
    const encrypted=this.secureStorage.encryptString(payload);
    if(!Buffer.isBuffer(encrypted)||!encrypted.length)throw new Error('OS-protected credential storage failed. No credential was saved.');
    fs.mkdirSync(this.directory,{recursive:true,mode:0o700});
    const file=this.filename(),temporary=file+'.tmp-'+crypto.randomUUID();
    try{fs.writeFileSync(temporary,encrypted,{mode:0o600,flag:'wx'});fs.renameSync(temporary,file);}finally{try{fs.unlinkSync(temporary);}catch{}}
    return this.status();
  }
  read(){
    if(!fs.existsSync(this.filename()))return null;
    if(!this.available())throw new Error('OS-protected credential storage is unavailable. Sign in normally.');
    let value;
    try{
      const bytes=fs.readFileSync(this.filename());if(bytes.length>16384)throw new Error();
      value=JSON.parse(this.secureStorage.decryptString(bytes));
      if(value.version!==1||value.workspace!==this.workspaceId()||typeof value.device_token!=='string'||!/^[A-Za-z0-9_-]{32,256}$/.test(value.device_token)||!Number.isFinite(value.expires_at))throw new Error();
    }catch{this.forget();throw new Error('The remembered device credential cannot be unlocked. Sign in again to enroll this device.');}
    if(value.expires_at<=this.clock()){this.forget();return null;}
    return {device_token:value.device_token,expires_at:value.expires_at};
  }
  forget(){try{fs.unlinkSync(this.filename());}catch(error){if(error.code!=='ENOENT')throw new Error('The remembered device credential could not be removed.');}return {saved:false};}
}
module.exports={RememberedLogin};
