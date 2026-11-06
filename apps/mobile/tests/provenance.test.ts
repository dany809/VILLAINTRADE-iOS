import {describe,it,expect} from 'vitest';
import {isModelMessage,isConversationEvent,isLegacySimulationEvent,activeEvents} from '../src/provenance';
describe('conversation provenance',()=>{
 it('includes genuine structured model findings',()=>expect(isModelMessage({kind:'agent_message',payload:{model_generated:true}})).toBe(true));
 it('does not call an unavailable-provider diagnostic a model response even in legacy records',()=>expect(isModelMessage({kind:'agent_message',payload:{diagnostic_code:'AI_NOT_CONFIGURED'}})).toBe(false));
 it('excludes explicit nongenerated findings from conversation',()=>expect(isConversationEvent({kind:'agent_message',payload:{model_generated:false}})).toBe(false));
 it('retains user messages separately from operational audit events',()=>{expect(isConversationEvent({kind:'user_message'})).toBe(true);expect(isConversationEvent({kind:'discussion_unavailable'})).toBe(false);});
 it('tolerates missing records without inventing provenance',()=>expect(isModelMessage(null)).toBe(false));
});

describe('live account event separation',()=>{
 it('withholds archived paper council scope while preserving genuine current research',()=>{
  const finding={kind:'council_result',payload:{run_id:'archived-run',scope:'paper',mode:'analysis',model_generated:true,verdict:'BUY'}};
  expect(isConversationEvent(finding)).toBe(true);expect(isLegacySimulationEvent(finding)).toBe(true);
  for(const scope of ['research','live',undefined])expect(isLegacySimulationEvent({...finding,payload:{...finding.payload,scope}})).toBe(false);
  expect(isLegacySimulationEvent({kind:'user_message',payload:{message:'Discuss this paper about liquidity'}})).toBe(false);
  const linked=[{kind:'council_started',payload:{run_id:'archived-run',mode:'analysis'}},{kind:'agent_message',payload:{message_kind:'council_projection',council_run_id:'archived-run',model_generated:true}}];
  const current={kind:'agent_message',payload:{message_kind:'council_projection',council_run_id:'current-run',model_generated:true}};
  const raw=[...linked,finding,current],before=JSON.stringify(raw);
  expect(activeEvents(raw)).toEqual([current]);expect(activeEvents(linked,raw)).toEqual([]);
  expect(activeEvents([current],raw)).toEqual([current]);expect(JSON.stringify(raw)).toBe(before);
  expect(activeEvents([...linked,{...finding,payload:{...finding.payload,scope:undefined,mode:'PAPER_EVALUATION'}}])).toEqual([]);
 });
 it('excludes archived simulated financial events without treating user discussion as simulated results',()=>{
  expect(isLegacySimulationEvent({kind:'paper_order_recorded'})).toBe(true);expect(isLegacySimulationEvent({kind:'simulated_exit'})).toBe(true);expect(isLegacySimulationEvent({kind:'account_connected',payload:{simulated:true}})).toBe(true);expect(isLegacySimulationEvent({kind:'account_connected',payload:{source:'MT5'}})).toBe(false);expect(isLegacySimulationEvent({kind:'user_message',payload:{message:'Explain the old paper research'}})).toBe(false);
 });
});
