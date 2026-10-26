import {describe,it,expect} from 'vitest';
import {isModelMessage,isConversationEvent} from '../src/provenance';
describe('conversation provenance',()=>{
 it('includes genuine structured model findings',()=>expect(isModelMessage({kind:'agent_message',payload:{model_generated:true}})).toBe(true));
 it('does not call an unavailable-provider diagnostic a model response even in legacy records',()=>expect(isModelMessage({kind:'agent_message',payload:{diagnostic_code:'AI_NOT_CONFIGURED'}})).toBe(false));
 it('excludes explicit nongenerated findings from conversation',()=>expect(isConversationEvent({kind:'agent_message',payload:{model_generated:false}})).toBe(false));
 it('retains user messages separately from operational audit events',()=>{expect(isConversationEvent({kind:'user_message'})).toBe(true);expect(isConversationEvent({kind:'discussion_unavailable'})).toBe(false);});
 it('tolerates missing records without inventing provenance',()=>expect(isModelMessage(null)).toBe(false));
});
