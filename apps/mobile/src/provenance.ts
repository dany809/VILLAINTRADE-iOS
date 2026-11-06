export function isModelMessage(event:any):boolean {const p=event?.payload||{};return (event?.kind||event?.type)==='agent_message'&&!p.diagnostic_code&&p.model_generated!==false;}
export function isConversationEvent(event:any):boolean{return ['user_message','council_result','council_started'].includes(event?.kind||event?.type)||isModelMessage(event);}

/** Archived simulation events are not live account evidence. */
export function isLegacySimulationEvent(event:any):boolean{const kind=String(event?.kind||event?.type||''),p=event?.payload||{};return kind.includes('paper')||kind.startsWith('simulated_')||p.scope==='paper'||p.simulated===true||['PAPER_EVALUATION','PAPER_SIMULATION'].includes(p.mode||p.execution_mode);}

/** Resolve archived council links before removing their result from active views. */
export function activeEvents(events:any[],context:any[]=events):any[]{
 const archived=new Set(context.filter(e=>(e?.kind||e?.type)==='council_result'&&isLegacySimulationEvent(e)).map(e=>e?.payload?.run_id).filter(id=>typeof id==='string'&&id.length>0));
 return events.filter(e=>!isLegacySimulationEvent(e)&&!archived.has(e?.payload?.run_id)&&!archived.has(e?.payload?.council_run_id));
}
