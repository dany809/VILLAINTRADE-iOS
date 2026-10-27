/* Stage22: isolated report UI; not a trading terminal. Avoid HTML injection. */
(()=>{'use strict';
const root=document.getElementById('wr21-lab');if(!root)return;
const $=id=>document.getElementById(id);
let report=null, demoDataset=false;
const state=$('wr22-state');
function line(box,label,value){const e=document.createElement('div');e.className='wr22-line';
 const k=document.createElement('span');k.textContent=label;const v=document.createElement('strong');v.textContent=String(value);
 e.append(k,v);box.append(e);}
function format(v){return v===null||v===undefined?'N/A':Number(v).toLocaleString(undefined,{maximumFractionDigits:3});}
function render(data){report=data;
 $('wr22-panel').hidden=false;
 $('wr22-hash').textContent=data.fingerprint_sha256;
 $('wr22-origin').textContent=data.source_label==='synthetic_demo'?'SYNTHETIC · NO MARKET DATA':'USER-SUPPLIED · NOT VERIFIED';
 $('wr22-train-bars').textContent=data.design.train_bars;
 $('wr22-holdout-bars').textContent=data.design.holdout_bars;
 $('wr22-test-start').textContent=new Date(data.design.holdout_start_timestamp*1000).toLocaleString();
 const metrics=$('wr22-cost-grid');metrics.replaceChildren();
 for(const name of ['low_friction','medium_friction','high_friction']){
  const r=data.holdout_cost_scenarios[name];const card=document.createElement('article');card.className='wr22-cost';
  const h=document.createElement('h5');h.textContent=name.replaceAll('_',' ').toUpperCase();card.append(h);
  line(card,'Round trip friction',`${r.fee_bps_per_side} bps fee + ${r.slippage_bps_per_side} bps slippage per side`);
  line(card,'Paper holdout result',`${format(r.paper_return_pct)}%`);
  line(card,'Paper benchmark',`${format(r.benchmark_return_pct)}%`);
  line(card,'Max marked drawdown',`${format(r.max_drawdown_pct)}%`);
  line(card,'Completed paper trades',r.completed_trades);
  metrics.append(card);
 }
 const train=$('wr22-training');train.replaceChildren();
 line(train,'In-sample paper return',`${format(data.training.paper_return_pct)}%`);
 line(train,'In-sample completed trades',data.training.completed_trades);
 line(train,'In-sample max drawdown',`${format(data.training.max_drawdown_pct)}%`);
 const sim=$('wr22-block');sim.replaceChildren();
 const b=data.block_bootstrap;
 if(b.available){line(sim,'Illustrative simulations',b.trials);line(sim,'Block length',b.block_length+' candles');
 line(sim,'Horizon',b.horizon_candles+' candles');line(sim,'5th–95th simulated percentiles',`${format(b.p05_pct)}% to ${format(b.p95_pct)}%`);
 line(sim,'Simulated paths below zero',`${format(b.simulated_down_fraction_pct)}% · not a real probability`);
 }else line(sim,'Unavailable',b.reason);
 const notes=$('wr22-cautions');notes.replaceChildren();
 for(const o of data.observations){const n=document.createElement('p');const tag=document.createElement('b');tag.textContent=o.code+' · ';
 n.append(tag,document.createTextNode(o.message));notes.append(n);}
 for(const entry of data.limitations){const n=document.createElement('p');n.textContent=entry;notes.append(n);}
 state.textContent='Historical paper integrity report ready · no model, wallet, or external data involved.';
}
function csrf(){return document.cookie.split(';').map(x=>x.trim()).find(x=>x.startsWith('vt_csrf='))?.slice(8)||'';}
$('wr22-run').addEventListener('click',async()=>{
 const csv_text=$('wr21-csv').value.trim();if(!csv_text){state.textContent='Load historical CSV or synthetic demo in the lab above.';return;}
 // Labels are informational only and never certify provenance.
 const source_label=demoDataset?'synthetic_demo':'user_supplied_unverified';
 $('wr22-run').disabled=true;state.textContent='Checking split, friction scenarios and historical evidence…';
 try{const r=await fetch('/war-room/stage22/integrity',{method:'POST',credentials:'same-origin',headers:{'Accept':'application/json','Content-Type':'application/json','X-VT-CSRF':decodeURIComponent(csrf())},body:JSON.stringify({csv_text,source_label})});
 const out=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof out.detail==='string'?out.detail:'HTTP '+r.status);
 render(out);
 }catch(err){report=null;$('wr22-panel').hidden=true;state.textContent='Integrity check failed: '+String(err.message).slice(0,130);}
 finally{$('wr22-run').disabled=false;}
});
$('wr22-export').addEventListener('click',()=>{
 if(!report)return;const blob=new Blob([JSON.stringify(report,null,2)],{type:'application/json'});
 const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;
 link.download='VILLAINTRADE_Stage22_offline_paper_integrity_'+report.fingerprint_sha256.slice(0,10)+'.json';
 document.body.append(link);link.click();link.remove();URL.revokeObjectURL(url);
});
$('wr21-csv').addEventListener('input',()=>{demoDataset=false;report=null;$('wr22-panel').hidden=true;state.textContent='Dataset changed. Run integrity checks again.';});
$('wr21-file').addEventListener('change',()=>{demoDataset=false;report=null;$('wr22-panel').hidden=true;});
$('wr21-demo').addEventListener('click',()=>{demoDataset=true;report=null;$('wr22-panel').hidden=true;});
})();
