/* Native Electron + actual Python backend acceptance. No provider keys or trades.
   DISPLAY=:91 VT_PYTHON=/workspace/.venv-final/bin/python node test/electron-smoke.cjs
   Requires an X server on Linux (Windows/macOS use their native display).
*/
'use strict';
const {_electron:electron,expect}=require('playwright-core');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto'),net=require('node:net');
async function freePort(){const s=net.createServer();await new Promise(r=>s.listen(0,'127.0.0.1',r));const p=s.address().port;await new Promise(r=>s.close(r));return p;}
function code(secret,offset=0){const chars='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';let bits='';for(const c of secret.replace(/=/g,''))bits+=chars.indexOf(c).toString(2).padStart(5,'0');const key=Buffer.from(bits.match(/.{8}/g).map(x=>parseInt(x,2)));const counter=Buffer.alloc(8);counter.writeBigUInt64BE(BigInt(Math.floor((Date.now()/1000+offset)/30)));const raw=crypto.createHmac('sha1',key).update(counter).digest(),pos=raw[19]&15;return String((raw.readUInt32BE(pos)&0x7fffffff)%1000000).padStart(6,'0');}
async function run(){
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt-electron-')),port=await freePort(),root=path.resolve(__dirname,'../../..'),checks=[],errors=[];
 let app;
 try{
  app=await electron.launch({executablePath:require('electron'),args:[path.resolve(__dirname,'..'),'--no-sandbox'],cwd:path.resolve(__dirname,'..'),timeout:90000,env:{...process.env,VT_DESKTOP_TEST_MODE:'1',VT_DESKTOP_TEST_USER_DATA_DIR:path.join(tmp,'native'),VT_DESKTOP_TEST_DATA_DIR:path.join(tmp,'backend'),VT_DESKTOP_TEST_PORT:String(port),VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',VT_ENABLE_LIVE_EXECUTION:'false',VT_RESEARCH30_DB_PATH:path.join(tmp,'unavailable-original-study.sqlite')}});
  const window=await app.firstWindow();window.on('pageerror',e=>errors.push(e.message));
  await window.waitForURL('http://127.0.0.1:'+port+'/',{timeout:120000});
  await window.locator('#auth-dialog').waitFor({state:'visible'});checks.push('Native window automatically starts an actual isolated Python backend and loads the authoritative desktop interface');
  const exposure=await window.evaluate(()=>({node:typeof require,process:typeof process,native:typeof window.villaintradeDesktop}));if(exposure.node!=='undefined'||exposure.process!=='undefined'||exposure.native!=='object')throw new Error('Renderer isolation failed');checks.push('Node and process unavailable to the renderer; only the narrow native bridge is exposed');
  const password='Native-e2e-'+crypto.randomUUID();await window.locator('#auth-password').fill(password);await window.locator('#auth-submit').click();
  await window.locator('#totp-enrollment').waitFor({state:'visible'});const secret=(await window.locator('#totp-secret').innerText()).trim();await window.locator('#totp-code').fill(code(secret));await window.locator('#totp-form button[type=submit]').click();await window.locator('#auth-dialog').waitFor({state:'visible'});await window.locator('#auth-password').fill(password);await window.locator('#auth-totp').fill(code(secret,30));await window.locator('#auth-submit').click();await window.locator('#auth-dialog').waitFor({state:'hidden'});checks.push('Real password setup, authenticator enrollment and two-factor login succeed in the native window');
  await window.locator('.nav[data-page=agents]').click();await window.waitForFunction(()=>window.VT_V11_AGENTS&&window.VT_V11_AGENTS.ready());if(await window.locator('#const-stage .node').count()!==6)throw new Error('Original planetary agents missing');checks.push('Unchanged V11 planetary renderer displays all six individual agents');
  for(const name of ['command','warroom','markets','accounts','strategy','performance','security','research']){await window.locator('.nav[data-page='+name+']').click();await window.locator('#page-'+name).waitFor({state:'visible'});if(!await window.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))throw new Error('Native layout overflow: '+name);}checks.push('All nine existing workspaces render in the native desktop window without horizontal overflow');
  await window.locator('.nav[data-page=research]').click();await window.locator('#research-health').filter({hasText:'JOURNAL_UNAVAILABLE'}).waitFor({state:'visible'});if(fs.existsSync(path.join(tmp,'unavailable-original-study.sqlite')))throw new Error('Original journal replaced');checks.push('Research30 missing-journal state is honest and creates no replacement study');
  await window.locator('.nav[data-page=command]').click();await window.screenshot({path:path.join(root,'docs','desktop-native-preview.png'),fullPage:true});
  await window.evaluate(()=>window.villaintradeDesktop.openSettings());let settings;
  for(let n=0;n<50;n++){settings=app.windows().find(w=>w.url().endsWith('/settings.html'));if(settings)break;await new Promise(r=>setTimeout(r,100));}
  if(!settings)throw new Error('Native settings did not open');await settings.locator('#save').waitFor({state:'visible'});await settings.locator('#close-to-tray').check();await settings.locator('#save').click();if(!JSON.parse(fs.readFileSync(path.join(tmp,'native','desktop-settings.json'))).closeToTray)throw new Error('Tray preference not persisted');checks.push('Native settings window saves minimize-to-tray preference in private application storage');
  await settings.locator('#updates').click();await settings.waitForFunction(()=>document.getElementById('status').textContent.includes('Signed automatic updates are not configured'));checks.push('Unconfigured update source reports its signing/feed blocker and downloads nothing');
  const appState=await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows().find(w=>w.webContents.getURL().startsWith('http://'));const prefs=w.webContents.getLastWebPreferences();w.maximize();return {maximized:w.isMaximized(),sandbox:prefs.sandbox,contextIsolation:prefs.contextIsolation,nodeIntegration:prefs.nodeIntegration};});
  if(!appState.sandbox||!appState.contextIsolation||appState.nodeIntegration)throw new Error('Native web preferences are not isolated');checks.push('Native maximize and hardened web preferences exercised');
  // Graceful quit uses the authenticated private native shutdown endpoint.
  await app.close();app=null;
  let stopped=false;for(let n=0;n<40;n++){try{await fetch('http://127.0.0.1:'+port+'/api/final/health',{signal:AbortSignal.timeout(300)});}catch{stopped=true;break;}await new Promise(r=>setTimeout(r,100));}
  if(!stopped)throw new Error('Managed Python backend survived native quit');checks.push('Application quit gracefully stops its actual managed Python backend');
  if(errors.length)throw new Error('Native renderer errors: '+errors.join('; '));checks.push('No uncaught renderer JavaScript errors');
  const report={type:'Actual Electron window + real isolated Python backend on Linux dummy Xorg',checks,passed:checks.length,page_errors:errors,financial_transactions:0,provider_credentials_used:false,native_windows_verified:false,limitations:['Windows installer/signature/MT5 terminal not exercised on Linux','Native OS notification delivery and Windows login autostart require Windows acceptance','Test invokes developer no-sandbox flag only for this managed headless executor; production configuration retains sandbox:true']};fs.writeFileSync(path.join(root,'docs','DESKTOP_NATIVE_E2E.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
 }finally{if(app)await app.close();fs.rmSync(tmp,{recursive:true,force:true});}
}
run().catch(e=>{console.error(e.stack);process.exitCode=1;});
