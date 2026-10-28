/* Disposable Windows-runner acceptance of an actual old→new installed app.
   Only engineering authentication and journal fixtures; no provider or orders. */
'use strict';
const {_electron}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),net=require('node:net'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const args=process.argv.slice(2),value=name=>args[args.indexOf(name)+1];
function code(secret,offset=0){const chars='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';let bits='';for(const c of secret.replace(/=/g,''))bits+=chars.indexOf(c).toString(2).padStart(5,'0');const key=Buffer.from(bits.match(/.{8}/g).map(x=>parseInt(x,2)));const counter=Buffer.alloc(8);counter.writeBigUInt64BE(BigInt(Math.floor((Date.now()/1000+offset)/30)));const raw=crypto.createHmac('sha1',key).update(counter).digest(),pos=raw[19]&15;return String((raw.readUInt32BE(pos)&0x7fffffff)%1000000).padStart(6,'0');}
async function until(task,message,timeout=90000){const deadline=Date.now()+timeout;while(Date.now()<deadline){try{if(await task())return;}catch{}await new Promise(r=>setTimeout(r,100));}throw new Error(message);}
async function port(){const s=net.createServer();await new Promise(r=>s.listen(0,'127.0.0.1',r));const p=s.address().port;await new Promise(r=>s.close(r));return p;}
async function main(){
 assert.equal(process.platform,'win32');assert.equal(process.env.GITHUB_ACTIONS,'true');
 const phase=value('--phase'),workspace=path.resolve(value('--workspace')),executable=path.resolve(value('--exe')),version=value('--expected-version'),reportPath=path.resolve(value('--report'));
 assert.ok(['prepare','verify'].includes(phase));
 const relative=path.relative(path.resolve(process.env.RUNNER_TEMP),workspace);assert.ok(relative&&!relative.startsWith('..')&&!path.isAbsolute(relative));
 const native=path.join(workspace,'native'),backend=path.join(workspace,'backend'),settingsFile=path.join(native,'desktop-settings.json');
 const marker='Version-upgrade engineering fixture: no genuine account, observation, AI opinion or order.';
 if(phase==='prepare'){assert.equal(fs.existsSync(settingsFile),false);fs.mkdirSync(native,{recursive:true});fs.writeFileSync(settingsFile,JSON.stringify({dataDir:backend,port:await port(),closeToTray:false,notifications:false,launchAtLogin:false,windowBounds:{x:10,y:10,width:1250,height:850}}));}
 const settings=JSON.parse(fs.readFileSync(settingsFile)),url='http://127.0.0.1:'+settings.port;
 let app;const errors=[];let report,backendPid;
 try{
  app=await _electron.launch({executablePath:executable,args:['--user-data-dir='+native],cwd:os.homedir(),timeout:90000,env:{...process.env,VT_ENABLE_LIVE_EXECUTION:'false',VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',VT_RESEARCH30_DB_PATH:path.join(workspace,'research30.sqlite')}});
  const actual=await app.evaluate(({app})=>({packaged:app.isPackaged,version:app.getVersion(),userData:app.getPath('userData'),sandbox:!app.commandLine.hasSwitch('no-sandbox')}));
  assert.equal(actual.packaged,true);assert.equal(actual.version,version);assert.equal(actual.sandbox,true);assert.equal(path.resolve(actual.userData).toLowerCase(),native.toLowerCase());
  const window=await app.firstWindow();window.setDefaultTimeout(30000);window.on('pageerror',e=>errors.push(e.message));await window.waitForURL(url+'/',{timeout:120000});
  if(phase==='prepare'){
   await window.locator('#auth-dialog').waitFor({state:'visible'});const password='Upgrade-fixture-'+crypto.randomUUID();await window.locator('#auth-password').fill(password);await window.locator('#auth-submit').click();
   await window.locator('#totp-enrollment').waitFor({state:'visible'});const secret=(await window.locator('#totp-secret').innerText()).trim();await window.locator('#totp-code').fill(code(secret));await window.locator('#totp-form button[type=submit]').click();
   await window.locator('#auth-dialog').waitFor({state:'visible'});await window.locator('#auth-password').fill(password);await window.locator('#auth-totp').fill(code(secret,30));await window.locator('#remember-device').check();await window.locator('#auth-submit').click();await window.locator('#auth-dialog').waitFor({state:'hidden'});
   await window.locator('.nav[data-page=warroom]').click();await window.locator('#warroom-message').fill(marker);await window.locator('#warroom-message-form button[type=submit]').click();
  }else{await until(()=>window.evaluate(()=>!!sessionStorage.getItem('vt_session')),'The upgraded app did not restore the original protected remembered session');await window.locator('#auth-dialog').waitFor({state:'hidden'});}
  await until(()=>window.evaluate(async message=>{const token=sessionStorage.getItem('vt_session');if(!token)return false;const response=await fetch('/api/final/warroom',{headers:{Authorization:'Bearer '+token}});return response.ok&&(await response.json()).messages.some(e=>e.kind==='user_message'&&e.payload?.message===message);},marker),'The original authenticated War Room journal was not readable');
  const nativeState=await window.evaluate(()=>window.villaintradeDesktop.get());backendPid=nativeState.backendProcessId;assert.ok(Number.isInteger(backendPid)&&backendPid>1);assert.equal(nativeState.rememberedLogin.available,true);assert.equal(nativeState.rememberedLogin.saved,true);assert.equal(nativeState.backendIdentity.application_version,version);assert.deepEqual(nativeState.backendIdentity,nativeState.expectedBackendIdentity);
  const state=await window.evaluate(async()=>{const response=await fetch('/api/final/state',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}});return response.json();});
  if(phase==='verify')assert.equal(state.auth.two_factor,false);assert.equal(state.health.live_execution_enabled,false);
  const health=await (await fetch(url+'/api/final/health')).json();assert.equal(health.packaged,true);assert.equal(health.build_identity.application_version,version);assert.equal(health.live_execution_enabled,false);
  await window.locator('.nav[data-page=research]').click();await window.locator('#page-research').waitFor({state:'visible'});
  assert.deepEqual(errors,[]);
  report={passed:true,phase,application_version:version,source_commit:health.build_identity.source_commit,build_identity:health.build_identity,packaged:true,real_windows:true,original_journal_verified:true,remembered_session_preserved:phase==='verify',remembered_credential_saved:true,live_execution_disabled:true,private_workspace:true,page_errors:[],financial_transactions:0,provider_credentials_used:false,fixture_marker_sha256:crypto.createHash('sha256').update(marker).digest('hex')};
 }finally{if(app)await app.close();}
 await until(async()=>{try{await fetch(url+'/api/final/health',{signal:AbortSignal.timeout(300)});return false;}catch{return true;}},'An upgrade-test backend remained after application quit',10000);
 await until(()=>{try{process.kill(backendPid,0);return false;}catch(error){return error.code==='ESRCH';}},'The actual installed backend process survived application quit',15000);
 report.backend_process_exited=true;report.graceful_shutdown_verified=true;fs.mkdirSync(path.dirname(reportPath),{recursive:true});fs.writeFileSync(reportPath,JSON.stringify(report,null,2));console.log(JSON.stringify(report));
}
main().catch(error=>{console.error(error.stack);process.exitCode=1;});
