'use strict';
const {app,BrowserWindow,Menu,Tray,Notification,ipcMain,dialog,shell,screen,session,nativeImage,safeStorage} = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {SettingsStore,OperationQueue,deferredSave,visibleBounds,safeUpdateURL,notification,BackendSupervisor} = require('./core.cjs');
const {RememberedLogin}=require('./remembered-login.cjs');
const sourceRoot = path.resolve(__dirname,'../../..');
const localFiles = ['startup.html','settings.html'].map(n=>path.join(__dirname,n));
const externalHosts = new Set(['console.groq.com','platform.openai.com','ollama.com','www.metatrader5.com','tailscale.com']);
let mainWindow,settingsWindow,tray,store,backend,rememberedLogin,quitting=false,exitAuthorized=false,quitPromise=null,lastStatus={phase:'WAITING',detail:'Select the preserved data folder, or create a new private local workspace.'};
const notificationSeen = new Set();
const operations=new OperationQueue();let boundsSave;
function mutate(task){if(quitting)return Promise.reject(new Error('VILLAINTRADE is shutting down. Wait until it closes before starting it again.'));return operations.run(task);}

function iconPath(){return app.isPackaged ? path.join(process.resourcesPath,'app-icon.png') : path.join(sourceRoot,'assets/branding/app-icon.png');}
function localPage(sender) {const value=sender.getURL().split('#')[0];return localFiles.some(p=>pathToFileURL(p).href===value);}
function senderAllowed(event, requireLocal=false) {
  const sender=event.sender;
  if (![mainWindow?.webContents,settingsWindow?.webContents].includes(sender) || event.senderFrame!==sender.mainFrame) throw new Error('Untrusted desktop caller.');
  const validLocal=localPage(sender);
  if (requireLocal && !validLocal)throw new Error('This operation requires native desktop settings.');
  if (!validLocal && (!backend?.url || new URL(sender.getURL()).origin!==backend.url))throw new Error('Untrusted desktop document.');
}
function backendSender(event){senderAllowed(event);if(localPage(event.sender)||!backend?.ready)throw new Error('This operation requires the verified application workspace.');}
function sendStatus(value){lastStatus=value;for(const w of [mainWindow,settingsWindow])if(w&&!w.isDestroyed())w.webContents.send('vt:status',value);}
function menu(){
  const template=[{label:'VILLAINTRADE',submenu:[{label:'Desktop settings…',accelerator:'CmdOrCtrl+,',click:openSettings},{label:'Open wallet workspace in browser',click:openWalletBrowser},{label:'Check for updates…',click:()=>checkUpdates().then(result=>{if(result.message)dialog.showMessageBox(mainWindow,{type:'info',message:result.message});}).catch(showSafeError)},{type:'separator'},{label:'Quit',accelerator:'CmdOrCtrl+Q',click:()=>app.quit()}]},
    {label:'Edit',submenu:[{role:'undo'},{role:'redo'},{type:'separator'},{role:'cut'},{role:'copy'},{role:'paste'},{role:'selectAll'}]},
    {label:'View',submenu:[{role:'reload'},{role:'forceReload'},{type:'separator'},{role:'resetZoom'},{role:'zoomIn'},{role:'zoomOut'},{type:'separator'},{role:'togglefullscreen'},{label:'Maximize / restore',click:()=>{if(mainWindow.isMaximized())mainWindow.unmaximize();else mainWindow.maximize();}}]},
    {label:'Window',submenu:[{role:'minimize'},{role:'close'},{label:'Show command center',click:showMain}]}];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}
