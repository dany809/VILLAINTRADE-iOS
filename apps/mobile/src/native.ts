import {Capacitor,registerPlugin} from '@capacitor/core';
import {App} from '@capacitor/app';
import {LocalNotifications} from '@capacitor/local-notifications';
interface Session {token?:string;expiresAt?:number}
interface SecureBridge {configure(options:{origin:string}):Promise<void>;saveSession(options:{origin:string;token:string;expiresAt?:number;biometric?:boolean}):Promise<void>;loadSession(options:{origin:string;biometric?:boolean}):Promise<Session>;clearSession(options:{origin:string}):Promise<void>;biometricStatus():Promise<{available:boolean;biometryType?:string}>;unlock(options:{origin:string}):Promise<Session>}
const bridge=registerPlugin<SecureBridge>('VillainSecure');
export const native=Capacitor.isNativePlatform();
export const secure={
 async configure(origin:string){if(native)await bridge.configure({origin});},
 async save(origin:string,token:string,expiresAt?:number){if(native)await bridge.saveSession({origin,token,expiresAt,biometric:localStorage.getItem('vt.mobile.biometric')!=='false'});},
 async unlock(origin:string):Promise<Session>{if(!native)return {};await bridge.configure({origin});return localStorage.getItem('vt.mobile.biometric')==='false'?bridge.loadSession({origin}):bridge.unlock({origin});},
 async clear(origin:string){if(native)await bridge.clearSession({origin});},
 async status(){return native?bridge.biometricStatus():{available:false};}
};
export async function lifecycle(callback:(active:boolean)=>void){
 if(native)await App.addListener('appStateChange',({isActive})=>callback(isActive));
 else document.addEventListener('visibilitychange',()=>callback(!document.hidden));
}
export async function enableNotifications():Promise<string>{
 if(native){const result=await LocalNotifications.requestPermissions();return result.display==='granted'?'Native local alerts enabled while the app receives backend events.':'Notification permission was not granted.';}
 if(!('Notification'in window))return 'This browser does not support notifications.';
 const result=await Notification.requestPermission();return result==='granted'?'Browser alerts enabled while this app is open.':'Notification permission was not granted.';
}
let id=1000;
export async function notify(title:string,body:string){
 if(native){if((await LocalNotifications.checkPermissions()).display==='granted')await LocalNotifications.schedule({notifications:[{id:++id,title,body,schedule:{at:new Date(Date.now()+200)}}]});}
 else if('Notification'in window&&Notification.permission==='granted')new Notification(title,{body});
}
