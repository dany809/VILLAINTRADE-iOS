/** Mobile observes desktop authorization. It can stop a session, never start one. */
export function liveSessionStatus(live:Record<string,any>={},now=Date.now()/1000){
 if(!live||typeof live!=='object')live={};
 const expires=typeof live.expires_at==='number'&&Number.isFinite(live.expires_at)?live.expires_at:null;
 const blockers=Array.isArray(live.blockers)?live.blockers:[];
 const known=live.mode==='LIVE'&&typeof live.active==='boolean';
 const active=live.mode==='LIVE'&&live.active===true&&expires!==null&&expires>now&&blockers.length===0;
 return {active,expires,blockers,label:!known?'Live session status unavailable':active?'Desktop authorization active':live.active===true&&expires!==null&&expires<=now?'Desktop authorization expired':blockers.length?'Live session blocked':'Live session stopped',reason:typeof live.reason==='string'?live.reason:known?'Start requires fresh authentication and two-factor verification on desktop.':'Refresh the backend to verify desktop authorization status.'};
}
export function executionMode(health:Record<string,unknown>={},live:Record<string,any>={}){
 if(!health||typeof health!=='object')health={};
 if(!live||typeof live!=='object')live={};
 const emergency=typeof health.emergency_engaged==='boolean'?health.emergency_engaged:health.emergency_stop===true;
 if(emergency)return {warning:true,text:'Emergency stop engaged · new entries are blocked. Existing positions are not liquidated.'};
 if(health.system_fault===true)return {warning:true,text:'System fault · review broker reconciliation and audit diagnostics on desktop.'};
 const status=liveSessionStatus(live);
 if(status.active)return {warning:true,text:'Desktop live authorization active · this phone is read-only and can stop the session.'};
 if(live.active===true)return {warning:true,text:status.label+' · refresh the desktop status. No authorization is assumed.'};
 return {warning:false,text:'Read-only monitoring · live authorization is managed on desktop.'};
}
