'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const I=require('../public/assets/vt-terminal-indicators.js');
const rows=(n=300,trend=0)=>Array.from({length:n},(_,i)=>({timestamp:1700000000+60*i,open:100+trend*i,high:102+trend*i,low:98+trend*i,close:100+trend*i,volume:10+i}));
for(const d of I.catalog)test(`${d.id}: finite aligned studies, no mutations`,()=>{const data=rows(300,.1).map((r,i)=>{const wave=Math.sin(i/3)*2;return {...r,open:r.open+wave,high:r.high+wave,low:r.low+wave,close:r.close+wave};}),before=JSON.stringify(data),result=I.compute(data,d.id);assert(result.series.length>0);for(const line of result.series){assert.equal(line.values.length,data.length);assert(line.values.every(v=>v===null||Number.isFinite(v)));assert(line.values.some(v=>v!==null));}assert.equal(JSON.stringify(data),before);assert.equal(result.native_mt5_buffer_verified,false);});
test('40 studies preserve the 38 terminal studies plus existing VWAP and Fibonacci',()=>{assert.equal(I.catalog.length,40);assert.equal(new Set(I.catalog.map(x=>x.id)).size,40);assert(I.catalog.some(x=>x.id==='VWAP'));assert(I.catalog.some(x=>x.id==='Fibonacci'));});
test('SMA/EMA warmup and exact simple arithmetic',()=>{assert.deepEqual(I.ma([1,2,3,4],3),[null,null,2,3]);assert.deepEqual(I.ma([1,2,3,4],3,'EMA'),[null,null,2,3]);});
test('Constant series RSI = 50, positive trend RSI = 100',()=>{assert.equal(I.compute(rows(),'RSI').series[0].values.at(-1),50);assert.equal(I.compute(rows(300,1),'RSI').series[0].values.at(-1),100);});
test('Constant price MACD and StdDev = 0',()=>{for(const s of I.compute(rows(),'MACD').series)assert.equal(s.values.at(-1),0);assert.equal(I.compute(rows(),'Standard Deviation').series[0].values.at(-1),0);});
test('ATR constant range = 4',()=>assert.equal(I.compute(rows(),'ATR').series[0].values.at(-1),4));
test('Bollinger constant-series bands meet at the actual price',()=>{for(const s of I.compute(rows(),'Bollinger Bands').series)assert.equal(s.values.at(-1),100);});
test('Fractals do not confirm the last two bars',()=>{for(const s of I.compute(rows(),'Fractals').series)assert.deepEqual(s.values.slice(-2),[null,null]);});
test('Invalid configuration and numbers rejected',()=>{assert.throws(()=>I.compute(rows(),'RSI',{period:0}));assert.throws(()=>I.compute(rows(),'FRAMA',{period:15}));assert.throws(()=>I.compute([{open:1,high:2,low:0,close:NaN,volume:1}],'RSI'));assert.throws(()=>I.compute(rows(),'UNKNOWN'));});

test('Preserved window VWAP uses actual provider volume and leaves zero-volume values unavailable',()=>{const data=[{open:10,high:12,low:8,close:10,volume:2},{open:20,high:22,low:18,close:20,volume:1}];assert.deepEqual(I.compute(data,'VWAP').series[0].values,[10,40/3]);assert.deepEqual(I.compute(data.map(r=>({...r,volume:0})),'VWAP').series[0].values,[null,null]);});
test('Preserved window Fibonacci includes measurable 79% confluence without inventing prices',()=>{const data=[{open:10,high:20,low:0,close:10,volume:1},{open:12,high:15,low:5,close:12,volume:1}],line=I.compute(data,'Fibonacci').series.find(x=>x.name==='Window Fibonacci 0.79');assert.deepEqual(line.values,[15.8,15.8]);});
