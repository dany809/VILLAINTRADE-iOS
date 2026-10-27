/* VILLAINTRADE Stage 20: authenticated, shared-board AI research. No scripted replies or trades. */
(()=>{'use strict';
const root=document.getElementById('vt-warroom');if(!root)return;
const $=id=>root.querySelector('#'+id);
const agents=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'];
const glyph={Alpha:'α',Bravo:'β',Charlie:'χ',Delta:'δ',Echo:'ε',Foxtrot:'φ',You:'★'};
const color={Alpha:'#77e8bc',Bravo:'#fb9b9e',Charlie:'#7fb6ff',Delta:'#bd9bff',Echo:'#ffe086',Foxtrot:'#ffa377',You:'#6ccef7'};
let selected=null,task=null,renderKey='',busy=false,chatBusy=false,localStatus=null;
function info(v){$('wr-info').textContent=v;}
function state(s){$('wr-state').textContent=String(s).replaceAll('_',' ').toUpperCase();}
function csrf(){return document.cookie.split(';').map(x=>x.trim()).find(x=>x.startsWith('vt_csrf='))?.slice(8)||'';}
async function api(path,method='GET',body){
 const args={method,credentials:'same-origin',headers:{'Accept':'application/json'}};
 if(method!=='GET'){args.headers['Content-Type']='application/json';args.headers['X-VT-CSRF']=decodeURIComponent(csrf());args.body=JSON.stringify(body||{});}
 const response=await fetch('/war-room/'+path,args);const data=await response.json().catch(()=>({}));
 if(!response.ok){const detail=typeof data.detail==='string'?data.detail:('HTTP '+response.status);throw Error(detail.slice(0,100));}
 return data;
}
function el(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n;}
function fmt(value){return value===null||value===undefined||value===''?'UNKNOWN':String(value);}
function facts(room){const s=room?.snapshot||{};const a=s.provider_aggregates||{};
 $('wr-token').textContent=room?.mint||'No active investigation';
 $('wr-pair').textContent=s.pair?s.pair.slice(0,9)+'…'+s.pair.slice(-5):'—';
 $('wr-price').textContent=s.price_usd?'$'+s.price_usd:'—';
 $('wr-liquidity').textContent=s.liquidity_usd?'$'+Number(s.liquidity_usd).toLocaleString():'—';
 $('wr-model-calls').textContent=(room?.model_calls??0)+' / 12';
 $('wr-sync').textContent=s.observed_at?'Retrieved · '+new Date(s.observed_at).toLocaleTimeString():'Waiting for provider';
 const cov=$('wr-coverage');cov.replaceChildren();
 function line(title,value,klass){const r=el('div','wr-coverage-line '+(klass||''));r.append(el('span','',title),el('strong','',fmt(value)));cov.append(r);}
 if(!s.observed_at){cov.append(el('div','wr-coverage-missing','No saved provider snapshot for this room.'));return;}
 const legacy=!Object.hasOwn(s,'provider_aggregates');
 line('1h % change · provider',legacy?'NOT SAVED IN OLD ROOM':a.price_change_h1_pct===null?'NOT PROVIDED':fmt(a.price_change_h1_pct)+'%', 'wr-covered');
 line('24h % change · provider',legacy?'NOT SAVED IN OLD ROOM':a.price_change_h24_pct===null?'NOT PROVIDED':fmt(a.price_change_h24_pct)+'%', 'wr-covered');
 line('1h volume · provider',legacy?'NOT SAVED IN OLD ROOM':a.volume_h1_usd===null?'NOT PROVIDED':'$'+fmt(a.volume_h1_usd),'wr-covered');
 line('24h volume · provider',legacy?'NOT SAVED IN OLD ROOM':a.volume_h24_usd===null?'NOT PROVIDED':'$'+fmt(a.volume_h24_usd),'wr-covered');
 line('1h buys / sells',legacy?'NOT SAVED IN OLD ROOM':fmt(a.buys_h1)+' / '+fmt(a.sells_h1),'wr-covered');
 const missed=s.unavailable_verification||['OHLCV candle history','Independent token security audit','Executable swap quote / slippage','Authenticated latest trade tick'];
 cov.append(el('div','wr-coverage-missing','NOT VERIFIED: '+missed.join(' · ')));
}
function message(m){const person=m.role==='user'?'You':m.agent;const row=el('article','wr-msg'+(person==='You'?' wr-user-msg':''));row.style.setProperty('--wr-agent',color[person]||'#8ecfd1');
 const avatar=el('span','wr-avatar',glyph[person]||'?');avatar.setAttribute('aria-hidden','true');row.append(avatar);
 const main=el('div','wr-message');const by=el('div','wr-byline');let label='ROUND 1 / FIRST TAKE';
 if(m.role==='user')label='YOU / QUESTION';else if(m.phase==='rebuttal')label='ROUND 2 / CHALLENGE';else if(m.phase==='chat')label='INTERACTIVE / '+String(m.provider||'model').toUpperCase();
 by.append(el('b','',person),el('small','',label));if(m.reply_to)by.append(el('em','','↳ to '+m.reply_to));
 main.append(by,el('div','wr-bubble',m.body),el('div','wr-memo',(person==='You'?'Your saved message':'AI interpretation · unverified')+' · '+new Date(m.created).toLocaleTimeString()));row.append(main);return row;
}
async function showRoom(data){selected=data.id;state(data.state);facts(data);
 const running=['queued','fetching','round_one','round_two'].includes(data.state);
 $('wr-stop').disabled=!running;$('wr-launch').disabled=running||busy;$('wr-local-open').disabled=running||busy;
 const [legacy,extra]=[data.posts||[],data.interactive_posts||[]];
 const timeline=[...legacy.map((p,i)=>({...p,_id:'legacy-'+i})),...extra.map(p=>({...p,phase:'chat',_id:'chat-'+p.id}))]
   .sort((a,b)=>a.created.localeCompare(b.created)||a._id.localeCompare(b._id));
 const sig=data.id+'|'+timeline.map(x=>x._id).join(',');
 if(sig!==renderKey){renderKey=sig;const feed=$('wr-feed');const nearBottom=feed.scrollHeight-feed.scrollTop-feed.clientHeight<170;
  feed.replaceChildren();if(!timeline.length)feed.append(el('div','wr-empty',running?'Fetching public evidence / waiting for real model responses…':'No messages yet. Ask an agent below.'));
  for(const post of timeline)feed.append(message(post));if(nearBottom)feed.scrollTop=feed.scrollHeight;
 }
 const counts={};for(const p of timeline)if(p.role!=='user')counts[p.agent]=(counts[p.agent]||0)+1;
 root.querySelectorAll('.wr-person').forEach(p=>p.classList.toggle('on',!!counts[p.dataset.agent]));
 if(data.state==='failed')info('Debate stopped: '+(data.error||'Provider unavailable')+'. Existing posts and local chat remain usable.');
 else if(data.state==='complete')info('Research room saved. You can now join the conversation below. No trades.');
 else if(data.state==='interrupted')info('Original debate interrupted; saved posts can still be discussed.');
 else info('Council '+String(data.state).replaceAll('_',' ')+' · only genuine provider replies are shown.');
}
async function refresh(){if(!selected)return;try{const id=selected;const [r,h]=await Promise.all([api('status/'+id),api('stage20/history/'+id)]);if(id===selected){r.interactive_posts=h.posts;await showRoom(r);}}
 catch(err){info('Unable to retrieve conversation: '+err.message);}}
function watch(){if(task)clearInterval(task);refresh();task=setInterval(()=>{if(!document.hidden)refresh();},2200);}
async function recents(){try{const r=await api('recent');const box=$('wr-recent');box.replaceChildren();
 for(const x of r.rooms.slice(0,7)){const btn=el('button','',x.mint.slice(0,5)+'… · '+x.state);btn.type='button';btn.title=x.created;
 btn.addEventListener('click',()=>{selected=x.id;renderKey='';watch();});box.append(btn);}
 if(!selected&&r.rooms.length){selected=r.rooms[0].id;watch();}}
 catch(err){info('Sign into the local authenticated dashboard: '+err.message);}}
function keyError(err){if(err.message==='GROQ_RATE_LIMIT')return 'Groq quota reached. Select LOCAL Ollama or wait for the provider to reset; no automatic retries.';
 if(err.message==='OLLAMA_OFFLINE')return 'Local Ollama is not running. Install Ollama and run: ollama serve (if needed).';
 if(err.message==='LOCAL_MODEL_NOT_INSTALLED')return 'Local model missing. In PowerShell run: ollama pull llama3.2:3b';
 if(err.message==='LOCAL_TIMEOUT')return 'Local CPU inference timed out. Try a smaller installed model.';
 return err.message;}
$('wr-start-form').addEventListener('submit',async e=>{e.preventDefault();if(busy)return;busy=true;
 $('wr-launch').disabled=true;try{const r=await api('start','POST',{mint:$('wr-mint').value.trim(),question:$('wr-question').value.trim(),share_public_evidence_with_groq:$('wr-consent').checked});selected=r.id;renderKey='';watch();await recents();}
 catch(err){info('Cannot start Groq debate: '+keyError(err));}finally{busy=false;$('wr-launch').disabled=false;}});
$('wr-local-open').addEventListener('click',async()=>{if(busy)return;busy=true;$('wr-local-open').disabled=true;
 try{const mint=$('wr-mint').value.trim();if(!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(mint))throw Error('Enter a valid public Solana mint first.');
 const r=await api('stage20/open-local','POST',{mint,question:$('wr-question').value.trim()});selected=r.id;renderKey='';watch();await recents();$('wr-chat-health').textContent='Local room opened using a real public snapshot; ask an agent. Live market data still requires internet.';}
 catch(err){info('Cannot open local room: '+keyError(err));}finally{busy=false;$('wr-local-open').disabled=false;}});
$('wr-stop').addEventListener('click',async()=>{if(!selected)return;try{await api('cancel/'+selected,'POST');info('Cancelling original debate…');}catch(err){info(keyError(err));}});
$('wr-chat-provider').addEventListener('change',()=>{$('wr-chat-consent').required=$('wr-chat-provider').value==='groq';});
$('wr-chat-form').addEventListener('submit',async e=>{e.preventDefault();if(chatBusy)return;
 if(!selected){$('wr-chat-health').textContent='Select an existing debate or open a public research room first.';return;}
 const provider=$('wr-chat-provider').value;const agent=$('wr-chat-agent').value;const msg=$('wr-chat-text').value.trim();
 if(!msg)return;if(provider==='groq'&&!$('wr-chat-consent').checked){$('wr-chat-health').textContent='Check the cloud consent box before sending anything to Groq.';return;}
 chatBusy=true;$('wr-chat-send').disabled=true;$('wr-chat-health').textContent='Waiting for '+(provider==='local'?'your local CPU model':'Groq')+'… this can take time.';
 try{await api('stage20/chat/'+selected,'POST',{agent,message:msg,provider,share_public_evidence_with_groq:provider==='groq'&&$('wr-chat-consent').checked});
 $('wr-chat-text').value='';$('wr-chat-consent').checked=false;$('wr-chat-health').textContent='Reply saved. All agents can see it on subsequent prompts.';
 }catch(err){$('wr-chat-health').textContent='No AI reply: '+keyError(err)+' Your question may still be saved to the local journal.';}
 finally{chatBusy=false;$('wr-chat-send').disabled=false;await refresh();}});
for(const name of agents){const tag=el('div','wr-person',glyph[name]+' '+name);tag.dataset.agent=name;tag.style.setProperty('--wr-agent',color[name]);$('wr-roster').append(tag);}
async function refreshCloudStatus(){try{const g=await api('health');$('wr-provider').textContent=g.provider_configured?'GROQ CONFIGURED':'GROQ NOT CONFIGURED';}catch{$('wr-provider').textContent='PROVIDER STATUS UNAVAILABLE';}}
window.addEventListener('villaintrade:providers-updated',refreshCloudStatus);
window.addEventListener('villaintrade:page',e=>{if(e.detail.name==='warroom')refreshCloudStatus();});
(async()=>{refreshCloudStatus();try{const h=await api('stage20/health');localStatus=h;
 $('wr-chat-health').textContent=h.model_installed?'LOCAL READY · '+h.local_model : h.ollama_online?'Ollama online; install local model: ollama pull '+h.local_model:'LOCAL OFFLINE · optional install: Ollama + '+h.local_model;
 }catch(err){$('wr-chat-health').textContent='Unable to check providers: '+err.message;}
 await recents();})();
})();
