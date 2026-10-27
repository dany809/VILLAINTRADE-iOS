/* Desktop interactions use authenticated local endpoints; never synthesize activity. */
(()=>{'use strict';
const $=id=>document.getElementById(id), names=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'];
const descriptions=[
'Explores momentum and volume, and states where the evidence is incomplete.',
'Challenges exposure, liquidity, and unsupported confidence before a decision.',
'Examines chart evidence and separates observed changes from inferred structure.',
'Investigates missing security evidence; never claims an unperformed contract audit.',
'Questions liquidity and execution costs, including the limits of available quotes.',
'Challenges the consensus and explores what would invalidate the thesis.'
];
let selected=0, statuses=new Map(), busy=false;
function select(i){selected=i;document.querySelectorAll('#const-stage .node').forEach((b,j)=>{b.classList.toggle('selected',j===i);b.setAttribute('aria-pressed',String(j===i));});$('world-name').textContent=names[i];$('world-role').textContent=document.querySelectorAll('#const-stage .node strong')[i].textContent;$('world-description').textContent=descriptions[i];}
document.querySelectorAll('#const-stage .node').forEach((b,i)=>b.addEventListener('click',()=>select(i)));
$('motion').addEventListener('click',()=>{const paused=$('motion').getAttribute('aria-pressed')!=='true';$('motion').setAttribute('aria-pressed',String(paused));$('motion').textContent=paused?'Resume animation':'Pause animation';});
$('world-open').addEventListener('click',()=>{const card=document.querySelector('[data-agent-card="'+names[selected]+'"]');if(card){card.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth',block:'center'});const target=card.querySelector('button:not(:disabled)')||card;target.setAttribute('tabindex','-1');target.focus({preventScroll:true});}});
window.addEventListener('villaintrade:agents-updated',e=>{statuses=new Map((e.detail.agents||[]).map(a=>[a.name,a]));document.querySelectorAll('#const-stage .node').forEach(b=>{const a=statuses.get(b.dataset.member);b.querySelector('.node-state').textContent=!e.detail.available?'BACKEND UNAVAILABLE':a?.running?'MONITORING':'STOPPED';});});
function clearStudy(){for(const id of ['candidates','observations','priced','errors'])$('r30-'+id).textContent='—';$('r30-progress').value=0;$('r30-elapsed').textContent='—';$('r30-window').textContent='No journal loaded.';$('r30-last').textContent='Last completed scan unknown.';$('r30-coverage').replaceChildren();}
async function readStudy(){if(busy)return;busy=true;$('r30-refresh').disabled=true;$('r30-status').textContent='Reading existing journal…';try{const d=await api('/desktop/research30');clearStudy();$('r30-path').textContent=d.path||'';if(!d.available){$('r30-status').textContent=d.message;return;}const s=d.summary;$('r30-status').textContent=({RECENT_SCAN:'Recent scan recorded. This does not prove the collector is still running.',STALE:'No completed scan in the last 30 minutes. Check the collector on your PC.',COMPLETE:'Study window completed. Observations remain available.',NOT_STARTED:'Journal exists, but no study was started.',NO_COMPLETED_SCAN:'No completed scan recorded yet.'})[d.status]||d.status;
for(const [id,key] of [['candidates','candidates_discovered'],['observations','price_observations'],['priced','priced_candidates'],['errors','fetch_errors']])$('r30-'+id).textContent=String(s[key]);
$('r30-progress').value=Math.min(30,s.days_elapsed);$('r30-elapsed').textContent=s.days_elapsed+' / 30 days';$('r30-window').textContent=(s.start_utc||'Not started')+' → '+(s.end_utc||'—');$('r30-last').textContent='Last completed scan: '+(s.last_completed_scan_utc||'None')+' · Last quote: '+(s.last_observation_utc||'None');
for(const [h,v] of Object.entries(s.outcomes)){const tr=document.createElement('tr');for(const value of [h,v.covered_tokens,v.pending_tokens,v.missing_followup_tokens,v.pair_changed_tokens,v.never_priced_tokens]){const td=document.createElement('td');td.textContent=String(value);tr.append(td);}$('r30-coverage').append(tr);}
}catch(err){clearStudy();$('r30-status').textContent='Journal unavailable: '+err.message;}finally{busy=false;$('r30-refresh').disabled=false;}}
$('r30-refresh').addEventListener('click',readStudy);
$('refreshBtn').addEventListener('click',()=>{if($('page-observatory').classList.contains('active'))readStudy();});
window.addEventListener('villaintrade:page',e=>{if(e.detail.name==='observatory')readStudy();});
// Authenticated sessions already contain the API credential server-side.
if(location.pathname.startsWith('/ui/')){const n=$('agentsAuthNotice');n.firstChild.textContent='';for(const child of [...n.childNodes]){if(child.nodeType===3)child.textContent='';}n.querySelector('strong').textContent='Authenticated local session · ';n.querySelectorAll('code').forEach(x=>x.remove());n.querySelectorAll('strong:not(:first-child)').forEach(x=>x.remove());const info=document.createElement('p');info.textContent='Start monitoring checks backend connectivity. Use the War Room for AI research. Live trading is disabled.';n.prepend(info);}
})();
