export class ApiError extends Error {constructor(message:string,public status=0,public code='NETWORK'){super(message);}}
export function validOrigin(raw:string,dev=false,native=false):string{
 let url:URL;try{url=new URL(raw.trim());}catch{throw new Error('Enter the complete HTTPS address of your configured backend.');}
 if(url.username||url.password||url.search||url.hash||!['','/'].includes(url.pathname))throw new Error('Use an origin only, without credentials, path, query or fragment.');
 const host=url.hostname.toLowerCase(),loopback=host==='localhost'||host.endsWith('.localhost')||host.startsWith('127.')||['[::1]','[::]','0.0.0.0'].includes(host);
 if(native&&loopback)throw new Error('Loopback addresses refer to this iPhone. Enter the Windows backend’s private HTTPS hostname.');
 if(url.protocol!=='https:'&&!(dev&&!native&&['localhost','127.0.0.1','[::1]'].includes(host)&&url.protocol==='http:'))throw new Error('A trusted HTTPS backend is required.');
 return url.origin;
}
export type Snapshot={state:Record<string,any>;version:number;cursor:number;server_time:number;capabilities?:Record<string,any>};
export type EventFrame={type:string;[key:string]:any};
function canonical(value:any):string{if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';if(value&&typeof value==='object')return '{'+Object.keys(value).filter(k=>value[k]!==undefined).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';return JSON.stringify(value);}
const counter=(value:any)=>Number.isSafeInteger(value)&&value>=0;
const record=(value:any)=>value!==null&&typeof value==='object'&&!Array.isArray(value);
interface Pending{key:string;version:number;created:number}
export class Client{
 private credential='';private backend='';private epoch=0;private requests=new Set<AbortController>();
 expiresAt=0;version=0;cursor=0;private eventCursor=0;private streamBaseline=false;private lastServerTime=0;private lastSocketSnapshot=0;
 private pending:Record<string,Pending>={};private socket?:WebSocket;private reconnect?:ReturnType<typeof setTimeout>;private retries=0;private active=false;private refresh?:ReturnType<typeof setInterval>;private renewal?:Promise<void>;private snapshotRequest?:{epoch:number,promise:Promise<Snapshot>};
 onSnapshot:(snapshot:Snapshot)=>void=()=>{};onFrame:(frame:EventFrame)=>void=()=>{};onConnection:(state:string)=>void=()=>{};onExpired:()=>void=()=>{};onRenewed:(token:string,expires:number)=>void=()=>{};
 constructor(origin='',private transport:typeof fetch=globalThis.fetch.bind(globalThis)){
  this.backend=origin;
  try{const saved=JSON.parse(localStorage.getItem('vt.mobile.pending')||'{}');if(record(saved))for(const [hash,entry]of Object.entries(saved)){const e=entry as Pending;if(/^[a-f0-9]{64}$/.test(hash)&&typeof e?.key==='string'&&/^[a-f0-9-]{36}$/.test(e.key)&&counter(e.version)&&Number.isFinite(e.created))this.pending[hash]=e;}}catch{this.pending={};}
 }
 get token(){return this.credential;}
 set token(value:string){if(this.credential!==value){this.invalidateRequests();this.credential=value;if(!value){this.version=0;this.cursor=0;this.eventCursor=0;this.streamBaseline=false;this.lastServerTime=0;this.expiresAt=0;}}}
 get origin(){return this.backend;}
 set origin(value:string){if(this.backend!==value){this.lock();this.backend=value;}}
 private invalidateRequests(){this.epoch++;for(const controller of this.requests)controller.abort();this.requests.clear();this.snapshotRequest=undefined;}
 lock(){this.stop();this.renewal=undefined;this.invalidateRequests();this.credential='';this.expiresAt=0;this.version=0;this.cursor=0;this.eventCursor=0;this.streamBaseline=false;this.lastServerTime=0;}
 async request<T=any>(path:string,options:RequestInit={},auth=true):Promise<T>{
  if(!path.startsWith('/')||path.startsWith('//'))throw new ApiError('Invalid API path',0,'INVALID_PATH');
  // Rotation revokes the previous bearer; avoid starting a request halfway through it.
  if(auth&&path!=='/auth/renew'&&this.renewal)await this.renewal;
  const sentToken=this.token,epoch=this.epoch,origin=this.origin;
  const controller=new AbortController();this.requests.add(controller);const timer=setTimeout(()=>controller.abort(),20000);
  try{
   const response=await this.transport(origin+'/api/v1'+path,{...options,redirect:'error',cache:'no-store',signal:controller.signal,headers:{Accept:'application/json',...(options.body?{'Content-Type':'application/json'}:{}),...(auth?{Authorization:'Bearer '+sentToken}:{}),...options.headers}});
   let result:any;try{result=await response.json();}catch{if(response.status===401&&auth&&this.epoch===epoch&&this.token===sentToken){this.lock();this.onExpired();}throw new ApiError('The backend returned a non-JSON response. Check the private HTTPS proxy routes /api/v1 to VILLAINTRADE.',response.status,'INVALID_RESPONSE');}
   if(!response.ok){
    if(response.status===401&&auth&&this.epoch===epoch&&this.token===sentToken){this.lock();this.onExpired();}
    const detail=result?.detail??result?.result?.detail;throw new ApiError(typeof detail==='string'?detail:detail?.message||result?.message||'The request could not be completed.',response.status,detail?.code||result?.code||'API_ERROR');
   }
   if(epoch!==this.epoch||origin!==this.origin)throw new ApiError('The session changed before the request completed.',0,'SESSION_CHANGED');
   if(!record(result)&&!Array.isArray(result))throw new ApiError('The backend returned an invalid JSON response.',response.status,'INVALID_RESPONSE');
   return result as T;
  }catch(error){
   if(error instanceof ApiError)throw error;
   if(epoch!==this.epoch)throw new ApiError('The session changed before the request completed.',0,'SESSION_CHANGED');
   throw new ApiError(controller.signal.aborted?'Backend request timed out. Check the computer and private connection.':'Backend unavailable. Check that the Windows computer is awake and the private HTTPS connection is active.');
  }finally{clearTimeout(timer);this.requests.delete(controller);}
 }
 private validateSession(result:any){if(!record(result)||typeof result.token!=='string'||!result.token||!Number.isFinite(result.expires_at)||result.expires_at<=0)throw new ApiError('The backend returned an invalid authentication response.',200,'INVALID_RESPONSE');}
 async login(password:string,totp:string){this.lock();const result=await this.request('/auth/login',{method:'POST',body:JSON.stringify({password,totp})},false);this.validateSession(result);this.token=result.token;this.expiresAt=result.expires_at;return result;}
 async renew(){
  if(this.renewal)return this.renewal;
  const operation=(async()=>{const result=await this.request('/auth/renew',{method:'POST'});this.validateSession(result);const wasActive=this.active;this.stop();this.token=result.token;this.expiresAt=result.expires_at;if(wasActive)this.start();this.onRenewed(this.token,this.expiresAt);})();
  this.renewal=operation;try{await operation;}finally{if(this.renewal===operation)this.renewal=undefined;}
 }
 private acceptSnapshot(result:any):boolean{
  if(!record(result)||!record(result.state)||!counter(result.version)||!counter(result.cursor)||!Number.isFinite(result.server_time)||result.server_time<0)throw new ApiError('The backend returned an invalid synchronized state. Check API compatibility.',200,'INVALID_SNAPSHOT');
  // HTTP and WebSocket observations may arrive out of order.
  if(result.version<this.version||result.server_time<this.lastServerTime)return false;
  this.version=result.version;this.cursor=Math.max(this.cursor,result.cursor);this.lastServerTime=result.server_time;this.onSnapshot(result);return true;
 }
 async snapshot(){
  if(this.renewal)await this.renewal;
  if(this.snapshotRequest?.epoch===this.epoch)return this.snapshotRequest.promise;
  const epoch=this.epoch,promise=this.request<Snapshot>('/sync/snapshot').then(result=>{if(this.epoch!==epoch)throw new ApiError('The session changed before synchronization completed.',0,'SESSION_CHANGED');const establishBaseline=!this.streamBaseline&&!this.active;if(this.acceptSnapshot(result)&&establishBaseline){this.eventCursor=result.cursor;this.streamBaseline=true;}return result;});
  this.snapshotRequest={epoch,promise};try{return await promise;}finally{if(this.snapshotRequest?.promise===promise)this.snapshotRequest=undefined;}
 }
 private persistPending(){try{localStorage.setItem('vt.mobile.pending',JSON.stringify(this.pending));}catch{/* memory-only dedup still applies */}}
 async command(operation:string,payload:Record<string,any>={},key?:string){
  const origin=this.origin,epoch=this.epoch;
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical([origin,operation,payload]))))).map(x=>x.toString(16).padStart(2,'0')).join('');
  if(this.origin!==origin||this.epoch!==epoch)throw new ApiError('The session changed before the command was sent.',0,'SESSION_CHANGED');
  const pending=this.pending[hash]||{key:key||crypto.randomUUID(),version:this.version,created:Date.now()};
  this.pending[hash]=pending;this.persistPending();const body=canonical({operation,payload,expected_version:pending.version});
  try{
   const result=await this.request('/sync/commands',{method:'POST',headers:{'Idempotency-Key':pending.key},body});
   if(!record(result)||!counter(result.version)||!('result'in result))throw new ApiError('Command outcome is unconfirmed because the backend response was invalid.',0,'COMMAND_PENDING');
   delete this.pending[hash];this.persistPending();this.version=Math.max(this.version,result.version);
   await this.snapshot().catch(()=>this.onConnection('offline'));return result;
  }catch(error){
   if(error instanceof ApiError&&error.status>0&&error.code!=='COMMAND_PENDING'&&error.code!=='INVALID_RESPONSE'){delete this.pending[hash];this.persistPending();}
   if(error instanceof ApiError&&(error.code==='COMMAND_PENDING'||error.code==='INVALID_RESPONSE'||error.status===0))throw new ApiError('Command outcome is unconfirmed. Refresh and inspect the state. Retrying the same action reuses its original request identifier.',error.status,'COMMAND_PENDING');
   throw error;
  }
 }
 start(){
  if(this.active||!this.token)return;this.active=true;this.connect();
  this.refresh=setInterval(()=>{if(this.active&&this.token){if(this.expiresAt*1000-Date.now()<300000)void this.renew().catch(()=>{});else if(!this.socket||this.socket.readyState!==1||Date.now()-this.lastSocketSnapshot>45000)void this.snapshot().catch(()=>this.onConnection('offline'));}},30000);
 }
 pause(){this.stop();}
 stop(){this.active=false;if(this.reconnect)clearTimeout(this.reconnect);if(this.refresh)clearInterval(this.refresh);this.reconnect=undefined;this.refresh=undefined;const ws=this.socket;this.socket=undefined;ws?.close();}
 private connect(){
  if(!this.active||!this.token)return;
  const wsURL=this.origin.replace(/^http/,'ws')+'/api/v1/events';this.onConnection('connecting');
  const ws=new WebSocket(wsURL);this.socket=ws;const epoch=this.epoch,current=()=>this.socket===ws&&this.active&&this.epoch===epoch;
  ws.onopen=()=>{if(!current()){ws.close();return;}ws.send(JSON.stringify({token:this.token,cursor:this.eventCursor}));};
  ws.onmessage=event=>{
   if(!current())return;
   try{const frame=JSON.parse(event.data);if(!record(frame)||typeof frame.type!=='string')throw new Error('Invalid frame');if(frame.type==='snapshot'){const snapshot=frame.snapshot||frame.data||frame;if(this.acceptSnapshot(snapshot)){this.retries=0;this.lastSocketSnapshot=Date.now();this.onConnection('live');}}if(counter(frame.cursor))this.cursor=Math.max(this.cursor,frame.cursor);this.onFrame(frame);if(frame.type==='events'&&Array.isArray(frame.events)&&counter(frame.cursor)){this.eventCursor=Math.max(this.eventCursor,frame.cursor);this.streamBaseline=true;}}catch{this.onConnection('stale');}
  };
  ws.onerror=()=>{if(current())this.onConnection('offline');};
  ws.onclose=event=>{
   if(!current())return;if(event.code===4401||event.code===1008){this.lock();this.onExpired();return;}
   this.socket=undefined;this.onConnection('offline');const delay=Math.min(30000,1000*2**Math.min(this.retries++,5));
   this.reconnect=setTimeout(()=>{if(this.active&&this.epoch===epoch){void this.snapshot().catch(()=>{});this.connect();}},delay);
  };
 }
}
