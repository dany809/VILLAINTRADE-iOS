'use strict';
const {EventEmitter} = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const net = require('node:net');
const {spawn} = require('node:child_process');
const {pathToFileURL} = require('node:url');

const DEFAULTS = Object.freeze({port: 8000, dataDir: '', closeToTray: false, launchAtLogin: false,
  notifications: false, windowBounds: null});
const NOTIFICATIONS = Object.freeze({
  proposal_created: ['Trading proposal', 'A new proposal is ready for review. No order was authorized.'],
  proposal_blocked: ['Risk protection', 'A proposed trade was blocked by the execution controls.'],
  research19_recovery_blocked: ['Research30 needs attention', 'Research recovery is blocked. Open Research30 health.'],
  research19_ai_failed: ['Research council unavailable', 'A research model assessment could not complete.'],
  research19_replay_blocked: ['Research replay needs attention', 'Historical processing paused safely; original observations were preserved.'],
  paper_position_opened: ['Paper simulation', 'A simulated position was opened.'],
  paper_position_closed: ['Paper simulation', 'A simulated position was closed.'],
  simulated_entry: ['Paper simulation', 'A simulated position was opened.'],
  simulated_exit: ['Paper simulation', 'A simulated position was closed.'],
  paper_order_recorded: ['Paper simulation', 'A simulated order was recorded.'],
  emergency_stop: ['Emergency stop', 'The execution gateway emergency state changed. Check the application.']
});

function normalizeSettings(value) {
  const result = {...DEFAULTS};
  if (!value || typeof value !== 'object' || Array.isArray(value)) return result;
  if (Number.isInteger(value.port) && value.port >= 1024 && value.port <= 65535) result.port = value.port;
  if (typeof value.dataDir === 'string' && path.isAbsolute(value.dataDir) && value.dataDir.length <= 2048) result.dataDir = path.resolve(value.dataDir);
  for (const key of ['closeToTray', 'launchAtLogin', 'notifications']) if (typeof value[key] === 'boolean') result[key] = value[key];
  const b = value.windowBounds;
  if (b && ['x', 'y', 'width', 'height'].every(k => Number.isInteger(b[k])) && b.width >= 1000 && b.height >= 700 && b.width <= 10000 && b.height <= 10000) result.windowBounds = {x:b.x,y:b.y,width:b.width,height:b.height};
  return result;
}

class SettingsStore {
  constructor(filename) { this.filename = filename; this.value = {...DEFAULTS}; this.read(); }
  read() {try {this.value = normalizeSettings(JSON.parse(fs.readFileSync(this.filename, 'utf8')));} catch {this.value = {...DEFAULTS};} return this.value;}
  save(changes) {
    const keys = Object.keys(changes || {});
    if (!changes || keys.some(k => !Object.hasOwn(DEFAULTS, k))) throw new Error('Unknown desktop setting.');
    const next = normalizeSettings({...this.value, ...changes});
    if (Object.hasOwn(changes, 'port') && changes.port !== next.port) throw new Error('Port must be an integer from 1024 to 65535.');
    for (const key of ['closeToTray','launchAtLogin','notifications']) if (Object.hasOwn(changes,key) && typeof changes[key] !== 'boolean') throw new Error('Invalid desktop setting.');
    fs.mkdirSync(path.dirname(this.filename), {recursive:true,mode:0o700});
    const temporary = this.filename + '.tmp-' + crypto.randomUUID();
    fs.writeFileSync(temporary, JSON.stringify(next, null, 2), {mode:0o600});
    fs.renameSync(temporary, this.filename); this.value = next; return next;
  }
}

