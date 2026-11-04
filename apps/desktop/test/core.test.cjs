'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),net=require('node:net');
const {once}=require('node:events');
const {pathToFileURL}=require('node:url');
const {SettingsStore,normalizeSettings,visibleBounds,safeUpdateURL,trustedPage,notification,checkPort,verifyBuildIdentity,BackendSupervisor}=require('../src/core.cjs');
async function freePort(){const s=net.createServer();s.listen(0,'127.0.0.1');await once(s,'listening');const p=s.address().port;await new Promise(r=>s.close(r));return p;}
const displays=[{workArea:{x:0,y:0,width:1920,height:1080}},{workArea:{x:1920,y:0,width:1920,height:1080}}];
test('settings normalize only known bounded fields',()=>{
  const value=normalizeSettings({port:443,notifications:'yes',dataDir:'../secret',extra:'not-kept'});
  assert.equal(value.port,8000);assert.equal(value.notifications,false);assert.equal(value.dataDir,'');assert.equal(value.extra,undefined);
});
test('private atomic settings persist and reject unknown changes',()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt-native-test-'));
  try{const name=path.join(tmp,'settings.json'),s=new SettingsStore(name);s.save({port:8123,notifications:true,dataDir:tmp});
    assert.equal(new SettingsStore(name).value.port,8123);assert.equal(new SettingsStore(name).value.notifications,true);
    assert.throws(()=>s.save({port:80}),/1024/);assert.equal(s.value.port,8123);assert.throws(()=>s.save({privateKey:'never'}),/Unknown/);
    if(process.platform!=='win32')assert.equal(fs.statSync(name).mode&0o777,0o600);
  }finally{fs.rmSync(tmp,{recursive:true,force:true});}
});
test('corrupt settings trigger explicit fresh selection rather than guessed existing data',()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt-native-test-'));const file=path.join(tmp,'settings.json');
  try{fs.writeFileSync(file,'{broken');assert.equal(new SettingsStore(file).value.dataDir,'');}finally{fs.rmSync(tmp,{recursive:true,force:true});}
});
test('saved second-monitor placement preserved while detached monitor placement recovered',()=>{
  const b={x:2100,y:100,width:1400,height:900};assert.deepEqual(visibleBounds(b,displays),b);
  assert.deepEqual(visibleBounds({x:-5000,y:0,width:1400,height:900},displays),{width:1500,height:1000});
});
test('navigation permits only its own HTTP backend and explicit native files',()=>{
  assert.equal(trustedPage('http://127.0.0.1:8000/','http://127.0.0.1:8000'),true);
  for(const u of ['http://127.0.0.1:9999/','https://evil.example/','javascript:alert(1)','file:///etc/passwd'])assert.equal(trustedPage(u,'http://127.0.0.1:8000'),false);
  const localFile=path.join(os.tmpdir(),'vt-native-test','startup.html');
  assert.equal(trustedPage(pathToFileURL(localFile).href,null,[localFile]),true);
  assert.equal(trustedPage(pathToFileURL(path.join(os.tmpdir(),'vt-native-test','other.html')).href,null,[localFile]),false);
});
for(const value of ['http://release.example/','https://u:p@release.example/','https://localhost/','https://127.0.0.1/','https://[::1]/','javascript:alert(1)'])test('unsafe update source refused: '+value,()=>assert.equal(safeUpdateURL(value),false));
test('explicit HTTPS release source accepted',()=>assert.equal(safeUpdateURL('https://releases.example/villaintrade'),true));
test('notifications require fresh source identifiers and never render passed message bodies',()=>{
  assert.equal(notification({id:'paper:3',category:'paper',kind:'simulated_entry',timestamp:100},100).title,'Paper simulation');
  const n=notification({id:'journal:3',category:'signals',kind:'proposal_created',timestamp:100,body:'fabricated raw price'},100);assert.ok(!n.body.includes('fabricated'));
  assert.equal(notification({id:'paper:3',category:'paper',timestamp:100},500),null);assert.equal(notification({id:'invalid/id',category:'paper',timestamp:100},100),null);assert.equal(notification({id:3,kind:'unknown',timestamp:100},100),null);
});
test('occupied local port rejected instead of attaching to another running service',async()=>{
  const server=net.createServer();server.listen(0,'127.0.0.1');await once(server,'listening');
  try{await assert.rejects(checkPort(server.address().port),/already in use/);}finally{await new Promise(r=>server.close(r));}
});
function supervisor(extra={}){return new BackendSupervisor({command:process.execPath,args:[path.join(__dirname,'fixtures/managed-child.cjs')],readyTimeout:3000,stopTimeout:1000,...extra});}
test('managed process readiness checks nonce digest and graceful shutdown waits for actual exit',async()=>{
  const manager=supervisor(),port=await freePort(),statuses=[];manager.on('status',s=>statuses.push(s.phase));
  try{await manager.start({port,dataDir:os.tmpdir()});const child=manager.child;assert.equal(manager.ready,true);assert.ok(statuses.includes('READY'));await manager.stop();assert.equal(child.exitCode,0);assert.equal(manager.child,null);assert.equal(manager.ready,false);}finally{await manager.stop();}
});
test('simultaneous startup requests launch one backend and all await readiness',async()=>{
  let spawned=0;const {spawn}=require('node:child_process');
  const manager=supervisor({spawnFn:(...args)=>{spawned++;return spawn(...args);}}),options={port:await freePort(),dataDir:os.tmpdir()};
  try{await Promise.all([manager.start(options),manager.start(options),manager.start(options)]);assert.equal(spawned,1);assert.equal(manager.ready,true);}finally{await manager.stop();}
});
test('stopping during asynchronous startup cannot create an orphan backend',async()=>{
  let spawned=0;const {spawn}=require('node:child_process');const manager=supervisor({spawnFn:(...args)=>{spawned++;return spawn(...args);}});
  const pending=manager.start({port:await freePort(),dataDir:os.tmpdir()});await manager.stop();await pending;
  assert.equal(spawned,0);assert.equal(manager.child,null);assert.equal(manager.ready,false);
});
test('packaged backend identity must exactly match desktop build metadata',()=>{
  const expected={build_id:'release123',source_commit:'abc123',source_tree_sha256:'a'.repeat(64),application_version:'20.0.0'};
  assert.equal(verifyBuildIdentity({build_identity:{...expected}},expected),true);
  for(const key of Object.keys(expected))assert.equal(verifyBuildIdentity({build_identity:{...expected,[key]:'old'}},expected),false);
  assert.equal(verifyBuildIdentity({},expected),false);
});
test('nonce-correct but outdated packaged backend is stopped and rejected',async()=>{
  const manager=supervisor({expectedBuildIdentity:{build_id:'current',source_commit:'abc123',source_tree_sha256:'a'.repeat(64),application_version:'20.0.0'}});
  try{await assert.rejects(manager.start({port:await freePort(),dataDir:os.tmpdir()}),/does not match/);assert.equal(manager.child,null);assert.equal(manager.ready,false);}finally{await manager.stop();}
});
test('health identity mismatch fails closed and stops the wrong responder child',async()=>{
  const manager=supervisor({env:{VT_TEST_BAD_ID:'1'}});
  try{await assert.rejects(manager.start({port:await freePort(),dataDir:os.tmpdir()}),/different service/);assert.equal(manager.child,null);assert.equal(manager.ready,false);}finally{await manager.stop();}
});
test('missing executable returns an actionable failure without waiting full readiness timeout',async()=>{
  const manager=supervisor({command:path.join(os.tmpdir(),'vt-missing-'+Date.now())});const started=Date.now();
  try{await assert.rejects(manager.start({port:await freePort(),dataDir:os.tmpdir()}),/could not be launched/);assert.equal(manager.child,null);assert.ok(Date.now()-started<2000);}finally{await manager.stop();}
});
test('crash recovery retries a bounded number then visibly stops',async()=>{
  const manager=supervisor({env:{VT_TEST_EXIT_AFTER_MS:'300'},crashLimit:1,retryDelay:()=>10});let stopped;
  const complete=new Promise(resolve=>stopped=resolve);manager.on('status',s=>{if(s.phase==='STOPPED')stopped(s);});
  try{await manager.start({port:await freePort(),dataDir:os.tmpdir()});const result=await Promise.race([complete,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Crash recovery did not stop')),5000))]);assert.match(result.detail,/repeated failures/);assert.equal(manager.child,null);}finally{await manager.stop();}
});
test('Electron security contract keeps Node out of the page and denies webview/permissions',()=>{
  const source=fs.readFileSync(path.join(__dirname,'../src/main.cjs'),'utf8');
  for(const expected of ['contextIsolation:true','nodeIntegration:false','sandbox:true','webSecurity:true','setPermissionRequestHandler','will-attach-webview','setWindowOpenHandler','requestSingleInstanceLock'])assert.ok(source.includes(expected),expected);
  assert.ok(!source.includes('webSecurity:false'));
  assert.ok(source.includes("ipcMain.handle('vt:open-browser',event=>"));assert.ok(!source.includes("ipcMain.handle('vt:open-browser',(event,url)"));
});

test('a delayed health response cannot resurrect readiness after actual process shutdown',async()=>{
  let release,enteredResolve;const entered=new Promise(resolve=>enteredResolve=resolve);
  const gate=new Promise(resolve=>release=resolve),phases=[];
  const manager=supervisor({fetchFn:async(url,options)=>{
    if(url.endsWith('/health')){enteredResolve();await gate;return {ok:true,json:async()=>({app:'VILLAINTRADE',instance_id:manager.instanceId})};}
    return fetch(url,options);
  }});
  manager.on('status',event=>phases.push(event.phase));
  const pending=manager.start({port:await freePort(),dataDir:os.tmpdir()});
  try{await entered;await manager.stop();release();await pending;assert.equal(manager.ready,false);assert.equal(manager.health,null);assert.equal(manager.child,null);assert.equal(phases.includes('READY'),false);}finally{release();await manager.stop();}
});
test('concurrent stop requests share shutdown and do not abandon a process',async()=>{
  let shutdowns=0;const manager=supervisor({fetchFn:(url,options)=>{if(url.endsWith('/shutdown'))shutdowns++;return fetch(url,options);}});
  await manager.start({port:await freePort(),dataDir:os.tmpdir()});const child=manager.child;
  await Promise.all([manager.stop(),manager.stop(),manager.stop()]);assert.equal(shutdowns,1);assert.equal(child.exitCode,0);assert.equal(manager.child,null);
});
test('startup failure before readiness rejects, then bounded recovery launches a fresh child',async()=>{
  let spawned=0;const {spawn}=require('node:child_process');
  const manager=supervisor({retryDelay:()=>1,spawnFn:(command,args,options)=>{spawned++;return spawn(command,args,{...options,env:{...options.env,...(spawned===1?{VT_TEST_EXIT_AFTER_MS:'1'}:{})}});}});
  try{
    const recovered=once(manager,'ready');
    await assert.rejects(manager.start({port:await freePort(),dataDir:os.tmpdir()}),/exited before/);
    await recovered;assert.equal(spawned,2);assert.equal(manager.ready,true);
  }finally{await manager.stop();}
});
test('native workspace operations serialize failures, switches and restarts without losing later work',async()=>{
  const {OperationQueue}=require('../src/core.cjs'),queue=new OperationQueue(),events=[];let release;
  const gate=new Promise(resolve=>release=resolve);
  const start=queue.run(async()=>{events.push('start');await gate;events.push('ready');});
  const failed=queue.run(()=>{events.push('failed-switch');throw new Error('workspace invalid');});
  const observed=assert.rejects(failed,/workspace invalid/);
  const restart=queue.run(()=>events.push('restart'));
  await new Promise(resolve=>setImmediate(resolve));assert.deepEqual(events,['start']);
  release();await Promise.all([start,observed,restart]);assert.deepEqual(events,['start','ready','failed-switch','restart']);
});
test('window motion batches settings writes and quit flushes the final placement',async()=>{
  const {deferredSave}=require('../src/core.cjs'),writes=[],saver=deferredSave(value=>writes.push(value),15);
  for(let i=0;i<100;i++)saver.schedule({x:i});
  assert.equal(writes.length,0);await new Promise(resolve=>setTimeout(resolve,30));assert.deepEqual(writes,[{x:99}]);
  saver.schedule({x:100});saver.flush();await new Promise(resolve=>setTimeout(resolve,30));assert.deepEqual(writes,[{x:99},{x:100}]);
});
test('managed process receives a workspace path containing spaces and non-ASCII characters intact',async()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt path 日本語 café '));
  const manager=supervisor();
  try{await manager.start({port:await freePort(),dataDir:tmp});const response=await fetch(manager.url+'/fixture-path');assert.equal((await response.json()).dataDir,tmp);}finally{await manager.stop();fs.rmSync(tmp,{recursive:true,force:true});}
});

test('bind probe closes a stale browser connection before waiting for listener shutdown',async()=>{
  const port=await freePort();let client,probe,accepted=false;
  const createServer=handler=>{
    probe=net.createServer(handler);const listen=probe.listen.bind(probe);
    probe.listen=(options,ready)=>{
      // Hold the listening notification until a real TCP connection is
      // accepted, reproducing an in-flight browser reconnect at the probe.
      probe.once('connection',()=>{accepted=true;ready();});
      return listen(options,()=>{client=net.connect(options.port,options.host);client.on('error',()=>{});});
    };
    return probe;
  };
  try{
    await Promise.race([checkPort(port,createServer),new Promise((_,reject)=>setTimeout(()=>reject(new Error('Bind probe retained the stale connection')),1000))]);
    assert.equal(accepted,true);assert.equal(probe.listening,false);
  }finally{client?.destroy();if(probe?.listening)await new Promise(resolve=>probe.close(resolve));}
});

test('automatic crash recovery retries a transient occupied port within its original budget',async()=>{
  const {spawn}=require('node:child_process');let spawned=0,interference,blocked=0;
  const manager=supervisor({crashLimit:3,retryDelay:()=>25,spawnFn:(...args)=>{spawned++;return spawn(...args);}});
  const options={port:await freePort(),dataDir:os.tmpdir()};
  try{
    await manager.start(options);const old=manager.child;
    const recovered=once(manager,'ready');
    manager.on('status',event=>{if(event.detail.startsWith('Recovery is waiting')){blocked++;interference.close();}});
    old.once('exit',()=>{interference=net.createServer(socket=>socket.destroy());interference.listen(options.port,'127.0.0.1');});
    old.kill();
    await Promise.race([recovered,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Transient port prevented bounded recovery')),5000))]);
    assert.equal(blocked,1);assert.equal(spawned,2);assert.equal(manager.ready,true);
    assert.notEqual(manager.child.pid,old.pid);assert.equal(manager.retries.length,2);
  }finally{await manager.stop();if(interference?.listening)await new Promise(resolve=>interference.close(resolve));}
});

test('persistent foreign listener exhausts bounded recovery without spawning or attaching',async()=>{
  const {spawn}=require('node:child_process');let spawned=0,interference,blocked=0;
  const manager=supervisor({crashLimit:3,retryDelay:()=>25,spawnFn:(...args)=>{spawned++;return spawn(...args);}});
  const options={port:await freePort(),dataDir:os.tmpdir()};
  try{
    await manager.start(options);
    const stopped=new Promise(resolve=>manager.on('status',event=>{if(event.detail.startsWith('Recovery is waiting'))blocked++;if(event.phase==='STOPPED')resolve(event);}));
    manager.child.once('exit',()=>{interference=net.createServer(socket=>socket.destroy());interference.listen(options.port,'127.0.0.1');});
    manager.child.kill();
    const result=await Promise.race([stopped,new Promise((_,reject)=>setTimeout(()=>reject(new Error('Foreign listener recovery did not stop')),5000))]);
    assert.match(result.detail,/repeated failures/);assert.equal(blocked,3);assert.equal(spawned,1);
    assert.equal(interference.listening,true);assert.equal(manager.ready,false);assert.equal(manager.child,null);assert.equal(manager.retries.length,3);
  }finally{await manager.stop();if(interference?.listening)await new Promise(resolve=>interference.close(resolve));}
});

test('an operational child error retains ownership until actual process exit',async()=>{
  const manager=supervisor();const options={port:await freePort(),dataDir:os.tmpdir()};
  try{
    await manager.start(options);const child=manager.child;
    const failure=new Error('Engineering failed kill fixture');failure.code='EPERM';child.emit('error',failure);child.emit('error',failure);
    assert.doesNotThrow(()=>process.kill(child.pid,0));assert.equal(manager.child,child);
    await manager.start(options);assert.equal(manager.child,child);
    await manager.stop();assert.equal(child.exitCode,0);assert.equal(manager.child,null);
  }finally{await manager.stop();}
});

test('stale child exit and error callbacks cannot demote a newer owner',async()=>{
  const manager=supervisor();const options={port:await freePort(),dataDir:os.tmpdir()};
  try{
    await manager.start(options);const old=manager.child;
    const oldExit=old.listeners('exit')[0],oldError=old.listeners('error')[0];
    await manager.stop();await manager.start(options);const current=manager.child,health=manager.health;
    oldExit(9);oldError(new Error('Engineering stale callback fixture'));
    assert.equal(manager.child,current);assert.equal(manager.ready,true);assert.equal(manager.health,health);assert.equal(manager.timer,null);
  }finally{await manager.stop();}
});
