const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const file = require('node:path').join(__dirname, '../assets/phantom_wallet.js');
const code = fs.readFileSync(file,'utf8');
function el(){return {disabled:false,textContent:'',style:{},listeners:{},addEventListener(k,f){this.listeners[k]=f}};}
async function scenario(withProvider){
  const ids={};for(const id of ['phantomStatus','phantomAddress','phantomBalance','phantomConnect','phantomRefresh','phantomDisconnect','phantomDiagnostics'])ids[id]=el();
  const backendUrls=[];
  let mockProvider;
  if(withProvider){
    const handlers={};
    mockProvider={isPhantom:true,publicKey:'11111111111111111111111111111111',
      on(name,handler){handlers[name]=handler},removeListener(name){delete handlers[name]},
      async connect(){return {publicKey:this.publicKey}},async disconnect(){handlers.disconnect?.()},
      _handlers:handlers};
  }
  const ctx={
    document:{getElementById(id){return ids[id]}},
    window:{phantom:withProvider?{solana:mockProvider}:undefined,solana:null,
      isSecureContext:true,location:{protocol:'http:',hostname:'127.0.0.1',host:'127.0.0.1:5500'},addEventListener(){}},
    localStorage:{getItem(key){assert.equal(key,'villaintrade_api_url');return 'http://127.0.0.1:8123'}},
    AbortSignal:{timeout(){return undefined}},
    fetch:async url=>{backendUrls.push(url);throw new Error('Backend unavailable')},
    console,Number,Error,Promise,encodeURIComponent,
  };
  vm.createContext(ctx);vm.runInContext(code,ctx);
  assert.ok(ids.phantomConnect.listeners.click);
  await ids.phantomConnect.listeners.click();
  if(withProvider){
    assert.equal(ids.phantomAddress.textContent,'11111111111111111111111111111111');
    assert.equal(ids.phantomConnect.disabled,true);
    await new Promise(resolve=>setTimeout(resolve,0));
    assert.match(ids.phantomStatus.textContent,/Phantom is connected/);
    assert.ok(backendUrls[0].startsWith('http://127.0.0.1:8123/solana/balance/'));
    await ids.phantomDisconnect.listeners.click();
    assert.equal(ids.phantomConnect.disabled,false);
  } else {
    assert.match(ids.phantomStatus.textContent,/No Phantom Solana provider detected/);
    assert.equal(ids.phantomConnect.disabled,false);
  }
}
(async()=>{await scenario(false);await scenario(true);console.log('Wallet DOM smoke: 2 scenarios passed');})().catch(e=>{console.error(e);process.exitCode=1});
