export function isModelMessage(event:any):boolean {const p=event?.payload||{};return (event?.kind||event?.type)==='agent_message'&&!p.diagnostic_code&&p.model_generated!==false;}
export function isConversationEvent(event:any):boolean{return (event?.kind||event?.type)==='user_message'||isModelMessage(event);}
