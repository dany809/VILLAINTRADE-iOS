/* Unified desktop controller. Financial displays use backend/provider values only. */
(()=>{'use strict';
const $=id=>document.getElementById(id), BASE='/api/final';
const names=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'], colors=['#ff6c4c','#ffb573','#d4acff','#ff5984','#81b5ff','#92e6c6'];
const roles=['Market Intelligence','Strategy Analyst','Quantitative Researcher','Risk Commander','Consensus Engine','System Commander'];
const descriptions=['Analyzes verified pricing, liquidity, volatility, volume, spread, and market timestamps.','Evaluates the configured nine-step liquidity-sweep sequence using measurable technical rules.','Checks historical sample coverage, statistical uncertainty, costs, and out-of-sample research.','Challenges position sizing, stop distance, exposure, available margin, and execution risk.','Combines council findings, records conflicts, and requires unanimous evidence before a proposal.','Supervises system health, stale data, failures, agent coordination, and the audit record.'];
let token=sessionStorage.getItem('vt_session')||'', state={}, setupNeeded=false, selectedAgent=0, selectedMarket='crypto', currentPage='command', approvalId=null, lastCandles=[], toastTimer, refreshing=false, chartQuote=null, sessionTwoFactor=false, marketLoading=false;
const desktop=window.villaintradeDesktop;
let rememberedAvailable=false, marketGeneration=0, sessionGeneration=0, researchChart=null, brokerClockDirty=false;
let signalChartIntent=0,pendingSignalChart=null;
let marketController=null, warroomGeneration=0, warroomPending=false, brokerClockGeneration=0, accountGeneration=0;
const apiRequests=new Set();
let renderedViews=new WeakMap();
const pagedViews=new Map(),VIEW_PAGE_SIZE=50;
// Cache only rendered sections, never API results. Retain live DOM controls on
// unchanged polls; any external clear, auth boundary or changed payload rebuilds.
function clearRenderedViews(){renderedViews=new WeakMap();pagedViews.clear();document.querySelectorAll('.workspace-pager').forEach(pager=>{pager.hidden=true;pager.replaceChildren();});}
function renderView(id,value,render,key='view'){
 const root=typeof id==='string'?$(id):id,signature=JSON.stringify(value);
 let entries=renderedViews.get(root);if(!entries){entries=new Map();renderedViews.set(root,entries);}
 const prior=entries.get(key),children=root.childNodes;
 if(prior&&prior.signature===signature&&root.isConnected&&children.length===prior.nodes.length&&prior.nodes.every((child,index)=>child===children[index]))return false;
 render(root);entries.set(key,{signature,nodes:[...root.childNodes]});return true;
}
// Pagination changes only the visible slice. Full fetched records stay in state
// for comparison and accounting; no journal, research or configuration is edited.
function pageRows(id,rows,label,rerender,scope=''){
 let view=pagedViews.get(id);
 if(!view){
  let bar=$(id+'-pager');if(!bar){bar=node('nav','actions workspace-pager');bar.id=id+'-pager';$(id).before(bar);}
  bar.replaceChildren();bar.setAttribute('aria-label',label+' pages');
  const previous=node('button','button','Previous'),select=node('select'),next=node('button','button','Next'),summary=node('span','field-help');
  previous.type=next.type='button';previous.setAttribute('aria-label','Previous '+label+' page');next.setAttribute('aria-label','Next '+label+' page');select.setAttribute('aria-label',label+' page');select.setAttribute('aria-controls',id);summary.id=id+'-page-summary';summary.setAttribute('role','status');
  bar.append(previous,select,next,summary);view={bar,previous,select,next,page:0,scope,rerender,pages:1};pagedViews.set(id,view);
  const move=page=>{view.page=Math.max(0,Math.min(view.pages-1,page));view.rerender();};previous.onclick=()=>move(view.page-1);next.onclick=()=>move(view.page+1);select.onchange=()=>move(Number(select.value));
 }
 if(view.scope!==scope){view.scope=scope;view.page=0;}
 view.rerender=rerender;view.pages=Math.max(1,Math.ceil(rows.length/VIEW_PAGE_SIZE));view.page=Math.min(view.page,view.pages-1);view.bar.hidden=rows.length<=VIEW_PAGE_SIZE;
 renderView(view.select,view.pages,select=>{select.replaceChildren();for(let page=0;page<view.pages;page++)select.add(new Option('Page '+(page+1)+' of '+view.pages,String(page)));});
 view.select.value=String(view.page);view.previous.disabled=view.page===0;view.next.disabled=view.page===view.pages-1;
 const start=view.page*VIEW_PAGE_SIZE,end=Math.min(rows.length,start+VIEW_PAGE_SIZE);text(id+'-page-summary',rows.length?(start+1)+'–'+end+' of '+rows.length+' loaded records':'No loaded records');
 return rows.slice(start,end);
}
const walletControl=window.VT_WALLET?.create({api,refresh,toast,getState:()=>state});
const signalsControl=window.VT_SIGNALS?.create({api,toast,openChart:openSignalChart,isActive:()=>Boolean(token)&&currentPage==='signals',isAuthenticated:()=>Boolean(token)});
const symbols={crypto:'SOLUSD',forex:'EUR_USD',gold:'XAU_USD',stocks:''};
function node(tag,cls,txt){const el=document.createElement(tag);if(cls)el.className=cls;if(txt!==undefined&&txt!==null)el.textContent=String(txt);return el;}
function text(id,value){const target=$(id);if(!target)return;const next=value===null||value===undefined||value===''?'—':String(value);if(target.textContent!==next)target.textContent=next;}
function asArray(x){if(Array.isArray(x))return x;if(x&&typeof x==='object')return Object.values(x);return [];}
function fmt(v,d=2){if(v===null||v===undefined||v===''||!Number.isFinite(Number(v)))return '—';return Number(v).toLocaleString(undefined,{maximumFractionDigits:d,minimumFractionDigits:Math.min(d,2)});}
function price(v){if(v===null||v===undefined||v===''||!Number.isFinite(Number(v)))return '—';const n=Number(v),absolute=Math.abs(n);return n.toLocaleString(undefined,absolute>0&&absolute<1e-8?{maximumSignificantDigits:8,...(absolute<1e-12?{notation:'scientific'}:{})}:{maximumFractionDigits:8});}
function utc(v){if(!v)return '—';let n=v;if(typeof n==='number')n=n<1e12?n*1000:n;const d=new Date(n);return Number.isFinite(d.getTime())?d.toISOString().replace('T',' ').replace('.000Z',' UTC'):String(v);}
function message(value){if(typeof value==='string')return value;if(!value)return '';return JSON.stringify(value,null,2);}
function toast(msg,error=false){clearTimeout(toastTimer);const el=$('toast');el.textContent=String(msg);el.classList.toggle('error',error);el.hidden=false;toastTimer=setTimeout(()=>el.hidden=true,error?9500:5000);}
async function api(path,{method='GET',body,auth=true,signal}={}){
 const requestToken=token,requestGeneration=sessionGeneration,headers={Accept:'application/json'},controller=new AbortController();apiRequests.add(controller);
 if(body!==undefined)headers['Content-Type']='application/json';
 if(auth&&requestToken)headers.Authorization='Bearer '+requestToken;
 const forwardAbort=()=>controller.abort();
 signal?.addEventListener('abort',forwardAbort,{once:true});if(signal?.aborted)controller.abort();
 const timeout=setTimeout(()=>controller.abort(),method==='GET'?45000:180000);
 let response,data;
 try{
  response=await fetch(BASE+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal:controller.signal});
  try{data=await response.json();}catch{throw new Error('Backend returned an invalid response ('+response.status+'). Check connection diagnostics.');}
  if(data===null||typeof data!=='object')throw new Error('Backend returned an invalid response.');
 }catch(e){
  if(requestGeneration!==sessionGeneration){const stale=new Error('Session changed; the earlier response was discarded.');stale.stale=true;throw stale;}
  if(e.name==='AbortError'&&signal?.aborted){const stale=new Error('Superseded market request discarded.');stale.stale=true;throw stale;}
  if(e.name==='AbortError')throw new Error(method==='GET'?'Request timed out. Check connection diagnostics.':'Request timed out; its outcome is unconfirmed. Refresh the current state before retrying.');
  if(e instanceof TypeError)throw new Error('Local backend unreachable. Open Desktop settings and check the managed backend.');
  throw e;
 }finally{clearTimeout(timeout);signal?.removeEventListener('abort',forwardAbort);apiRequests.delete(controller);}
 if(requestGeneration!==sessionGeneration||(auth&&requestToken!==token)){const error=new Error('Session changed; the earlier response was discarded.');error.stale=true;throw error;}
 if(!response.ok){
  if(response.status===401&&auth){invalidateSession();showLogin();}
  const detail=data.detail||data.error||data.message||response.statusText;
  const err=new Error((typeof detail==='string'?detail:JSON.stringify(detail))+(data.hint?' '+data.hint:''));err.data=data;err.status=response.status;throw err;
 }
 if(method==='POST'&&(path==='/accounts/connect'||path==='/accounts/disconnect')){
  accountGeneration++;brokerClockGeneration++;signalChartIntent++;pendingSignalChart=null;signalsControl?.clear();clearRenderedViews();cancelMarketRequest();window.VT_PRO_CHART?.clearPrivate?.();clearMarket();$('broker-symbols').replaceChildren();
  state.account={};state.positions=[];state.connection={provider:body?.provider||null,health:path.endsWith('/disconnect')?'disconnected':'refreshing'};renderState();
 }
 return data;
}
async function action(button,fn){if(button)button.disabled=true;try{return await fn();}catch(e){if(e.stale)return;toast(e.message,true);if(e.status===401)text('auth-error',e.message);}finally{if(button)button.disabled=false;}}
function goto(page){if(page==='warroom')page='agents';if(!$('page-'+page))return;currentPage=page;document.querySelectorAll('.page').forEach(el=>el.classList.toggle('active',el.id==='page-'+page));document.querySelectorAll('[data-page]').forEach(el=>el.classList.toggle('active',el.dataset.page===page));const title={command:'Command Center',agents:'AI Agents',warroom:'War Room',markets:'Markets',accounts:'Wallet & Brokers',strategy:'Strategy Lab',performance:'Performance',security:'Security',research:'Research30',signals:'Signals'}[page];text('page-title',title);text('breadcrumb','OPERATIONS / '+title.toUpperCase());document.title='VILLAINTRADE · '+title;if(page!=='security')hideEnrollment();if(page==='agents')loadWarroom();if(page==='strategy')loadStrategy();if(page==='research')loadResearch();if(page==='security')loadAISettings();if(page==='security')loadSessions();if(page==='markets')requestAnimationFrame(drawChart);window.scrollTo({top:0,behavior:'instant'});window.dispatchEvent(new CustomEvent('vt-page-change',{detail:{page}}));}
document.querySelectorAll('[data-page],[data-goto]').forEach(b=>b.addEventListener('click',()=>goto(b.dataset.page||b.dataset.goto)));
function hideEnrollment(){$('totp-enrollment').hidden=true;text('totp-secret','');$('totp-uri').removeAttribute('href');}
function invalidateSession(){
 // One boundary for expiry, logout, authenticator changes and explicit revocation.
 sessionGeneration++;clearRenderedViews();cancelMarketRequest();warroomGeneration++;warroomPending=false;for(const controller of apiRequests)controller.abort();apiRequests.clear();
 void walletControl?.cancel?.();token='';state={};signalChartIntent++;pendingSignalChart=null;signalsControl?.clear();sessionTwoFactor=false;refreshing=false;marketLoading=false;approvalId=null;brokerClockDirty=false;
 sessionStorage.removeItem('vt_session');window.VT_COUNCIL_UI?.clear();hideEnrollment();warroomEvents=[];researchState={};researchSelection.clear();researchLoading=false;
 for(const id of ['research-health','research-gaps-summary','research-ai-summary','research-gaps','research-comparison','research-theses','research-evidence','research-ai','research-outcome-result','research30-result','backtest-result','token-results','mint-risk-result','services-diagnostic','feed-diagnostics','sessions-list','warroom-feed','approval-summary','ai-diagnostic'])$(id)?.replaceChildren();
 for(const id of ['paper-config','strategy-config','research-path','ai-key','warroom-message','warroom-search','totp-code','auth-password','auth-totp'])if($(id))$(id).value='';
 $('broker-fields').querySelectorAll('input').forEach(input=>input.value='');
 document.querySelectorAll('dialog[open]').forEach(dialog=>{if(dialog.id!=='auth-dialog')dialog.close();});
 window.VT_PRO_CHART?.clearPrivate?.();clearMarket();renderState();renderWarroom([]);text('wr-provider-name','Authenticate to inspect provider');
}
function showLogin(){if(!$('auth-dialog').open)$('auth-dialog').showModal();text('auth-title',setupNeeded?'Establish command.':'Unlock command.');text('auth-help',setupNeeded?'Create your local administrator password (at least 15 characters). Enroll an authenticator before approving orders.':'Sign in to your encrypted local workspace.');text('auth-submit',setupNeeded?'Create secure workspace':'Unlock workspace');$('auth-totp-label').hidden=setupNeeded;$('auth-password').autocomplete=setupNeeded?'new-password':'current-password';}
$('auth-dialog').addEventListener('cancel',e=>e.preventDefault());
$('auth-form').addEventListener('submit',async e=>{
 e.preventDefault();const button=$('auth-submit');button.disabled=true;text('auth-error','');
 try{const password=$('auth-password').value,totp=$('auth-totp').value.trim();let enrollment=null;
  if(setupNeeded){enrollment=await api('/auth/setup',{method:'POST',body:{password},auth:false});setupNeeded=false;}
  const login=await api('/auth/login',{method:'POST',body:{password,...(totp?{totp}:{})},auth:false});
  if(typeof login.token!=='string'||!login.token)throw new Error('Backend returned an invalid authentication response.');sessionGeneration++;clearRenderedViews();token=login.token;sessionStorage.setItem('vt_session',token);sessionTwoFactor=Boolean(login.two_factor);state.auth={two_factor:sessionTwoFactor};
  if(rememberedAvailable&&$('remember-device').checked){
   try{await desktop.forgetDevice(token);const device=await api('/auth/device/enroll',{method:'POST',body:{}});await desktop.rememberDevice({device_token:device.device_token,expires_at:device.expires_at});text('remember-status','This device can restore a monitoring session. Fresh authentication protects sensitive changes.');}
   catch(err){toast('Signed in. Device login was not saved: '+err.message,true);}
  }
  $('auth-dialog').close();await refresh();
  if(enrollment){goto('security');text('totp-secret',enrollment.secret);$('totp-uri').href=enrollment.uri;$('totp-enrollment').hidden=false;toast('Workspace created. Add this secret to your authenticator and confirm a code.');}
 }catch(err){text('auth-error',err.message);toast(err.message,true);}
 finally{$('auth-password').value='';$('auth-totp').value='';button.disabled=false;}
});
$('logout').addEventListener('click',()=>action($('logout'),async()=>{try{await desktop?.forgetDevice?.(token);try{await api('/auth/logout',{method:'POST',body:{}});}catch(error){if(error.status!==401)throw error;}}finally{invalidateSession();showLogin();}}));
$('fresh-login').onclick=()=>{setupNeeded=false;showLogin();text('auth-help','Enter your password and current authenticator code, then retry the sensitive action.');};
$('forget-device').onclick=()=>action($('forget-device'),async()=>{if(!desktop?.forgetDevice)throw new Error('Saved device login is supported in the native Windows application.');await desktop.forgetDevice(token);$('remember-device').checked=false;text('remember-status','Saved device login removed.');toast('Saved credential removed from this device.');});
$('totp-enroll').addEventListener('click',()=>action($('totp-enroll'),async()=>{const enrollment=await api('/auth/totp/enroll',{method:'POST',body:{}});text('totp-secret',enrollment.secret);$('totp-uri').href=enrollment.uri;$('totp-enrollment').hidden=false;}));
$('totp-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{await api('/auth/totp/confirm',{method:'POST',body:{code:$('totp-code').value.trim()}});$('totp-code').value='';invalidateSession();toast('Authenticator confirmed. Wait for the next authenticator code, then sign in again. Each code can be used once.');showLogin();});});
function table(container,columns,rows){
 const headers=columns.map(column=>String(column[0])),cells=rows.map(row=>columns.map(column=>String(message(typeof column[1]==='function'?column[1](row):row[column[1]]??'—'))));
 renderView(container,[headers,cells],root=>{root.replaceChildren();if(!cells.length){root.append(node('p','empty','No verified records available.'));return;}
  const wrap=node('div','table-wrap'),tab=node('table'),thead=node('thead'),head=node('tr');for(const label of headers)head.append(node('th','',label));thead.append(head);tab.append(thead);
  const body=node('tbody');for(const row of cells){const tr=node('tr');for(const value of row)tr.append(node('td','',value));body.append(tr);}tab.append(body);wrap.append(tab);root.append(wrap);
 },'table');
}
function statusOf(a){return a?.status||(a?.running?'monitoring':state.health?.monitoring?'awaiting data':'stopped');}
function agentDecision(a){return a?.last_decision||a?.decision||{};}
function agentByIndex(i){const agents=asArray(state.agents);return agents.find(a=>String(a.name||'').toLowerCase()===names[i].toLowerCase())||agents[i]||{};}
function updateSelected(){text('council-ask-selected','Ask '+names[selectedAgent]+' ↗');const a=agentByIndex(selectedAgent),d=agentDecision(a);text('world-name',names[selectedAgent]);text('world-role',a.name||roles[selectedAgent]);text('world-description',descriptions[selectedAgent]);document.querySelectorAll('#const-stage .node').forEach((b,i)=>{b.classList.toggle('selected',i===selectedAgent);b.setAttribute('aria-pressed',String(i===selectedAgent));});}
document.querySelectorAll('#const-stage .node').forEach((b,i)=>b.addEventListener('click',()=>{selectedAgent=i;updateSelected();$('warroom-agent').value=names[i];$('warroom-agent').dispatchEvent(new Event('change'));}));
$('motion').addEventListener('click',()=>{const paused=$('motion').getAttribute('aria-pressed')!=='true';$('motion').setAttribute('aria-pressed',String(paused));text('motion',paused?'Resume animation':'Pause animation');});
function renderAgents(){renderView('agent-details',[Boolean(token),Boolean(state.health?.monitoring),state.agents],root=>{root.replaceChildren();for(let i=0;i<6;i++){const a=agentByIndex(i),d=agentDecision(a),card=node('article','agent-card');card.style.setProperty('--agent-color',colors[i]);card.append(node('span','agent-unit','UNIT 0'+(i+1)+' / SHARED CONTEXT'),node('h3','',names[i]),node('h4','',a.name||roles[i]),node('p','',descriptions[i]));const decision=node('div','decision');decision.append(node('span','eyebrow','LATEST RECORDED ANALYSIS'),node('p','',d.explanation||d.reason||d.analysis||d.summary||(token?'No decision recorded. Configure AI and activate monitoring.':'Authenticate to read recorded analysis.')));card.append(decision);const line=node('div','status-line');line.append(node('span','',statusOf(a).toUpperCase()),node('span','',d.research_only?(d.research_classification||'RESEARCH UNAVAILABLE'):d.approved===true?'APPROVE':d.approved===false?'HOLD':'NO VOTE'));card.append(line);root.append(card);} });document.querySelectorAll('#const-stage .node .node-state').forEach((label,i)=>{const next=statusOf(agentByIndex(i)).toUpperCase();if(label.textContent!==next)label.textContent=next;});updateSelected();}
function renderAccount(){const a=state.account;renderView('account-detail',[a,state.connection?.provider,state.connection?.health],root=>{root.replaceChildren();if(!a||!Object.keys(a).length){root.append(node('p','empty','No verified broker account connected.'));}else{const dl=node('dl','account-list');const fields=[['Provider',state.connection?.provider||a.provider],['Source',a.source],['Account',a.account_id||a.id||a.login],['Currency',a.currency],['Balance',fmt(a.balance)],['Available margin',fmt(a.margin_available??a.margin_free??a.available_margin??a.free_margin)],['Equity',fmt(a.equity??a.NAV)],['Margin used',fmt(a.margin_used??a.margin)],['Source timestamp',utc(a.timestamp??a.time)],['Connection',a.stale?'STALE SNAPSHOT · '+(state.connection?.health||'unavailable'):state.connection?.health]];for(const [label,value]of fields){const r=node('div','market-row');r.append(node('span','source',label),node('strong','',value??'—'));dl.append(r);}root.append(dl);}});const ph=state.phantom||state.wallet;text('phantom-detail',ph?'Phantom '+(ph.public_key||ph.address||'')+' · SOL balance '+price(ph.balance_sol??ph.balance?.balance_sol??ph.balance?.balance??ph.balance)+' · '+(ph.source||ph.balance?.source||'Solana RPC')+' · read-only public address':'Phantom: not connected');table('open-positions',[['Instrument',r=>r.symbol||r.instrument],['Direction',r=>r.side||r.type],['Size',r=>r.units??r.volume??r.size],['Entry',r=>price(r.entry??r.entry_price??r.price_open??r.price)],['Unrealized PnL',r=>fmt(r.unrealized_pnl??r.unrealizedPL??r.profit)]],asArray(state.positions));}
function renderProposals(){const proposals=asArray(state.proposals);renderView('proposals',proposals,root=>{root.replaceChildren();if(!proposals.length){root.append(node('p','empty','No proposals recorded. Monitoring needs verified data, a valid strategy setup, unanimous analysis, and risk approval.'));return;}for(const p of proposals){const order=p.order||p.payload||p,proposalState=p.state||p.status||'pending',card=node('article','proposal-card');card.append(node('h4','',(order.symbol||order.instrument||'Unknown instrument')+' · '+String(order.side||order.direction||'').toUpperCase()+' · '+proposalState));const grid=node('div','proposal-grid');for(const [k,v]of [['Size',order.units??order.size??order.volume],['Entry',price(order.entry??order.entry_price)],['Stop-loss',price(order.stop_loss??order.stop)],['Take-profit',price(order.take_profit??order.target)],['Risk',fmt(order.risk_amount??order.risk_usd)],['Estimated costs',fmt(order.expected_cost??order.expected_costs??order.costs)],['Created',utc(p.created??p.created_at??p.timestamp)],['Consensus',p.consensus??'See recorded council decisions']]){const el=node('div');el.append(node('small','',k),node('strong','',v??'—'));grid.append(el);}card.append(grid,node('p','',p.explanation||p.reason||order.risk_explanation||''));const actions=node('div','actions'),approve=node('button','button primary','Review & approve'),reject=node('button','button','Reject');approve.type=reject.type='button';const pending=['pending','proposed','ready','pending_approval','awaiting_user'].includes(String(proposalState).toLowerCase());reject.disabled=!pending;approve.disabled=true;approve.textContent='Live execution locked';approve.title='This release supports paper evaluation. Real orders are disabled.';approve.addEventListener('click',()=>{approvalId=p.id||p.proposal_id;text('approval-summary',JSON.stringify(p,null,2));$('approval-dialog').showModal();});reject.addEventListener('click',()=>action(reject,async()=>{await api('/proposals/'+encodeURIComponent(p.id||p.proposal_id)+'/reject',{method:'POST',body:{}});toast('Proposal rejected.');await refresh();}));actions.append(approve,reject);card.append(actions);root.append(card);}});}
$('approval-cancel').addEventListener('click',()=>$('approval-dialog').close());$('approval-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{const result=await api('/proposals/'+encodeURIComponent(approvalId)+'/approve',{method:'POST',body:{}});$('approval-dialog').close();toast('Gateway outcome: '+(result.status||result.execution?.status||'recorded; check execution history'));await refresh();});});
function renderFeed(id,events){renderView(id,events.slice(-8),root=>{root.replaceChildren();if(!events.length){root.append(node('p','empty','No recorded events available.'));return;}for(const e of events.slice(-8).reverse()){const article=node('article');article.append(node('time','',utc(e.timestamp||e.created_at||e.time)),node('p','',(e.agent||e.name||e.event||e.kind||'System')+' · '+message(e.payload?.reason||e.payload?.message||e.payload?.explanation||e.explanation||e.message||e.summary||e.detail||e.data||e.payload||e.status||e)));root.append(article);}});}
function renderState(){const health=state.health||{},account=state.account||{},proposals=asArray(state.proposals),performance=state.performance||{};text('metric-agents',token?(health.monitoring?asArray(state.agents).filter(a=>['ready','analyzing','monitoring'].includes(a.status)).length+' / 6':'0 / 6'):'—');text('metric-equity',account.stale?'—':fmt(account.equity??account.NAV));text('metric-account-source',account.stale?'Snapshot is stale · reconnect for live equity':account.source||'No verified account connected');text('metric-proposals',token?proposals.filter(p=>['pending','pending_approval','ready','proposed','awaiting_user'].includes(p.state||p.status||'pending')).length:'—');text('metric-pnl',fmt(performance.realized_net_pnl));text('footer-status',health.last_cycle?'Last analysis '+utc(health.last_cycle):'No verified cycle recorded');const notice=$('global-notice');notice.hidden=false;const incident=health.emergency_engaged===true;notice.classList.toggle('error',incident||Boolean(health.system_fault));text('global-notice',incident?'EMERGENCY STOP ACTIVE · '+(health.emergency_reason||'Explicit intervention blocks new entries.'):health.system_fault?'SYSTEM FAULT · '+(state.connection?.error||'Audit or unreconciled execution requires attention.'):health.error||('LIVE EXECUTION LOCKED · '+(health.monitoring?'Agent monitoring operational':'Read-only monitoring available')+' · '+(health.paper_enabled?'Paper trading enabled':'Paper trading disabled')));renderView('market-overview',Object.entries(state.markets||{}).map(([market,data])=>[market,data?.symbol,data?.source,data?.status,data?.quote?.source,data?.quote?.executable]),marketRoot=>{marketRoot.replaceChildren();for(const [market,label,sym]of [['crypto','Crypto / Solana','◎'],['forex','Forex','↔'],['gold','Gold / XAU','◇'],['stocks','Stocks / CFDs','▥']]){const data=state.markets?.[market]||{},row=node('div','market-row'),copy=node('div');copy.append(node('strong','',label),node('small','',data.symbol||data.source||'Provider connection required'));row.append(node('span','market-icon',sym),copy,node('span','market-state',data.status||(data.quote?.source?(data.quote.executable?'EXECUTABLE QUOTE':'SOURCE OBSERVATION'):'NO VERIFIED FEED')));const openMarket=()=>{setMarket(market);goto('markets');};row.setAttribute('role','button');row.tabIndex=0;row.setAttribute('aria-label','Open '+label);row.addEventListener('click',openMarket);row.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();openMarket();}});marketRoot.append(row);}});renderAgents();renderAccount();walletControl?.render();renderProposals();renderFeed('system-feed',asArray(state.audit||state.events||state.warroom));renderFeed('audit-history',asArray(state.audit||state.events||state.warroom));table('execution-history',[['Time',r=>utc(r.created||r.created_at||r.timestamp)],['Proposal',r=>r.proposal_id||r.id],['Broker order',r=>r.broker_order_id||r.order_id||r.result?.broker_order_id||r.result?.order_id],['Status',r=>r.state||r.status],['Result',r=>r.message||r.error||r.result?.status||'—']],asArray(state.executions));renderView('performance-metrics',[performance.realized_net_pnl,performance.unrealized_pnl,performance.drawdown_pct,performance.confirmed_executions],metrics=>{metrics.replaceChildren();for(const [label,value]of [['REALIZED NET PNL',fmt(performance.realized_net_pnl)],['UNREALIZED PNL',fmt(performance.unrealized_pnl)],['DRAWDOWN',performance.drawdown_pct==null?'—':fmt(performance.drawdown_pct)+'%'],['CONFIRMED EXECUTIONS',performance.confirmed_executions??'—']]){const m=node('article','metric');m.append(node('span','',label),node('strong','',value));metrics.append(m);}});text('research-status',performance.message?performance.message+'\n'+JSON.stringify(performance.coverage||{},null,2):'No verified evidence of a trading edge has been established.');renderView('security-state',[Boolean(token),state.auth?.two_factor??state.security?.two_factor??sessionTwoFactor,Boolean(health.emergency_engaged)],sec=>sec.replaceChildren(node('p','field-help','Session: '+(token?'authenticated':'locked')+' · Two-factor: '+((state.auth?.two_factor??state.security?.two_factor??sessionTwoFactor)?'verified for this session':'not verified for this session')+' · Emergency intervention: '+(health.emergency_engaged?'ENGAGED':'none')+' · Live execution: locked')));if(currentPage==='agents')renderWarroom(state.warroom||[]);renderPaper();window.VT_CINEMATIC?.render(state);}
async function refresh(){
 if(refreshing===token||!token)return;
 const session=token,roomGeneration=warroomGeneration,roomWasPending=warroomPending,clockGeneration=brokerClockGeneration,accountVersion=accountGeneration;refreshing=session;
 try{const incoming=await api('/state');if(session!==token||accountVersion!==accountGeneration)return;
 // State polls must not replace a newer explicit council result or clock save.
 if(roomGeneration!==warroomGeneration||roomWasPending||warroomPending)incoming.warroom=warroomEvents;
 if(clockGeneration!==brokerClockGeneration&&state.connection)incoming.connection={...incoming.connection,market_timestamp_basis:state.connection.market_timestamp_basis};
 state=incoming;syncBrokerClock();renderState();const h=$('connection-health');h.className='pill healthy';h.replaceChildren(node('i'),document.createTextNode('LOCAL BACKEND ONLINE'));}
 catch(e){if(e.stale||session!==token)return;const h=$('connection-health');h.className='pill failed';h.replaceChildren(node('i'),document.createTextNode(e.status===401?'SESSION EXPIRED':'BACKEND UNAVAILABLE'));text('footer-status',e.message);throw e;}
 finally{if(refreshing===session)refreshing=false;
  if(session===token&&accountVersion!==accountGeneration)void refresh().catch(()=>{});
 }
}
$('refresh').addEventListener('click',()=>action($('refresh'),refresh));
$('start-agents').addEventListener('click',()=>action($('start-agents'),async()=>{const symbol=$('market-symbol').value.trim()||symbols[selectedMarket];if(!symbol){goto('markets');toast('Enter a verified Solana pool address or select Forex / Gold before starting the council.',true);return;}await api('/agents/start',{method:'POST',body:{market:selectedMarket,symbol,timeframe:['1m','5m','15m'].includes($('market-timeframe').value)?$('market-timeframe').value:'5m'}});toast('Monitoring activated (lower-timeframe scan). Account data is shared with all six agents.');await refresh();}));
$('stop-agents').addEventListener('click',()=>action($('stop-agents'),async()=>{await api('/agents/stop',{method:'POST',body:{}});toast('Agent monitoring stopped.');await refresh();}));
async function emergency(enabled){await api('/emergency',{method:'POST',body:{enabled}});toast(enabled?'Emergency stop activated. New submissions are blocked.':'Emergency stop reset. Future orders still require approval.');await refresh();}
$('emergency').addEventListener('click',()=>action($('emergency'),()=>emergency(true)));$('security-emergency').addEventListener('click',()=>action($('security-emergency'),()=>emergency(true)));$('resume-gateway').addEventListener('click',()=>action($('resume-gateway'),()=>emergency(false)));
// V18: Stage19-style live discussion backed only by the authenticated V17 API.
let warroomView='discussion', warroomEvents=[];
const wrAgentNames=['Market Intelligence','Strategy Analyst','Quantitative Researcher','Risk Commander','Consensus Engine','System Commander'];
const wrAgentColors=['#71e1cf','#ffb18b','#a6b9ff','#e99bbd','#e0d58c','#86d0fa'];
function wrTime(v){if(v===undefined||v===null)return '—';const n=Number(v);return utc(Number.isFinite(n)?n:v);}
function wrRaw(e){return e&&typeof e.payload==='object'&&e.payload?e.payload:{};}
function wrHasText(x){return typeof x==='string'&&x.trim().length>0;}
function wrCreateEntry(item){
 if(item.council)return window.VT_COUNCIL_UI.render(item.council,{api});
 const entry=node('article','vt-council-entry'+(item.user?' me':'')+(item.notice?' notice':''));
 entry.style.setProperty('--member-color',item.color||'#83e1cd');
 entry.append(node('span','vt-council-avatar',item.glyph||'◈'));
 const main=node('div','vt-council-entry-main'),by=node('div','vt-council-entry-by');
 by.append(node('b','',item.title),node('small','',item.subtitle||''));
 main.append(by,node('div','vt-council-bubble',item.body),node('div','vt-council-entry-meta',wrTime(item.timestamp)));
 entry.append(main);return entry;
}
function wrGroup(entries){
 const timeline=[];
 for(const e of entries){
  const p=wrRaw(e),kind=e.kind||e.type||'';
  if(kind==='council_result'){
   timeline.push({council:p,timestamp:e.timestamp});
  }else if(kind==='council_started'){
   const complete=entries.some(x=>x.kind==='council_result'&&wrRaw(x).run_id===p.run_id);
   if(!complete)timeline.push({title:'Council',subtitle:'REVIEW IN PROGRESS',body:'Specialists are assessing the evidence. No completed recommendation yet.',timestamp:e.timestamp,glyph:'◈',notice:true});
  }else if(kind==='agent_message'){
   if(p.message_kind==='council_projection')continue; // Native-client compatibility; the verdict card above is authoritative.
   const code=p.diagnostic_code||'';
   if(code==='AI_RATE_LIMIT'){
    const prior=timeline[timeline.length-1];
    if(prior&&prior.group==='limit'&&Math.abs(Number(e.timestamp)-Number(prior.timestamp))<90){prior.count+=1;continue;}
    timeline.push({group:'limit',count:1,title:'CLOUD QUOTA / COUNCIL PAUSED',subtitle:'PROVIDER COOLDOWN',body:'Groq/OpenAI returned HTTP 429. Agents withheld approval. No new model response was invented.',timestamp:e.timestamp,color:'#eac18a',glyph:'!',notice:true});
    continue;
   }
   const idx=wrAgentNames.indexOf(p.role),i=idx>=0?idx:Math.max(0,Math.min(5,Number(p.agent_id||1)-1));
   const name=wrAgentNames[i],decision=p.message_kind==='research_answer'?(p.model_generated?'RESEARCH ANSWER':'RESEARCH UNAVAILABLE'):String(p.decision||'abstain').toUpperCase();
   const diag=p.diagnostic||{};const body=(code?('['+code+'] '+String(p.reason||'No verified response')):String(p.reason||'No structured explanation returned'))+(diag.http_status?' · HTTP '+diag.http_status:'')+(diag.provider?' · '+diag.provider+' / '+(diag.model||''):'')+(diag.provider_code?' · '+diag.provider_code:'')+(diag.remediation?'\n'+diag.remediation:'')+(diag.retry_after_seconds?' · Retry after '+diag.retry_after_seconds+' seconds':'')+(p.research_symbol?'\nResearch subject: '+p.research_symbol:'')+(diag.validation_error?'\nValidation: '+diag.validation_error:'')+(p.evidence_keys?.length?'\nEvidence: '+p.evidence_keys.join(', '):'');
   timeline.push({title:name,subtitle:decision+' · '+(p.name||names[i]||'COUNCIL'),body,timestamp:e.timestamp,color:wrAgentColors[i],glyph:String(i+1).padStart(2,'0')});
  }else if(kind==='user_message'){
   timeline.push({title:'You',subtitle:'QUESTION / JOURNALED',body:String(p.message||'').slice(0,2000),timestamp:e.timestamp,user:true,color:'#84cfff',glyph:'★'});
  }else if(warroomView==='audit' && ['discussion_unavailable','proposal_created','proposal_blocked','ai_settings_changed','analysis_unavailable'].includes(kind)){
   timeline.push({title:'System event',subtitle:kind.replaceAll('_',' ').toUpperCase(),body:String(p.reason||p.error_type||p.symbol||p.model||kind),timestamp:e.timestamp,notice:true,color:'#d4b49c',glyph:'◈'});
  }
 }
 return timeline;
}
function updateWarroomHealth(){
 const health=state.health||{},cool=health.ai_cooldown||{},watch=asArray(state.watchlist)[0]||{},members=asArray(state.agents);
 const active=members.filter(a=>['ready','analyzing','monitoring'].includes(a.status)).length;
 text('wr-agent-count',active+' / 6 READY');
 text('wr-current-market',(watch.market||'—').toUpperCase()+' / '+(watch.symbol||'—'));
 text('wr-last-scan',utc(health.last_cycle));
 const remaining=Math.max(0,Number(cool.remaining_seconds)||0);
 text('wr-cooldown',remaining?(remaining<60?remaining+' sec remaining':Math.ceil(remaining/60)+' min remaining'):'No active cooldown');
 const pill=$('wr-ai-health');if(pill){pill.classList.toggle('warn',remaining>0);pill.textContent=remaining?'AI PAUSED · '+(cool.code||'RETRY'):health.provider_configured?'◉ AI CONFIGURED':'○ AI NOT CONFIGURED';}
 const alert=$('wr-alert');if(alert){alert.classList.toggle('warn',remaining>0);alert.textContent=remaining?'AI retry paused: '+(cool.code||'provider cooldown')+'. Recorded messages remain readable; market monitoring is separate.':'Model output is research. Every real trade requires the separate deterministic risk gateway and your explicit authorization.';}
 const latest=warroomEvents.filter(e=>e.kind==='council_result').at(-1),review=latest?.payload;
 if(review?.mode==='analysis' && Date.now()/1000-Number(review.created_at)<180){
  const reviewed=asArray(review.agents).filter(a=>a.stance!=='UNAVAILABLE');
  text('wr-agent-count',reviewed.length+' / 6 REVIEWED');
  document.querySelectorAll('#const-stage .node .node-state').forEach((label,i)=>{const a=asArray(review.agents).find(a=>a.name===names[i]);label.textContent=a?.stance==='UNAVAILABLE'?'UNAVAILABLE':a?'REVIEWED':statusOf(members[i]).toUpperCase();});
 }
 const roster=$('wr-roster');if(roster){roster.replaceChildren();for(let i=0;i<6;i++){
  const member=members[i]||{},person=node('div','vt-council-person'+(['ready','analyzing','monitoring'].includes(member.status)?' ready':''));
  person.style.setProperty('--member-color',wrAgentColors[i]);person.append(node('b','',names[i]),node('span','',wrAgentNames[i]),node('small','',String(member.status||'inactive').toUpperCase().replaceAll('_',' ')));roster.append(person);
 }}
}
function renderWarroom(entries){
 const root=$('warroom-feed');if(!root)return;
 warroomEvents=asArray(entries);const search=$('warroom-search').value.toLowerCase();const filtered=search?warroomEvents.filter(e=>JSON.stringify(e).toLowerCase().includes(search)):warroomEvents;
 renderView(root,[warroomView,search,filtered],()=>{
 const wasNearBottom=root.scrollHeight-root.scrollTop-root.clientHeight<100;
 const timeline=wrGroup(filtered);
 root.replaceChildren();
 if(!timeline.length){const empty=node('div','vt-council-empty');empty.append(node('b','','THE COUNCIL IS READY FOR A QUESTION.'),node('span','','Send a research question to the council or activate monitoring with valid market evidence. Replies appear only when a provider successfully answers.'));root.append(empty);}
 for(const item of timeline){if(item.group==='limit')item.body='Provider quota exhausted. '+item.count+' council member'+(item.count===1?'':'s')+' abstained; recorded votes are not model-generated answers. No trade was approved.';root.append(wrCreateEntry(item));}
 if(wasNearBottom)root.scrollTop=root.scrollHeight;
 });updateWarroomHealth();
}
async function loadWarroom(){
 if(!token)return;
 const generation=++warroomGeneration;warroomPending=true;
 try{
  const [data,config]=await Promise.all([api('/warroom'),api('/settings/ai')]);
  if(generation!==warroomGeneration)return;
  text('wr-provider-name',(config.provider||'unknown').toUpperCase()+' / '+(config.model||'—'));
  if(config.cooldown){state.health=state.health||{};state.health.ai_cooldown=config.cooldown;}
  state.warroom=data.messages||data.warroom||data;renderWarroom(state.warroom);
 }catch(e){if(!e.stale&&generation===warroomGeneration)toast(e.message,true);}
 finally{if(generation===warroomGeneration)warroomPending=false;}
}
$('council-start-monitoring').addEventListener('click',()=>$('start-agents').click());
$('council-ask-selected').addEventListener('click',()=>{$('warroom-agent').value=names[selectedAgent];$('warroom-agent').dispatchEvent(new Event('change'));$('warroom-message').focus();});
$('warroom-message').addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();$('warroom-message-form').requestSubmit($('warroom-message-form').querySelector('button[type=submit]'));}});
$('warroom-refresh').addEventListener('click',()=>action($('warroom-refresh'),loadWarroom));
$('wr-open-security').addEventListener('click',()=>goto('security'));
$('warroom-agent').addEventListener('change',()=>{const one=Boolean($('warroom-agent').value);if(one){selectedAgent=names.indexOf($('warroom-agent').value);updateSelected();}text('wr-message-status',one?'Single-specialist research: one AI request, no broker authorization.':'Council analysis uses a bounded private review. Ordinary questions use one coordinated answer.');});
document.querySelectorAll('[data-wr-view]').forEach(button=>button.addEventListener('click',()=>{warroomView=button.dataset.wrView;document.querySelectorAll('[data-wr-view]').forEach(b=>{b.classList.toggle('active',b===button);b.setAttribute('aria-pressed',String(b===button));});renderWarroom(warroomEvents);}));
$('warroom-message-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{
 const response=await api('/warroom/message',{method:'POST',body:{message:$('warroom-message').value,agent:$('warroom-agent').value||null,...($('market-symbol').value.trim()?{market:selectedMarket,symbol:$('market-symbol').value.trim()}: {})}});
 $('warroom-message').value='';
 const running=response.discussion_queued===true;
 const remain=Number(response.cooldown?.remaining_seconds)||0;
 text('wr-message-status',running?'Council request queued. One answer or verdict will appear; use Why? for the recorded discussion.':'Message saved, but no new debate started. '+(remain?'Provider quota cooldown: '+Math.ceil(remain/60)+' minutes left.':'Another council discussion is already running.'));
 await loadWarroom();
});});
function syncBrokerClock(){
 const choice=$('broker-market-timestamp-basis');
 if(choice&&!brokerClockDirty&&document.activeElement!==choice)choice.value=['hfm_server','hfm_server_eu'].includes(state.connection?.market_timestamp_basis)?state.connection.market_timestamp_basis:'utc';
}
function brokerFields(){
 const mt=$('broker-provider').value==='mt5',root=$('broker-fields');root.replaceChildren();brokerClockDirty=false;
 for(const [id,label,type]of mt?[['login','Terminal account login','text'],['password','Broker password','password'],['server','Exact broker server','text'],['path','Terminal executable path (optional)','text']]:[['account_id','OANDA live account ID','text'],['token','OANDA personal access token','password']]){
  const l=node('label','',label),i=node('input');i.id='broker-'+id;i.name=id;i.type=type;i.required=id!=='path';i.autocomplete='off';l.append(i);root.append(l);
 }
 if(mt){
  const label=node('label','','MT5 market timestamp interpretation'),select=node('select');select.id='broker-market-timestamp-basis';select.name='market_timestamp_basis';
  for(const [value,title]of [['utc','UTC (official SDK default)'],['hfm_server','HFM calendar (GMT+2 / GMT+3; transition dates unavailable)'],['hfm_server_eu','HFM legacy EU clock (assumed transition hour)']]){const option=node('option','',title);option.value=value;select.append(option);}
  select.setAttribute('aria-describedby','broker-clock-help');select.addEventListener('change',()=>{brokerClockDirty=true;});label.append(select);root.append(label);
  const help=node('p','field-help','Keep UTC unless Windows time has been synchronized and your HFM feed is confirmed to encode server time. HFM interpretation affects quotes and candles only; raw timestamps are retained. History is configured separately in the chart Tools menu. The calendar profile rejects transition dates; the legacy EU profile assumes the EU transition hour, which is not independently broker-verified. Stop monitoring and resolve open paper positions before changing this setting.');help.id='broker-clock-help';root.append(help);syncBrokerClock();
 }
 if(mt&&desktop?.selectTerminal){const browse=node('button','button','Browse MT5 terminal');browse.type='button';browse.onclick=()=>action(browse,async()=>{const picked=await desktop.selectTerminal();if(!picked.cancelled)$('broker-path').value=picked.path;});root.append(browse);}
 text('broker-help',mt?'Requires Windows, the official MetaTrader5 Python package, and a locally installed MT5 terminal. HFM uses the exact supported MT5 server assigned to your account.':'Uses OANDA’s official live v20 REST API. Regional account permissions and instrument availability apply.');
}
$('broker-provider').addEventListener('change',brokerFields);brokerFields();
$('broker-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{
 const credentials={};$('broker-fields').querySelectorAll('input').forEach(i=>{if(i.value.trim())credentials[i.name]=i.name==='login'?Number(i.value):i.value;});
 if($('broker-provider').value==='mt5')credentials.market_timestamp_basis=$('broker-market-timestamp-basis').value;
 await api('/accounts/connect',{method:'POST',body:{provider:$('broker-provider').value,credentials}});brokerClockDirty=false;
 $('broker-fields').querySelectorAll('input').forEach(i=>i.value='');toast('Broker connection checked. Shared account monitoring is available to all six agents.');await refresh();
});});
$('disconnect-account').addEventListener('click',()=>action($('disconnect-account'),async()=>{await api('/accounts/disconnect',{method:'POST',body:{}});toast('Broker disconnected.');await refresh();}));
$('disconnect-phantom').addEventListener('click',()=>action($('disconnect-phantom'),()=>walletControl.disconnect()));
async function loadSessions(){if(!token)return;try{const result=await api('/auth/sessions'),sessions=asArray(result.sessions||result),root=$('sessions-list');root.replaceChildren();if(!sessions.length){root.append(node('p','empty','No sessions recorded.'));return;}for(const s of sessions){const row=node('div','market-row'),copy=node('div');copy.append(node('strong','',s.current?'This session':s.active?'Active session':'Inactive session'),node('small','',utc(s.created_at)+' · '+(s.two_factor?'2FA verified':'password only')+' · last used '+utc(s.last_used)));const revoke=node('button','button','Revoke');revoke.type='button';revoke.disabled=!s.active;revoke.addEventListener('click',()=>action(revoke,async()=>{await api('/auth/sessions/'+encodeURIComponent(s.session_id)+'/revoke',{method:'POST',body:{}});if(s.current){invalidateSession();showLogin();}else await loadSessions();toast('Session revoked.');}));row.append(copy,revoke);root.append(row);}}catch(e){toast(e.message,true);}}
$('sessions-refresh').addEventListener('click',()=>action($('sessions-refresh'),loadSessions));
$('sessions-revoke-all').addEventListener('click',()=>action($('sessions-revoke-all'),async()=>{await api('/auth/sessions/revoke',{method:'POST',body:{}});invalidateSession();showLogin();toast('All sessions revoked.');}));
$('connect-phantom').addEventListener('click',()=>action($('connect-phantom'),()=>walletControl.open()));
function cancelMarketRequest(){marketGeneration++;marketLoading=false;marketController?.abort();marketController=null;}
function setMarket(market){cancelMarketRequest();$('broker-symbols').replaceChildren();if($('market-symbol').value.trim())symbols[selectedMarket]=$('market-symbol').value.trim();selectedMarket=market;$('market-symbol').value=symbols[market];$('market-symbol').placeholder=market==='crypto'?'Solana GeckoTerminal pool address':market==='gold'?'XAU_USD':market==='stocks'?'Exact broker stock symbol, e.g. select Intel in Market Watch':'EUR_USD';document.querySelectorAll('[data-market]').forEach(b=>{b.classList.toggle('selected',b.dataset.market===market);b.setAttribute('aria-selected',String(b.dataset.market===market));});clearMarket();}
document.querySelectorAll('[data-market]').forEach(b=>b.addEventListener('click',()=>setMarket(b.dataset.market)));
function marketClockNote(record){if(!['hfm_server','hfm_server_eu'].includes(record?.timestamp_basis))return '';const offset=record.timestamp_offset_seconds;return ' · UTC interpreted from HFM server time'+(typeof offset==='number'&&Number.isFinite(offset)?' (raw server offset '+(offset>=0?'+':'')+(offset/3600)+'h; user configured)':' (user configured)');}
function clearMarket(resetAlert=true){pendingSignalChart=null;window.VT_PRO_CHART?.clearSignal?.();showClockReview([]);if(resetAlert)window.VT_PRO_CHART?.resetAlert?.();researchChart=null;lastCandles=[];chartQuote=null;for(const id of ['quote-price','quote-bid','quote-ask','quote-spread','quote-time'])text(id,'—');text('quote-symbol','NO FEED LOADED');text('market-source','Source: not connected');text('chart-status','Load timestamped provider candles for this environment.');$('chart-status').hidden=false;drawChart();}
$('market-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,loadMarket);});
async function loadMarket(){
 if(marketLoading)return;marketLoading=true;const generation=++marketGeneration,market=selectedMarket,controller=new AbortController();marketController=controller;
 try{
  const symbol=$('market-symbol').value.trim(),timeframe=$('market-timeframe').value;
  if(!symbol)throw new Error('Enter the exact provider instrument, or load the broker catalog.');
  symbols[selectedMarket]=symbol;researchChart=null;
  const query='?symbol='+encodeURIComponent(symbol)+'&timeframe='+encodeURIComponent(timeframe);
  const current=()=>generation===marketGeneration&&market===selectedMarket&&symbol===$('market-symbol').value.trim()&&timeframe===$('market-timeframe').value;
  const errors={quote:'',candles:''},diagnosticErrors={quote:null,candles:null};
  let historicalNotice='',quoteDone=false,candlesDone=false,candleSource='',candleClockNote='';
  const source=()=>{
   const q=chartQuote;
   text('market-source',q?(q.observation_state==='cached'?'CACHED observation · ':'')+'Quote: '+(q.source||'unspecified')+' · '+utc(q.timestamp)+(q.timestamp_policy?' · clock policy '+q.timestamp_policy:'')+marketClockNote(q):(quoteDone?'No live quote.':'Quote request pending.'));
   if(candlesDone&&lastCandles.length)text('market-source',$('market-source').textContent+' · '+lastCandles.length+' provider candles · '+timeframe+' · '+candleSource+(marketClockNote(q)?'':candleClockNote));
  };
  const progress=()=>{
   if(!current())return;
   source();const messages=[historicalNotice,errors.quote,errors.candles].filter(Boolean);
   if(!quoteDone)messages.push('Quote request pending; available candles remain usable.');
   if(!candlesDone)messages.push('Candle request pending; available quote is shown independently.');
   text('feed-diagnostics',messages.join('\n')||'Provider observations loaded. Forming bars are chart-only; strategy inputs remain completed candles.');
   $('chart-status').hidden=lastCandles.length>0;
   if(!lastCandles.length)text('chart-status',errors.candles||(!candlesDone?'Loading provider candles…':historicalNotice||'No provider candles available.'));
   showClockReview(Object.values(diagnosticErrors));
  };
  showClockReview([]);text('feed-diagnostics','Requesting quote and historical/chart candles independently…');
  // Publish each independently validated result as soon as it arrives. A slow
  // history request must not hide a fresh quote (or an available candle chart).
  const quoteTask=async()=>{
   let candidateQuote=null;
   try{const value=await api('/markets/'+market+'/quote'+query,{signal:controller.signal});candidateQuote=value.quote||value;}
   catch(error){
    if(!current())return;diagnosticErrors.quote=error.data;
    if(['PRICE_STALE','MARKET_CLOSED'].includes(error.data?.code)){
     try{candidateQuote=await api('/markets/'+market+'/last-observation?symbol='+encodeURIComponent(symbol),{signal:controller.signal});historicalNotice='Last known broker quote — not live or executable. Session closure is not confirmed; check the broker session and terminal connection.';}
     catch{historicalNotice='Live quote unavailable or stale. Historical candles are displayed independently. Check the instrument session, terminal connection and timestamp policy.';}
    }else errors.quote='Quote: '+error.message;
   }
   if(!current())return;quoteDone=true;chartQuote=candidateQuote;
   if(chartQuote){
    const q=chartQuote,old=q.observation_state==='last_known'||q.display_only;
    text('quote-symbol',(q.provider_symbol||q.symbol||symbol)+(old?' · LAST OBSERVATION — NOT EXECUTABLE':q.executable?' · BROKER QUOTE':' · SOURCE OBSERVATION'));
    text('quote-time-label',q.timestamp_verified===false?'Provider time unavailable':'Source time UTC');
    text('quote-price',price(q.price??q.mid??q.last));text('quote-bid',price(q.bid));text('quote-ask',price(q.ask));text('quote-spread',price(q.ask!=null&&q.bid!=null?q.ask-q.bid:null));text('quote-time',utc(q.timestamp));
   }else{for(const id of ['quote-price','quote-bid','quote-ask','quote-spread','quote-time'])text(id,'—');text('quote-symbol',symbol+' · NO LIVE QUOTE');}
   if(window.VT_PRO_CHART?.updateQuote)window.VT_PRO_CHART.updateQuote(chartQuote,{market,symbol,timeframe});else drawChart();
   progress();
  };
  const candleTask=async()=>{
   try{
    const result=await api('/markets/'+market+'/chart-candles'+query,{signal:controller.signal});if(!current())return;
    lastCandles=asArray(result.candles||result.data||result).filter(c=>['open','high','low','close'].every(k=>Number.isFinite(Number(c[k])))&&c.timestamp);
    candleSource=result.source||lastCandles[0]?.source||'provider';candleClockNote=marketClockNote(result)||marketClockNote(lastCandles[0]);
    if(!lastCandles.length)errors.candles='Provider returned no valid timestamped candles.';
   }catch(error){if(!current())return;lastCandles=[];errors.candles='Candles: '+error.message;diagnosticErrors.candles=error.data;}
   if(!current())return;candlesDone=true;drawChart();progress();
  };
  await Promise.all([quoteTask(),candleTask()]);
  if(current()){progress();const failed=Object.values(errors).filter(Boolean);if(failed.length)toast(failed.join(' · '),true);}
 }finally{if(generation===marketGeneration)marketLoading=false;if(marketController===controller)marketController=null;}
}
for(const id of ['market-symbol','market-timeframe'])$(id).addEventListener('change',()=>{cancelMarketRequest();clearMarket();});
function drawChart(){if(researchChart&&window.VT_PRO_CHART){window.VT_PRO_CHART.renderResearch(researchChart.points,researchChart.mint);return;}if(window.VT_PRO_CHART){window.VT_PRO_CHART.render(lastCandles,chartQuote,{market:selectedMarket,timeframe:$('market-timeframe').value,positions:[...asArray(state.positions),...asArray(state.paper?.positions)],strategy:state.markets?.[selectedMarket]?.strategy});applyPendingSignal();return;}const canvas=$('market-chart'),rect=canvas.parentElement.getBoundingClientRect(),dpr=Math.min(2,window.devicePixelRatio||1);if(rect.width<2)return;canvas.width=Math.round(rect.width*dpr);canvas.height=Math.round(rect.height*dpr);const g=canvas.getContext('2d');if(!g)return;g.scale(dpr,dpr);const W=rect.width,H=rect.height;g.clearRect(0,0,W,H);if(!lastCandles.length)return;const candles=lastCandles.slice(-120),values=candles.flatMap(c=>[Number(c.low),Number(c.high)]),min=Math.min(...values),max=Math.max(...values),pad=(max-min)*.12||max*.001||1,lo=min-pad,hi=max+pad,left=16,right=78,top=22,bottom=35,w=W-left-right,h=H-top-bottom,y=v=>top+(hi-v)/(hi-lo)*h;g.font='9px Consolas,monospace';g.lineWidth=1;for(let i=0;i<5;i++){const py=top+h*i/4,v=hi-(hi-lo)*i/4;g.strokeStyle='#2d2531';g.beginPath();g.moveTo(left,py);g.lineTo(W-right+8,py);g.stroke();g.fillStyle='#927e99';g.fillText(price(v),W-right+14,py+3);}const step=w/candles.length,bw=Math.max(1,Math.min(9,step*.6));candles.forEach((c,i)=>{const x=left+step*(i+.5),o=Number(c.open),cl=Number(c.close);g.strokeStyle=g.fillStyle=cl>=o?'#9bcbb0':'#dc8b9e';g.beginPath();g.moveTo(x,y(Number(c.high)));g.lineTo(x,y(Number(c.low)));g.stroke();g.fillRect(x-bw/2,Math.min(y(o),y(cl)),bw,Math.max(1,Math.abs(y(o)-y(cl))));});g.fillStyle='#9f879f';const stamps=[0,Math.floor(candles.length/2),candles.length-1];for(const [j,i]of stamps.entries()){const raw=candles[i].timestamp||candles[i].time,ts=utc(raw).replace(' UTC',''),label=ts.slice(5,16),width=g.measureText(label).width;g.fillText(label,j===0?left:j===2?W-right-width:left+w/2-width/2,H-10);}}
new ResizeObserver(()=>{if(currentPage==='markets'){if(window.VT_PRO_CHART)window.VT_PRO_CHART.resize();else drawChart();}}).observe($('market-chart').parentElement);
$('discover-tokens').addEventListener('click',()=>action($('discover-tokens'),async()=>{const d=await api('/markets/crypto/discover'),pools=d.tokens||d.pools||d.data||d.results||d;const rows=asArray(pools);table('token-results',[['Pool / token',r=>r.name||r.attributes?.name||r.symbol],['Address',r=>r.pool||r.address||r.attributes?.address||r.id],['Liquidity USD',r=>fmt(r.liquidity_usd??r.attributes?.reserve_in_usd)],['Source',r=>r.source||d.source||'GeckoTerminal']],rows);for(const r of rows){const b=node('button','button','Load '+(r.symbol||r.pool));b.onclick=()=>{setMarket('crypto');$('market-symbol').value='pool:'+r.pool;action(b,loadMarket);};$('token-results').append(b);}toast(rows.length+' provider records loaded.');}));
$('inspect-mint').addEventListener('click',()=>action($('inspect-mint'),async()=>{const mint=$('market-symbol').value.trim();if(!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(mint))throw new Error('Enter a Solana token mint address in the instrument field. A Kraken symbol or pool:address cannot be inspected as a mint.');$('mint-risk-result').hidden=false;text('mint-risk-result','Reading official Solana RPC mint metadata…');try{const result=await api('/markets/crypto/token-risk?mint='+encodeURIComponent(mint));text('mint-risk-result',JSON.stringify(result,null,2));}catch(e){text('mint-risk-result','Mint inspection unavailable: '+e.message);throw e;}}));
async function loadStrategy(){if(!token)return;try{const s=await api('/strategy');if(document.activeElement!==$('strategy-config'))$('strategy-config').value=JSON.stringify(s.config||s.strategy||s,null,2);}catch(e){toast(e.message,true);}}
$('strategy-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{let config;try{config=JSON.parse($('strategy-config').value);}catch(e){throw new Error('Configuration must be valid JSON.');}const result=await api('/strategy',{method:'PUT',body:config});$('strategy-config').value=JSON.stringify(result.config||result.strategy||result,null,2);toast('Strategy configuration validated and saved.');});});
$('backtest-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{const symbol=$('market-symbol').value.trim()||symbols[selectedMarket];if(!symbol)throw new Error('Select a provider instrument in Markets before researching historical data.');let config;try{config=JSON.parse($('strategy-config').value);}catch(e){throw new Error('Strategy configuration must be valid JSON.');}text('backtest-result','Loading historical provider candles and evaluating chronological research…');try{const result=await api('/research/backtest',{method:'POST',body:{market:selectedMarket,symbol,timeframe:['1m','5m','15m'].includes($('market-timeframe').value)?$('market-timeframe').value:'5m',count:Number($('backtest-count').value),config}});text('backtest-result',JSON.stringify(result,null,2));}catch(e){text('backtest-result','Historical research unavailable: '+e.message);throw e;}});});
$('ai-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{const body={provider:$('ai-provider').value,model:$('ai-model').value.trim(),api_key:$('ai-key').value,requests_per_minute:Number($('ai-rpm').value),max_tokens:Number($('ai-tokens').value),scan_interval_seconds:Number($('ai-interval').value)};await api('/settings/ai',{method:'POST',body});$('ai-key').value='';toast('AI provider saved to the encrypted local vault.');await refresh();});});
function tick(){text('utc-clock',new Date().toISOString().slice(11,19)+' UTC');}tick();setInterval(tick,1000);setInterval(()=>{if(token&&!document.hidden)refresh().catch(()=>{});},10000);
setInterval(()=>{if(token&&!document.hidden&&currentPage==='markets'&&lastCandles.length&&!marketLoading&&!researchChart&&!window.VT_PRO_CHART?.autoRefreshEnabled?.())loadMarket().catch(e=>toast(e.message,true));},30000);
async function boot(){renderState();setMarket('crypto');try{const health=await api('/health',{auth:false});const authStatus=await api('/auth/status',{auth:false});setupNeeded=!authStatus.initialized;const h=$('connection-health');h.className='pill healthy';h.replaceChildren(node('i'),document.createTextNode('LOCAL BACKEND ONLINE'));if(desktop?.get){const native=await desktop.get();rememberedAvailable=Boolean(native.rememberedLogin?.available);$('remember-label').hidden=!rememberedAvailable;text('remember-status',native.rememberedLogin?.reason||'Opt in while signing in to save a protected device credential.');}if(!token&&!setupNeeded&&desktop?.restoreDevice){try{const restored=await desktop.restoreDevice();if(restored.restored&&restored.token){token=restored.token;sessionTwoFactor=false;sessionStorage.setItem('vt_session',token);}}catch(e){text('auth-error','Saved login unavailable. Sign in with your password.');}}if(!token)showLogin();else await refresh();}catch(e){text('connection-health','BACKEND UNAVAILABLE');$('connection-health').className='pill failed';text('auth-error',e.message);setupNeeded=false;showLogin();}}
// Integrated feed diagnostics, isolated paper controls, and provider connection checks.
function renderPaper(){const p=state.paper;if(!p){pageRows('paper-history',[],'Simulated journal',renderPaper);text('paper-summary','Authenticate to inspect the simulated ledger.');$('paper-config').value='';$('paper-open').replaceChildren();$('paper-history').replaceChildren();return;}text('paper-summary','PAPER SIMULATION · '+p.config.currency+' balance '+fmt(p.balance)+' · equity '+fmt(p.equity)+' · realized net '+fmt(p.statistics.realized_net_pnl)+' · '+p.statistics.trades+' closed simulations · '+(p.valuation_state==='current'?'current observed valuation':'STALE / UNVERIFIED VALUATION — new risk blocked'));if(document.activeElement!==$('paper-config'))$('paper-config').value=JSON.stringify(p.config,null,2);const history=pageRows('paper-history',p.history||[],'Simulated journal',renderPaper);renderView('paper-history',history,()=>table('paper-history',[['Time',r=>utc(r.closed)],['Instrument',r=>r.order.symbol],['Side',r=>r.order.side],['Entry',r=>price(r.entry)],['Exit',r=>price(r.exit)],['Net simulated PnL',r=>fmt(r.net_pnl)],['Reason',r=>r.reason]],history),'history-data');renderView('paper-open',[p.config.currency,p.positions||[]],open=>{open.replaceChildren();for(const pos of p.positions||[]){const row=node('div','market-row'),b=node('button','button','Close simulated position');row.append(node('span','',pos.order.symbol+' · '+pos.order.side+' · '+pos.units+' @ '+price(pos.entry)+' · unrealized net '+fmt(pos.unrealized_net_pnl)+' '+p.config.currency+' · '+(pos.valuation_state==='current'?'observed':'stale valuation')),b);b.onclick=()=>action(b,async()=>{await api('/paper/positions/'+pos.id+'/close',{method:'POST'});await refresh();});open.append(row);}});}
$('paper-form').addEventListener('submit',e=>{e.preventDefault();action(e.submitter,async()=>{let config;try{config=JSON.parse($('paper-config').value);}catch{throw new Error('Paper configuration must be valid JSON.');}await api('/paper/config',{method:'PUT',body:config});await refresh();toast(config.enabled?'Paper simulation enabled. No broker orders will be sent.':'New paper orders stopped. Existing simulated positions remain monitored.');});});
$('feed-check').addEventListener('click',()=>action($('feed-check'),async()=>{
 const generation=marketGeneration,market=selectedMarket,symbol=$('market-symbol').value.trim(),timeframe=$('market-timeframe').value;
 text('feed-diagnostics','Checking quote and history separately…');
 const r=await api('/markets/'+market+'/diagnostics?symbol='+encodeURIComponent(symbol)+'&timeframe='+encodeURIComponent(timeframe));
 if(generation!==marketGeneration||market!==selectedMarket||symbol!==$('market-symbol').value.trim()||timeframe!==$('market-timeframe').value)return;
 text('feed-diagnostics',JSON.stringify(r,null,2));showClockReview(Object.values(r.checks||{}).map(check=>check.error));
}));
$('broker-instruments').addEventListener('click',()=>action($('broker-instruments'),async()=>{const market=selectedMarket,account=accountGeneration,r=await api('/markets/'+market+'/instruments');if(market!==selectedMarket||account!==accountGeneration)return;const list=$('broker-symbols');list.replaceChildren();for(const x of r.instruments||[]){const o=node('option');o.value=x.symbol;o.label=x.description||x.symbol;list.append(o);}text('feed-diagnostics','Loaded '+(r.instruments||[]).length+' '+market+' instrument suggestions from '+(r.provider||'provider')+'. Select the exact name from the instrument field suggestions, then check quotes and candles separately.');}));
$('ai-test').addEventListener('click',()=>action($('ai-test'),async()=>{text('ai-diagnostic','Validating saved provider and structured JSON response…');try{const r=await api('/settings/ai/test',{method:'POST'});text('ai-diagnostic',JSON.stringify(r,null,2));}catch(e){text('ai-diagnostic',JSON.stringify(e.data||{detail:e.message},null,2));throw e;}}));
$('warroom-search').addEventListener('input',()=>renderWarroom(warroomEvents));
window.addEventListener('vt-price-alert',e=>toast('Price alert: '+e.detail.symbol+' observed '+e.detail.price+' crossed '+e.detail.target));

async function loadAISettings(){if(!token)return;try{const c=await api('/settings/ai');$('ai-provider').value=c.provider||'groq';$('ai-model').value=c.model||'';$('ai-rpm').value=c.requests_per_minute||12;$('ai-tokens').value=c.max_tokens||650;$('ai-interval').value=c.scan_interval_seconds||60;text('ai-diagnostic',c.key_saved?'A provider key is saved in the local encrypted vault. Leave the key field blank to preserve it.':'No key is saved for this provider. Enter its API key locally.');}catch(e){text('ai-diagnostic',e.message);}}
$('ai-model-list').onclick=()=>action($('ai-model-list'),async()=>{const r=await api('/settings/ai/models',{method:'POST',body:{provider:$('ai-provider').value,api_key:$('ai-key').value}});const options=$('available-ai-models');options.replaceChildren();for(const id of r.models||[]){const o=node('option');o.value=id;options.append(o);}text('ai-diagnostic',(r.models||[]).length+' model IDs returned by the official provider API. Select an available model, save it, then run the structured connection test.');});
$('broker-diagnostic-test').onclick=()=>action($('broker-diagnostic-test'),async()=>{text('services-diagnostic','Checking native SDK, terminal, account, positions, history and instruments without submitting orders…');try{text('services-diagnostic',JSON.stringify(await api('/accounts/diagnostics',{method:'POST',body:{}}),null,2));await refresh();}catch(e){text('services-diagnostic',JSON.stringify(e.data||{detail:e.message},null,2));throw e;}});
$('services-check').onclick=()=>action($('services-check'),async()=>{const r=await api('/services/availability');text('services-diagnostic',JSON.stringify(r,null,2));});
$('attach-mt5').onclick=()=>action($('attach-mt5'),async()=>{
  // Honor an explicitly selected terminal; never choose silently among two.
  if($('broker-provider').value!=='mt5'){$('broker-provider').value='mt5';brokerFields();}let path=($('broker-path')?.value||'').trim();
  if(!path){
    const services=await api('/services/availability');
    const paths=services.mt5?.terminal_paths||[];
    if(paths.length>1)throw new Error('Multiple MT5 terminals found. Select MetaTrader 5 / HFM on the left and enter the HFM terminal executable path before clicking Attach.');
    if(paths.length===1)path=paths[0];
  }
  const credentials={market_timestamp_basis:$('broker-market-timestamp-basis').value,...(path?{path}:{})};
  await api('/accounts/connect',{method:'POST',body:{provider:'mt5',credentials}});brokerClockDirty=false;
  await refresh();
  text('services-diagnostic','Attached to the selected signed-in MT5 terminal. Live execution remains locked; read-only monitoring is available.');
});

$('research30-status').onclick=()=>action($('research30-status'),async()=>{const r=await api('/research/journal');text('research30-result',JSON.stringify(r,null,2));});
let researchLoading=false,researchState={},researchSelection=new Set();
function renderResearchTheses(){const r=researchState,theses=pageRows('research-theses',r.theses||[],'Research theses',renderResearchTheses,r.path||r.metadata?.path||'');renderView('research-theses',theses,root=>{root.replaceChildren();for(const row of theses){const d=row.detail||{},card=node('article','panel'),head=node('h3','',d.classification||row.stance);const chosen=node('input');chosen.type='checkbox';chosen.checked=researchSelection.has(row.mint);chosen.setAttribute('aria-label','Compare '+row.mint);chosen.onchange=()=>{if(chosen.checked)researchSelection.add(row.mint);else researchSelection.delete(row.mint);};card.append(chosen);card.append(head,node('p','source',row.mint+' · '+row.scored_utc+' · score '+row.score+' (rule-based, not a probability)'),node('p','',d.growth_hypothesis||d.thesis||'No verified growth hypothesis stored'),node('p','field-help','Measured strengths: '+(d.strengths||[]).join(' · ')),node('p','field-help','Risks / unknowns: '+[...(d.concerns||[]),...(d.unknowns||[])].join(' · ')));const actions=node('div','actions');for(const [label,fn]of [['Inspect evidence',async()=>text('research-evidence',JSON.stringify(row,null,2))],['Chart saved observations',async()=>{const data=await api('/research30/token/'+encodeURIComponent(row.mint)+'/observations');setMarket('crypto');$('market-symbol').value=row.mint;researchChart={points:data.observations,mint:row.mint};goto('markets');lastCandles=[];chartQuote=null;drawChart();$('chart-status').hidden=true;text('market-source','Original Research30 sampled observations · historical quotes, not trades or live OHLCV');text('quote-symbol',row.mint);text('quote-price','HISTORICAL RESEARCH');}],['Six-agent thesis debate',async()=>{await api('/research30/token/'+encodeURIComponent(row.mint)+'/debate',{method:'POST'});toast('Research council queued. Opinions remain separate from market evidence and order authorization.');}],['Scan with strategy / paper',async()=>{await api('/research30/token/'+encodeURIComponent(row.mint)+'/scan',{method:'POST'});toast('Added to measured strategy scans. Paper must be enabled separately; no real order authorized.');}]]){const b=node('button','button',label);b.type='button';b.onclick=()=>action(b,fn);actions.append(b);}card.append(actions);root.append(card);}if(!theses.length)root.append(node('p','empty','No persisted thesis records are available. Existing study must be connected and safely resumed; no observations are manufactured.'));});}
async function loadResearch(){if(researchLoading||!token)return;researchLoading=true;try{researchState=await api('/research30/state');const r=researchState;const meta=r.metadata||{};text('research-health',(r.phase||'UNAVAILABLE')+' · '+(r.collector_running_verified?'collector verified in this application':'collector not verified running here')+'\n'+(r.message||'')+'\nOriginal study: '+(meta.start_utc||r.expected_start_utc||'—')+' → '+(meta.end_utc||r.expected_end_utc||'—')+'\nCandidates: '+(meta.candidates??'unavailable')+' · observations: '+(meta.observations??'unavailable')+'\nLast quote: '+(meta.last_observation_utc||'unavailable')+'\nHeartbeat age seconds: '+(r.heartbeat_age_seconds??'unavailable'));if(document.activeElement!==$('research-path'))$('research-path').value=r.path||meta.path||$('research-path').value;text('research-gaps',JSON.stringify(r.gaps||[],null,2));text('research-gaps-summary',!r.available?'Collection coverage unavailable until the original journal is connected.':asArray(r.gaps).length?asArray(r.gaps).length+' recorded collection gaps in this snapshot. Inspect details for times and causes.':'No gap records returned. This alone does not establish complete collection.');text('research-ai-summary',asArray(r.assessments).length+' stored model assessments in this snapshot · '+(r.ai?.running?'Research model job running':r.ai?.error?'Research model job needs attention':'No active research model job')+'.');renderResearchTheses();text('research-ai',JSON.stringify({model_assessments:r.assessments||[],ai_job:r.ai||{},paper_simulation:r.paper_attribution||{}},null,2));}catch(e){text('research-health',e.message);}finally{researchLoading=false;}}
$('research-start').onclick=()=>action($('research-start'),async()=>{await api('/research30/start',{method:'POST',body:{path:$('research-path').value.trim()||null}});await loadResearch();});
$('research-pause').onclick=()=>action($('research-pause'),async()=>{await api('/research30/pause',{method:'POST'});await loadResearch();});
$('research-resume').onclick=()=>action($('research-resume'),async()=>{await api('/research30/resume',{method:'POST'});await loadResearch();});
$('research-refresh').onclick=()=>action($('research-refresh'),loadResearch);
$('research-compare').onclick=()=>table('research-comparison',[['Mint',r=>r.mint],['Classification',r=>r.detail?.classification||r.stance],['Score',r=>r.score],['As of UTC',r=>r.scored_utc],['Pool liquidity USD',r=>fmt(r.detail?.features?.liquidity_usd)],['1h momentum %',r=>fmt(r.detail?.features?.h1_change_pct)],['Missing evidence',r=>(r.detail?.unknowns||[]).join(' · ')]],(researchState.theses||[]).filter(r=>researchSelection.has(r.mint)));
$('research-outcomes').onclick=()=>action($('research-outcomes'),async()=>text('research-outcome-result',JSON.stringify(await api('/research30/outcomes'),null,2)));
setInterval(()=>{if(token&&!document.hidden&&currentPage==='research')loadResearch();},10000);

function showClockReview(errors){
 const relevant=errors.find(error=>error?.validation_reason==='timestamp_in_future'&&['utc','hfm_server','hfm_server_eu'].includes(error.timestamp_basis));
 let panel=$('market-clock-review');
 if(!relevant){if(panel)panel.hidden=true;return;}
 if(!panel){
  panel=node('div','market-clock-review');panel.id='market-clock-review';panel.setAttribute('role','status');
  const copy=node('p','');copy.id='market-clock-summary';panel.append(copy);
  const review=node('button','button','Review MT5 timestamp settings');review.type='button';review.id='review-market-clock';
  review.addEventListener('click',()=>action(review,async()=>{if(!window.VT_PRO_CHART?.openClockSettings)throw new Error('Open Wallet & Brokers to review the connected MT5 timestamp interpretation.');await window.VT_PRO_CHART.openClockSettings();}));
  panel.append(review);$('feed-diagnostics').insertAdjacentElement('beforebegin',panel);
 }
 const labels={utc:'UTC (SDK default)',hfm_server:'HFM calendar',hfm_server_eu:'HFM legacy EU clock'};
 const skew=typeof relevant.clock_skew_seconds==='number'&&Number.isFinite(relevant.clock_skew_seconds)?' Observed discrepancy: '+fmt(relevant.clock_skew_seconds,2)+' seconds.':'';
 text('market-clock-summary','MT5 is using '+labels[relevant.timestamp_basis]+'.'+skew+' Review this account’s provider clock interpretation. A synchronized PC and a broker server-time encoding are separate settings; no automatic timestamp shift is applied.');
 panel.hidden=false;
}
async function terminalApi(path,options){
 const result=await api(path,options);
 if(path==='/settings/mt5-time'&&options?.method==='PUT'){
  // A successful explicit clock change supersedes every old-policy request,
  // including requests for the same instrument and timeframe.
  brokerClockGeneration++;cancelMarketRequest();clearMarket();
  const basis={utc:'utc','hfm-server-calendar':'hfm_server','hfm-server-eu':'hfm_server_eu'}[result.market];
  if(basis){state.connection={...state.connection,market_timestamp_basis:basis};brokerClockDirty=false;syncBrokerClock();}
 }
 return result;
}
// Signal inspection uses the existing authenticated market loader. It never
// calls order or paper-entry endpoints, and cannot revive an older context.
function applyPendingSignal(){const pending=pendingSignalChart;if(!pending||!lastCandles.length)return;if(pending.intent!==signalChartIntent||pending.session!==sessionGeneration||pending.account!==accountGeneration||pending.record.market!==selectedMarket||pending.record.symbol!==$('market-symbol').value.trim()||pending.record.timeframe!==$('market-timeframe').value)return;pendingSignalChart=null;pending.applied=window.VT_PRO_CHART?.setSignal?.(pending.record)===true;}
async function openSignalChart(id){
 const intent=++signalChartIntent,session=sessionGeneration,account=accountGeneration,initialMarket=marketGeneration;
 const record=await api('/signals/'+encodeURIComponent(id));
 if(intent!==signalChartIntent||session!==sessionGeneration||account!==accountGeneration||initialMarket!==marketGeneration)return;
 if(record.id!==id||!window.VT_SIGNALS?.approved(record))throw Error('This signal does not have seven verified model approvals and valid market levels.');
 cancelMarketRequest();if(record.market!==selectedMarket)setMarket(record.market);clearMarket();$('market-symbol').value=record.symbol;$('market-timeframe').value=record.timeframe;goto('markets');
 const pending={record,intent,session,account,applied:false};pendingSignalChart=pending;const expected=marketGeneration+1;await loadMarket();
 if(intent!==signalChartIntent||session!==sessionGeneration||account!==accountGeneration||marketGeneration!==expected||record.market!==selectedMarket||record.symbol!==$('market-symbol').value.trim()||record.timeframe!==$('market-timeframe').value)return;
 applyPendingSignal();if(!lastCandles.length){pendingSignalChart=null;throw Error('Signal selected, but provider candles are unavailable. Check the feed; no chart history was invented.');}
 if(!pending.applied)throw Error('Signal levels could not be verified against the selected chart. Refresh the signal and try again.');
}
window.VT_PRO_CHART?.bind?.({api:terminalApi,toast,goto,
 getContext:()=>({market:selectedMarket,symbol:$('market-symbol').value.trim(),timeframe:$('market-timeframe').value}),
 isActive:()=>Boolean(token)&&currentPage==='markets',
 load:async(market,symbol,timeframe)=>{if(market!==selectedMarket)setMarket(market);const changed=symbol!==$('market-symbol').value.trim()||timeframe!==$('market-timeframe').value;$('market-symbol').value=symbol;$('market-timeframe').value=timeframe;if(changed){cancelMarketRequest();clearMarket();}await loadMarket();}
});
boot();
})();
