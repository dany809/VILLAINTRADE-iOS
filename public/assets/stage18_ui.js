/* Stage 18 — real backend-connected historical sandbox mode + offline structure replay.
   No keys are transferred, no wallet access, no execution/order routes. */
(()=>{
  'use strict';
  const byId=id=>document.getElementById(id);
  const toggle=byId('vt18-paper-toggle');
  const paperStatus=byId('vt18-paper-status');
  const badge=byId('vt18-paper-badge');
  const walletBadge=byId('vt18-wallet-badge');
  function setSandboxState(data){
    const on=data?.historical_sandbox_enabled===true;
    const safe=data?.mainnet_execution_enabled===false&&data?.wallet_signing_enabled===false&&data?.auto_orders_enabled===false;
    toggle.disabled=!safe;
    toggle.checked=on&&safe;
    badge.textContent=on&&safe?'SANDBOX ON':'OFF';
    paperStatus.textContent=safe?(on?'Sandbox research enabled locally; no orders or wallet access.':'Sandbox research OFF; live execution permanently locked.'):'Unexpected backend safety state — controls disabled.';
    if(!safe) paperStatus.style.color='#ff9fab';
  }
  async function refreshMode(){
    try { if(typeof window.api!=='function')throw Error('No local API client');setSandboxState(await window.api('/sandbox/status')); }
    catch(e){toggle.disabled=true;toggle.checked=false;badge.textContent='UNAVAILABLE';paperStatus.textContent=`Sandbox backend unavailable: ${e.message}`;}
  }
  toggle?.addEventListener('change',async()=>{
    const desired=toggle.checked;toggle.disabled=true;paperStatus.textContent='Updating secure local sandbox status…';
    try{setSandboxState(await window.api('/sandbox/toggle',{method:'POST',body:{enabled:desired}}));}
    catch(e){paperStatus.textContent=`Sandbox switch failed: ${e.message}`;await refreshMode();}
  });
  refreshMode();
  byId('vt18-open-replay')?.addEventListener('click',()=>{
    const nav=document.querySelector('.nav-btn[data-page="agents"]');nav?.click();
    byId('vt18-structure-lab')?.scrollIntoView({behavior:'smooth',block:'start'});
  });
  // Derive the wallet badge ONLY from the actual public-address field.
  function walletSync(){
    const address=(byId('phantomAddress')?.textContent||'').trim();
    const connected=address!=='Not connected'&&address.length>=32&&address.length<=44;
    if(walletBadge){walletBadge.textContent=connected?'ADDRESS CONNECTED':'DISCONNECTED';walletBadge.className=connected?'status status-running':'status status-stopped';}
    if(!connected&&byId('phantomBalance')?.textContent==='0 SOL'){
      byId('phantomBalance').textContent='—';
    }
  }
  if(byId('phantomAddress'))new MutationObserver(walletSync).observe(byId('phantomAddress'),{subtree:true,childList:true,characterData:true});
  walletSync();
  // Offline two-timeframe CSV reader. Strict shape/size checks, no external fetch.
  function csvToRows(src){
    if(src.length>650000)throw Error('One CSV is larger than 650 KB.');
    const lines=src.replace(/\r/g,'').split('\n').filter(x=>x.trim());
    if(lines.length<161||lines.length>5001)throw Error('Need 160–5000 closed candles per CSV.');
    const header=lines.shift().split(',').map(s=>s.trim().toLowerCase());
    if(header[0]==='time')header[0]='timestamp';
    const required=['timestamp','open','high','low','close','volume'];
    if(header.length!==required.length||required.some((h,i)=>header[i]!==h))throw Error('CSV header: timestamp,open,high,low,close,volume');
    return lines.map((line,i)=>{
      const items=line.split(',').map(s=>s.trim());
      if(items.length!==6)throw Error(`Invalid CSV at row ${i+2}.`);
      return Object.fromEntries(required.map((key,j)=>[key,items[j]]));
    });
  }
  const output=byId('vt18-replay-output');
  const feedback=byId('vt18-replay-status');
  function addText(node,tag,label,clazz){const e=document.createElement(tag);e.textContent=label;if(clazz)e.className=clazz;node.appendChild(e);return e;}
  function makeChart(target,points,level){
    if(!Array.isArray(points)||points.length<2)return;
    const prices=points.map(p=>Number(p.close)).filter(Number.isFinite);
    if(prices.length<2)return;
    const max=Math.max(...prices,level);const min=Math.min(...prices,level);
    const spread=Math.max(max-min,Math.abs(max)*0.000001,0.000000001);
    const xy=(v,i)=>`${(i*800/(prices.length-1)).toFixed(2)},${(174-((v-min)/spread)*148).toFixed(2)}`;
    const ns='http://www.w3.org/2000/svg',wrap=document.createElement('div');wrap.className='vt18-chart-wrap';
    const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 800 200');svg.setAttribute('role','img');svg.setAttribute('aria-label','Historical close series and previous key level');
    const line=document.createElementNS(ns,'polyline');line.setAttribute('fill','none');line.setAttribute('stroke','#7ce9d9');line.setAttribute('stroke-width','2.2');line.setAttribute('points',prices.map((v,i)=>xy(v,i)).join(' '));svg.appendChild(line);
    const y=174-((level-min)/spread)*148;const marker=document.createElementNS(ns,'line');for(const [k,v] of [['x1','0'],['x2','800'],['y1',y.toFixed(2)],['y2',y.toFixed(2)],['stroke','#f0b86f'],['stroke-width','2'],['stroke-dasharray','7 5']])marker.setAttribute(k,v);svg.appendChild(marker);
    wrap.appendChild(svg);addText(wrap,'p','Historic closes (teal) and selected prior key level (amber). Not a live signal.','vt18-chart-caption');target.appendChild(wrap);
  }
  function drawReplay(data){
    output.replaceChildren();
    const summary=addText(output,'div','','vt18-replay-summary');
    for(const [n,label] of [[data.sweeps_found,'Historical sweeps'],[data.structure_shifts,'Structure proxies'],[data.gap_proxies,'Gap proxies'],[data.completed_historical_patterns,'Retest/departures']]){
      const stat=addText(summary,'div','','vt18-replay-stat');addText(stat,'b',String(n));addText(stat,'span',label);
    }
    addText(output,'p',data.market_open,'sv-note');
    if(!data.events?.length){addText(output,'p','No historical sweeps met the candle-based rules in the usable window. This does not imply market predictability.','sv-note');return;}
    const last=data.events[data.events.length-1];
    makeChart(output,data.historical_close_preview||[],Number(last.prior_key_level));
    const list=addText(output,'div','','vt18-replay-events');
    for(const [index,event] of data.events.slice().reverse().entries()){
      const card=addText(list,'article','','vt18-replay-event');
      addText(card,'h3',`${event.direction_study==='HIGH_SWEPT'?'Prior high swept':'Prior low swept'} · ${event.sweep_at}`);
      addText(card,'p',`Historic level ${event.prior_key_level}; sweep extreme ${event.historical_sweep_extreme}`);
      addText(card,'p',`Pattern stage: ${event.stage}`,'vt18-stage');
      addText(card,'p',`Lower timeframe structure: ${event.ltf_shift_type||'not seen'}${event.ltf_structure_shift_at?' at '+event.ltf_structure_shift_at:''}`);
      if(event.fib_79_retracement_reference!=null)addText(card,'p',`79% historical retracement reference: ${event.fib_79_retracement_reference} (not an extension)`);
      if(event.fvg_proxy)addText(card,'p',`Three-candle gap proxy: ${event.fvg_proxy.lower}–${event.fvg_proxy.upper} · midpoint ${event.fvg_proxy.equilibrium}`);
      if(event.historical_retest_at)addText(card,'p',`Retest ${event.historical_retest_at} · departure ${event.historical_departure_at}`);
      if(index===0)addText(card,'p','No verified order flow, breaker block, stop, target or trading execution.','sv-note');
    }
  }
  byId('vt18-replay-run')?.addEventListener('click',async()=>{
    const a=byId('vt18-htf')?.files?.[0],b=byId('vt18-ltf')?.files?.[0];
    if(!a||!b){feedback.textContent='Choose both higher and lower timeframe CSV files.';return;}
    if(a===b||a.name===b.name){feedback.textContent='Choose different higher and lower timeframe datasets.';return;}
    const button=byId('vt18-replay-run');button.disabled=true;output.replaceChildren();feedback.textContent='Examining completed historical candles…';
    try{
      const [higher_candles,lower_candles]=await Promise.all([a.text().then(csvToRows),b.text().then(csvToRows)]);
      const data=await window.api('/strategy-lab/structure-replay',{method:'POST',body:{higher_candles,lower_candles}});
      if(data.mode!=='OFFLINE_EDUCATIONAL_HISTORICAL_ANNOTATION'||data.execution_enabled!==false||data.live_signals!==false)throw Error('Unexpected server mode; results discarded.');
      drawReplay(data);
      feedback.textContent=`Completed offline historical study: ${data.higher_bars} higher candles, ${data.lower_bars} lower candles. Nothing sent to a wallet or exchange.`;
    }catch(e){feedback.textContent=`Historical replay unavailable: ${e?.message||'Unknown error'}`;}
    finally{button.disabled=false;}
  });
})();
