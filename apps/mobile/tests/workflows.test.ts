import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {webcrypto} from 'node:crypto';
const native=vi.hoisted(()=>({native:false,secure:{configure:vi.fn(async()=>{}),save:vi.fn(async()=>{}),clear:vi.fn(async()=>{})},lifecycle:vi.fn(async()=>{}),enableNotifications:vi.fn(),notify:vi.fn()}));
vi.mock('../src/native',()=>native);
const data={state:{health:{emergency_engaged:false},account:{equity:123,currency:'USD'},paper:{positions:[]}},version:1,cursor:1,server_time:123};
const response=(value:any,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}}));
class Socket{onopen:any;onmessage:any;onclose:any;onerror:any;send(){}close(){}}
const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();};
const click=(selector:string)=>{const node=document.querySelector(selector)as HTMLButtonElement;expect(node).not.toBeNull();node.click();};
async function login(){(document.querySelector('#backend-origin')as HTMLInputElement).value='https://desktop.example';(document.querySelector('#login-password')as HTMLInputElement).value='fixture password';(document.querySelector('#login-totp')as HTMLInputElement).value='123456';document.querySelector('#login-form')!.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await flush();}
let handler:(url:string,options:any)=>Promise<Response>;
let fetcher:ReturnType<typeof vi.fn>;
beforeEach(async()=>{
 vi.resetModules();vi.clearAllMocks();vi.useFakeTimers();vi.stubGlobal('crypto',webcrypto);vi.stubGlobal('WebSocket',Socket);localStorage.clear();document.body.innerHTML='<div id="app"></div>';window.scrollTo=vi.fn();HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','');};
 window.Plotly={react:vi.fn(async(node:HTMLElement)=>node.classList.add('js-plotly-plot')),purge:vi.fn(),relayout:vi.fn()};
 handler=(url)=>url.endsWith('/auth/login')?response({token:'opaque-fixture-session',expires_at:Date.now()/1000+3600}):url.endsWith('/sync/snapshot')?response(data):response({});
 fetcher=vi.fn((url:any,options:any)=>handler(String(url),options));vi.stubGlobal('fetch',fetcher);
 await import('../src/main');
});
afterEach(()=>{vi.clearAllTimers();vi.useRealTimers();vi.unstubAllGlobals();document.body.innerHTML='';});
describe('actual mobile control workflows with isolated provider fixtures',()=>{
 it('login renders verified state and lock removes private views',async()=>{await login();expect(document.querySelector('#content')!.textContent).toContain('123');click('[data-page="more"]');click('[data-page="settings"]');click('[data-action="lock"]');expect(document.querySelector('#login-form')).not.toBeNull();expect(document.querySelector('#content')!.textContent).not.toContain('ACCOUNT EQUITY');});
 it('displays private HTTPS proxy errors without pretending login succeeded',async()=>{handler=()=>Promise.resolve(new Response('<html>wrong upstream</html>',{status:200}));await login();expect(document.querySelector('#login-error')!.textContent).toContain('non-JSON');expect(document.querySelector('#login-form')).not.toBeNull();});
 it('a delayed crypto request cannot replace a selected gold quote',async()=>{
  await login();const previous=handler;let finishQuote!:(value:Response)=>void,finishCandles!:(value:Response)=>void;
  handler=(url,options)=>url.includes('/markets/crypto/quote')?new Promise(resolve=>{finishQuote=resolve;}):url.includes('/markets/crypto/candles')?new Promise(resolve=>{finishCandles=resolve;}):url.includes('/markets/gold/quote')?response({price:2400,source:'Gold fixture'}):url.includes('/markets/gold/candles')?response({candles:[]}):previous(url,options);
  click('[data-page="markets"]');await flush();click('[data-market="gold"]');await flush();expect(document.querySelector('.quote-card')!.textContent).toContain('2,400');
  finishQuote(new Response(JSON.stringify({price:100,source:'Crypto fixture'})));finishCandles(new Response(JSON.stringify({candles:[]})));await flush();expect(document.querySelector('.quote-card')!.textContent).toContain('Gold fixture');expect(document.querySelector('.quote-card')!.textContent).not.toContain('Crypto fixture');
 });
 it('removes the old plotted instrument while the next instrument is loading',async()=>{
  await login();const previous=handler;handler=(url,options)=>url.includes('/markets/crypto/quote')?response({price:100,source:'Crypto fixture'}):url.includes('/markets/crypto/candles')?response({candles:[{timestamp:123,open:100,high:101,low:99,close:100}]}):url.includes('/markets/gold/')?new Promise(()=>{}):previous(url,options);
  click('[data-page="markets"]');await flush();expect(document.querySelector('#market-chart')!.classList.contains('js-plotly-plot')).toBe(true);click('[data-market="gold"]');await flush();expect(document.querySelector('#market-chart')!.classList.contains('js-plotly-plot')).toBe(false);expect(document.querySelector('#market-chart')!.textContent).toContain('No historical candles');
 });
 it('renders backend contract-aware simulated PnL without recomputing units on phone',async()=>{
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,state:{...data.state,paper:{positions:[{id:'p',entry:1,mark:1.01,units:1,entry_fee:2,unrealized_net_pnl:998,order:{symbol:'EURUSD',side:'buy',unit_size:100000}}]}}}):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="paper"]');expect(document.querySelector('#content')!.textContent).toContain('998');expect(document.querySelector('#content')!.textContent).not.toContain('-1.99');
 });
 it('does not invent study dates or progress for an unavailable journal',async()=>{
  await login();click('[data-page="research"]');await flush();expect(document.querySelector('#content')!.textContent).toContain('Verified start Not recorded');expect(document.querySelector('.progress')).toBeNull();
 });
 it('offline sign-out still clears the local session and explains unconfirmed server revocation',async()=>{
  await login();const previous=handler;handler=(url,options)=>url.endsWith('/auth/logout')?Promise.reject(new Error('fixture network loss')):previous(url,options);
  click('[data-page="more"]');click('[data-page="settings"]');click('[data-action="logout"]');const dialog=document.querySelector('#confirm-dialog')as HTMLDialogElement;dialog.returnValue='confirm';dialog.dispatchEvent(new Event('close'));await flush();
  expect(native.secure.clear).toHaveBeenCalledWith('https://desktop.example');expect(document.querySelector('#login-form')).not.toBeNull();expect(document.querySelector('#toast')!.textContent).toContain('Backend revocation could not be confirmed');
 });
 it('refreshes an active market but suspends requests while backgrounded',async()=>{
  await login();const previous=handler;handler=(url,options)=>url.includes('/markets/crypto/quote')?response({price:100,source:'Fixture'}):url.includes('/markets/crypto/candles')?response({candles:[]}):previous(url,options);
  click('[data-page="markets"]');await flush();const quotes=()=>fetcher.mock.calls.filter(([url])=>String(url).includes('/markets/crypto/quote')).length;expect(quotes()).toBe(1);
  await vi.advanceTimersByTimeAsync(30000);expect(quotes()).toBe(2);const lifecycle=native.lifecycle.mock.calls.at(-1)![0]as (value:boolean)=>void;lifecycle(false);await vi.advanceTimersByTimeAsync(60000);expect(quotes()).toBe(2);
 });

 it('maps position overlays through the sourced broker symbol without including other instruments',async()=>{
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,state:{...data.state,positions:[{symbol:'EURUSD',entry:1.1},{symbol:'GBPUSD',entry:1.3}]}}):url.includes('/markets/forex/quote')?response({symbol:'EUR_USD',provider_symbol:'EURUSD',price:1.1,source:'MT5 fixture'}):url.includes('/markets/forex/candles')?response({candles:[{timestamp:123,open:1.1,high:1.2,low:1,close:1.1}]}):previous(url,options);
  await login();click('[data-market="forex"]');await flush();const calls=vi.mocked(window.Plotly.react).mock.calls;const layout=calls.at(-1)![2]as any;expect(layout.shapes.map((shape:any)=>shape.y0)).toEqual([1.1]);
 });

});
