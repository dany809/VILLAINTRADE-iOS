/* Compact, informational decisions. No execution endpoint is called by this module. */
(()=>{'use strict';
 const cards=new Map();
 let expirations=new WeakMap();
 const el=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls||'';if(text!=null)e.textContent=String(text);return e;};
 const date=t=>Number.isFinite(Number(t))?new Date(Number(t)*1000).toISOString().replace('T',' ').replace(/\.\d+Z$/,' UTC'):'Unavailable';
 const block=(title,text)=>{const s=el('section','council-why-section');s.append(el('h4','',title),el('p','',text||'Not supplied'));return s;};
 function detail(title){const d=el('details','council-expand');d.append(el('summary','',title));return d;}
 function detailsView(record){
  const root=el('div','council-why-content'),r=record.result||{};
  root.append(block('The decision',r.reason));
  if(r.strongest_support)root.append(block('Strongest support',r.strongest_support));
  if(r.counterargument)root.append(block('Strongest objection',r.counterargument));
  const blockers=[...(r.blockers||[]),...(r.limitations||[])];
  if(blockers.length)root.append(block('Unknowns & blockers',[...new Set(blockers)].join('\n')));
  if((r.changes_needed||[]).length)root.append(block('What would change this',r.changes_needed.join('\n')));
  for(const [name,failure] of Object.entries(record.failures||{})){const d=failure.diagnostic||{};root.append(block(name+' unavailable',[d.code||failure.code,d.provider,d.model,d.http_status,d.provider_code,d.remediation].filter(Boolean).join(' · ')));}
  const team=el('div','council-positions');
  for(const a of r.agents||[]){const row=el('article','council-position');row.append(el('b','',a.name),el('span','',a.stance),el('p','',a.summary));team.append(row);}
  if(team.childNodes.length)root.append(block('Specialist positions','Independent initial views; later revisions remain recorded below.'),team);
  const evidence=detail('Supporting observations');
  evidence.append(el('p','council-footnote','Provider observations and application state, not independent guarantees. Retrieval time is not market-event time.'));
  for(const e of record.snapshot?.evidence||[]){const row=el('div','council-evidence-row');row.append(el('b','',e.path),el('code','',e.value),el('small','',e.evidence_ref+' · '+e.source+' · '+(e.event_time?date(e.event_time):'Event time unavailable')+' · '+e.availability));evidence.append(row);}
  root.append(evidence);
  const discussion=detail('Recorded specialist discussion');
  discussion.append(el('p','council-footnote','Actual application messages and concise rationales—not a model’s private chain-of-thought.'));
  for(const m of record.messages||[]){const row=el('article','council-private-message');row.dataset.messageRef=m.message_ref;row.append(el('b','',m.sender+' → '+m.recipient),el('small','',m.kind+' · round '+m.round+' · '+date(m.created_at)),el('p','',m.content));
   if(m.reply_to)row.append(el('small','','In reply to '+m.reply_to));
   if(m.evidence_refs?.length)row.append(el('small','','References: '+m.evidence_refs.join(', ')));
   if(m.payload?.prior_stance)row.append(el('small','','Position: '+m.payload.prior_stance+' → '+m.payload.stance));
   if(m.payload?.disposition)row.append(el('small','','Responder assessment: '+m.payload.disposition));
   discussion.append(row);
  }
  root.append(discussion,el('p','council-footnote','Informational recommendation only. No order was submitted.'));
  return root;
 }
 function render(result,{api}={}){
  const cacheKey=JSON.stringify(result);
  const cached=cards.get(result.run_id);if(cached?.key===cacheKey){cached.expire();return cached.card;}
  const card=el('article','council-decision-card');card.dataset.runId=result.run_id;
  const asset=result.asset||{},head=el('div','council-decision-head');
  const identity=el('div','council-decision-identity');identity.append(el('small','','COUNCIL / '+String(asset.market||'RESEARCH').toUpperCase()),el('b','',asset.symbol==='unselected'?'Research':asset.symbol));
  head.append(identity);
  const question=result.mode==='question';
  const expired=!question&&Number(result.valid_until)<=Date.now()/1000;
  const label=question?(result.status==='complete'?'ANSWER':'UNAVAILABLE'):expired&&result.verdict!=='UNAVAILABLE'?'STALE':result.verdict||'UNAVAILABLE';
  const verdict=el('strong','council-verdict',label);verdict.dataset.verdict=label;head.append(verdict);card.append(head);
  if(question)card.append(el('p','council-answer',result.answer||result.reason));
  const foot=el('div','council-decision-foot');foot.append(el('small','',date(result.created_at)+(result.scope==='paper'?' · Paper simulation, not a live order':' · Research, not an order')+(result.mode!=='question'&&result.freshness!=='verified'?' · No verified live quote':'')));
  const why=el('button','council-why-button','Why?');why.type='button';why.setAttribute('aria-expanded','false');why.setAttribute('aria-label','Why this council result?');
  const panel=el('section','council-why');panel.id='why-'+result.run_id;panel.hidden=true;why.setAttribute('aria-controls',panel.id);
  let loaded=false;
  why.addEventListener('click',async()=>{
   const opening=panel.hidden;panel.hidden=!opening;why.setAttribute('aria-expanded',String(opening));
   if(!opening||loaded)return;
   panel.replaceChildren(el('p','','Loading recorded evidence…'));why.disabled=true;
   try{const record=await api('/council/decisions/'+encodeURIComponent(result.run_id));if(!card.isConnected)return;panel.replaceChildren(detailsView(record));loaded=true;}
   catch(error){if(error.stale||!card.isConnected)return;panel.replaceChildren(el('p','','Details unavailable: '+error.message));}
   finally{why.disabled=false;}
  });
  foot.append(why);card.append(foot);
  if(expired)card.append(el('p','council-state-warning','Historical result. Refresh the analysis before relying on it.'));
  else if(result.status!=='complete')card.append(el('p','council-state-warning',result.reason||'The council is incomplete.'));
  card.append(panel);
  const expire=()=>{if(question||result.verdict==='UNAVAILABLE'||verdict.dataset.verdict==='STALE'||!(Number(result.valid_until)<=Date.now()/1000))return;verdict.textContent='STALE';verdict.dataset.verdict='STALE';let warning=card.querySelector('.council-state-warning');if(!warning){warning=el('p','council-state-warning');card.insertBefore(warning,panel);}warning.textContent='Historical result. Refresh the analysis before relying on it.';};
  expirations.set(card,expire);cards.set(result.run_id,{key:cacheKey,card,expire});if(cards.size>40)cards.delete(cards.keys().next().value);return card;
 }
 // Reuse is capped at 40 cards; expiry must cover every connected decision.
 // Weak tracking retains no detached DOM after the reuse cache releases it.
 setInterval(()=>{for(const card of document.querySelectorAll('.council-decision-card'))expirations.get(card)?.();},1000);
 window.VT_COUNCIL_UI=Object.freeze({render,detailsView,clear:()=>{cards.clear();expirations=new WeakMap();}});
})();