// Native workspace changes share one queue so separate IPC calls cannot launch
// different managers against one writable database. A failure does not poison it.
class OperationQueue {
  constructor(){this.tail=Promise.resolve();}
  run(task){const result=this.tail.then(task);this.tail=result.catch(()=>{});return result;}
}
function deferredSave(save,delay=250){
  let timer=null,pending=null;
  const flush=()=>{clearTimeout(timer);timer=null;if(pending){const value=pending;pending=null;save(value);}};
  return {schedule(value){pending=value;clearTimeout(timer);timer=setTimeout(flush,delay);},flush};
}

function visibleBounds(saved, displays) {
  if (!saved) return {width:1500, height:1000};
  const visible = displays.some(({workArea:a}) => Math.max(saved.x,a.x) < Math.min(saved.x+saved.width,a.x+a.width)-100 && Math.max(saved.y,a.y) < Math.min(saved.y+saved.height,a.y+a.height)-100);
  if (!visible) return {width:Math.min(1500,displays[0]?.workArea.width||1500),height:Math.min(1000,displays[0]?.workArea.height||1000)};
  return saved;
}

function safeUpdateURL(value) {
  try {const u=new URL(value);return u.protocol==='https:' && !u.username && !u.password && !u.hash && u.hostname!=='localhost' && !/^127\.|^\[::1\]$/.test(u.hostname);} catch {return false;}
}
function trustedPage(value, backendURL, localFiles=[]) {
  try {const u=new URL(value);if (backendURL && u.origin===new URL(backendURL).origin && u.protocol==='http:') return true;
    return u.protocol==='file:' && localFiles.some(file=>u.href.split('#')[0]===pathToFileURL(file).href);
  } catch {return false;}
}
function notification(event, now=Date.now()/1000) {
  if (!event || (typeof event.id!=='string' && !Number.isInteger(event.id)) || !/^[A-Za-z0-9:._-]{1,160}$/.test(String(event.id))) return null;
  const stamp=typeof event.timestamp==='number'?event.timestamp:Date.parse(event.timestamp)/1000;
  const groups={signals:['Trading signal','A recorded trading signal is ready to inspect. No order was authorized.'],theses:['Research thesis','A research thesis update is available.'],research:['Research30 alert','Check the research collector health and recorded gaps.'],risk:['Risk protection','A risk-control event is ready to inspect.'],system:['System health','An operational health event requires attention.'],paper:['Paper simulation','A simulated trading event was recorded.']};
  const copy=NOTIFICATIONS[event.kind]||groups[event.category];
  if(!copy || !Number.isFinite(stamp) || Math.abs(now-stamp)>300)return null;
  return {id:String(event.id),kind:event.kind,title:copy[0],body:copy[1]};
}
function checkPort(port, createServer=net.createServer) {
  return new Promise((resolve,reject)=>{
    // A stale browser poll can reach this short-lived bind probe. It is not an
    // HTTP service: close accepted sockets so close() cannot wait indefinitely.
    const server=createServer(socket=>{socket.on('error',()=>{});socket.destroy();});
    server.once('error',()=>{
      const error=new Error('The selected local port is already in use. Stop the older VILLAINTRADE backend or choose another desktop port.');
      error.code='VT_PORT_UNAVAILABLE';reject(error);
    });
    server.listen({host:'127.0.0.1',port,exclusive:true},()=>server.close(resolve));
  });
}
function verifyBuildIdentity(data,expected){
  if(!expected)return true; // Source development has no packaged identity.
  const actual=data?.build_identity;
  return !!actual && ['build_id','source_commit','source_tree_sha256','application_version'].every(key=>typeof expected[key]==='string'&&actual[key]===expected[key]);
}

