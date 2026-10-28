'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {tokenAmount}=require('../public/assets/wallet.js');
function element(){return {textContent:'',disabled:false,hidden:false,listeners:{},addEventListener(name,fn){this.listeners[name]=fn;}};}
function scenario({provider,fragment='#id='+'a'.repeat(64)+'&ticket='+'b'.repeat(64),response=200}={}){
 const elements={};for(const id of ['wallet-browser-status','wallet-browser-connect','wallet-browser-disconnect'])elements[id]=element();
 const calls=[],history=[],window={phantom:provider?{solana:provider}:undefined};
 const context={window,document:{getElementById:id=>elements[id]},location:{hash:fragment,pathname:'/wallet/connect'},history:{replaceState(...args){history.push(args);}},URLSearchParams,
 fetch:async(url,options)=>{calls.push({url,options});return {ok:response===200,status:response};}};
 vm.runInNewContext(fs.readFileSync(require('node:path').join(__dirname,'../public/assets/wallet-handoff.js'),'utf8'),context);
 return {elements,calls,history,context};
}
test('raw SPL token formatting does not round u64 holdings',()=>{
 assert.equal(tokenAmount('18446744073709551615',9),'18446744073.709551615');
 assert.equal(tokenAmount('1000000000',9),'1');assert.equal(tokenAmount('1',9),'0.000000001');
 assert.equal(tokenAmount('0',9),'0');assert.equal(tokenAmount('100',0),'100');
 assert.equal(tokenAmount('bad',9),'Unavailable');assert.equal(tokenAmount('1',true),'Unavailable');
});
test('missing extension leaves an actionable empty state and no authorization',()=>{
 const s=scenario();assert.match(s.elements['wallet-browser-status'].textContent,/Install Phantom/);assert.equal(s.calls.length,0);
 assert.deepEqual(s.history[0],[null,'','/wallet/connect']);
});
test('invalid handoff never invokes extension or backend',()=>{
 let calls=0;const s=scenario({provider:{isPhantom:true,connect:async()=>{calls++;}},fragment:'#ticket=bad'});
 assert.match(s.elements['wallet-browser-status'].textContent,/invalid or has expired/);assert.equal(calls,0);assert.equal(s.calls.length,0);
});
test('approved extension returns only public address via narrowly scoped capability',async()=>{
 let connected=0,disconnected=0;
 const s=scenario({provider:{isPhantom:true,connect:async()=>{connected++;return {publicKey:'1'.repeat(32)};},disconnect:async()=>{disconnected++;}}});
 await s.elements['wallet-browser-connect'].listeners.click();
 assert.equal(connected,1);assert.equal(s.calls.length,1);
 const {url,options}=s.calls[0];assert.equal(url,'/api/final/accounts/phantom/handoff/authorize');
 assert.equal(options.headers.Authorization,'WalletHandoff '+'b'.repeat(64));
 assert.deepEqual(JSON.parse(options.body),{handoff_id:'a'.repeat(64),public_key:'1'.repeat(32)});
 assert.equal(options.credentials,'omit');assert.equal(options.redirect,'error');
 assert.match(s.elements['wallet-browser-status'].textContent,/Public address approved/);
 await s.elements['wallet-browser-disconnect'].listeners.click();assert.equal(disconnected,1);
});
test('rejected Phantom permissions do not POST a connection',async()=>{
 const s=scenario({provider:{isPhantom:true,connect:async()=>{throw Object.assign(new Error('secret should never render'),{code:4001});}}});
 await s.elements['wallet-browser-connect'].listeners.click();assert.equal(s.calls.length,0);
 assert.match(s.elements['wallet-browser-status'].textContent,/rejected/);assert.doesNotMatch(s.elements['wallet-browser-status'].textContent,/secret/);
});
test('expired handoff response does not display successful app connection',async()=>{
 const s=scenario({provider:{isPhantom:true,connect:async()=>({publicKey:'1'.repeat(32)})},response:404});
 await s.elements['wallet-browser-connect'].listeners.click();assert.equal(s.elements['wallet-browser-connect'].hidden,false);
 assert.doesNotMatch(s.elements['wallet-browser-status'].textContent,/Public address approved/);
});
