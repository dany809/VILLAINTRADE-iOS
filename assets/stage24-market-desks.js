/* VILLAINTRADE Stage 24: three historical research desks in the existing protected app.
 * Deliberately offline: no external requests, no trading, no wallet, no live prices, no invented AI predictions.
 * Analyzes only locally imported or explicitly SYNTHETIC OHLCV candles.
 */
(function (root) {
  'use strict';
  const SETTINGS = Object.freeze({
    crypto: { label: 'Crypto / Meme Coins', symbols: ['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BONK/USDT', 'WIF/USDT', 'PEPE/USDT', 'CUSTOM'], note: 'Meme-coin contracts, holder distribution, honeypot risks, pool liquidity, and slippage are NOT verified by candles.', },
    forex: { label: 'Forex', symbols: ['EUR/USD', 'GBP/USD', 'AUD/CAD', 'USD/JPY', 'USD/CAD', 'AUD/USD', 'CUSTOM'], note: 'OTC pricing, weekend gaps, broker-specific spread, swaps and event calendars are NOT verified by candles.' },
    gold: { label: 'Gold', symbols: ['XAU/USD', 'XAU/EUR', 'CUSTOM'], note: 'Metal-market sessions, news releases, contract specifications and execution spreads are NOT verified by candles.' }
  });
  const FRAMES = Object.freeze({ '1m':60, '5m':300, '15m':900, '1h':3600, '4h':14400, '1d':86400 });
  const MIN_BARS = 140;

  function median(values) {
    if (!values.length) return NaN;
    const s = values.slice().sort((a,b)=>a-b), mid=s.length>>1;
    return s.length%2?s[mid]:(s[mid-1]+s[mid])/2;
  }
  function parseTimestamp(v) {
    const s=String(v).trim();
    if (/^\d{10}$/.test(s)) return Number(s);
    if (/^\d{13}$/.test(s)) return Number(s)/1000;
    // Explicit timezone mandatory. Dates without TZ depend on user's computer locale.
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?(?:Z|[+-]\d{2}:\d{2})$/i.test(s)) throw Error('Use ISO 8601 timestamps with timezone (for example 2026-01-01T12:00:00Z), or Unix seconds/milliseconds.');
    const t=Date.parse(s)/1000;
    if (!Number.isFinite(t)) throw Error('Invalid ISO timestamp.');
    return t;
  }
  function parseCsv(csv) {
    if (typeof csv !== 'string' || csv.length>1200000) throw Error('Provide a local CSV under 1.2 MB.');
    const lines=csv.trim().replace(/^\uFEFF/,'').split(/\r?\n/).filter(Boolean);
    if (lines.length<MIN_BARS+1) throw Error('At least '+MIN_BARS+' completed OHLCV candles are required.');
    if (lines.length>10001) throw Error('Maximum 10,000 candle rows per analysis.');
    const header=lines[0].split(',').map(x=>x.trim().toLowerCase());
    const cols=['timestamp','open','high','low','close'];
    const ix={}; for(const col of cols){ix[col]=header.indexOf(col); if(ix[col]<0) throw Error('CSV column missing: '+col);}
    ix.volume=header.indexOf('volume');
    const candles=[];let missingVol=ix.volume<0;
    for(let i=1;i<lines.length;i++){
      const parts=lines[i].split(',').map(x=>x.trim().replace(/^"|"$/g,''));
      const t=parseTimestamp(parts[ix.timestamp]);
      const row={t, o:Number(parts[ix.open]),h:Number(parts[ix.high]),l:Number(parts[ix.low]),c:Number(parts[ix.close]),v:ix.volume<0?null:(parts[ix.volume]===''?null:Number(parts[ix.volume]))};
      if(!Number.isFinite(t)||!([row.o,row.h,row.l,row.c].every(Number.isFinite))) throw Error('Non-numeric OHLC data at CSV row '+(i+1));
      if(Math.min(row.o,row.h,row.l,row.c)<=0||row.l>Math.min(row.o,row.c)||row.h<Math.max(row.o,row.c)||row.h<row.l) throw Error('Invalid candle OHLC geometry at row '+(i+1));
      if(row.v===null)missingVol=true;
      if(row.v!==null&&(!Number.isFinite(row.v)||row.v<0)) throw Error('Invalid volume at row '+(i+1));
      if(candles.length&&row.t<=candles[candles.length-1].t) throw Error('Candles must be sorted oldest to newest, without duplicated times (row '+(i+1)+').');
      candles.push(row);
    }
    const intervals=candles.slice(1).map((row,i)=>row.t-candles[i].t);
    const seconds=median(intervals);
    if(!Object.values(FRAMES).some(s=>Math.abs(s-seconds)<0.01)) throw Error('Dataset interval '+seconds+' seconds is unsupported. Use consistent 1m, 5m, 15m, 1h, 4h or 1d candles.');
    const gaps=intervals.filter(v=>v>seconds*1.1).length;
    const warnings=[];
    if(gaps) warnings.push(gaps+' larger-than-normal time gaps found; these may be closures, missing candles or provider interruptions.');
    if(missingVol) warnings.push('Volume missing or incomplete: volume-based research is unavailable.');
    if(candles[candles.length-1].t> Date.now()/1000 + 86400) warnings.push('Dataset contains a future timestamp; verify timezone and provenance.');
    warnings.push('Candle completion and symbol identity cannot be verified. Ensure the final row is a CLOSED candle.');
    return { candles, seconds, interval:Object.keys(FRAMES).find(k=>FRAMES[k]===seconds), gaps, missingVol, warnings };
  }
  function ema(values, period) {
    if(values.length<period)return null;
    let v=values.slice(0,period).reduce((s,x)=>s+x,0)/period;
    const k=2/(period+1);for(let i=period;i<values.length;i++)v=values[i]*k+v*(1-k);
    return v;
  }
  function rsi(values, period=14) {
    if(values.length<=period)return null;
    let up=0,dn=0;
    for(let i=1;i<=period;i++){const d=values[i]-values[i-1];up+=Math.max(0,d);dn+=Math.max(0,-d);}
    up/=period;dn/=period;
    for(let i=period+1;i<values.length;i++){const d=values[i]-values[i-1];up=(up*(period-1)+Math.max(d,0))/period;dn=(dn*(period-1)+Math.max(-d,0))/period;}
    return dn===0?(up===0?50:100):100-(100/(1+up/dn));
  }
  function atr(rows,n=14){if(rows.length<=n)return null;
    const tr=[];
    for(let i=1;i<rows.length;i++)tr.push(Math.max(rows[i].h-rows[i].l,Math.abs(rows[i].h-rows[i-1].c),Math.abs(rows[i].l-rows[i-1].c)));
    let a=tr.slice(0,n).reduce((x,y)=>x+y,0)/n;
    for(let i=n;i<tr.length;i++)a=(a*(n-1)+tr[i])/n;
    return a;
  }
  function higherTimeframe(rows, seconds, factor=4){
    const bucket=seconds*factor, groups=new Map();
    for(const c of rows){const key=Math.floor(c.t/bucket);if(!groups.has(key)) groups.set(key,[]);groups.get(key).push(c);}
    const out=[];
    for(const group of groups.values()){
      // Reject partial/incomplete buckets or buckets with gaps (prevent misleading HTF signals).
      if(group.length!==factor||group.some((v,i)=>i>0&&(v.t-group[i-1].t)!==seconds))continue;
      out.push({t:group[0].t,o:group[0].o,h:Math.max(...group.map(x=>x.h)),l:Math.min(...group.map(x=>x.l)),c:group[group.length-1].c,v:group.every(x=>x.v!==null)?group.reduce((s,x)=>s+x.v,0):null});
    }
    return out;
  }
  function structure(rows){
    const last=rows[rows.length-1], prior=rows.slice(-21,-1);
    const oldHigh=Math.max(...prior.map(r=>r.h)),oldLow=Math.min(...prior.map(r=>r.l));
    const bullishSweep=last.l<oldLow&&last.c>oldLow;
    const bearishSweep=last.h>oldHigh&&last.c<oldHigh;
    let pivotHigh=null,pivotLow=null;
    for(let i=2;i<rows.length-2;i++){
      if(rows[i].h>rows[i-1].h&&rows[i].h>rows[i-2].h&&rows[i].h>rows[i+1].h&&rows[i].h>rows[i+2].h)pivotHigh=rows[i].h;
      if(rows[i].l<rows[i-1].l&&rows[i].l<rows[i-2].l&&rows[i].l<rows[i+1].l&&rows[i].l<rows[i+2].l)pivotLow=rows[i].l;
    }
    const bullishBreak=pivotHigh!==null&&last.c>pivotHigh;
    const bearishBreak=pivotLow!==null&&last.c<pivotLow;
    const n=rows.length;
    const upGap=rows[n-1].l>rows[n-3].h, downGap=rows[n-1].h<rows[n-3].l;
    return {oldHigh,oldLow,bullishSweep,bearishSweep,bullishBreak,bearishBreak,upGap,downGap,pivotHigh,pivotLow};
  }
  // Deterministic, time-ordered ONE-BAR paper baseline. Not AI and not a tradable quote.
  function holdout(rows,frictionBps=10){
    const start=60, split=Math.floor(rows.length*.70);
    function segment(from,to){let matches=0,total=0,gross=0,net=0;
      for(let i=Math.max(start,from);i<Math.min(to,rows.length-1);i++){
        const values=rows.slice(0,i+1).map(c=>c.c); // historical data through i ONLY
        const short=ema(values,20), long=ema(values,50);
        const dir=short>long?1:-1;
        const nextMove=rows[i+1].c-rows[i].c;
        if(Math.sign(nextMove)===dir)matches++;
        const ret=dir*nextMove/rows[i].c*10000;
        gross+=ret;net+=ret-frictionBps;total++;
      }
      return {count:total,matched:matches,accuracy:total?matches/total*100:null,grossBps:gross,netBps:net};
    }
    return {split,train:segment(start,split-1),test:segment(split,rows.length-1),frictionBps};
  }
  function analyze(parsed,market,expectedFrame,frictionBps=10){
    if(!SETTINGS[market]) throw Error('Unknown market.');
    if(parsed.interval!==expectedFrame) throw Error('Selected timeframe '+expectedFrame+' does not match imported '+parsed.interval+' candles. Change selector or import matching data.');
    const rows=parsed.candles,closes=rows.map(x=>x.c),last=rows[rows.length-1];
    const short=ema(closes,20),long=ema(closes,50),rs=rsi(closes),a=atr(rows),s=structure(rows),htf=higherTimeframe(rows,parsed.seconds);
    const hCloses=htf.map(x=>x.c);
    const hFast=ema(hCloses,8), hSlow=ema(hCloses,21);
    const trend=short>long?'Bullish structure':short<long?'Bearish structure':'Mixed structure';
    const higher=hFast===null||hSlow===null?'Insufficient confirmed 4× bars':hFast>hSlow?'Bullish HTF proxy':hFast<hSlow?'Bearish HTF proxy':'Flat HTF proxy';
    const aligned=hFast!==null&&hSlow!==null&&Math.sign(short-long)===Math.sign(hFast-hSlow);
    const measuredVol=rows.slice(-31,-1).map(x=>x.v).filter(x=>x!==null);
    const volMedian=measuredVol.length===30?median(measuredVol):null;
    const volumeRatio=volMedian>0&&last.v!==null?last.v/volMedian:null;
    const base=holdout(rows,frictionBps);
    let bias='Mixed / no clear evidence';
    if(aligned&&rs>=40&&rs<=80&&short>long)bias='Bullish historical bias';
    if(aligned&&rs<=60&&rs>=20&&short<long)bias='Bearish historical bias';
    const lenses=[
      ['Alpha · Momentum',`EMA20 / EMA50: ${trend}. RSI14: ${rs.toFixed(1)}. Price-action indicators, not future certainty.`],
      ['Bravo · Risk',`ATR14: ${(a/last.c*100).toFixed(2)}% of close. ${parsed.gaps} time gaps. Broker spread, fees and real slippage are unknown.`],
      ['Charlie · Structure',s.bullishBreak?'Close above latest confirmed pivot high.':s.bearishBreak?'Close below latest confirmed pivot low.':`No confirmed pivot break on final candle. Prior 20-bar range ${fmt(s.oldLow)}–${fmt(s.oldHigh)}.`],
      ['Delta · Liquidity',s.bullishSweep?'Historical low wick sweep proxy.':s.bearishSweep?'Historical high wick sweep proxy.':`No 20-bar wick sweep on final candle. ${s.upGap?'Upward':s.downGap?'Downward':'No'} 3-bar gap proxy.`],
      ['Echo · Participation',volumeRatio===null?'Volume unavailable or insufficient to estimate relative participation.':`Last-bar volume ${volumeRatio.toFixed(2)}× the preceding 30-bar median. This does not certify market depth.`],
      ['Foxtrot · Skeptic',!aligned?'Short and 4×-bar trends conflict or higher timeframe evidence is insufficient.':`Both observed EMA proxies align, but the paper baseline has only ${base.test.count} holdout comparisons and no executable quotes.`],
    ];
    const warnings=parsed.warnings.concat([SETTINGS[market].note,'Historical bias is not a live signal, win probability, or investment recommendation. No trades are executed.']);
    if(htf.length<21)warnings.push('Insufficient complete higher-timeframe candles; higher-timeframe agreement unavailable.');
    if(parsed.gaps>rows.length*.1)warnings.push('More than 10% of timestamp transitions contain gaps. Interpret trend and validation cautiously.');
    return {market,bias,trend,higher,aligned,price:last.c,rsi:rs,atrPct:a/last.c*100,short,long,structure:s,volumeRatio,lenses,warnings,holdout:base,rows,htfBars:htf.length,frame:parsed.interval,latest:last.t};
  }
  function fmt(n){return Number(n).toLocaleString(undefined,{maximumFractionDigits:n>=10?3: n>=1?5:8});}
  function synthetic(frame,market){
    let seed=market==='crypto'?92713:market==='forex'?81341:63712;
    let close=market==='crypto'?180:market==='forex'?1.08:2680;
    const base=FRAMES[frame],end=Math.floor(Date.UTC(2025,4,1)/1000/base)*base;
    const lines=['timestamp,open,high,low,close,volume'];
    for(let i=0;i<420;i++){
      seed=(Math.imul(seed,1664525)+1013904223)>>>0;
      const u=seed/4294967296,open=close;
      const amplitude=market==='crypto'?0.010:market==='gold'?0.0028:0.0016;
      close=Math.max(.0001,close*(1+(u-.49)*amplitude+Math.sin(i/23)*amplitude*.2));
      const wiggle=amplitude*.22,high=Math.max(open,close)*(1+wiggle),low=Math.min(open,close)*(1-wiggle);
      lines.push([new Date((end+i*base)*1000).toISOString(),open.toFixed(7),high.toFixed(7),low.toFixed(7),close.toFixed(7),2000+seed%1700].join(','));
    }
    return lines.join('\n');
  }
  const Core={SETTINGS,FRAMES,MIN_BARS,parseCsv,ema,rsi,atr,higherTimeframe,structure,holdout,analyze,synthetic,fmt};
  if(typeof module==='object'&&module.exports)module.exports=Core;
  if(!root || !root.document)return;
  root.VT24Core=Core;
  const doc=root.document;
  const svgNS='http://www.w3.org/2000/svg';
  const el=(tag,cls,txt)=>{const n=doc.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n;};
  function addMetric(parent,name,value){const box=el('div','vt24-metric');box.append(el('small','',name),el('strong','',value));parent.append(box);}
  function addLine(parent,name,value){const box=el('div','vt24-line');box.append(el('span','',name),el('b','',value));parent.append(box);}
  function draw(svg,rows){
    while(svg.firstChild)svg.removeChild(svg.firstChild);
    const series=rows.slice(-160).map(x=>x.c);
    let min=Math.min(...series),max=Math.max(...series);
    if(max===min){max+=1;min-=1;}
    const points=series.map((v,i)=>`${(i/(series.length-1)*690+5).toFixed(2)},${(145-(v-min)/(max-min)*130).toFixed(2)}`).join(' ');
    const line=doc.createElementNS(svgNS,'polyline');line.setAttribute('points',points);line.setAttribute('stroke','#8fe4d6');line.setAttribute('stroke-width','2');line.setAttribute('fill','none');svg.append(line);
    const note=doc.createElementNS(svgNS,'text');note.setAttribute('x','10');note.setAttribute('y','162');note.textContent='Historical closes only · last '+series.length+' candles · not a live chart';svg.append(note);
  }
  function install(container){
    const kind=container.dataset.vt24Market,config=SETTINGS[kind];if(!config)return;
    container.innerHTML=`<div class="vt24-top"><div><strong>Multi-market research engine</strong><p>Six evidence lenses, 4×-bar trend proxy, wick sweeps, pivot breaks, fair-value-gap proxies and a strictly chronological 70/30 paper holdout. No market feed or order execution.</p></div><span class="vt24-pill">NO LIVE SIGNAL / NO GUARANTEES</span></div>
    <div class="vt24-form-grid">
      <div class="vt24-field"><label>Instrument (label only)</label><select data-vt24="symbol"></select></div>
      <div class="vt24-field"><label>Candle timeframe</label><select data-vt24="frame"><option>1m</option><option>5m</option><option>15m</option><option selected>1h</option><option>4h</option><option>1d</option></select></div>
      <div class="vt24-field"><label>Hypothetical round-trip friction</label><select data-vt24="cost"><option value="2">2 bps</option><option value="10" selected>10 bps</option><option value="30">30 bps</option><option value="75">75 bps</option></select></div>
      <div class="vt24-field vt24-file"><label>OHLCV CSV · timestamp,open,high,low,close,volume</label><input type="file" accept=".csv,text/csv" data-vt24="file" aria-label="Upload local historical candles"></div>
      <div class="vt24-field"><label>Data integrity</label><span class="vt24-badge">LOCAL · UNVERIFIED PROVENANCE</span><small style="font-size:10px;color:#9bb2c0">140–10,000 completed candles · UTC timestamps</small></div>
    </div>
    <div class="vt24-buttons"><button type="button" class="vt24-button primary" data-vt24="analyze">Analyze historical candles</button><button type="button" class="vt24-button" data-vt24="demo">Load clearly synthetic demo</button><button type="button" class="vt24-button" data-vt24="clear">Clear data</button></div>
    <div class="vt24-state" data-vt24="status" role="status" aria-live="polite">No dataset loaded. Select an instrument, match the CSV's candle interval, then import historical OHLCV; or load a clearly labeled synthetic demo.</div>
    <section class="vt24-results" data-vt24="results" hidden>
      <div class="vt24-metrics" data-vt24="metrics"></div>
      <div class="vt24-split"><article class="vt24-panel"><h4>Observed historical price structure</h4><svg class="vt24-chart" data-vt24="chart" viewBox="0 0 700 170" role="img" aria-label="Local historical close price line"></svg><p class="vt24-summary" data-vt24="summary"></p></article>
      <article class="vt24-panel"><h4>Chronological holdout · paper baseline</h4><div data-vt24="validation"></div><p class="vt24-summary">Fixed EMA20/50 one-bar direction baseline, evaluated only against the NEXT recorded close. This is <b>not AI</b>, not an executable strategy and not a probability estimate. Both sides of a hypothetical round trip incur the total friction selected above.</p></article></div>
      <h3>Six specialist research perspectives · deterministic evidence</h3><div class="vt24-lenses" data-vt24="lenses"></div>
      <div class="vt24-disclosure" data-vt24="warnings"></div>
      <div class="vt24-buttons" style="margin-top:15px"><button type="button" class="vt24-button" data-vt24="ai">Open existing AI Chat with a critical-review prompt ↗</button><button type="button" class="vt24-button" data-vt24="lab">Open original Historical Lab ↗</button></div>
    </section>`;
    const $=name=>container.querySelector('[data-vt24="'+name+'"]');
    const symbol=$('symbol');for(const val of config.symbols){const op=el('option','',val);op.value=val;symbol.append(op);}
    let localCsv='', origin='', lastAnalysis=null;
    const status=message=>{$('status').textContent=message;};
    const clearResults=()=>{$('results').hidden=true;lastAnalysis=null;};
    $('file').addEventListener('change',async()=>{
      clearResults();const file=$('file').files?.[0];if(!file)return;
      if(file.size>1200000){status('CSV exceeds 1.2 MB.');localCsv='';return;}
      try {localCsv=await file.text();origin='USER-SUPPLIED · UNVERIFIED';status('Imported '+file.name+' ('+file.size+' bytes). Not uploaded to any service. Instrument identity is NOT verified.');}
      catch(err){localCsv='';status('Unable to read local file: '+err.message);}
    });
    $('demo').addEventListener('click',()=>{localCsv=synthetic($('frame').value,kind);origin='SYNTHETIC DEMONSTRATION · NOT REAL DATA';$('file').value='';clearResults();status('SYNTHETIC DEMONSTRATION loaded: 420 fabricated '+$('frame').value+' candles. NOT historical market prices.');});
    $('clear').addEventListener('click',()=>{localCsv='';origin='';$('file').value='';clearResults();status('Dataset cleared. Nothing is saved or transmitted.');});
    $('frame').addEventListener('change',clearResults);
    symbol.addEventListener('change',clearResults);
    $('cost').addEventListener('change',clearResults);
    $('analyze').addEventListener('click',()=>{
      clearResults();if(!localCsv){status('Select a local OHLCV CSV or load the SYNTHETIC demonstration first.');return;}
      try {
        const parsed=parseCsv(localCsv);const analysis=analyze(parsed,kind,$('frame').value,Number($('cost').value));lastAnalysis=analysis;
        const source=origin==='SYNTHETIC DEMONSTRATION · NOT REAL DATA'?'SYNTHETIC / FALSE PRICES':'USER-SUPPLIED / UNVERIFIED';
        status('Research complete · '+source+' · '+parsed.candles.length+' closed-candle rows assumed · no market connection, no orders, no price forecast.');
        const metrics=$('metrics');metrics.replaceChildren();
        addMetric(metrics,'Historical bias (uncalibrated)',analysis.bias);
        addMetric(metrics,'Last dataset close',fmt(analysis.price));
        addMetric(metrics,'RSI14 · computed',analysis.rsi.toFixed(1));
        addMetric(metrics,'ATR14 / close',analysis.atrPct.toFixed(2)+'%');
        addMetric(metrics,'4× confirmed bars',String(analysis.htfBars));
        addMetric(metrics,'Timeframe',analysis.frame);
        addMetric(metrics,'Latest source timestamp',new Date(analysis.latest*1000).toISOString().slice(0,16)+' UTC');
        addMetric(metrics,'Market feed','NOT CONNECTED');
        draw($('chart'),analysis.rows);
        $('summary').textContent=`${symbol.value} · ${origin}. ${analysis.trend}. 4×-bar context: ${analysis.higher}. None of these labels are verified trade signals.`;
        const val=$('validation');val.replaceChildren();const b=analysis.holdout;
        addLine(val,'Dataset division',`70% train / 30% holdout (${b.split}/${analysis.rows.length})`);
        addLine(val,'Training 1-bar agreement',b.train.accuracy===null?'Not available':b.train.accuracy.toFixed(1)+'% of '+b.train.count);
        addLine(val,'Holdout 1-bar agreement',b.test.accuracy===null?'Not available':b.test.accuracy.toFixed(1)+'% of '+b.test.count);
        addLine(val,'Holdout paper gross',b.test.grossBps.toFixed(1)+' bps summed');
        addLine(val,'Holdout paper after assumed friction',b.test.netBps.toFixed(1)+' bps summed');
        addLine(val,'Cost per hypothetical round trip',b.frictionBps+' bps');
        const lens=$('lenses');lens.replaceChildren();for(const [name,message] of analysis.lenses){const card=el('article','vt24-lens');card.append(el('strong','',name),el('p','',message));lens.append(card);}
        const warnings=$('warnings');warnings.replaceChildren();warnings.append(el('strong','','DATA & MODEL LIMITATIONS · '+origin));
        for(const item of analysis.warnings)warnings.append(el('p','',item));
        $('results').hidden=false;
      }catch(err){status('Analysis blocked: '+String(err.message).slice(0,240));}
    });
    $('ai').addEventListener('click',()=>{
      if(!lastAnalysis)return;
      const chat=doc.querySelector('.nav-btn[data-page="chat"]');if(chat)chat.click();
      const input=doc.getElementById('chatInput');if(!input)return;
      const a=lastAnalysis,b=a.holdout;
      input.value=`Please critically examine this OFFLINE historical research, not give a trading signal. ${symbol.value} ${a.frame}; data: ${origin}; bias: ${a.bias}; RSI ${a.rsi.toFixed(1)}, ATR ${a.atrPct.toFixed(2)}%, HTF ${a.higher}; next-bar holdout agreement ${b.test.accuracy.toFixed(1)}% (${b.test.count} comparisons), assumed total friction ${b.frictionBps}bps. Identify data limitations, counterarguments, overfitting and missing real-world information. No current/live data is supplied.`;
      input.focus();
    });
    $('lab').addEventListener('click',()=>{const nav=doc.querySelector('.nav-btn[data-page="research"]');if(nav)nav.click();});
  }
  doc.querySelectorAll('[data-vt24-market]').forEach(install);
})(typeof globalThis!=='undefined'?globalThis:this);
