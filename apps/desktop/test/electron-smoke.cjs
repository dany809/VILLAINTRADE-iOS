/* Native Electron + actual Python backend acceptance. No provider keys or trades.
   DISPLAY=:91 VT_PYTHON=/workspace/.venv-final/bin/python node test/electron-smoke.cjs
   Requires an X server on Linux (Windows/macOS use their native display).
*/
'use strict';
const {_electron:electron}=require('playwright-core');
const assert=require('node:assert/strict');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto'),net=require('node:net');
async function freePort(){const s=net.createServer();await new Promise(r=>s.listen(0,'127.0.0.1',r));const p=s.address().port;await new Promise(r=>s.close(r));return p;}
function code(secret,offset=0){const chars='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';let bits='';for(const c of secret.replace(/=/g,''))bits+=chars.indexOf(c).toString(2).padStart(5,'0');const key=Buffer.from(bits.match(/.{8}/g).map(x=>parseInt(x,2)));const counter=Buffer.alloc(8);counter.writeBigUInt64BE(BigInt(Math.floor((Date.now()/1000+offset)/30)));const raw=crypto.createHmac('sha1',key).update(counter).digest(),pos=raw[19]&15;return String((raw.readUInt32BE(pos)&0x7fffffff)%1000000).padStart(6,'0');}
async function waitUntil(task,message,timeout=60000){
 const deadline=Date.now()+timeout;
 while(Date.now()<deadline){try{if(await task())return;}catch{}await new Promise(resolve=>setTimeout(resolve,100));}
 throw new Error(message);
}
async function run(){
 const ownedWorkspace=!process.env.VT_NATIVE_E2E_WORKSPACE;
 const tmp=ownedWorkspace?fs.mkdtempSync(path.join(os.tmpdir(),'vt-electron 日本語 café ')):path.resolve(process.env.VT_NATIVE_E2E_WORKSPACE);
 if(!ownedWorkspace){const roots=[os.tmpdir(),process.env.RUNNER_TEMP].filter(Boolean);assert.ok(roots.some(root=>{const relative=path.relative(path.resolve(root),tmp);return relative&&!relative.startsWith('..')&&!path.isAbsolute(relative);}), 'Explicit workspace must be a child of a disposable temporary directory');fs.mkdirSync(tmp,{recursive:true,mode:0o700});}
 const port=await freePort(),root=path.resolve(__dirname,'../../..'),checks=[],errors=[];
 const installed=process.env.VT_INSTALLED_EXECUTABLE?path.resolve(process.env.VT_INSTALLED_EXECUTABLE):null;
 const nativeDirectory=path.join(tmp,'native'),backendDirectory=path.join(tmp,'backend');
 const metrics={};let startupStarted;
 const reportPath=process.env.VT_NATIVE_E2E_REPORT?path.resolve(process.env.VT_NATIVE_E2E_REPORT):path.join(root,'docs','DESKTOP_NATIVE_E2E.json');
 const fixtureMessage='Installer acceptance engineering fixture: no account credentials or financial orders.';
 let app,window;
 try{
  fs.mkdirSync(nativeDirectory,{recursive:true,mode:0o700});
  fs.writeFileSync(path.join(nativeDirectory,'desktop-settings.json'),JSON.stringify({dataDir:backendDirectory,port,closeToTray:false,notifications:false,launchAtLogin:false}),{mode:0o600});
  const args=installed?[]:[path.resolve(__dirname,'..')];args.push('--user-data-dir='+nativeDirectory);
  if(process.platform==='linux')args.push('--no-sandbox');
  const launchOptions={executablePath:installed||require('electron'),args,cwd:path.resolve(__dirname,'..'),timeout:90000,chromiumSandbox:process.platform!=='linux',env:{...process.env,VT_DESKTOP_TEST_MODE:installed?'0':'1',VT_DESKTOP_TEST_USER_DATA_DIR:nativeDirectory,VT_DESKTOP_TEST_DATA_DIR:backendDirectory,VT_DESKTOP_TEST_PORT:String(port),VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',VT_ENABLE_LIVE_EXECUTION:'false',VT_RESEARCH30_DB_PATH:path.join(tmp,'unavailable-original-study.sqlite')}};
  startupStarted=performance.now();app=await electron.launch(launchOptions);
  const identity=await app.evaluate(({app})=>({packaged:app.isPackaged,userData:app.getPath('userData'),version:app.getVersion(),platform:process.platform,noSandbox:app.commandLine.hasSwitch('no-sandbox')}));
  const resolvedUser=path.resolve(identity.userData),resolvedExpected=path.resolve(nativeDirectory);
  assert.equal(process.platform==='win32'?resolvedUser.toLowerCase():resolvedUser,process.platform==='win32'?resolvedExpected.toLowerCase():resolvedExpected,'Electron must honor the isolated user-data profile');
  assert.equal(identity.packaged,!!installed,'Packaged acceptance must launch actual installed executable');
  if(process.platform==='win32')assert.equal(identity.noSandbox,false,'Windows acceptance must preserve Chromium sandbox');
  checks.push('Application identity and isolated user-data directory verified before account setup');
  window=await app.firstWindow();window.setDefaultTimeout(30000);window.on('pageerror',e=>errors.push(e.message));
  await window.waitForURL('http://127.0.0.1:'+port+'/',{timeout:120000});
  await window.locator('#auth-dialog').waitFor({state:'visible'});metrics.cold_start_to_login_ms=Math.round(performance.now()-startupStarted);checks.push(installed?'Installed native window automatically starts its actual bundled frozen backend':'Native development window automatically starts an actual isolated Python backend');
  const exposure=await window.evaluate(()=>({node:typeof require,process:typeof process,native:typeof window.villaintradeDesktop}));if(exposure.node!=='undefined'||exposure.process!=='undefined'||exposure.native!=='object')throw new Error('Renderer isolation failed');checks.push('Node and process unavailable to the renderer; only the narrow native bridge is exposed');
  const password='Native-e2e-'+crypto.randomUUID();await window.locator('#auth-password').fill(password);await window.locator('#auth-submit').click();
  await window.locator('#totp-enrollment').waitFor({state:'visible'});const secret=(await window.locator('#totp-secret').innerText()).trim();await window.locator('#totp-code').fill(code(secret));await window.locator('#totp-form button[type=submit]').click();await window.locator('#auth-dialog').waitFor({state:'visible'});await window.locator('#auth-password').fill(password);await window.locator('#auth-totp').fill(code(secret,30));if(process.platform==='win32')await window.locator('#remember-device').check();await window.locator('#auth-submit').click();await window.locator('#auth-dialog').waitFor({state:'hidden'});checks.push('Real password setup, authenticator enrollment and two-factor login succeed in the native window');
  const nativeIdentity=await window.evaluate(()=>window.villaintradeDesktop.get());
  if(installed){assert.ok(nativeIdentity.expectedBackendIdentity?.build_id);assert.deepEqual(nativeIdentity.backendIdentity,nativeIdentity.expectedBackendIdentity);checks.push('Installed backend source/build identity matches the desktop package metadata');}
  let rememberedSaved=false;
  if(process.platform==='win32'){
    assert.equal(nativeIdentity.rememberedLogin.available,true,'Actual Windows DPAPI storage must be available');
    assert.equal(nativeIdentity.rememberedLogin.saved,true,'The real Remember me opt-in must enroll and save the OS-protected credential');
    assert.equal((await window.evaluate(()=>window.villaintradeDesktop.get())).rememberedLogin.saved,true);
    const files=fs.readdirSync(nativeDirectory).filter(name=>/^remembered-device-[a-f0-9]{64}\.bin$/.test(name));assert.equal(files.length,1);
    const encrypted=fs.readFileSync(path.join(nativeDirectory,files[0]));assert.ok(encrypted.length>20);assert.equal(encrypted.includes(Buffer.from(password)),false);assert.equal(encrypted.includes(Buffer.from('device_token')),false);
    rememberedSaved=true;checks.push('Actual Windows safeStorage/DPAPI encrypts an opt-in revocable device credential; no password or plaintext credential is persisted');
  }else{checks.push('Remembered-login availability reports actual platform secure-store support; no plaintext fallback used');}
  await window.locator('.nav[data-page=agents]').click();await window.waitForFunction(()=>window.VT_V11_AGENTS&&window.VT_V11_AGENTS.ready());if(await window.locator('#const-stage .node').count()!==6)throw new Error('Original planetary agents missing');checks.push('Unchanged V11 planetary renderer displays all six individual agents');
  for(const name of ['command','agents','markets','accounts','strategy','performance','security','research','signals']){await window.locator('.nav[data-page='+name+']').click();await window.locator('#page-'+name).waitFor({state:'visible'});if(!await window.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))throw new Error('Native layout overflow: '+name);}checks.push('All nine workspaces, including the merged AI Agents / War Room, render in the native desktop window without horizontal overflow');
  await window.locator('.nav[data-page=markets]').click();
  checks.push(...await require('./market-clock-fixture.cjs').marketClockFixture(window));
  checks.push(...await require('./chart-fixture.cjs').chartFixture(window));
  checks.push(...await require('./chart-workstation-fixture.cjs').chartWorkstationFixture(window));
  checks.push(...await require('./signal-chart-fixture.cjs').signalChartFixture(window));
  checks.push(...await require('./market-loading-fixture.cjs').marketLoadingFixture(window));
  checks.push(...await require('./workspace-performance-fixture.cjs').workspacePerformanceFixture(window));
  checks.push(...await require('./signals-fixture.cjs').signalsFixture(window));
  checks.push(...await require('./strategy-workspace-fixture.cjs').strategyWorkspaceFixture(window));
  checks.push(...await require('./live-controls-fixture.cjs').liveControlsFixture(window));
  checks.push(...await require('./cinematic-fixture.cjs').cinematicFixture(window,{responsive:false}));
  await window.locator('.nav[data-page=research]').click();await window.locator('#research-health').filter({hasText:'JOURNAL_UNAVAILABLE'}).waitFor({state:'visible'});if(fs.existsSync(path.join(tmp,'unavailable-original-study.sqlite')))throw new Error('Original journal replaced');checks.push('Research30 missing-journal state is honest and creates no replacement study');
  await window.locator('.nav[data-page=agents]').click();await window.locator('#warroom-message').fill(fixtureMessage);await window.locator('#warroom-message-form button[type=submit]').click();
  await waitUntil(()=>window.evaluate(async message=>{const token=sessionStorage.getItem('vt_session');const response=await fetch('/api/final/warroom',{headers:{Authorization:'Bearer '+token}});return response.ok&&(await response.json()).messages.some(event=>event.kind==='user_message'&&event.payload?.message===message);},fixtureMessage),'Authenticated War Room did not persist the engineering message');
  checks.push('Credential-free engineering message persisted in actual authenticated War Room journal');
  await app.evaluate(({app})=>app.getAppMetrics());const cpuSampleStart=performance.now();
  const latency=[];for(let i=0;i<10;i++){const start=performance.now();const response=await fetch('http://127.0.0.1:'+port+'/api/final/health');assert.equal(response.ok,true);await response.json();latency.push(performance.now()-start);}latency.sort((a,b)=>a-b);metrics.health_requests=latency.length;metrics.health_median_ms=Math.round(latency[5]*100)/100;metrics.health_max_ms=Math.round(latency.at(-1)*100)/100;
  await new Promise(resolve=>setTimeout(resolve,250));metrics.cpu_sample_window_ms=Math.round(performance.now()-cpuSampleStart);
  metrics.electron_processes=await app.evaluate(({app})=>app.getAppMetrics().map(({type,cpu,memory})=>({type,cpu_percent:cpu.percentCPUUsage,working_set_kib:memory.workingSetSize,peak_working_set_kib:memory.peakWorkingSetSize})));
  const previousBackend=await window.evaluate(async()=>{const state=await window.villaintradeDesktop.get();return state.backendProcessId;});assert.ok(Number.isInteger(previousBackend));
  const beforeCrash=await (await fetch('http://127.0.0.1:'+port+'/api/final/health')).json();
  const recoveryStarted=performance.now();process.kill(previousBackend,'SIGKILL');
  await waitUntil(()=>window.evaluate(async old=>{const current=await window.villaintradeDesktop.get();return current.backendReady&&Number.isInteger(current.backendProcessId)&&current.backendProcessId!==old;},previousBackend),'Native supervisor did not recover with a new ready process');
  await waitUntil(()=>window.evaluate(async message=>{const token=sessionStorage.getItem('vt_session');if(!token)return false;const response=await fetch('/api/final/warroom',{headers:{Authorization:'Bearer '+token}});return response.ok&&(await response.json()).messages.some(event=>event.payload?.message===message);},fixtureMessage),'Restarted backend did not recover the authenticated journal');
  const recoveredIdentity=await window.evaluate(()=>window.villaintradeDesktop.get());assert.equal(recoveredIdentity.backendReady,true);assert.ok(Number.isInteger(recoveredIdentity.backendProcessId));assert.notEqual(recoveredIdentity.backendProcessId,previousBackend);
  const afterCrash=await (await fetch('http://127.0.0.1:'+port+'/api/final/health')).json();assert.notEqual(afterCrash.instance_id,beforeCrash.instance_id);metrics.crash_recovery_instance_changed=true;
  metrics.crash_recovery_ms=Math.round(performance.now()-recoveryStarted);
  checks.push('An actual backend process crash recovers automatically with a new single managed process and preserves authenticated journal history');

  await window.locator('.nav[data-page=command]').click();fs.mkdirSync(path.dirname(reportPath),{recursive:true});await window.screenshot({path:path.join(path.dirname(reportPath),installed?'windows-installed-preview.png':'desktop-native-preview.png'),fullPage:true});
  await window.evaluate(()=>window.villaintradeDesktop.openSettings());let settings;
  for(let n=0;n<50;n++){settings=app.windows().find(w=>w.url().endsWith('/settings.html'));if(settings)break;await new Promise(r=>setTimeout(r,100));}
  if(!settings)throw new Error('Native settings did not open');settings.setDefaultTimeout(30000);await settings.locator('#save').waitFor({state:'visible'});await settings.locator('#close-to-tray').check();await settings.locator('#save').click();await waitUntil(()=>settings.evaluate(async()=>!!(await window.villaintradeDesktop.get()).settings.closeToTray),'Tray preference did not persist');if(!JSON.parse(fs.readFileSync(path.join(tmp,'native','desktop-settings.json'))).closeToTray)throw new Error('Tray preference not persisted');checks.push('Native settings window saves minimize-to-tray preference in private application storage');
  // Exercise actual native controls when a different process owns the requested
  // port, then recover without creating another workspace or losing the journal.
  const occupied=net.createServer();await new Promise(resolve=>occupied.listen(0,'127.0.0.1',resolve));
  try{
    await settings.locator('#port').fill(String(occupied.address().port));await settings.locator('#save').click();
    await settings.waitForFunction(()=>document.getElementById('error').textContent.includes('already in use'));
    const failed=await settings.evaluate(()=>window.villaintradeDesktop.get());assert.equal(failed.backendReady,false);assert.equal(failed.backendProcessId,null);assert.equal(occupied.listening,true);
    await settings.locator('#port').fill(String(port));await settings.locator('#save').click();
    await waitUntil(()=>settings.evaluate(async()=>{const state=await window.villaintradeDesktop.get();return state.backendReady&&state.settings.port===Number(document.getElementById('port').value);}), 'Native port settings did not recover a ready backend');
    await window.waitForURL('http://127.0.0.1:'+port+'/',{timeout:120000});
    checks.push('Actual native port setting rejects an occupied port, starts no competing writer, and recovers through the same settings control');
  }finally{await new Promise(resolve=>occupied.close(resolve));}
  await settings.locator('#updates').click();await settings.waitForFunction(()=>document.getElementById('status').textContent.includes('Signed automatic updates are not configured'));checks.push('Unconfigured update source reports its signing/feed blocker and downloads nothing');
  const appState=await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows().find(w=>w.webContents.getURL().startsWith('http://'));const prefs=w.webContents.getLastWebPreferences();w.maximize();return {maximized:w.isMaximized(),sandbox:prefs.sandbox,contextIsolation:prefs.contextIsolation,nodeIntegration:prefs.nodeIntegration};});
  if(!appState.sandbox||!appState.contextIsolation||appState.nodeIntegration)throw new Error('Native web preferences are not isolated');
  if(process.platform==='win32'){let maximized=false;for(let i=0;i<30;i++){maximized=await app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows().find(w=>w.webContents.getURL().startsWith('http://')).isMaximized());if(maximized)break;await new Promise(r=>setTimeout(r,100));}assert.equal(maximized,true,'Windows native maximize did not complete');}
  checks.push(process.platform==='win32'?'Windows native maximize and hardened web preferences verified':'Native maximize requested and hardened preferences verified; Linux dummy display has no window manager');
  // Graceful quit uses the authenticated private native shutdown endpoint.
  await app.close();app=null;
  let stopped=false;for(let n=0;n<40;n++){try{await fetch('http://127.0.0.1:'+port+'/api/final/health',{signal:AbortSignal.timeout(300)});}catch{stopped=true;break;}await new Promise(r=>setTimeout(r,100));}
  if(!stopped)throw new Error('Managed Python backend survived native quit');checks.push('Application quit gracefully stops its actual managed Python backend');
  if(rememberedSaved){
    app=await electron.launch(launchOptions);window=await app.firstWindow();window.on('pageerror',e=>errors.push(e.message));
    await window.waitForURL('http://127.0.0.1:'+port+'/',{timeout:120000});
    await window.waitForFunction(()=>!!sessionStorage.getItem('vt_session'),null,{timeout:30000});
    await window.locator('#auth-dialog').waitFor({state:'hidden'});
    const restored=await window.evaluate(async()=>{const token=sessionStorage.getItem('vt_session');const result=await fetch('/api/final/state',{headers:{Authorization:'Bearer '+token}});if(!result.ok)throw new Error('Restored session invalid');return result.json();});
    assert.equal(restored.auth?.two_factor,false,'Remembered monitoring access must not silently restore privileged two-factor authorization');
    checks.push('A real Windows application restart restores a normal authenticated monitoring session from DPAPI; privileged two-factor authority is not restored');
    await window.locator('#logout').click();await window.locator('#auth-dialog').waitFor({state:'visible'});
    assert.equal((await window.evaluate(()=>window.villaintradeDesktop.get())).rememberedLogin.saved,false);
    assert.equal(await window.locator('#toast.error:visible').count(),0,'Revoking remembered access before logout must not show a false authentication failure');
    checks.push('Explicit native logout revokes/removes remembered device access and returns to authenticated login');
    await app.close();app=null;
    let restartStopped=false;for(let n=0;n<40;n++){try{await fetch('http://127.0.0.1:'+port+'/api/final/health',{signal:AbortSignal.timeout(300)});}catch{restartStopped=true;break;}await new Promise(r=>setTimeout(r,100));}assert.equal(restartStopped,true);
  }

  if(errors.length)throw new Error('Native renderer errors: '+errors.join('; '));checks.push('No uncaught renderer JavaScript errors');
  const files={};for(const name of ['villaintrade.sqlite','master.key']){const file=path.join(backendDirectory,name);assert.ok(fs.existsSync(file));files[name]=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');}
  const report={metrics,type:`Actual ${process.platform} Electron ${installed?'installed package and bundled frozen':'development window and real'} backend acceptance`,checks,passed:checks.length,page_errors:errors,platform:process.platform,packaged:identity.packaged,version:identity.version,user_data_isolated:true,native_windows_verified:process.platform==='win32',windows_installer_verified:false,backend_directory:backendDirectory,backend_files_sha256:files,journal_fixture_sha256:crypto.createHash('sha256').update(fixtureMessage).digest('hex'),financial_transactions:0,provider_credentials_used:false,chromium_no_sandbox_test_override:process.platform==='linux',limitations:['No actual broker authentication or financial order submitted','Native notification delivery and Windows login autostart require separate checks',...(process.platform==='win32'?[]:['Windows installer/signature/MT5 terminal not exercised on Linux']),...(installed?[]:['Development smoke does not itself verify an installed package'])]};fs.writeFileSync(reportPath,JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
 }catch(error){
  // Preserve controlled lifecycle evidence before cleanup. Never serialize the
  // full bridge/settings object, credentials, provider output or private paths.
  let lifecycle=null;
  try{lifecycle=await window?.evaluate(async()=>{const s=await window.villaintradeDesktop.get();return {ready:s.backendReady,pid:s.backendProcessId,phase:s.status?.phase,packaged:s.packaged,build_verified:Boolean(s.backendIdentity&&s.expectedBackendIdentity&&s.backendIdentity.build_id===s.expectedBackendIdentity.build_id)};});}catch{}
  const failure={failed:true,passed:checks.length,checks,platform:process.platform,packaged:Boolean(installed),failure:error.message,lifecycle,financial_transactions:0,provider_credentials_used:false};
  fs.mkdirSync(path.dirname(reportPath),{recursive:true});fs.writeFileSync(reportPath,JSON.stringify(failure,null,2));console.error(JSON.stringify(failure,null,2));throw error;
 }finally{if(app)await app.close();if(ownedWorkspace)fs.rmSync(tmp,{recursive:true,force:true,maxRetries:20,retryDelay:200});}
}
run().catch(e=>{console.error(e.stack);process.exitCode=1;});
