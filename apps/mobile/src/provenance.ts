export function isModelMessage(event:any):boolean {const p=event?.payload||{};return (event?.kind||event?.type)==='agent_message'&&!p.diagnostic_code&&p.model_generated!==false;}
export function isConversationEvent(event:any):boolean{return ['user_message','council_result','council_started'].includes(event?.kind||event?.type)||isModelMessage(event);}

/** Archived simulation events are not live account evidence. */
export function isLegacySimulationEvent(event:any):boolean{const kind=String(event?.kind||event?.type||''),p=event?.payload||{};return kind.includes('paper')||kind.startsWith('simulated_')||p.simulated===true||['PAPER_EVALUATION','PAPER_SIMULATION'].includes(p.mode||p.execution_mode);}
