/* Local mathematical studies, never execution signals. No network or fake prices.
 * Warm-up values stay null. Native MT5 buffer/seed equivalence is not certified.
 * Reference definitions: https://www.metatrader5.com/en/terminal/help/indicators
 */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.VTIndicators=api;})(typeof globalThis!=='undefined'?globalThis:this,function(){'use strict';
 const finite=v=>typeof v==='number'&&Number.isFinite(v), mean=a=>a.reduce((s,v)=>s+v,0)/a.length;
 const validN=n=>{n=Number(n);if(!Number.isInteger(n)||n<2||n>500)throw Error('Period must be an integer from 2 to 500.');return n;};
 const map2=(a,b,fn)=>a.map((v,i)=>finite(v)&&finite(b[i])?fn(v,b[i],i):null);
 function rolling(a,n,fn=mean){n=validN(n);return a.map((_,i)=>{if(i<n-1)return null;const w=a.slice(i-n+1,i+1);return w.every(finite)?fn(w):null;});}
 function smooth(a,n,kind='EMA'){n=validN(n);let last=null,seed=[];const out=[];for(const v of a){if(!finite(v)){seed=[];last=null;out.push(null);continue;}if(last===null){seed.push(v);if(seed.length<n){out.push(null);continue;}last=mean(seed);}else{const k=kind==='SMMA'?1/n:2/(n+1);last+=k*(v-last);}out.push(last);}return out;}
 function ma(a,n,method='SMA'){if(method==='SMA')return rolling(a,n);if(method==='LWMA')return rolling(a,n,w=>w.reduce((s,v,i)=>s+v*(i+1),0)/(n*(n+1)/2));if(!['EMA','SMMA'].includes(method))throw Error('Unsupported moving-average method');return smooth(a,n,method);}
 const sd=(a,n)=>rolling(a,n,w=>{const m=mean(w);return Math.sqrt(mean(w.map(v=>(v-m)**2)));});
 const ratio=(a,b,scale=100)=>map2(a,b,(x,y)=>y===0?0:scale*x/y);
 const diff=a=>a.map((v,i)=>i&&finite(v)&&finite(a[i-1])?v-a[i-1]:null);
 const series=(name,values,more={})=>({name,values:values.map(v=>finite(v)?v:null),...more});
 const catalog=[
 ['VWAP','Window volume-weighted price','Trend',20],['Fibonacci','Window Fibonacci levels','Trend',20],
 ['AMA','Adaptive Moving Average','Trend',10],['ADX','Average Directional Movement','Trend',14],['ADX Wilder','ADX Wilder','Trend',14],['Bollinger Bands','Bollinger Bands','Trend',20],['DEMA','Double Exponential MA','Trend',14],['Envelopes','Envelopes','Trend',14],['FRAMA','Fractal Adaptive MA','Trend',16],['Ichimoku','Ichimoku Kinko Hyo','Trend',9],['Moving Average','Moving Average','Trend',20],['Parabolic SAR','Parabolic SAR','Trend',14],['Standard Deviation','Standard Deviation','Trend',20],['TEMA','Triple Exponential MA','Trend',14],['VIDYA','Variable Index Dynamic Average','Trend',14],
 ['ATR','Average True Range','Oscillators',14],['Bears Power','Bears Power','Oscillators',13],['Bulls Power','Bulls Power','Oscillators',13],['Chaikin','Chaikin Oscillator','Oscillators',10],['CCI','Commodity Channel Index','Oscillators',20],['DeMarker','DeMarker','Oscillators',14],['Force Index','Force Index','Oscillators',13],['MACD','MACD','Oscillators',12],['Momentum','Momentum','Oscillators',14],['OsMA','Moving Average of Oscillator','Oscillators',12],['RSI','Relative Strength Index','Oscillators',14],['RVI','Relative Vigor Index','Oscillators',10],['Stochastic','Stochastic Oscillator','Oscillators',5],['TRIX','Triple Exponential Average','Oscillators',14],['Williams %R','Williams Percent Range','Oscillators',14],
 ['A/D','Accumulation / Distribution','Volumes',14],['MFI','Money Flow Index','Volumes',14],['OBV','On Balance Volume','Volumes',14],['Volumes','Volumes','Volumes',14],
 ['Accelerator','Accelerator Oscillator','Bill Williams',5],['Alligator','Alligator','Bill Williams',13],['Awesome','Awesome Oscillator','Bill Williams',34],['Fractals','Fractals (confirmed)','Bill Williams',5],['Gator','Gator Oscillator','Bill Williams',13],['BW MFI','Market Facilitation Index','Bill Williams',14]
 ].map(([id,name,group,period])=>({id,name,group,period}));
 function compute(rows,id,params={}){
  if(!Array.isArray(rows))throw Error('Candle array required');
  const def=catalog.find(v=>v.id===id);if(!def)throw Error('Unknown indicator');
  const n=validN(params.period??def.period),method=params.method||'SMA';
  const o=rows.map(r=>+r.open),h=rows.map(r=>+r.high),l=rows.map(r=>+r.low),c=rows.map(r=>+r.close),v=rows.map(r=>+r.volume);
  if([o,h,l,c,v].some(a=>a.some(x=>!finite(x))))throw Error('Studies require finite provider OHLCV');
  const med=map2(h,l,(a,b)=>(a+b)/2),typ=c.map((x,i)=>(h[i]+l[i]+x)/3);
  const src={Close:c,Open:o,High:h,Low:l,Median:med,Typical:typ,Weighted:c.map((x,i)=>(h[i]+l[i]+2*x)/4)}[params.price||'Close'];
  if(!src)throw Error('Unknown applied price');
  const tr=c.map((x,i)=>i?Math.max(h[i]-l[i],Math.abs(h[i]-c[i-1]),Math.abs(l[i]-c[i-1])):h[i]-l[i]);
  const up=c.map((x,i)=>i?Math.max(x-c[i-1],0):null),down=c.map((x,i)=>i?Math.max(c[i-1]-x,0):null);
  const atr=smooth(tr,n,'SMMA'),pane=def.group!=='Trend'||['ADX','ADX Wilder','Standard Deviation'].includes(id);
  let result=[],levels=[];
  const add=(name,a,more={})=>result.push(series(name,a,more));
  const ad=()=>{let sum=0;return c.map((x,i)=>sum+=h[i]===l[i]?0:((2*x-l[i]-h[i])/(h[i]-l[i]))*v[i]);};
  const ao=()=>map2(ma(med,5),ma(med,34),(a,b)=>a-b);
  const macd=()=>{const slow=validN(params.slow??26),fast=validN(params.fast??n),signal=validN(params.signal??9);const main=map2(ma(src,fast,'EMA'),ma(src,slow,'EMA'),(a,b)=>a-b);return [main,ma(main,signal,'SMA')];};
  const midpoint=k=>map2(rolling(h,k,a=>Math.max(...a)),rolling(l,k,a=>Math.min(...a)),(a,b)=>(a+b)/2);
  switch(id){
   case 'VWAP':{let total=0,volume=0;add('Window VWAP (provider volume)',typ.map((price,i)=>{total+=price*v[i];volume+=v[i];return volume>0?total/volume:null;}));break;}
   case 'Fibonacci':{const low=Math.min(...l),high=Math.max(...h);for(const level of [0,.236,.382,.5,.618,.79,1,1.272,1.618])add('Window Fibonacci '+level,c.map(()=>low+(high-low)*level));break;}
   case 'Moving Average':add(method+' '+n,ma(src,n,method));break;
   case 'DEMA':case 'TEMA':{const a=ma(src,n,'EMA'),b=ma(a,n,'EMA'),d=ma(b,n,'EMA');add(id+' '+n,id==='DEMA'?map2(a,b,(x,y)=>2*x-y):a.map((x,i)=>finite(d[i])?3*x-3*b[i]+d[i]:null));break;}
   case 'Bollinger Bands':{const mid=ma(src,n),dev=sd(src,n),k=Number(params.deviation??2);if(!finite(k)||k<=0||k>10)throw Error('Deviation must be between 0 and 10');add('BB upper',map2(mid,dev,(a,b)=>a+k*b));add('BB '+n,mid);add('BB lower',map2(mid,dev,(a,b)=>a-k*b));break;}
   case 'Envelopes':{const m=ma(src,n,method),k=Number(params.deviation??.1)/100;add('Envelope upper',m.map(x=>finite(x)?x*(1+k):null));add('Envelope lower',m.map(x=>finite(x)?x*(1-k):null));break;}
   case 'Standard Deviation':add('StdDev '+n,sd(src,n));break;
   case 'ATR':add('ATR '+n,atr);break;
   case 'RSI':{const g=ma(up,n,'SMMA'),d=ma(down,n,'SMMA');add('RSI '+n,map2(g,d,(a,b)=>b===0?(a===0?50:100):100-100/(1+a/b)));levels=[30,70];break;}
   case 'Momentum':add('Momentum '+n,src.map((x,i)=>i<n?null:src[i-n]===0?null:100*x/src[i-n]));levels=[100];break;
   case 'MACD':case 'OsMA':{const [a,b]=macd();if(id==='MACD'){add('MACD',a,{kind:'bar'});add('Signal',b);}else add('OsMA',map2(a,b,(x,y)=>x-y),{kind:'bar'});levels=[0];break;}
   case 'Stochastic':{const hi=rolling(h,n,a=>Math.max(...a)),lo=rolling(l,n,a=>Math.min(...a));const k=c.map((x,i)=>finite(hi[i])?(hi[i]===lo[i]?50:100*(x-lo[i])/(hi[i]-lo[i])):null),a=ma(k,validN(params.slowing??3)),b=ma(a,validN(params.signal??3));add('%K',a);add('%D',b);levels=[20,80];break;}
   case 'Williams %R':{const hi=rolling(h,n,a=>Math.max(...a)),lo=rolling(l,n,a=>Math.min(...a));add('Williams %R '+n,c.map((x,i)=>finite(hi[i])?(hi[i]===lo[i]?0:-100*(hi[i]-x)/(hi[i]-lo[i])):null));levels=[-80,-20];break;}
   case 'CCI':{const avg=ma(typ,n),md=rolling(typ,n,w=>{const a=mean(w);return mean(w.map(x=>Math.abs(x-a)));});add('CCI '+n,typ.map((x,i)=>finite(md[i])?(md[i]===0?0:(x-avg[i])/(.015*md[i])):null));levels=[-100,100];break;}
   case 'Bulls Power':case 'Bears Power':{const e=ma(c,n,'EMA');add(id,map2(id==='Bulls Power'?h:l,e,(a,b)=>a-b),{kind:'bar'});levels=[0];break;}
   case 'Force Index':add('Force '+n,ma(c.map((x,i)=>i?(x-c[i-1])*v[i]:null),n,'EMA'));levels=[0];break;
   case 'DeMarker':{const a=ma(h.map((x,i)=>i?Math.max(0,x-h[i-1]):null),n),b=ma(l.map((x,i)=>i?Math.max(0,l[i-1]-x):null),n);add('DeMarker '+n,map2(a,b,(x,y)=>x+y===0?.5:x/(x+y)));levels=[.3,.7];break;}
   case 'OBV':{let sum=0;add('OBV',c.map((x,i)=>sum+=i?Math.sign(x-c[i-1])*v[i]:v[i]));break;}
   case 'A/D':add('A/D',ad());break;
   case 'Volumes':add('Provider volume',v,{kind:'bar'});break;
   case 'MFI':{const pos=typ.map((x,i)=>i?(x>typ[i-1]?x*v[i]:0):null),neg=typ.map((x,i)=>i?(x<typ[i-1]?x*v[i]:0):null),sum=a=>a.reduce((s,x)=>s+x,0);add('MFI '+n,map2(rolling(pos,n,sum),rolling(neg,n,sum),(a,b)=>b===0?(a===0?50:100):100-100/(1+a/b)));levels=[20,80];break;}
   case 'Chaikin':{const a=ad();add('Chaikin',map2(ma(a,3,'EMA'),ma(a,n,'EMA'),(x,y)=>x-y));levels=[0];break;}
   case 'Awesome':add('Awesome',ao(),{kind:'bar'});levels=[0];break;
   case 'Accelerator':{const a=ao();add('Accelerator',map2(a,ma(a,5),(x,y)=>x-y),{kind:'bar'});levels=[0];break;}
   case 'BW MFI':add('BW MFI',v.map((x,i)=>x>0?(h[i]-l[i])/x:null),{kind:'bar'});break;
   case 'Fractals':add('Confirmed high fractal',h.map((x,i)=>i>=2&&i<h.length-2&&x>h[i-1]&&x>h[i-2]&&x>h[i+1]&&x>h[i+2]?x:null),{kind:'markers',symbol:'triangle-up'});add('Confirmed low fractal',l.map((x,i)=>i>=2&&i<l.length-2&&x<l[i-1]&&x<l[i-2]&&x<l[i+1]&&x<l[i+2]?x:null),{kind:'markers',symbol:'triangle-down'});break;
   case 'Alligator':case 'Gator':{const jaw=ma(med,13,'SMMA'),teeth=ma(med,8,'SMMA'),lips=ma(med,5,'SMMA');if(id==='Alligator'){add('Jaws',jaw,{shift:8});add('Teeth',teeth,{shift:5});add('Lips',lips,{shift:3});}else{const shift=(a,n)=>a.map((_,i)=>i<n?null:a[i-n]);add('Gator upper',map2(shift(jaw,8),shift(teeth,5),(a,b)=>Math.abs(a-b)),{kind:'bar'});add('Gator lower',map2(shift(teeth,5),shift(lips,3),(a,b)=>-Math.abs(a-b)),{kind:'bar'});}break;}
   case 'Ichimoku':{const ten=midpoint(n),k=validN(params.slow??26),kij=midpoint(k);add('Tenkan',ten);add('Kijun',kij);add('Senkou A',map2(ten,kij,(a,b)=>(a+b)/2),{shift:k});add('Senkou B',midpoint(validN(params.long??52)),{shift:k});add('Chikou',c,{shift:-k});break;}
   case 'TRIX':{const a=ma(ma(ma(src,n,'EMA'),n,'EMA'),n,'EMA');add('TRIX '+n,a.map((x,i)=>i&&finite(x)&&finite(a[i-1])&&a[i-1]!==0?100*(x-a[i-1])/a[i-1]:null));levels=[0];break;}
   case 'RVI':{const weighted=a=>a.map((_,i)=>i<3?null:(a[i]+2*a[i-1]+2*a[i-2]+a[i-3])/6),num=ma(weighted(map2(c,o,(a,b)=>a-b)),n),den=ma(weighted(map2(h,l,(a,b)=>a-b)),n),a=ratio(num,den,1);add('RVI',a);add('RVI signal',a.map((_,i)=>i<3||a.slice(i-3,i+1).some(x=>!finite(x))?null:(a[i]+2*a[i-1]+2*a[i-2]+a[i-3])/6));levels=[0];break;}
   case 'ADX':case 'ADX Wilder':{const kind=id==='ADX Wilder'?'SMMA':'EMA';const plus=h.map((x,i)=>!i?null:(x-h[i-1]>l[i-1]-l[i]?Math.max(0,x-h[i-1]):0)),minus=l.map((x,i)=>!i?null:(l[i-1]-x>h[i]-h[i-1]?Math.max(0,l[i-1]-x):0));const t=ma(tr,n,kind),p=ratio(ma(plus,n,kind),t),m=ratio(ma(minus,n,kind),t),dx=map2(p,m,(a,b)=>a+b===0?0:100*Math.abs(a-b)/(a+b));add(id+' '+n,ma(dx,n,kind));add('+DI',p);add('-DI',m);levels=[25];break;}
   case 'VIDYA':{const gains=rolling(up,n,a=>a.reduce((s,x)=>s+x,0)),loss=rolling(down,n,a=>a.reduce((s,x)=>s+x,0));let last=null;add('VIDYA '+n,src.map((x,i)=>{if(!finite(gains[i]))return null;const g=gains[i],d=loss[i],k=(g+d===0?0:Math.abs((g-d)/(g+d)))*2/(n+1);last=last===null?mean(src.slice(i-n+1,i+1)):k*x+(1-k)*last;return last;}));break;}
   case 'AMA':{let last=null;add('AMA '+n,src.map((x,i)=>{if(i<n)return null;const change=Math.abs(x-src[i-n]);let noise=0;for(let j=i-n+1;j<=i;j++)noise+=Math.abs(src[j]-src[j-1]);const sc=((noise?change/noise:0)*(2/3-2/31)+2/31)**2;last=last===null?mean(src.slice(i-n,i)):last;return last+=sc*(x-last);}));break;}
   case 'FRAMA':{if(n%2)throw Error('FRAMA requires an even period');let last=null;const half=n/2;add('FRAMA '+n,src.map((x,i)=>{if(i<n-1)return null;const range=(a,b)=>Math.max(...h.slice(a,b))-Math.min(...l.slice(a,b));const n1=range(i-n+1,i-half+1)/half,n2=range(i-half+1,i+1)/half,n3=range(i-n+1,i+1)/n;const dim=n3>0&&n1+n2>0?(Math.log(n1+n2)-Math.log(n3))/Math.log(2):1,alpha=Math.max(.01,Math.min(1,Math.exp(-4.6*(dim-1))));last=last===null?mean(src.slice(i-n+1,i+1)):alpha*x+(1-alpha)*last;return last;}));break;}
   case 'Parabolic SAR':{const step=Number(params.step??.02),maximum=Number(params.maximum??.2);if(!(step>0&&maximum>=step&&maximum<=1))throw Error('Invalid SAR acceleration');let rising=c.length>1?c[1]>=c[0]:true,ep=rising?h[0]:l[0],sar=rising?l[0]:h[0],af=step;const a=c.map((_,i)=>{if(!i)return null;sar+=af*(ep-sar);if(rising){sar=Math.min(sar,l[i-1],i>1?l[i-2]:l[i-1]);if(l[i]<sar){rising=false;sar=ep;ep=l[i];af=step;}else if(h[i]>ep){ep=h[i];af=Math.min(maximum,af+step);}}else{sar=Math.max(sar,h[i-1],i>1?h[i-2]:h[i-1]);if(h[i]>sar){rising=true;sar=ep;ep=h[i];af=step;}else if(l[i]<ep){ep=l[i];af=Math.min(maximum,af+step);}}return sar;});add('Parabolic SAR',a,{kind:'markers',symbol:'circle'});break;}
   default:throw Error('Indicator is not implemented');
  }
  return {id,name:def.name,period:n,pane:!['Fractals','Alligator'].includes(id)&&pane,series:result,levels,parameters:{...params,period:n},source:'local_formula',native_mt5_buffer_verified:false};
 }
 return Object.freeze({catalog,compute,ma,rolling,smooth});
});