class BackendSupervisor extends EventEmitter {
  constructor({command,args=[],env={},spawnFn=spawn,fetchFn=fetch,expectedBuildIdentity=null,readyTimeout=90000,stopTimeout=15000,crashLimit=3,retryDelay=n=>Math.min(1000*2**n,15000)}) {
    super();Object.assign(this,{command,args,env,spawnFn,fetchFn,expectedBuildIdentity,readyTimeout,stopTimeout,crashLimit,retryDelay});
    this.child=null;this.stopping=false;this.retries=[];this.timer=null;this.ready=false;this.options=null;this.startPromise=null;this.stopPromise=null;this.generation=0;this.health=null;
  }
  status(phase, detail) {this.emit('status',{phase,detail,time:Date.now()});}
  start(options){
    // IPC, startup and a crash-recovery timer can request launch together. Share
    // the complete readiness operation, including the asynchronous port check.
    if(this.stopPromise)return this.stopPromise.then(()=>this.start(options));
    if(this.startPromise)return this.startPromise;
    if(this.child)return Promise.resolve();
    clearTimeout(this.timer);this.timer=null;
    const pending=this._start(options);
    this.startPromise=pending.finally(()=>{this.startPromise=null;});
    return this.startPromise;
  }
  async _start(options) {
    if (this.child) return;
    this.options=options;this.stopping=false;this.ready=false;this.health=null;
    const generation=++this.generation;
    const {port,dataDir}=options;
    await checkPort(port);
    if(this.stopping||generation!==this.generation)return;
    this.nonce=crypto.randomBytes(32).toString('hex');this.instanceId=crypto.createHash('sha256').update(this.nonce).digest('hex');
    this.url='http://127.0.0.1:'+port;this.status('STARTING','Starting and verifying the managed local backend…');
    const child=this.spawnFn(this.command,[...this.args,'--port',String(port),'--data-dir',dataDir,'--parent-pid',String(process.pid)],{
      env:{...process.env,...this.env,VT_PORT:String(port),VT_DATA_DIR:dataDir,VT_DESKTOP_NONCE:this.nonce,VT_ENABLE_LIVE_EXECUTION:'false'},
      stdio:['ignore','pipe','pipe'],windowsHide:true,cwd:path.dirname(this.command)
    });this.child=child;
    // Do not forward arbitrary provider errors or raw process output to logs/UI.
    child.stdout?.resume();child.stderr?.resume();
    let launchFailed=false;
    child.on('error',()=>{
      if(this.child!==child||generation!==this.generation)return;
      // ChildProcess errors also include failed kill operations. An allocated
      // PID remains our responsibility until exit; do not abandon a live writer.
      launchFailed=!Number.isInteger(child.pid);
      if(launchFailed){this.child=null;this.status('ERROR','The managed backend could not start. Verify the installed sidecar and antivirus quarantine history.');}
      else this.status('ERROR','A managed backend operation failed. Its process remains tracked; no replacement writer was started.');
    });
    child.once('exit',(code)=>{
      if(this.child!==child)return;
      this.child=null;this.ready=false;this.health=null;
      if (this.stopping) return;
      this.status('ERROR','The managed backend exited (code '+String(code ?? 'signal')+'). Account data has not been reset.');
      this.scheduleRecovery(generation);
    });
    const deadline=Date.now()+this.readyTimeout;
    while (Date.now()<deadline && this.child===child && !this.stopping) {
      try {
        const response=await this.fetchFn(this.url+'/api/final/health',{signal:AbortSignal.timeout(1500),redirect:'error'});
        const data=await response.json();
        if(this.stopping||generation!==this.generation||this.child!==child)return;
        if (response.ok && data.app==='VILLAINTRADE' && data.instance_id===this.instanceId) {
          if(!verifyBuildIdentity(data,this.expectedBuildIdentity))throw new Error('BUILD_IDENTITY_MISMATCH');
          this.health={build_identity:data.build_identity||null,version:data.version||null,packaged:data.packaged??null};
          this.ready=true;this.status('READY','Local backend verified. Your existing account and research controls are available.');this.emit('ready',this.url);return;
        }
        if (response.ok && data.instance_id!==this.instanceId) throw new Error('IDENTITY_MISMATCH');
      } catch(error) {if (['IDENTITY_MISMATCH','BUILD_IDENTITY_MISMATCH'].includes(error.message)) {await this.stop();throw new Error(error.message==='BUILD_IDENTITY_MISMATCH'?'The installed backend build does not match this desktop release. Reinstall the complete current installer; your account data has not been reset.':'A different service answered on the selected port. VILLAINTRADE refused to attach.');}}
      await new Promise(resolve=>setTimeout(resolve,200));
    }
    if (this.child===child && !this.stopping) {await this.stop();throw new Error('Backend readiness timed out. Check the selected data folder, matching master.key, installed dependencies and database health.');}
    if(launchFailed)throw new Error('The managed backend executable could not be launched. Reinstall the complete application or check antivirus quarantine.');
    if(!this.stopping&&generation===this.generation)throw new Error('The managed backend exited before it was ready. Check desktop diagnostics; automatic recovery is bounded and preserves the workspace.');
  }
  scheduleRecovery(generation){
    if(this.stopping||generation!==this.generation||this.timer)return;
    const now=Date.now();this.retries=this.retries.filter(t=>now-t<300000);
    if(this.retries.length>=this.crashLimit){this.status('STOPPED','Automatic recovery paused after repeated failures. Use Retry after checking diagnostics.');return;}
    this.retries.push(now);
    this.timer=setTimeout(async()=>{
      this.timer=null;
      // A crash can precede readiness. Do not reuse the failed start promise.
      try{await this.startPromise;}catch{}
      if(this.stopping||generation!==this.generation)return;
      const pending=this.start(this.options),attemptGeneration=this.generation;
      try{await pending;}catch(error){
        if(this.stopping||attemptGeneration!==this.generation)return;
        // Windows can retain the crashed listener briefly. Recheck the port
        // within the SAME crash budget; never attach to or terminate its owner.
        // Initial/manual occupied-port failures still reject immediately.
        if(error.code==='VT_PORT_UNAVAILABLE'&&!this.child){
          this.status('ERROR','Recovery is waiting for the local port to become available. No second backend was started.');
          this.scheduleRecovery(attemptGeneration);
        }else if(!this.timer){this.status('STOPPED','Recovery could not start the backend. Use Retry or change the local port.');}
      }
    },this.retryDelay(this.retries.length));
  }
  stop(){
    if(this.stopPromise)return this.stopPromise;
    const pending=this._stop();
    this.stopPromise=pending.finally(()=>{this.stopPromise=null;});
    return this.stopPromise;
  }
  async _stop() {
    this.stopping=true;this.generation++;clearTimeout(this.timer);this.timer=null;this.ready=false;this.health=null;
    const child=this.child;if (!child)return;
    this.status('STOPPING','Saving state and stopping the backend…');
    // Register before requesting shutdown: a fast graceful exit must not be
    // missed, and a replacement must not start until the old process is gone.
    const exited=new Promise((resolve,reject)=>{
      let forceTimer;
      const deadline=setTimeout(()=>{
        child.kill();
        forceTimer=setTimeout(()=>reject(new Error('The previous backend did not exit. Close it before retrying; a second writer was not started.')),5000);
      },this.stopTimeout);
      child.once('exit',()=>{clearTimeout(deadline);clearTimeout(forceTimer);resolve();});
      if(child.exitCode!==null||child.signalCode){clearTimeout(deadline);resolve();}
    });
    try {await this.fetchFn(this.url+'/api/desktop/shutdown',{method:'POST',headers:{'X-VT-Desktop-Nonce':this.nonce},signal:AbortSignal.timeout(2000),redirect:'error'});} catch {}
    await exited;
    if (this.child===child) this.child=null;
  }
  async retry() {this.retries=[];await this.stop();await this.startPromise;await this.start(this.options);}
}

module.exports={DEFAULTS,SettingsStore,OperationQueue,deferredSave,normalizeSettings,visibleBounds,safeUpdateURL,trustedPage,notification,checkPort,verifyBuildIdentity,BackendSupervisor};
