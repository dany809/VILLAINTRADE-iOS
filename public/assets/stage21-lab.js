/* Stage21: text-safe user-controlled historical research. Never executes orders. */
(()=>{'use strict';
const root=document.getElementById('wr21-lab');if(!root)return;
const $=id=>root.querySelector('#'+id);
let source='user_supplied_unverified',running=false;
function el(tag,cls,txt){const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=String(txt);return n;}
function put(id,value){$(id).textContent=String(value);}
function pretty(v,dec=2){return v===null||v===undefined?'N/A':Number(v).toLocaleString(undefined,{maximumFractionDigits:dec});}
function item(parent,k,v){const row=el('div','wr21-detail');row.append(el('span','',k),el('strong','',v));parent.append(row);}
function polyline(chart,data,stroke){if(!data.length)return;
 const nums=data.map(Number).filter(Number.isFinite);if(nums.length!==data.length)return;
 const lo=Math.min(...nums),hi=Math.max(...nums),span=hi-lo||1;
 const xy=data.map((y,i)=>`${(i/(data.length-1)*680+10).toFixed(2)},${(135-(y-lo)/span*120).toFixed(2)}`).join(' ');
 const l=document.createElementNS('http://www.w3.org/2000/svg','polyline');
 l.setAttribute('points',xy);l.setAttribute('fill','none');l.setAttribute('stroke',stroke);l.setAttribute('stroke-width','2');
 l.setAttribute('stroke-linejoin','round');chart.append(l);
}
function render(d){const stats=$('wr21-stats');stats.replaceChildren();
 const metrics=[['CANDLES',d.data.candles],['LAST CLOSE',pretty(d.data.latest_close,8)],['RSI 14',pretty(d.indicators.rsi14)],
 ['PAPER INDEX END',pretty(d.paper_replay.ending_index)],['PAPER RETURN',pretty(d.paper_replay.net_change_pct)+'%'],
 ['PAPER MAX DRAWDOWN',pretty(d.paper_replay.max_drawdown_pct)+'%'],
 ['PAPER TRADES',d.paper_replay.completed_paper_trades],['BENCHMARK RETURN',pretty(d.paper_replay.benchmark_buy_hold_change_pct)+'%']];
 for(const [name,value] of metrics){const c=el('div','wr21-stat');c.append(el('small','',name),el('strong','',value));stats.append(c);}
 const hist=$('wr21-structure');hist.replaceChildren();item(hist,'SMA 20',pretty(d.indicators.sma20,8));item(hist,'SMA 50',pretty(d.indicators.sma50,8));
 item(hist,'Latest 20-bar sweep',String(d.indicators.last_candle_sweep).replaceAll('_',' '));
 item(hist,'Pivot highs above price',d.indicators.confirmed_historical_levels.historical_pivot_highs.map(v=>pretty(v,8)).join(' · ')||'None confirmed');
 item(hist,'Pivot lows below price',d.indicators.confirmed_historical_levels.historical_pivot_lows.map(v=>pretty(v,8)).join(' · ')||'None confirmed');
 item(hist,'Recent 3-candle gaps',d.indicators.historical_three_candle_gaps.length+' candidates (not verified orders)');
 const sim=$('wr21-sim');sim.replaceChildren();const b=d.bootstrap;
 item(sim,'Method','Historical log-return bootstrap');item(sim,'Simulated paths',pretty(b.trials,0));
 item(sim,'Simulated horizon',b.horizon_candles+' bars');
 item(sim,'5th percentile',pretty(b.simulated_change_pct.p05)+'%');
 item(sim,'Median',pretty(b.simulated_change_pct.p50)+'%');
 item(sim,'95th percentile',pretty(b.simulated_change_pct.p95)+'%');
 item(sim,'Sampled outcomes below 0',pretty(b.simulated_paths_down_pct)+'% (not a real probability)');
 const chart=$('wr21-chart');Array.from(chart.children).filter(n=>n.tagName.toLowerCase()!=='title').forEach(n=>n.remove());
 // Historical close chart preview is based on the validated imported CSV.
 const csv=$('wr21-csv').value.trim().split(/\r?\n/);const header=csv[0].split(',').map(s=>s.trim().toLowerCase());
 const idx=header.indexOf('close');const close=csv.slice(1).map(line=>Number(line.split(',')[idx]));
 const step=Math.max(1,Math.floor(close.length/120));
 polyline(chart,close.filter((_,i)=>i%step===0),'#70d9d3');
 polyline(chart,d.paper_replay.curve.map(p=>p.index),'#fcbe79');
 $('wr21-results').hidden=false;
 put('wr21-source',d.source_label==='synthetic_demo'?'SYNTHETIC DEMO · NOT MARKET DATA':'USER-SUPPLIED HISTORICAL DATA · SOURCE NOT VERIFIED');
 const foot=$('wr21-warnings');foot.replaceChildren();
 for(const warning of d.data.quality_warnings)foot.append(el('p','', 'Data quality: '+warning));
 for(const note of d.notes)foot.append(el('p','',note));
 foot.append(el('p','','Paper replay: SMA20/50 long-flat, previous candle signal → next candle open; 0.10% paper fee each way, ignores spread/slippage/funding. In-sample only. Never use this as proof of profitability.'));
}
$('wr21-file').addEventListener('change',async()=>{const file=$('wr21-file').files?.[0];if(!file)return;
 if(file.size>180000){put('wr21-status','File too large. Maximum 180 KB of CSV text.');return;}
 try{$('wr21-csv').value=await file.text();source='user_supplied_unverified';put('wr21-status','Imported '+file.name+' · unverified historical data.');}
 catch{put('wr21-status','Unable to read that local file.');}});
$('wr21-csv').addEventListener('input',()=>{source='user_supplied_unverified';});
$('wr21-demo').addEventListener('click',()=>{
 let seed=112358,close=100;const lines=['timestamp,open,high,low,close,volume'];
 for(let i=0;i<180;i++){seed=(seed*1664525+1013904223)>>>0;const noise=(seed/4294967296-.5)*2.9;
  const open=close;close=Math.max(5,open*(1+(noise+Math.sin(i/9)*.32)/100));
  const high=Math.max(open,close)*1.004,low=Math.min(open,close)*.996;
  const ts=new Date(Date.UTC(2025,0,1)+i*3600000).toISOString();
  lines.push([ts,open.toFixed(5),high.toFixed(5),low.toFixed(5),close.toFixed(5),(1800+(seed%600)).toFixed(0)].join(','));}
 $('wr21-csv').value=lines.join('\n');source='synthetic_demo';put('wr21-status','SYNTHETIC DEMO loaded · 180 artificial hourly candles, not live or historical market data.');
 $('wr21-results').hidden=true;
});
$('wr21-form').addEventListener('submit',async e=>{e.preventDefault();if(running)return;
 const csv_text=$('wr21-csv').value.trim();if(!csv_text){put('wr21-status','Provide OHLCV data first.');return;}
 running=true;$('wr21-analyze').disabled=true;put('wr21-status','Computing offline research…');
 try{const csrf=document.cookie.split(';').map(x=>x.trim()).find(x=>x.startsWith('vt_csrf='))?.slice(8)||'';
 const r=await fetch('/war-room/stage21/analyze',{method:'POST',credentials:'same-origin',headers:{'Accept':'application/json','Content-Type':'application/json','X-VT-CSRF':decodeURIComponent(csrf)},body:JSON.stringify({csv_text,source_label:source})});
 const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'HTTP '+r.status);
 render(d);put('wr21-status','Research complete · historical / simulated evidence only, no live feed.');
 }catch(err){$('wr21-results').hidden=true;put('wr21-status','Research failed: '+String(err.message).slice(0,150));}
 finally{running=false;$('wr21-analyze').disabled=false;}
});
})();