function lockWindow(win){
  win.webContents.setWindowOpenHandler(({url})=>{openOfficialLink(url);return {action:'deny'};});
  win.webContents.on('will-attach-webview',event=>event.preventDefault());
  win.webContents.on('will-navigate',(event,url)=>{const local=localFiles.some(p=>pathToFileURL(p).href===url.split('#')[0]);let own=false;try{own=backend?.url===new URL(url).origin;}catch{}if(!local&&!own){event.preventDefault();openOfficialLink(url);}});
  win.webContents.on('render-process-gone',(_e,details)=>{sendStatus({phase:'RENDERER_ERROR',detail:'The interface process stopped ('+details.reason+'). Reloading preserves backend data.'});if(!quitting)setTimeout(()=>{if(!win.isDestroyed())win.reload();},1000);});
}
function makeWindow(options={}){
  const win=new BrowserWindow({width:1500,height:1000,minWidth:1050,minHeight:730,backgroundColor:'#080a10',title:'VILLAINTRADE',icon:iconPath(),show:false,...options,
    webPreferences:{preload:path.join(__dirname,'preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true,allowRunningInsecureContent:false,backgroundThrottling:true}});
  lockWindow(win);win.once('ready-to-show',()=>win.show());return win;
}
function showMain(){if(!mainWindow||mainWindow.isDestroyed())return;if(mainWindow.isMinimized())mainWindow.restore();mainWindow.show();mainWindow.focus();}
function openSettings(){if(settingsWindow&&!settingsWindow.isDestroyed()){settingsWindow.show();settingsWindow.focus();return;}settingsWindow=makeWindow({parent:mainWindow,width:800,height:850,minWidth:670,minHeight:650,title:'VILLAINTRADE · Desktop settings'});settingsWindow.loadFile(path.join(__dirname,'settings.html'));settingsWindow.on('closed',()=>settingsWindow=null);}
function openOfficialLink(value){try{const u=new URL(value);if(u.protocol==='https:'&&!u.username&&!u.password&&externalHosts.has(u.hostname))shell.openExternal(u.href);}catch{}}
function openWalletBrowser(){if(!backend?.ready||!/^http:\/\/127\.0\.0\.1:\d+$/.test(backend.url))throw new Error('Start the verified local backend before opening its wallet workspace.');return shell.openExternal(backend.url);}
function walletAuthorizationURL(value){
  if(!backend?.ready||!/^http:\/\/127\.0\.0\.1:\d+$/.test(backend.url)||!value||Object.keys(value).some(key=>!['handoffId','ticket'].includes(key))||!/^[a-f0-9]{64}$/.test(value.handoffId||'')||!/^[a-f0-9]{64}$/.test(value.ticket||''))throw new Error('Invalid wallet authorization request.');
  return backend.url+'/wallet/connect#id='+value.handoffId+'&ticket='+value.ticket;
}
function showSafeError(error){sendStatus({phase:'ERROR',detail:error?.message?.slice(0,350)||'Desktop operation could not complete.'});if(mainWindow&&!mainWindow.isDestroyed())dialog.showMessageBox(mainWindow,{type:'error',title:'VILLAINTRADE',message:error?.message?.slice(0,350)||'Desktop operation could not complete.'});}
function supervisor(){
  const packaged=app.isPackaged;
  let command,args=[];
  if(packaged){command=path.join(process.resourcesPath,'backend',process.platform==='win32'?'villaintrade-backend.exe':'villaintrade-backend');}
  else {const local=path.join(sourceRoot,'.venv-final',process.platform==='win32'?'Scripts/python.exe':'bin/python');command=process.env.VT_PYTHON || (fs.existsSync(local)?local:(process.platform==='win32'?'python.exe':'python3'));args=[path.join(sourceRoot,'backend_host.py')];}
  if((packaged||path.isAbsolute(command))&&!fs.existsSync(command))throw new Error('The managed backend executable is missing. Reinstall the complete VILLAINTRADE package; the MT5 terminal is a separate required dependency.');
  const expectedBuildIdentity=packaged?require('../package.json').villaintradeBackend:null;
  if(packaged&&!expectedBuildIdentity)throw new Error('The desktop package has no verified backend build identity. Reinstall the current complete application.');
  const manager=new BackendSupervisor({command,args,expectedBuildIdentity});
  manager.on('status',sendStatus);
  manager.on('ready',url=>{if(mainWindow&&!mainWindow.isDestroyed())mainWindow.loadURL(url).catch(()=>sendStatus({phase:'ERROR',detail:'The local interface failed to load. Use Retry in Desktop settings.'}));});
  return manager;
}
async function launchBackend(){
  if(!store.value.dataDir){openSettings();return;}
  if(!backend)backend=supervisor();
  await backend.start({port:store.value.port,dataDir:store.value.dataDir});
}
async function restartBackend(){if(backend)await backend.stop();backend=null;await mainWindow.loadFile(path.join(__dirname,'startup.html'));await launchBackend();}
function updateLoginItem(){if(process.platform==='win32')app.setLoginItemSettings({openAtLogin:store.value.launchAtLogin,path:process.execPath,args:[]});}
async function selectData(existing){
  let chosen;
  if(existing){const result=await dialog.showOpenDialog(settingsWindow||mainWindow,{title:'Select your existing VILLAINTRADE data folder',properties:['openDirectory','dontAddToRecent']});if(result.canceled)return {cancelled:true};chosen=result.filePaths[0];if(!fs.existsSync(path.join(chosen,'villaintrade.sqlite')))throw new Error('Select the data directory containing the existing villaintrade.sqlite. No files were changed.');if(!fs.existsSync(path.join(chosen,'master.key')))throw new Error('The matching protected master.key is missing from this folder. Restore it before opening encrypted account data.');}
  else chosen=path.join(app.getPath('userData'),'backend-data');
  if(backend?.child){const answer=await dialog.showMessageBox(settingsWindow||mainWindow,{type:'warning',buttons:['Cancel','Stop and switch'],defaultId:0,cancelId:0,message:'Switch the backend data directory?',detail:'Monitoring will stop, then the selected journal will be opened. Existing source and data will not be copied, reset or removed.'});if(answer.response!==1)return {cancelled:true};await backend.stop();backend=null;}
  store.save({dataDir:chosen});return {dataDir:chosen,existing};
}
async function selectTerminal(){
  if(process.platform!=='win32')throw new Error('MetaTrader 5 terminal selection is available on Windows.');
  const result=await dialog.showOpenDialog(mainWindow,{title:'Select the intended HFM / MetaTrader 5 terminal',defaultPath:'C:\\Program Files\\HFM Metatrader 5\\terminal64.exe',filters:[{name:'MetaTrader 5 terminal',extensions:['exe']}],properties:['openFile','dontAddToRecent']});
  if(result.canceled)return {cancelled:true};
  const selected=result.filePaths[0];
  if(!path.isAbsolute(selected)||path.basename(selected).toLowerCase()!=='terminal64.exe'||!fs.statSync(selected).isFile())throw new Error('Select the 64-bit MetaTrader 5 terminal64.exe. Other executables are not supported.');
  return {cancelled:false,path:selected};
}
async function openNativeTerminal(){
  const picked=await selectTerminal();if(picked.cancelled)return picked;
  const answer=await dialog.showMessageBox(mainWindow,{type:'question',buttons:['Cancel','Open native MT5'],defaultId:0,cancelId:0,
    message:'Open the selected native MetaTrader 5 terminal?',
    detail:'This opens the full separate MT5 application with its existing account and Expert Advisor settings. VILLAINTRADE does not submit an order or synchronize drawings. Review any existing native automation before opening.'});
  if(answer.response!==1)return {cancelled:true};
  const {spawn}=require('node:child_process');
  await new Promise((resolve,reject)=>{const child=spawn(picked.path,[],{shell:false,detached:true,stdio:'ignore'});child.once('error',reject);child.once('spawn',()=>{child.unref();resolve();});});
  return {opened:true,separateNativeApplication:true};
}
async function restoreDevice(){
  const credential=rememberedLogin.read();if(!credential)return {restored:false};
  let response;
  try{response=await fetch(backend.url+'/api/final/auth/device/unlock',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({device_token:credential.device_token}),signal:AbortSignal.timeout(15000),redirect:'error'});}catch{throw new Error('The local backend is unavailable. Your protected device credential is retained; retry or sign in normally.');}
  if(!response.ok){if([400,401,403,404,410].includes(response.status))rememberedLogin.forget();throw new Error(response.status===429?'Device unlock is rate limited. Wait and retry, or sign in normally.':'Remembered device access expired or was revoked. Sign in normally to enroll this device again.');}
  const data=await response.json();
  if(typeof data.token!=='string'||!/^[A-Za-z0-9_-]{20,128}$/.test(data.token)||!Number.isFinite(data.expires_at))throw new Error('The backend returned an invalid device unlock response. Sign in normally.');
  return {...data,restored:true};
}
async function forgetDevice(token){
  let value;try{value=rememberedLogin.read();}catch{}finally{rememberedLogin.forget();}
  // Local removal is immediate even offline. If an authenticated session is
  // supplied, revoke server-side too. No raw password is accepted or retained.
  let revoked=false;
  if(value&&typeof token==='string'&&/^[A-Za-z0-9_-]{20,128}$/.test(token))try{const response=await fetch(backend.url+'/api/final/auth/device/revoke',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify({device_token:value.device_token}),signal:AbortSignal.timeout(5000),redirect:'error'});revoked=response.ok;}catch{}
  return {saved:false,revoked};
}
async function backendDiagnostics(){
  try{
    const response=await fetch(backend.url+'/api/desktop/diagnostics',{headers:{'X-VT-Desktop-Nonce':backend.nonce},signal:AbortSignal.timeout(15000),redirect:'error'});
    if(!response.ok)throw new Error();
    return await response.json();
  }catch{throw new Error('Packaged backend diagnostics could not complete. Restart the managed backend or reinstall the current complete application.');}
}
async function checkUpdates(){
  const policy=require('../package.json').villaintradeRelease;
  if(!app.isPackaged||process.platform!=='win32'||!policy?.publisher||!policy.signatureRequired||!safeUpdateURL(policy.updateURL||''))return {available:false,configured:false,message:'Signed automatic updates are not configured for this build. Install only a publisher-verified replacement from your trusted release source; account data remains separate.'};
  const {autoUpdater}=require('electron-updater');autoUpdater.autoDownload=false;autoUpdater.autoInstallOnAppQuit=false;autoUpdater.allowPrerelease=false;
  const result=await autoUpdater.checkForUpdates();
  if(!result?.isUpdateAvailable){await dialog.showMessageBox(mainWindow,{type:'info',message:'VILLAINTRADE is up to date.'});return {available:false,configured:true};}
  const choice=await dialog.showMessageBox(mainWindow,{type:'info',buttons:['Later','Download verified update'],defaultId:0,cancelId:0,message:'VILLAINTRADE '+result.updateInfo.version+' is available.',detail:'The downloaded Windows installer must match the configured publisher signature. Your database and keys remain outside the program directory.'});
  if(choice.response===1){await autoUpdater.downloadUpdate();const answer=await dialog.showMessageBox(mainWindow,{buttons:['Later','Save state and install'],defaultId:0,cancelId:0,message:'The signed update is ready.'});if(answer.response===1){quitting=true;boundsSave?.flush();try{await operations.run(()=>backend?.stop());}catch(error){quitting=false;throw error;}exitAuthorized=true;autoUpdater.quitAndInstall(false,true);}}
  return {available:true,configured:true,version:result.updateInfo.version};
}
function ipc(){
  ipcMain.handle('vt:get',event=>{senderAllowed(event);return {settings:store.value,status:lastStatus,platform:process.platform,packaged:app.isPackaged,version:app.getVersion(),backendReady:!!backend?.ready,backendProcessId:backend?.child?.pid||null,backendIdentity:backend?.health?.build_identity||null,expectedBackendIdentity:app.isPackaged?require('../package.json').villaintradeBackend:null,rememberedLogin:rememberedLogin.status()};});
  ipcMain.handle('vt:settings',async(event,changes)=>{senderAllowed(event,true);if(!changes||Object.keys(changes).some(k=>!['port','notifications','closeToTray','launchAtLogin'].includes(k)))throw new Error('Unknown native setting.');return mutate(async()=>{const oldPort=store.value.port;store.save(changes);updateLoginItem();if(oldPort!==store.value.port&&backend)await restartBackend();return store.value;});});
  ipcMain.handle('vt:select-data',async(event,existing)=>{senderAllowed(event,true);if(typeof existing!=='boolean')throw new Error('Invalid data selection.');return mutate(()=>selectData(existing));});
  ipcMain.handle('vt:start',async event=>{senderAllowed(event,true);return mutate(async()=>{if(!store.value.dataDir)throw new Error('Choose the original data directory or a new private workspace first.');await launchBackend();return {ready:!!backend?.ready};});});
  ipcMain.handle('vt:retry',async event=>{senderAllowed(event,true);return mutate(async()=>{await restartBackend();return {ready:!!backend?.ready};});});
  ipcMain.handle('vt:updates',async event=>{senderAllowed(event,true);return checkUpdates();});
  ipcMain.handle('vt:open-settings',event=>{senderAllowed(event);openSettings();return true;});
  ipcMain.handle('vt:open-browser',event=>{senderAllowed(event);return openWalletBrowser();});
  ipcMain.handle('vt:select-terminal',event=>{backendSender(event);return selectTerminal();});
  ipcMain.handle('vt:open-native-terminal',event=>{backendSender(event);return openNativeTerminal();});
  ipcMain.handle('vt:remember-device',(event,value)=>{backendSender(event);return rememberedLogin.save(value);});
  ipcMain.handle('vt:restore-device',event=>{backendSender(event);return restoreDevice();});
  ipcMain.handle('vt:forget-device',(event,token)=>{senderAllowed(event);return forgetDevice(token);});
  ipcMain.handle('vt:wallet-authorization',(event,value)=>{backendSender(event);return shell.openExternal(walletAuthorizationURL(value)).then(()=>({opened:true}));});
  ipcMain.handle('vt:wallet-focus',event=>{backendSender(event);showMain();return true;});
  ipcMain.handle('vt:backend-diagnostics',event=>{senderAllowed(event);if(!backend?.ready)throw new Error('Start the verified backend before running diagnostics.');return backendDiagnostics();});
  ipcMain.handle('vt:notify',(event,payload)=>{
    senderAllowed(event);if(!store.value.notifications||!Notification.isSupported())return false;
    const value=notification(payload);if(!value||notificationSeen.has(value.id))return false;
    notificationSeen.add(value.id);while(notificationSeen.size>500)notificationSeen.delete(notificationSeen.values().next().value);
    try {fs.writeFileSync(path.join(app.getPath('userData'),'notification-seen.json'),JSON.stringify([...notificationSeen]),{mode:0o600});}catch{}
    const n=new Notification({title:value.title,body:value.body,icon:iconPath(),silent:false});n.on('click',showMain);n.show();return true;
  });
}

app.setName('VILLAINTRADE');app.setAppUserModelId('com.villaintrade.desktop');
if(!app.isPackaged&&process.env.VT_DESKTOP_TEST_MODE==='1'&&process.env.VT_DESKTOP_TEST_USER_DATA_DIR){fs.mkdirSync(process.env.VT_DESKTOP_TEST_USER_DATA_DIR,{recursive:true,mode:0o700});app.setPath('userData',path.resolve(process.env.VT_DESKTOP_TEST_USER_DATA_DIR));}
if(!app.requestSingleInstanceLock()){app.quit();}
else {
  app.on('second-instance',showMain);
  app.whenReady().then(async()=>{
    store=new SettingsStore(path.join(app.getPath('userData'),'desktop-settings.json'));
    rememberedLogin=new RememberedLogin({directory:app.getPath('userData'),secureStorage:safeStorage,workspace:()=>store.value.dataDir||app.getPath('userData')});
    try {for(const id of JSON.parse(fs.readFileSync(path.join(app.getPath('userData'),'notification-seen.json'),'utf8')).slice(-500))if(typeof id==='string')notificationSeen.add(id);}catch{}
    if(!app.isPackaged&&process.env.VT_DESKTOP_TEST_MODE==='1'&&process.env.VT_DESKTOP_TEST_DATA_DIR)store.save({dataDir:path.resolve(process.env.VT_DESKTOP_TEST_DATA_DIR),port:Number(process.env.VT_DESKTOP_TEST_PORT||8000)});
    session.defaultSession.setPermissionRequestHandler((_wc,_permission,callback)=>callback(false));
    session.defaultSession.setPermissionCheckHandler(()=>false);
    mainWindow=makeWindow(visibleBounds(store.value.windowBounds,screen.getAllDisplays()));
    mainWindow.on('close',event=>{if(!quitting&&store.value.closeToTray&&tray){event.preventDefault();mainWindow.hide();}});
    boundsSave=deferredSave(value=>{try{store.save(value);}catch{sendStatus({phase:'SETTINGS_ERROR',detail:'Window placement could not be saved. Check available disk space and desktop settings permissions.'});}});
    const saveBounds=()=>{if(!mainWindow.isMaximized()&&!mainWindow.isFullScreen())boundsSave.schedule({windowBounds:mainWindow.getBounds()});};
    mainWindow.on('resize',saveBounds);mainWindow.on('move',saveBounds);
    ipc();await mainWindow.loadFile(path.join(__dirname,'startup.html'));menu();
    try {const image=nativeImage.createFromPath(iconPath()).resize({width:24,height:24});tray=new Tray(image);tray.setToolTip('VILLAINTRADE');tray.setContextMenu(Menu.buildFromTemplate([{label:'Open VILLAINTRADE',click:showMain},{label:'Desktop settings',click:openSettings},{type:'separator'},{label:'Quit and stop backend',click:()=>app.quit()}]));tray.on('double-click',showMain);}catch{tray=null;}
    updateLoginItem();await mutate(launchBackend);
  }).catch(showSafeError);
  app.on('window-all-closed',()=>{if(!store?.value.closeToTray||!tray)app.quit();});
  app.on('activate',showMain);
  app.on('before-quit',event=>{if(exitAuthorized)return;event.preventDefault();if(quitPromise)return;quitPromise=(async()=>{quitting=true;try{boundsSave?.flush();await operations.run(()=>backend?.stop());}catch(error){quitting=false;quitPromise=null;showSafeError(error);return;}tray?.destroy();exitAuthorized=true;app.quit();})();});
}
