/* Stage 13: upload private historical OHLCV locally; no trading or saved credentials. */
(()=>{
  'use strict';
  const root=document.getElementById('vt-strategy-lab');if(!root)return;
  const file=document.getElementById('sv-file');
  const button=document.getElementById('sv-submit');
  const status=document.getElementById('sv-status');
  const output=document.getElementById('sv-folds');
  const fmt=(n)=>typeof n==='number'&&Number.isFinite(n)?n.toFixed(3):'not measurable';
  const para=(parent,a,b)=>{const p=document.createElement('p');p.textContent=a+' '+b;parent.appendChild(p);};
  const parseCsv=text=>{
    if(text.length>650000)throw Error('File too large (max 650 KB).');
    const lines=text.replace(/\r/g,'').split('\n').filter(x=>x.trim());
    if(lines.length<161||lines.length>5001)throw Error('Need 160–5000 chronological candles plus a header row.');
    const header=lines.shift().split(',').map(x=>x.trim().toLowerCase());
    if(header[0]==='time')header[0]='timestamp';
    const expected=['timestamp','open','high','low','close','volume'];
    if(header.length!==6||expected.some((k,i)=>header[i]!==k))throw Error('CSV header must be timestamp,open,high,low,close,volume (in that order).');
    return lines.map((line,i)=>{
      const parts=line.split(',').map(x=>x.trim());
      if(parts.length!==6)throw Error('CSV row '+(i+2)+' has invalid columns.');
      const row={timestamp:parts[0]};
      expected.slice(1).forEach((k,ix)=>{row[k]=parts[ix+1]});
      return row;
    });
  };
  button?.addEventListener('click',async()=>{
    if(!file.files?.length){status.textContent='Choose a local OHLCV CSV first.';return}
    if(location.hostname!=='127.0.0.1'&&location.hostname!=='localhost'){
      status.textContent='PC-local only. Sign in at http://127.0.0.1:8000/login.';return;
    }
    button.disabled=true;output.replaceChildren();status.textContent='Evaluating chronological folds without trading…';
    try{
      const rows=parseCsv(await file.files[0].text());
      if(typeof window.api!=='function')throw Error('Secure backend unavailable.');
      const result=await window.api('/strategy-lab/evaluate',{method:'POST',body:{candles:rows,source_label:'Local CSV (unverified)'}});
      if(result.mode!=='OFFLINE_HISTORICAL_RESEARCH_ONLY'||result.execution_enabled!==false)throw Error('Unexpected server response.');
      status.textContent=`${result.bars} historical bars checked. Nothing submitted to Solana or Jupiter.`;
      para(output,'Dataset fingerprint (SHA-256):',result.dataset_sha256||'unavailable — unverified source');
      (result.folds||[]).forEach((f,i)=>{
        const card=document.createElement('div');card.className='sv-card';
        const title=document.createElement('strong');title.textContent='Out-of-sample fold '+(i+1);card.appendChild(title);
        para(card,'Window:',f.out_of_sample_start+' — '+f.out_of_sample_end);
        para(card,'Selected on training:',f.selected_parameters?`SMA ${f.selected_parameters.fast}/${f.selected_parameters.slow}`:'HOLD (no suitable training result)');
        para(card,'Modeled strategy net return:',fmt(f.out_of_sample.net_return_pct)+'%');
        para(card,'Buy-and-hold baseline:',fmt(f.buy_hold_baseline_return_pct)+'%');
        para(card,'Maximum observed drawdown:',fmt(f.out_of_sample.max_drawdown_pct)+'%');
        para(card,'Completed trades:',String(f.out_of_sample.completed_trades));
        (f.cost_sensitivity||[]).forEach(test=>{
          para(card,`${test.scenario} (${test.fee_bps_per_side}bps fee + ${test.slippage_bps_per_side}bps slippage / side):`,fmt(test.net_return_pct)+'%');
        });
        if(f.fragile_when_costs_increase){para(card,'Robustness warning:','Positive base scenario becomes nonpositive at higher assumed costs.');}
        para(card,'Verified real-money PnL:','NONE — hypothetical research only');
        output.appendChild(card);
      });
    }catch(e){status.textContent='Validation stopped: '+(e?.message||'unknown error');}
    finally{button.disabled=false}
  });
})();
