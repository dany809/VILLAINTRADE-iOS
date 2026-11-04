'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('villaintradeDesktop',Object.freeze({
  get:()=>ipcRenderer.invoke('vt:get'),save:changes=>ipcRenderer.invoke('vt:settings',changes),
  selectData:existing=>ipcRenderer.invoke('vt:select-data',existing),start:()=>ipcRenderer.invoke('vt:start'),
  retry:()=>ipcRenderer.invoke('vt:retry'),checkUpdates:()=>ipcRenderer.invoke('vt:updates'),
  openSettings:()=>ipcRenderer.invoke('vt:open-settings'),
  openBrowser:()=>ipcRenderer.invoke('vt:open-browser'),
  selectTerminal:()=>ipcRenderer.invoke('vt:select-terminal'),
  openNativeTerminal:()=>ipcRenderer.invoke('vt:open-native-terminal'),
  rememberDevice:value=>ipcRenderer.invoke('vt:remember-device',value),
  restoreDevice:()=>ipcRenderer.invoke('vt:restore-device'),
  forgetDevice:token=>ipcRenderer.invoke('vt:forget-device',token),
  openWalletAuthorization:value=>ipcRenderer.invoke('vt:wallet-authorization',value),
  focusWallet:()=>ipcRenderer.invoke('vt:wallet-focus'),
  backendDiagnostics:()=>ipcRenderer.invoke('vt:backend-diagnostics'),
  onStatus:callback=>{const handler=(_event,status)=>callback(status);ipcRenderer.on('vt:status',handler);return()=>ipcRenderer.removeListener('vt:status',handler);}
}));
// Notifications read authenticated actual events. Session tokens stay in the
// renderer's ephemeral session storage. Only explicit device enrollment sends an
// opaque device credential through the narrowly scoped native secure-store IPC.
window.addEventListener('DOMContentLoaded',()=>{
  if(location.protocol!=='http:'||location.hostname!=='127.0.0.1')return;
  let cursor=0,paperCursor=0,initialized=false,running=false;
  const poll=async()=>{
    if(running)return;running=true;
    try{
      const state=await ipcRenderer.invoke('vt:get');if(!state.settings.notifications)return;
      const token=sessionStorage.getItem('vt_session');if(!token)return;
      const response=await fetch('/api/v1/notifications?cursor='+cursor+'&paper_cursor='+paperCursor,{headers:{Authorization:'Bearer '+token},cache:'no-store'});if(!response.ok)return;
      const data=await response.json(),events=Array.isArray(data.items)?data.items:[];
      if(!initialized){cursor=data.cursor||0;paperCursor=data.paper_cursor||0;initialized=true;return;}
      for(const event of events)await ipcRenderer.invoke('vt:notify',{id:event.id,kind:event.kind,category:event.category,timestamp:event.timestamp});
      cursor=data.cursor||cursor;paperCursor=data.paper_cursor||paperCursor;
    }catch{}finally{running=false;}
  };
  setTimeout(poll,1000);setInterval(poll,20000);
});
