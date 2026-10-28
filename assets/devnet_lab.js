/* Stage12: authorized local-PC controls for isolated Devnet test transactions. */
(() => {
  'use strict';
  const root=document.getElementById('vt-devnet-lab');
  if(!root) return;
  const $=id=>document.getElementById(id);
  const info=$('devnet-status'), history=$('devnet-history'), address=$('devnet-address'),
        lessons=$('devnet-lessons'), active=$('devnet-active');
  const buttons=['devnet-prepare','devnet-start','devnet-stop','devnet-emergency','devnet-ack','devnet-refresh','devnet-probe','devnet-reconcile','devnet-audit'];
  const mobile=location.hostname!=='127.0.0.1' && location.hostname!=='localhost';
  function message(str){info.textContent=String(str);}
  async function call(path, opts={}) {
    if(typeof window.api!=='function') throw Error('Authenticated API unavailable');
    return window.api('/devnet-lab'+path,opts);
  }
  function busy(on){buttons.forEach(x=>{if($(x)) $(x).disabled=!!on||mobile;});}
  function draw(data){
    if(!data || data.network!=='solana-devnet' || data.mainnet_enabled!==false ||
       data.phantom_wallet_authority!==false || data.scope!=='ZERO_LAMPORT_SELF_TRANSFER_TEST_ONLY')
      throw Error('Unexpected Devnet response');
    active.textContent=data.active?'DEVNET TEST ACTIVE':'DEVNET TEST OFF';
    active.style.color=data.active?'#00e6a0':'#9da9bc';
    address.textContent=data.test_wallet_address||'Not created. Click Prepare Test Wallet on this PC.';
    history.replaceChildren();
    (data.recent||[]).slice(0,12).forEach(item=>{
      const p=document.createElement('p');
      p.textContent=`${item.at_utc} · ${item.event} · ${item.code}${item.signature?' · '+item.signature:''}`;
      history.appendChild(p);
    });
    if(!data.recent?.length) history.textContent='No recorded Devnet test transactions.';
    lessons.replaceChildren();
    (data.unresolved_failures||[]).forEach(block=>{
      const p=document.createElement('p');p.textContent=`BLOCKED: ${block.reason} · ${block.occurrences} occurrence(s)`;
      lessons.append(p);
    });
    if(!data.unresolved_failures?.length) lessons.textContent='No unresolved failure classes recorded.';
    if(data.pending_broadcast_review){const p=document.createElement('p');p.textContent='PENDING HUMAN REVIEW: uncertain previously broadcast Devnet check'+(data.pending_broadcast_review.signature?' · '+data.pending_broadcast_review.signature:' (no returned signature)')+'. Stop and inspect before acknowledging.';lessons.append(p);}
    message(`${data.confirmed_this_session}/${data.max_confirmed_this_session} confirmed TEST transactions this session · ${data.emergency_stopped?'EMERGENCY STOP ACTIVE':'Emergency stop ready'} · no swaps or real-money operations`);
  }
  async function refresh(){
    if(mobile){message('LAN PREVIEW: sensitive controls are available only on the PC at localhost, not from a phone over HTTP.');return;}
    try {draw(await call('/status'));}
    catch(e){message('Local authenticated Devnet backend unavailable. Check Settings → Backend Connection. '+e.message);}
  }
  async function action(route){
    if(mobile){message('PC-only control, intentionally unavailable over LAN HTTP.');return;}
    busy(true);
    try {draw(await call(route,{method:'POST'}));}
    catch(e){message(`Action rejected or unavailable: ${e.message}`);}
    finally{busy(false);}
  }
  $('devnet-prepare').addEventListener('click',()=>action('/prepare'));
  $('devnet-start').addEventListener('click',()=>action('/start'));
  $('devnet-stop').addEventListener('click',()=>action('/stop'));
  $('devnet-emergency').addEventListener('click',()=>action('/emergency-stop'));
  $('devnet-ack').addEventListener('click',()=>{
    if(confirm('Acknowledge past Devnet failures? Only after investigating the reason. Emergency stop stays locked until server restart.')) action('/acknowledge');
  });
  $('devnet-refresh').addEventListener('click',refresh);
  $('devnet-reconcile').addEventListener('click',async()=>{
    if(mobile){message('Local-PC only.');return;}
    busy(true);
    try{
      const result=await call('/reconcile',{method:'POST'});
      if(result?.no_broadcast!==true) throw Error('Unexpected reconciliation response');
      message(`Devnet recovery check: ${result.result}${result.reason?' — '+result.reason:''}. No transaction was sent.`);
      // Show any remaining operator-review blocks without overwriting the summary.
      if(result.still_blocked_until_acknowledged){
        const p=document.createElement('p');
        p.textContent='Recovered receipt confirmed, but prior failure blocks require explicit human acknowledgment.';
        lessons.appendChild(p);
      }
    }catch(e){message('Read-only receipt check failed: '+(e?.message||'Unknown error'));}
    finally{busy(false);}
  });
  $('devnet-audit').addEventListener('click',async()=>{
    if(mobile){message('Chain verification is available only on the local PC.');return;}
    busy(true);
    try{
      const data=await call('/chain-audit');
      if(data?.network!=='solana-devnet' || data.broadcast!==false || data.signing!==false)
        throw Error('Unexpected verification response');
      const summary=`On-chain Devnet audit: ${data.status} · ${data.verified}/${data.checked} historical signatures verified.`;
      message(summary);
      const panel=document.createElement('p');
      panel.textContent=summary+' The audit only READ public receipts and cannot submit transactions.';
      lessons.prepend(panel);
      (data.results||[]).forEach(row=>{
        const item=document.createElement('p');
        item.textContent=(row.verified?'VERIFIED: ':'UNVERIFIED: ')+String(row.signature||'(invalid signature)')+' · '+String(row.reason);
        lessons.append(item);
      });
    }catch(e){message('On-chain read-only check failed: '+(e.message||'Unknown error'));}
    finally{busy(false);}
  });
  $('devnet-probe').addEventListener('click',async()=>{
    if(mobile){message('Readiness check available only on this PC.');return;}
    busy(true);
    try{const data=await call('/probe');
      if(data?.network!=='solana-devnet'||data.genesis_verified!==true||data.execution_enabled!==false)
        throw Error('Unexpected Devnet probe data');
      message('Devnet RPC genesis and latest blockhash verified (read-only). No transaction sent.');
    }catch(e){message('Devnet RPC probe failed: '+(e?.message||'Unknown error'));}
    finally{busy(false);}
  });
  window.addEventListener('villaintrade:auth-updated',refresh);
  if(mobile) busy(true);
  refresh();
  setInterval(()=>{if(document.getElementById('page-agents')?.classList.contains('active') && !document.hidden) refresh();},20000);
})();
