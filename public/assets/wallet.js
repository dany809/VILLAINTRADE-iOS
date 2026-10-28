/* VILLAINTRADE public wallet view. Authorization stays with official Phantom. */
(function(scope){'use strict';
 const asAddress=value=>typeof value==='string'&&/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(value)?value:null;
 function tokenAmount(raw,decimals){
  if(typeof raw!=='string'||!/^\d{1,78}$/.test(raw)||!Number.isInteger(decimals)||decimals<0||decimals>255)return 'Unavailable';
  const padded=raw.padStart(decimals+1,'0'),cut=padded.length-decimals;
  return decimals?(padded.slice(0,cut)+'.'+padded.slice(cut)).replace(/\.?0+$/,'')||'0':raw;
 }
 function create({api,refresh,toast,getState,document=scope.document,desktop=scope.villaintradeDesktop,setTimer=scope.setTimeout.bind(scope),clearTimer=scope.clearTimeout.bind(scope)}){
  let dialog=null,status=null,address=null,balances=null,connectButton=null,refreshButton=null,pending=null,timer=null,running=false,generation=0;
  const provider=()=>scope.phantom?.solana?.isPhantom?scope.phantom.solana:scope.solana?.isPhantom?scope.solana:null;
  const make=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e;};
  const message=text=>{if(status)status.textContent=text;};
  const wrap=fn=>async()=>{if(running)return;running=true;for(const b of [connectButton,refreshButton])if(b)b.disabled=true;try{await fn();}catch(error){message(error?.code===4001?'Phantom connection rejected. No new public wallet was connected.':error?.message||'Wallet operation unavailable.');}finally{running=false;for(const b of [connectButton,refreshButton])if(b)b.disabled=false;}};
  function render(){
   if(!dialog)return;
   const wallet=getState()?.phantom||getState()?.wallet,snapshot=wallet?.balance||{},key=asAddress(wallet?.public_key||wallet?.address);
   address.textContent=key||'No public wallet address connected';
   connectButton.hidden=Boolean(key);refreshButton.hidden=!key;balances.replaceChildren();
   if(key){
    const value=snapshot.balance_sol??snapshot.balance;
    const balance=make('p','',value===undefined||value===null?'SOL balance unavailable':String(value)+' SOL');balances.append(balance);
    if(wallet.stale)balances.append(make('p','notice','Last observation is stale. Refresh to retry the RPC; no current balance is assumed.'));
    const tokenList=make('ul','wallet-tokens');
    for(const token of Array.isArray(snapshot.token_balances)?snapshot.token_balances:[]){tokenList.append(make('li','',tokenAmount(token.amount_raw,token.decimals)+' · '+String(token.mint)));}
    if(tokenList.children.length)balances.append(tokenList);
    if(snapshot.token_balances_complete===false)balances.append(make('p','field-help','One or more token programs could not be queried. The token list is incomplete.'));
    else if(snapshot.token_balances_complete===true&&!tokenList.children.length)balances.append(make('p','field-help','The RPC returned no SPL Token or Token-2022 accounts.'));
    if(snapshot.timestamp)balances.append(make('p','field-help','Observed '+new Date(snapshot.timestamp*1000).toISOString()+' · '+(snapshot.source||'Solana RPC')+' · retrieval time, not a market tick.'));
    if(!pending)message('Read-only public-address monitoring is available. This is not wallet ownership verification or spending permission.');
   }
  }
  async function cancel(){
   generation++;if(timer!==null){clearTimer(timer);timer=null;}
   const attempt=pending;pending=null;
   if(attempt)try{await api('/accounts/phantom/handoff/'+attempt.id+'/cancel',{method:'POST',body:{}});}catch{}
  }
  async function poll(attempt,epoch){
   if(epoch!==generation||pending!==attempt)return;
   try{
    const current=await api('/accounts/phantom/handoff/'+attempt.id);
    if(epoch!==generation||pending!==attempt)return;
    if(current.state==='authorized'){
     await api('/accounts/phantom/handoff/'+attempt.id+'/claim',{method:'POST',body:{}});
     if(epoch!==generation||pending!==attempt)return;
     pending=null;await refresh();render();message('Phantom approved the public-address connection. Confirmed balances are shared with the six-agent monitoring view. No signatures or transactions were requested.');
     await desktop?.focusWallet?.();toast?.('Phantom public-address monitoring connected.');return;
    }
    if(['cancelled','completed'].includes(current.state)){pending=null;await refresh();render();return;}
    message('Waiting for Phantom approval in your browser. This dialog returns here automatically after approval; you can cancel at any time.');
   }catch(error){
    if(epoch!==generation||pending!==attempt)return;
    // Expired/revoked session or handoff requires a new explicit attempt. A
    // network outage may recover while the original capability is still valid.
    if(Date.now()>=attempt.expires){pending=null;message('Phantom authorization expired. Start a new connection request.');return;}
    message('Waiting to reconnect to the local wallet service. '+(error?.message||''));
   }
   if(epoch===generation&&pending===attempt)timer=setTimer(()=>poll(attempt,epoch),2000);
  }
  async function connect(){
   const injected=provider();
   if(injected){
    message('Waiting for your public-address approval in Phantom…');
    const result=await injected.connect(),public_key=asAddress(result?.publicKey?.toString());
    if(!public_key)throw new Error('Phantom did not return a valid public address.');
    await api('/accounts/phantom',{method:'POST',body:{public_key}});await refresh();render();toast?.('Phantom public-address monitoring connected.');return;
   }
   if(!desktop?.openWalletAuthorization){message('Install Phantom in this browser profile, then try again. The official extension must approve the connection.');return;}
   await cancel();
   const handoff=await api('/accounts/phantom/handoff',{method:'POST',body:{}});
   if(!/^[a-f0-9]{64}$/.test(handoff.handoff_id||'')||!/^[a-f0-9]{64}$/.test(handoff.ticket||''))throw new Error('The backend returned an invalid wallet authorization request.');
   const attempt={id:handoff.handoff_id,expires:Date.now()+handoff.expires_in_seconds*1000};pending=attempt;
   try{await desktop.openWalletAuthorization({handoffId:attempt.id,ticket:handoff.ticket});}catch(error){await cancel();throw error;}
   // The ticket is never persisted or passed in an application-auth session.
   await poll(attempt,generation);
  }
  function ensureDialog(){
   if(dialog)return;
   dialog=make('dialog','wallet-dialog');dialog.id='phantom-connection-dialog';dialog.setAttribute('aria-labelledby','phantom-dialog-title');
   const close=make('button','button wallet-close','Close');close.type='button';close.addEventListener('click',()=>dialog.close());
   const title=make('h2','','Phantom / public wallet');title.id='phantom-dialog-title';
   address=make('p','wallet-address');status=make('p','notice');status.setAttribute('role','status');status.setAttribute('aria-live','polite');balances=make('div','wallet-balances');
   connectButton=make('button','button primary',desktop?'Authorize with Phantom extension':'Connect Phantom');connectButton.type='button';connectButton.addEventListener('click',wrap(connect));
   refreshButton=make('button','button','Refresh confirmed balances');refreshButton.type='button';refreshButton.addEventListener('click',wrap(async()=>{await api('/accounts/phantom/refresh',{method:'POST',body:{}});await refresh();render();}));
   const disconnectButton=make('button','button','Disconnect monitoring');disconnectButton.type='button';disconnectButton.addEventListener('click',wrap(disconnect));
   const explain=make('p','field-help','Authorization occurs in the official Phantom browser extension. Electron cannot use the extension installed in Chrome. VILLAINTRADE returns here automatically after approval. This connection requests only a public address; it cannot sign or spend.');
   const revoke=make('p','field-help','To revoke site permissions, open Phantom → Settings → Connected Apps → this local VILLAINTRADE site → Disconnect. Monitoring disconnection does not revoke approvals previously granted elsewhere.');
   dialog.append(close,make('span','eyebrow','VILLAINTRADE / WALLET CONTROL'),title,make('p','wallet-network','Solana mainnet-beta · read-only'),address,status,balances,connectButton,refreshButton,disconnectButton,explain,revoke);document.body.append(dialog);
   dialog.addEventListener('close',cancel);
   dialog.addEventListener('cancel',cancel);
  }
  async function open(){ensureDialog();render();if(!dialog.open)dialog.showModal();}
  async function disconnect(){
   await cancel();const injected=provider();
   // Clear server-side visibility even if Phantom is locked or unreachable.
   await api('/accounts/phantom/disconnect',{method:'POST',body:{}});
   let revoked=false;try{if(injected?.isConnected){await injected.disconnect();revoked=true;}}catch{}
   await refresh();render();message(revoked?'Monitoring and this browser’s Phantom connection were disconnected.':'Public-address monitoring disconnected. Revoke this site separately in Phantom → Settings → Connected Apps.');toast?.('Phantom monitoring disconnected.');
  }
  return {open,disconnect,render,cancel};
 }
 const api={create,tokenAmount,asAddress};if(typeof module==='object'&&module.exports)module.exports=api;else scope.VT_WALLET=Object.freeze(api);
})(typeof window!=='undefined'?window:globalThis);
