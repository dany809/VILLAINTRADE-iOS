import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {webcrypto} from 'node:crypto';
const native=vi.hoisted(()=>({native:false,secure:{configure:vi.fn(async()=>{}),save:vi.fn(async()=>{}),clear:vi.fn(async()=>{})},lifecycle:vi.fn(async()=>{}),enableNotifications:vi.fn(),notify:vi.fn()}));
vi.mock('../src/native',()=>native);
const data={state:{health:{emergency_engaged:false},account:{equity:123,currency:'USD'}},version:1,cursor:1,server_time:123};
const response=(value:any,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}}));
class Socket{onopen:any;onmessage:any;onclose:any;onerror:any;send(){}close(){}}
const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();};
const click=(selector:string)=>{const node=document.querySelector(selector)as HTMLButtonElement;expect(node).not.toBeNull();node.click();};
async function login(){(document.querySelector('#backend-origin')as HTMLInputElement).value='https://desktop.example';(document.querySelector('#login-password')as HTMLInputElement).value='fixture password';(document.querySelector('#login-totp')as HTMLInputElement).value='123456';document.querySelector('#login-form')!.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await flush();}
let handler:(url:string,options:any)=>Promise<Response>;
let fetcher:ReturnType<typeof vi.fn>;
beforeEach(async()=>{
 vi.resetModules();vi.clearAllMocks();vi.useFakeTimers();vi.stubGlobal('crypto',webcrypto);vi.stubGlobal('WebSocket',Socket);localStorage.clear();document.body.innerHTML='<div id="app"></div>';window.scrollTo=vi.fn();HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','');};HTMLDialogElement.prototype.close=function(){this.removeAttribute('open');this.dispatchEvent(new Event('close'));};
 window.Plotly={react:vi.fn(async(node:HTMLElement)=>node.classList.add('js-plotly-plot')),purge:vi.fn(),relayout:vi.fn()};
 handler=(url)=>url.endsWith('/auth/login')?response({token:'opaque-fixture-session',expires_at:Date.now()/1000+3600}):url.endsWith('/sync/snapshot')?response(data):response({});
 fetcher=vi.fn((url:any,options:any)=>handler(String(url),options));vi.stubGlobal('fetch',fetcher);
 await import('../src/main');
});
afterEach(()=>{vi.clearAllTimers();vi.useRealTimers();vi.unstubAllGlobals();document.body.innerHTML='';});
describe('actual mobile control workflows with isolated provider fixtures',()=>{
 it('keeps the six specialists and council composer in the same workspace',async()=>{
  await login();click('[data-page="agents"]');
  expect(document.querySelectorAll('.agent-card')).toHaveLength(6);
  expect(document.querySelector('#chat-form')).not.toBeNull();
  click('[data-action="audit"]');expect(document.querySelector('#content')!.textContent).toContain('Technical audit');
  expect(document.querySelectorAll('.agent-card')).toHaveLength(6);
  click('[data-page="more"]');click('[data-page="warroom"]');
  expect(document.querySelector('#app')!.getAttribute('data-page')).toBe('agents');
  expect(document.querySelector('.bottom-nav [data-page="agents"]')!.getAttribute('aria-current')).toBe('page');
  expect(document.querySelector('#chat-form')).not.toBeNull();
 });
 it('routes an individual specialist conversation through the existing authenticated command',async()=>{
  Element.prototype.scrollIntoView=vi.fn();
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/commands')?response({version:2,result:{recorded:true}}):previous(url,options);
  await login();click('[data-page="agents"]');click('[data-agent="2"]');click('[data-action="talk-agent"]');
  expect((document.querySelector('#chat-agent')as HTMLSelectElement).value).toBe('Charlie');
  expect(document.activeElement?.id).toBe('chat-message');
  (document.querySelector('#chat-message')as HTMLTextAreaElement).value='Isolated research question';
  document.querySelector('#chat-form')!.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await flush();
  const findCommand=()=>fetcher.mock.calls.find(([url,options])=>String(url).endsWith('/commands')&&String(options.body).includes('warroom.message'));
  await vi.waitFor(()=>expect(findCommand()).toBeDefined());await flush();
  const command=findCommand();
  expect(command).toBeDefined();
  expect(JSON.parse(command![1].body)).toMatchObject({operation:'warroom.message',payload:{agent:'Charlie',message:'Isolated research question'}});
 });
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
 it('uses verified broker performance and hides legacy simulation data without relabeling it',async()=>{
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,state:{...data.state,performance:{realized_net_pnl:17.25,verified_realized_events:2,message:'Verified provider window'},positions:[{symbol:'EURUSD',entry:1.1,profit:4.2}],paper:{balance:998888,statistics:{realized_net_pnl:777777},positions:[{id:'p',entry:1,mark:1.01,unrealized_net_pnl:666666,order:{symbol:'LEGACY_FIXTURE'}}]}}}):previous(url,options);
  await login();click('[data-page="more"]');expect(document.querySelector('[data-page="paper"]')).toBeNull();click('[data-page="performance"]');expect(document.querySelector('#content')!.textContent).toContain('17.25');expect(document.querySelector('#content')!.textContent).toContain('Verified provider window');expect(document.body.textContent).not.toMatch(/777777|666666|998888|LEGACY_FIXTURE/);expect(document.querySelector('[data-scope="paper"]')).toBeNull();
  click('[data-page="more"]');click('[data-page="account"]');expect(document.querySelector('#content')!.textContent).toContain('EURUSD');expect(document.querySelector('#content')!.textContent).not.toContain('LEGACY_FIXTURE');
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

 it('opens the seventh Scout workspace without changing the six specialists, and withholds incomplete votes',async()=>{
  const now=Date.now()/1000,signal={id:'a'.repeat(32),mode:'LIVE_RESEARCH',execution_authorized:false,market:'forex',symbol:'EURUSD.fixture',timeframe:'5m',side:'buy',entry:1.1,stop:1.09,target:1.12,created_at:now-1,expires_at:now+30,status:'active',approval_count:7,required_approvals:7,reason:'Isolated seven-agent fixture',provider:'FIXTURE',votes:Array.from({length:7},(_,i)=>({agent_id:i+1,approved:true,decision:'approve',model_generated:true,reason:'Fixture evidence',name:'Specialist '+i,evidence_keys:['strategy']}))};
  const previous=handler;handler=(url,options)=>url.includes('/signals/state')?response({scout:{status:'paused',enabled:false},coverage:{eligible:50,scanned:8,blocked:7},signals:[signal,{...signal,id:'b'.repeat(32),votes:signal.votes.slice(0,6)}],total:2}):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="signals"]');await flush();
  expect(document.querySelector('#content')!.textContent).toContain('Signal Scout');expect(document.querySelectorAll('[data-signal-chart]')).toHaveLength(1);expect(document.querySelector('#content')!.textContent).toContain('invalid signal record');expect(document.querySelector('.bottom-nav [data-page="more"]')!.getAttribute('aria-current')).toBe('page');
  const search=document.querySelector('#signal-search')as HTMLInputElement;search.value='no match';search.dispatchEvent(new Event('input',{bubbles:true}));expect(document.querySelectorAll('[data-signal-chart]')).toHaveLength(0);expect(document.querySelector('#signal-search')).toBe(search);
  click('[data-page="agents"]');expect(document.querySelectorAll('.agent-card')).toHaveLength(6);
 });
 it('spectates exact signal instrument and immutable levels; late older selection cannot replace it',async()=>{
  vi.spyOn(document,'hidden','get').mockReturnValue(false);
  const now=Date.now()/1000,votes=Array.from({length:7},(_,i)=>({agent_id:i+1,approved:true,decision:'approve',model_generated:true,reason:'Fixture',evidence_keys:['strategy']}));
  const first={id:'a'.repeat(32),mode:'LIVE_RESEARCH',execution_authorized:false,provider:'FIXTURE',reason:'Isolated seven-agent fixture',market:'forex',symbol:'EURUSD.fixture',timeframe:'5m',side:'buy',entry:1.1,stop:1.09,target:1.12,created_at:now-1,expires_at:now+20,status:'active',approval_count:7,required_approvals:7,votes};
  const last={...first,id:'b'.repeat(32),market:'stocks',symbol:'#Intel.fixture',timeframe:'15m',entry:100,stop:95,target:110};let finishFirst!:(r:Response)=>void;
  const previous=handler;handler=(url,options)=>url.includes('/signals/state')?response({scout:{status:'paused'},signals:[first,last],total:2}):url.endsWith('/signals/'+first.id)?new Promise(resolve=>{finishFirst=resolve;}):url.endsWith('/signals/'+last.id)?response(last):url.includes('/markets/stocks/quote')?response({price:100,source:'STOCK FIXTURE'}):url.includes('/markets/stocks/candles')?response({candles:[{timestamp:now-900,open:100,high:101,low:99,close:100}]}):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="signals"]');await flush();click('[data-signal-chart="'+first.id+'"]');await flush();click('[data-signal-chart="'+last.id+'"]');await flush();
  expect((document.querySelector('#market-symbol')as HTMLInputElement).value).toBe('#Intel.fixture');expect((document.querySelector('#timeframe')as HTMLSelectElement).value).toBe('15m');
  const layout=vi.mocked(window.Plotly.react).mock.calls.at(-1)![2] as any;expect(layout.shapes.map((shape:any)=>shape.y0)).toEqual([100,95,110]);expect(layout.shapes.every((shape:any)=>shape.editable===false)).toBe(true);expect(layout.yaxis.range[0]).toBeLessThan(95);expect(layout.yaxis.range[1]).toBeGreaterThan(110);
  finishFirst(new Response(JSON.stringify(first)));await flush();expect((document.querySelector('#market-symbol')as HTMLInputElement).value).toBe('#Intel.fixture');
  await vi.advanceTimersByTimeAsync(21000);expect(document.querySelector('.signal-chart-notice')!.textContent).toContain('EXPIRED');expect((vi.mocked(window.Plotly.react).mock.calls.at(-1)![2]as any).annotations[0].text).toContain('Historical');
  click('[data-action="signal-clear"]');await flush();expect((vi.mocked(window.Plotly.react).mock.calls.at(-1)![2]as any).shapes).toEqual([]);
 });
 it('polls Signals only while visible and foregrounded, and clears delayed private history on lock',async()=>{
  vi.spyOn(document,'hidden','get').mockReturnValue(false);
  const previous=handler;handler=(url,options)=>url.includes('/signals/state')?response({scout:{status:'paused'},signals:[],total:0}):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="signals"]');await flush();const requests=()=>fetcher.mock.calls.filter(([url])=>String(url).includes('/signals/state')).length;expect(requests()).toBe(1);
  await vi.advanceTimersByTimeAsync(5000);expect(requests()).toBe(2);click('[data-page="more"]');await vi.advanceTimersByTimeAsync(10000);expect(requests()).toBe(2);
  click('[data-page="signals"]');await flush();const before=requests(),life=native.lifecycle.mock.calls.at(-1)![0]as (active:boolean)=>void;life(false);await vi.advanceTimersByTimeAsync(10000);expect(requests()).toBe(before);life(true);await flush();
  let finish!:(r:Response)=>void;handler=(url,options)=>url.includes('/signals/state')?new Promise(resolve=>{finish=resolve;}):previous(url,options);
  click('[data-action="signals-refresh"]');await flush();click('[data-page="more"]');click('[data-page="settings"]');click('[data-action="lock"]');finish(new Response(JSON.stringify({signals:[],scout:{status:'PRIVATE_FIXTURE'}})));await flush();expect(document.querySelector('#login-form')).not.toBeNull();expect(document.body.textContent).not.toContain('PRIVATE_FIXTURE');
 });
 it('routes Scout controls through authenticated idempotent commands, never a trading endpoint',async()=>{
  const previous=handler;handler=(url,options)=>url.includes('/signals/state')?response({scout:{status:'paused',enabled:false},signals:[],total:0}):url.endsWith('/sync/commands')?response({version:2,result:{accepted:true}}):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="signals"]');await flush();click('[data-action="signals-scan"]');
  const findCommand=()=>fetcher.mock.calls.find(([url,options])=>String(url).endsWith('/commands')&&String(options.body).includes('signals.scan'));
  await vi.waitFor(()=>expect(findCommand()).toBeDefined());await flush();expect(JSON.parse(findCommand()![1].body)).toMatchObject({operation:'signals.scan',payload:{}});expect(fetcher.mock.calls.some(([url])=>String(url).includes('/proposals/')||String(url).includes('/paper/positions'))).toBe(false);
 });

 it('keeps scoped diagnostics expanded and focused across a changed Signals snapshot',async()=>{
  const candidate={scope:'candidate',symbol:'#ALGOUSDr',market:'crypto',code:'PROVIDER_DATA_INVALID',validation_reason:'timestamp_invalid',detail:'Fixture instrument timestamp unavailable',checked_at:100};
  let snapshot:any={scout:{status:'scanning',enabled:true,running:true,last_candidate:candidate,current:{market:'stocks',symbol:'#OTHER',timeframe:'5m'}},signals:[],total:0,diagnostics:[candidate,candidate],coverage:{eligible:10}};
  const previous=handler;handler=(url,options)=>url.includes('/signals/state')?response(snapshot):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="signals"]');await flush();
  expect(document.querySelector('.signal-health')!.classList.contains('error')).toBe(false);expect(document.querySelector('.signal-current')!.textContent).toContain('#OTHER');
  const disclosure=document.querySelector('.signal-diagnostics')!;disclosure.setAttribute('open','');const details=document.querySelector('.signal-diagnostic details')!;details.setAttribute('open','');const focus=details.querySelector('summary')as HTMLElement;focus.focus();const id=focus.id;
  snapshot={...snapshot,coverage:{eligible:11},diagnostics:[candidate,candidate,{...candidate,symbol:'#AIB',checked_at:101}]};click('[data-action="signals-refresh"]');await flush();
  expect(document.querySelectorAll('.signal-diagnostic')).toHaveLength(2);expect(document.querySelector('.signal-diagnostics')!.hasAttribute('open')).toBe(true);expect(document.getElementById(id)!.parentElement!.hasAttribute('open')).toBe(true);expect(document.activeElement?.id).toBe(id);expect(document.querySelectorAll('[data-signal-chart]')).toHaveLength(0);
 });

 it('shows a desktop live session and sends only an authenticated idempotent stop after confirmation',async()=>{
  let stopped=false;const now=Date.now()/1000,previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,version:stopped?2:1,server_time:now,state:{...data.state,live:{mode:'LIVE',active:!stopped,expires_at:now+300,reason:stopped?'Stopped by operator':'Desktop authorization verified',blockers:[],requires_fresh_auth:true}}}):url.endsWith('/sync/commands')?(stopped=true,response({version:2,result:{active:false}})):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="account"]');expect(document.querySelector('#content')!.textContent).toContain('Desktop authorization active');expect(document.querySelector('[data-action="live-start"]')).toBeNull();
  click('[data-action="live-stop"]');const dialog=document.querySelector('#confirm-dialog')as HTMLDialogElement;expect(dialog.textContent).toContain('Existing broker positions remain open');dialog.returnValue='confirm';dialog.dispatchEvent(new Event('close'));await vi.waitFor(()=>expect(stopped).toBe(true));await flush();
  const command=fetcher.mock.calls.find(([url])=>String(url).endsWith('/commands'))!;expect(JSON.parse(command[1].body)).toMatchObject({operation:'live.stop',payload:{}});expect(command[1].headers['Idempotency-Key']).toBeTruthy();expect(document.querySelector('#content')!.textContent).toContain('Live session stopped');expect(fetcher.mock.calls.some(([url,options])=>String(url).includes('/orders')||String(options?.body).includes('live.start')||String(options?.body).includes('paper.'))).toBe(false);
 });
 it('cancelling live stop does not change authorization or issue a command',async()=>{
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,state:{...data.state,live:{mode:'LIVE',active:true,expires_at:Date.now()/1000+300,blockers:[]}}}):previous(url,options);
  await login();click('[data-page="more"]');click('[data-page="account"]');click('[data-action="live-stop"]');const dialog=document.querySelector('#confirm-dialog')as HTMLDialogElement;dialog.returnValue='cancel';dialog.dispatchEvent(new Event('close'));await flush();expect(fetcher.mock.calls.some(([url])=>String(url).endsWith('/commands'))).toBe(false);
 });
 it('removes archived simulation notifications and overlays while preserving real provider positions',async()=>{
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,state:{...data.state,positions:[{symbol:'EURUSD',entry:1.1}],paper:{positions:[{entry:55,order:{symbol:'EURUSD'}}]},warroom:[{kind:'paper_order_recorded',payload:{message:'LEGACY_SIMULATED_RESULT'}}]}}):url.includes('/notifications')?response({items:[{kind:'paper_order_recorded',payload:{message:'LEGACY_SIMULATED_RESULT'}},{kind:'account_connected',payload:{message:'Verified account event'}}],preferences:{paper:true}}):url.includes('/markets/forex/quote')?response({symbol:'EUR_USD',provider_symbol:'EURUSD',price:1.1,source:'MT5 fixture'}):url.includes('/markets/forex/candles')?response({candles:[{timestamp:123,open:1.1,high:1.2,low:1,close:1.1}]}):previous(url,options);
  await login();click('[data-market="forex"]');await flush();expect((vi.mocked(window.Plotly.react).mock.calls.at(-1)![2]as any).shapes.map((x:any)=>x.y0)).toEqual([1.1]);click('[data-page="more"]');click('[data-page="notifications"]');await flush();expect(document.querySelector('input[name="paper"]')).toBeNull();expect(document.body.textContent).not.toContain('LEGACY_SIMULATED_RESULT');expect(document.body.textContent).toContain('Verified account event');
 });
 it('preserves exact selected council subject, exposes busy response and removes private Why dialog on lock',async()=>{
  const previous=handler;handler=(url,options)=>url.endsWith('/sync/snapshot')?response({...data,state:{...data.state,health:{provider_configured:true},warroom:[{kind:'council_started',payload:{run_id:'ARCHIVED_COUNCIL_RUN',mode:'analysis'}},{kind:'agent_message',payload:{message_kind:'council_projection',council_run_id:'ARCHIVED_COUNCIL_RUN',model_generated:true,message:'ARCHIVED_COUNCIL_PROJECTION'}},{kind:'council_result',payload:{run_id:'ARCHIVED_COUNCIL_RUN',scope:'paper',mode:'analysis',model_generated:true,reason:'ARCHIVED_COUNCIL_RESULT'}},{kind:'council_result',payload:{run_id:'fixture-run',model_generated:false,status:'unavailable',reason:'Provider quota exhausted',asset:{symbol:'EURUSD'}}}]}}):url.endsWith('/sync/commands')?response({version:2,result:{stored:true,discussion_queued:false}}):url.includes('/council/decisions/')?response({result:{reason:'PRIVATE_EVIDENCE_FIXTURE'}}):previous(url,options);
  await login();click('[data-market="forex"]');await flush();click('[data-page="agents"]');expect(document.body.textContent).toContain('Provider quota exhausted');expect(document.body.textContent).not.toContain('ARCHIVED_COUNCIL_');click('[data-council-run="fixture-run"]');await flush();expect(document.querySelector('dialog.observations-dialog')!.textContent).toContain('PRIVATE_EVIDENCE_FIXTURE');(document.querySelector('dialog.observations-dialog button')as HTMLButtonElement).click();
  (document.querySelector('#chat-message')as HTMLTextAreaElement).value='What about this instrument?';document.querySelector('#chat-form')!.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));await vi.waitFor(()=>expect(fetcher.mock.calls.some(([url])=>String(url).endsWith('/commands'))).toBe(true));await flush();const command=fetcher.mock.calls.find(([url])=>String(url).endsWith('/commands'))!;expect(JSON.parse(command[1].body).payload).toMatchObject({market:'forex',symbol:'EUR_USD'});expect(document.querySelector('#toast')!.textContent).toContain('council is busy');
  click('[data-council-run="fixture-run"]');await flush();click('[data-page="more"]');click('[data-page="settings"]');click('[data-action="lock"]');expect(document.querySelector('dialog.observations-dialog')).toBeNull();expect(document.body.textContent).not.toContain('PRIVATE_EVIDENCE_FIXTURE');
 });

});
