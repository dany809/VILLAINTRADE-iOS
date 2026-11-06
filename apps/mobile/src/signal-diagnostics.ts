/** Scoped backend diagnostics. Withheld instruments never imply a failed scan worker. */
const escape=(value:any)=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const readable=(value:any,limit=500)=>typeof value==='string'?value.length>limit?value.slice(0,limit)+'…':value:'';
const object=(value:any)=>value&&typeof value==='object'&&!Array.isArray(value)?value:null;
const markets:Record<string,string>={forex:'Forex',gold:'Gold',stocks:'Stocks / CFDs',crypto:'Crypto / Solana'};
const timestamp=(value:any)=>typeof value==='number'&&Number.isFinite(value)&&Math.abs(value)<8640000000000?new Date(value*1000).toISOString().replace('T',' ').replace('.000Z',' UTC'):'Not recorded';
const reason=(value:any)=>typeof value==='string'?readable(value):readable(value?.detail||value?.reason||value?.message)||readable(value?.code)||'Diagnostic details are unavailable.';
const summary=(value:any)=>[readable(value?.symbol,80),reason(value)].filter(Boolean).join(' · ');
const hint=(value:any)=>typeof value?.hint==='string'&&value.hint.trim()?`<p class="signal-diagnostic-hint">${escape(readable(value.hint,800))}</p>`:'';
const scope=(value:any)=>['candidate','worker','provider'].includes(value?.scope)?value.scope:'recorded';
const scopeName:Record<string,string>={candidate:'Candidate withheld',worker:'Scanner issue',provider:'AI provider issue',recorded:'Recorded check'};
// Stable disclosure identities preserve expanded evidence when a new group is inserted.
const identity=(value:string)=>{let hash=2166136261;for(let i=0;i<value.length;i++)hash=Math.imul(hash^value.charCodeAt(i),16777619);return (hash>>>0).toString(16);};

export function scoutHealth(scout:any){
 const rawError=scout?.last_error,error=rawError?.scope==='candidate'?null:rawError,candidate=scout?.last_candidate||(rawError?.scope==='candidate'?rawError:null);
 if(error)return `<div class="notice error signal-health" role="status"><strong>${error.scope==='provider'?'AI provider needs attention':'Scanner needs attention'}</strong><p>${escape(summary(error))}</p>${hint(error)}</div>`;
 const cooldown=scout?.cooldown;
 if(cooldown?.active===true)return `<div class="notice signal-health" role="status"><strong>Provider cooldown</strong><p>${Number.isFinite(cooldown.remaining_seconds)?Math.ceil(Math.max(0,cooldown.remaining_seconds))+' seconds remaining. ':' '}No approvals are invented.</p></div>`;
 if(scout?.provider_configured===false)return '<div class="notice signal-health" role="status"><strong>AI provider is not configured</strong><p>Configure and test the provider on desktop before scanning.</p></div>';
 if(candidate)return `<div class="notice signal-health candidate" role="status"><strong>Last withheld candidate</strong><p>${escape(summary(candidate))}</p>${hint(candidate)}<small>This candidate was not published. Other instruments are checked separately.</small></div>`;
 return '';
}

export function scoutCurrent(scout:any){
 const current=object(scout?.current);
 if(scout?.status!=='scanning'||!current||!readable(current.symbol))return '';
 return `<p class="signal-current"><span>Currently checking</span><strong>${escape(readable(current.symbol,80))}</strong><small>${escape([markets[current.market]||readable(current.market),readable(current.timeframe)].filter(Boolean).join(' · '))}</small></p>`;
}

export function groupedDiagnostics(values:any){
 const rows=Array.isArray(values)?values:[],groups=new Map<string,{latest:any;records:any[];key:string}>();
 for(const value of rows){const record=object(value)||{detail:typeof value==='string'?value:'Unrecognized diagnostic record'};const key=JSON.stringify([scope(record),record.market,record.symbol,record.code,record.validation_reason,record.detail||record.reason||record.message]);let group=groups.get(key);if(!group){group={latest:record,records:[],key};groups.set(key,group);}group.records.push(value);if(Number(record.checked_at||0)>=Number(group.latest.checked_at||0))group.latest=record;}
 return {total:rows.length,groups:[...groups.values()].sort((a,b)=>Number(b.latest.checked_at||0)-Number(a.latest.checked_at||0))};
}

export function signalDiagnostics(data:any){
 const {total,groups}=groupedDiagnostics(data?.diagnostics),coverage=object(data?.coverage?.per_market)||{};
 const coverageRows=Object.entries(coverage).map(([market,values])=>`<div><strong>${escape(markets[market]||market)}</strong><span>${object(values)?Object.entries(values as Record<string,any>).filter(([,value])=>typeof value==='number'&&Number.isFinite(value)).map(([key,value])=>escape(key.replaceAll('_',' '))+': '+value).join(' · '):'Details unavailable'}</span></div>`).join('');
 const cards=groups.map(group=>{const record=group.latest,code=[record.code,record.validation_reason].filter(v=>typeof v==='string'&&v.trim()).map(v=>readable(v,120)).join(' · '),id='signal-diagnostic-'+identity(group.key);return `<article class="signal-diagnostic"><div class="signal-diagnostic-head"><div><span class="signal-diagnostic-scope">${scopeName[scope(record)]}</span><strong>${escape(readable(record.symbol,80)||'Scanner')}</strong><small>${escape([markets[record.market]||readable(record.market),readable(record.provider),readable(record.timeframe)].filter(Boolean).join(' · '))}</small></div><span class="signal-diagnostic-count">${group.records.length} recorded</span></div><p>${escape(reason(record))}</p>${code?`<code>${escape(code)}</code>`:''}${hint(record)}<small class="signal-diagnostic-time">Last recorded ${escape(timestamp(record.checked_at))}</small><details data-signal-disclosure="${id}"><summary id="${id}-summary">Technical details · original records</summary><pre>${escape(JSON.stringify(group.records,null,2))}</pre></details></article>`;}).join('');
 return `<details class="signal-diagnostics" data-signal-disclosure="diagnostics"><summary id="signal-diagnostics-summary">Coverage and withheld checks${total?' · '+total:''}</summary>${coverageRows?`<div class="signal-market-coverage">${coverageRows}</div>`:''}<p class="signal-diagnostics-count">${total?total+' recorded '+(total===1?'check':'checks')+' · '+groups.length+' distinct '+(groups.length===1?'issue':'issues')+'. Repeated checks are grouped; original records remain available below.':'No withheld checks recorded in the available diagnostic history.'}</p><div class="signal-diagnostic-list">${cards}</div><details data-signal-disclosure="diagnostic-configuration"><summary id="signal-diagnostic-config-summary">Technical configuration and coverage</summary><pre>${escape(JSON.stringify({config:data?.config,coverage:data?.coverage},null,2))}</pre></details></details>`;
}
