'use strict';
const native=window.villaintradeDesktop;
const $=id=>document.getElementById(id);
function status(value){if($('phase'))$('phase').textContent=value.phase;if($('status'))$('status').textContent=value.detail;}
async function action(id,task){const button=$(id);if(!button)return;button.disabled=true;if($('error'))$('error').textContent='';try{await task();}catch(e){if($('error'))$('error').textContent=e.message;else status({phase:'ERROR',detail:e.message});}finally{button.disabled=false;}}
async function render(){const value=await native.get();status(value.status);if($('data-dir'))$('data-dir').textContent=value.settings.dataDir||'No data folder selected.';if($('port'))$('port').value=value.settings.port;for(const [id,key]of [['close-to-tray','closeToTray'],['launch-at-login','launchAtLogin'],['notifications','notifications']])if($(id))$(id).checked=value.settings[key];if($('release-identity'))$('release-identity').textContent='Desktop '+value.version+' · '+(value.packaged?'installed package':'source development')+' · Backend '+(value.backendIdentity?.application_version||'development')+' · Source '+(value.backendIdentity?.source_commit||'not frozen')+' · Build '+(value.backendIdentity?.build_id||'not frozen');if($('remembered-login-status'))$('remembered-login-status').textContent=(value.rememberedLogin.saved?'Remembered login saved. ':'No remembered login saved. ')+value.rememberedLogin.reason;if($('forget-device'))$('forget-device').disabled=!value.rememberedLogin.saved;if($('launch-at-login')&&value.platform!=='win32'){$('launch-at-login').disabled=true;$('launch-at-login').parentElement.title='Start-with-Windows is available in the Windows installer.';}}
if($('settings'))$('settings').onclick=()=>native.openSettings();
if($('existing'))$('existing').onclick=()=>action('existing',async()=>{await native.selectData(true);await render();});
if($('new-data'))$('new-data').onclick=()=>action('new-data',async()=>{await native.selectData(false);await render();});
if($('save'))$('save').onclick=()=>action('save',async()=>{await native.save({port:Number($('port').value),closeToTray:$('close-to-tray').checked,launchAtLogin:$('launch-at-login').checked,notifications:$('notifications').checked});await render();});
if($('updates'))$('updates').onclick=()=>action('updates',async()=>{const result=await native.checkUpdates();if(result.message)$('status').textContent=result.message;});
if($('start'))$('start').onclick=()=>action('start',()=>native.start());
if($('retry'))$('retry').onclick=()=>action('retry',()=>native.retry());
native.onStatus(status);render().catch(e=>status({phase:'ERROR',detail:e.message}));

if($('backend-diagnostics'))$('backend-diagnostics').onclick=()=>action('backend-diagnostics',async()=>{$('backend-diagnostic-result').textContent=JSON.stringify(await native.backendDiagnostics(),null,2);});
if($('forget-device'))$('forget-device').onclick=()=>action('forget-device',async()=>{await native.forgetDevice();await render();$('status').textContent='Remembered access was removed from this computer. Active sessions still obey server expiration and revocation.';});
