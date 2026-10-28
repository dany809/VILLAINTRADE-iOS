/* Official injected Phantom connect only. No app session, wallet secrets or signer. */
(()=>{'use strict';
 const $=id=>document.getElementById(id),status=$('wallet-browser-status'),button=$('wallet-browser-connect'),disconnect=$('wallet-browser-disconnect');
 const parameters=new URLSearchParams(location.hash.slice(1));
 const identifier=parameters.get('id'),ticket=parameters.get('ticket');
 // A fragment is never sent in HTTP/referrer logs. Remove it before extension
 // approval or other navigation, and hold the narrow capability in memory only.
 history.replaceState(null,'',location.pathname);
 const provider=window.phantom?.solana?.isPhantom?window.phantom.solana:window.solana?.isPhantom?window.solana:null;
 if(!/^[a-f0-9]{64}$/.test(identifier||'')||!/^[a-f0-9]{64}$/.test(ticket||'')){status.textContent='This connection link is invalid or has expired. Start Connect Phantom inside VILLAINTRADE again.';return;}
 if(!provider){status.textContent='Install Phantom in this browser profile, then start Connect Phantom inside VILLAINTRADE again. Electron does not contain the Phantom browser extension.';return;}
 status.textContent='Ready for Phantom approval. Only your public address is returned.';button.disabled=false;
 button.addEventListener('click',async()=>{
  button.disabled=true;status.textContent='Waiting for your approval in Phantom…';
  try{
   const result=await provider.connect(),key=result?.publicKey?.toString();
   if(!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(key||''))throw new Error('No valid public wallet address was returned.');
   const response=await fetch('/api/final/accounts/phantom/handoff/authorize',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'WalletHandoff '+ticket},body:JSON.stringify({handoff_id:identifier,public_key:key}),cache:'no-store',credentials:'omit',redirect:'error'});
   if(!response.ok)throw new Error(response.status===404?'This connection expired. Start again in VILLAINTRADE.':'The public-address return was rejected. Start again in VILLAINTRADE.');
   status.textContent='Public address approved. VILLAINTRADE is retrieving confirmed public balances and will return to the foreground. You may close this tab.';
   button.hidden=true;disconnect.hidden=false;
  }catch(error){status.textContent=error?.code===4001?'You rejected the Phantom connection. No wallet was connected.':error?.message==='No valid public wallet address was returned.'?error.message:'Phantom connection could not complete. Unlock Phantom and start again in VILLAINTRADE.';button.disabled=false;}
 });
 disconnect.addEventListener('click',async()=>{disconnect.disabled=true;try{await provider.disconnect();status.textContent='This site disconnected from Phantom. Disconnect the monitoring view in VILLAINTRADE separately.';}catch{status.textContent='Disconnect this site using Phantom → Settings → Connected Apps.';}finally{disconnect.disabled=false;}});
})();
