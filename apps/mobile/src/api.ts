export class ApiError extends Error {constructor(message:string,public status=0,public code='NETWORK'){super(message);}}
export function validOrigin(raw:string,dev=false,native=false):string{
 let url:URL;try{url=new URL(raw.trim());}catch{throw new Error('Enter the complete HTTPS address of your configured backend.');}
 if(url.username||url.password||url.search||url.hash||!['','/'].includes(url.pathname))throw new Error('Use an origin only, without credentials, path, query or fragment.');
 const loopback=['localhost','127.0.0.1','[::1]'].includes(url.hostname);
 if(native&&loopback)throw new Error('Loopback addresses refer to this iPhone. Enter the Windows backend’s private HTTPS hostname.');
 if(url.protocol!=='https:'&&!(dev&&!native&&loopback&&url.protocol==='http:'))throw new Error('A trusted HTTPS backend is required.');
 return url.origin;
}
export type Snapshot={state:Record<string,any>;version:number;cursor:number;server_time:number;capabilities?:Record<string,any>};
export type EventFrame={type:string;[key:string]:any};
function canonical(value:any):string{if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';if(value&&typeof value==='object')return '{'+Object.keys(value).filter(k=>value[k]!==undefined).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';return JSON.stringify(value);}
interface Pending{key:string;version:number;created:number}
export class Client{
 token='';expiresAt=0;version=0;cursor=0;origin='';
 private pending:Record<string,Pending>={};private socket?:WebSocket;private reconnect?:ReturnType<typeof setTimeout>;private retries=0;private active=false;private refresh?:ReturnType<typeof setInterval>;private renewal?:Promise<void>;
 onSnapshot:(snapshot:Snapshot)=>void=()=>{};onFrame:(frame:EventFrame)=>void=()=>{};onConnection:(state:string)=>void=()=>{};onExpired:()=>void=()=>{};onRenewed:(token:string,expires:number)=>void=()=>{};
 constructor(origin='',private transport:typeof fetch=globalThis.fetch.bind(globalThis)){this.origin=origin;try{const saved=JSON.parse(localStorage.getItem('vt.mobile.pending')||'{}');if(saved&&typeof saved==='object'&&!Array.isArray(saved))for(const [hash,entry]of Object.entries(saved)){const e=entry as Pending;if(/^[a-f0-9]{64}$/.test(hash)&&typeof e?.key==='string'&&/^[a-f0-9-]{36}$/.test(e.key)&&Number.isInteger(e.version)&&typeof e.created==='number')this.pending[hash]=e;}}catch{this.pending={};}}
 async request<T=any>(path:string,options:RequestInit={},auth=true):Promise<T>{
  if(!path.startsWith('/')||path.startsWith('//'))throw new ApiError('Invalid API path',0,'INVALID_PATH');
  const sentToken=this.token;const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),20000);
  try{
   const response=await this.transport(this.origin+'/api/v1'+path,{...options,redirect:'error',cache:'no-store',signal:controller.signal,headers:{Accept:'application/json',...(options.body?{'Content-Type':'application/json'}:{}),...(auth?{Authorization:'Bearer '+sentToken}:{}),...options.headers}});
   let result:any;try{result=await response.json();}catch{result={detail:'Backend returned an unreadable response.'};}
   if(!response.ok){if(response.status===401&&auth&&this.token===sentToken){this.token='';this.stop();this.onExpired();}const detail=result.detail??result.result?.detail;throw new ApiError(typeof detail==='string'?detail:detail?.message||result.message||'The request could not be completed.',response.status,detail?.code||result.code||'API_ERROR');}
   return result as T;
  }catch(error){if(error instanceof ApiError)throw error;throw new ApiError(controller.signal.aborted?'Backend request timed out. Check the computer and private connection.':'Backend unavailable. Check that the Windows computer is awake and the private HTTPS connection is active.');}
  finally{clearTimeout(timer);}
 }
 async login(password:string,totp:string){const result=await this.request('/auth/login',{method:'POST',body:JSON.stringify({password,totp})},false);this.token=result.token;this.expiresAt=result.expires_at;return result;}
 async renew(){if(this.renewal)return this.renewal;this.renewal=(async()=>{const result=await this.request('/auth/renew',{method:'POST'});const wasActive=this.active;this.stop();this.token=result.token;this.expiresAt=result.expires_at;if(wasActive)this.start();this.onRenewed(this.token,this.expiresAt);})();try{await this.renewal;}finally{this.renewal=undefined;}}
 async snapshot(){const result=await this.request<Snapshot>('/sync/snapshot');this.version=result.version;this.cursor=result.cursor;this.onSnapshot(result);return result;}
 private persistPending(){try{localStorage.setItem('vt.mobile.pending',JSON.stringify(this.pending));}catch{/* memory-only dedup still applies */}}
 async command(operation:string,payload:Record<string,any>={},key?:string){
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical([this.origin,operation,payload]))))).map(x=>x.toString(16).padStart(2,'0')).join('');
  const pending=this.pending[hash]||{key:key||crypto.randomUUID(),version:this.version,created:Date.now()};
  this.pending[hash]=pending;this.persistPending();
  const body=canonical({operation,payload,expected_version:pending.version});
  try{
   const result=await this.request('/sync/commands',{method:'POST',headers:{'Idempotency-Key':pending.key},body});
   delete this.pending[hash];this.persistPending();
   if(typeof result.version==='number')this.version=result.version;
   await this.snapshot().catch(()=>this.onConnection('offline'));return result;
  }catch(error){
   if(error instanceof ApiError&&error.status>0&&error.code!=='COMMAND_PENDING'){delete this.pending[hash];this.persistPending();}
   if(error instanceof ApiError&&(error.code==='COMMAND_PENDING'||error.status===0))throw new ApiError('Command outcome is unconfirmed. Refresh and inspect the state. Retrying the same action reuses its original request identifier.',error.status,'COMMAND_PENDING');
   throw error;
  }
 }

 start(){if(this.active)return;this.active=true;this.connect();this.refresh=setInterval(()=>{if(this.active&&this.token){void this.snapshot().catch(()=>this.onConnection('offline'));if(this.expiresAt*1000-Date.now()<300000)void this.renew().catch(()=>{});}},30000);}
 pause(){this.stop();}
 stop(){this.active=false;if(this.reconnect)clearTimeout(this.reconnect);if(this.refresh)clearInterval(this.refresh);this.socket?.close();this.socket=undefined;}
 private connect(){
  if(!this.active||!this.token)return;
  const wsURL=this.origin.replace(/^http/,'ws')+'/api/v1/events';this.onConnection('connecting');
  const ws=new WebSocket(wsURL);this.socket=ws;
  ws.onopen=()=>{if(!this.active){ws.close();return;}this.retries=0;ws.send(JSON.stringify({token:this.token,cursor:this.cursor}));};
  ws.onmessage=event=>{try{const frame=JSON.parse(event.data);if(frame.type==='snapshot'){const snapshot=frame.snapshot||frame.data||frame;if(snapshot.state){this.version=snapshot.version;this.cursor=snapshot.cursor;this.onSnapshot(snapshot);this.onConnection('live');}}if(typeof frame.cursor==='number')this.cursor=frame.cursor;this.onFrame(frame);}catch{this.onConnection('stale');}};
  ws.onerror=()=>this.onConnection('offline');
  ws.onclose=event=>{if(this.socket!==ws)return;if(event.code===4401||event.code===1008){this.token='';this.active=false;this.onExpired();return;}if(this.active){this.onConnection('offline');const delay=Math.min(30000,1000*2**Math.min(this.retries++,5));this.reconnect=setTimeout(()=>{void this.snapshot().catch(()=>{});this.connect();},delay);}};
 }
}
