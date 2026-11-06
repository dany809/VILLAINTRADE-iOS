import {describe,it,expect} from 'vitest';
import {approvedSignal,signalStatus,signalLevels,signalCards,signalsView} from '../src/signals';
const record=()=>({id:'a'.repeat(32),mode:'LIVE_RESEARCH',execution_authorized:false,provider:'FIXTURE',market:'forex',symbol:'EURUSD',timeframe:'5m',side:'buy',entry:1.1,stop:1.09,target:1.12,created_at:100,expires_at:200,status:'active',approval_count:7,required_approvals:7,reason:'Recorded evidence',votes:Array.from({length:7},(_,i)=>({agent_id:i+1,name:'Fixture '+i,decision:'approve',approved:true,model_generated:true,reason:'Engineering fixture',evidence_keys:['strategy']}))});
describe('server-published mobile signals',()=>{
 it('requires seven distinct genuine approvals, exact geometry and explicit identity',()=>{
  expect(approvedSignal(record())).toBe(true);
  for(const mutate of [(s:any)=>s.mode='PAPER_EVALUATION',(s:any)=>s.mode='LIVE',(s:any)=>s.execution_authorized=true,(s:any)=>s.provider=' ',(s:any)=>s.reason='',(s:any)=>s.votes[0].reason=' ',(s:any)=>s.votes[0].evidence_keys=[],(s:any)=>s.votes[0].evidence_keys=[' '],(s:any)=>s.votes.pop(),(s:any)=>s.votes[6].agent_id=1,(s:any)=>s.votes[2].approved=false,(s:any)=>s.votes[2].model_generated=false,(s:any)=>s.votes[0].decision='abstain',(s:any)=>s.entry=NaN,(s:any)=>s.stop=1.11,(s:any)=>s.market='unknown',(s:any)=>s.timeframe='bad',(s:any)=>s.expires_at=99]){const s=record();mutate(s);expect(approvedSignal(s)).toBe(false);}
 });
 it('retains historical approved levels, expires locally and never upgrades invalidation',()=>{
  const s=record();expect(approvedSignal(s)).toBe(true);if(!approvedSignal(s))throw Error();
  expect(signalStatus(s,150)).toBe('active');expect(signalStatus(s,201)).toBe('expired');s.status='invalidated';expect(signalStatus(s,150)).toBe('invalidated');
  const overlay=signalLevels(s,'forex','EURUSD','5m',150);expect(overlay.shapes.map(x=>x.y0)).toEqual([1.1,1.09,1.12]);expect(overlay.shapes.every(x=>x.editable===false)).toBe(true);expect(overlay.annotations[0].text).toContain('Historical');
  for(const context of [['forex','GBPUSD','5m'],['gold','EURUSD','5m'],['forex','EURUSD','1m']])expect(signalLevels(s,...context as [string,string,string]).shapes).toEqual([]);
 });
 it('withholds malformed approvals and escapes provider/model content',()=>{
  const s=record();s.symbol='<img src=x onerror=alert(1)>';s.reason='<script>unsafe</script>';
  const markup=signalCards({signals:[s,{...s,votes:[]}]},{market:'',status:'',search:''});
  expect(markup).toContain('&lt;script&gt;unsafe');expect(markup).not.toContain('<script>');expect(markup).toContain('invalid signal record');expect((markup.match(/data-signal-chart=/g)||[])).toHaveLength(1);
 });
 it('allows pausing an in-flight one-shot scan even when continuous scanning is disabled',()=>{
  const markup=signalsView({scout:{enabled:false,status:'scanning'},signals:[]},false,'',{market:'',status:'',search:''},0);
  expect(markup).toMatch(/data-action="signals-pause" >Pause/);
  expect(markup).toMatch(/data-action="signals-scan" disabled/);
  const interrupted=signalsView({scout:{enabled:true,running:false,status:'interrupted'},signals:[]},false,'',{market:'',status:'',search:''},0);
  expect(interrupted).toMatch(/data-action="signals-start" >Resume Scout/);
  const waiting=signalsView({scout:{enabled:true,running:true,status:'waiting',cooldown:{active:false}},signals:[]},false,'',{market:'',status:'',search:''},0);
  expect(waiting).toMatch(/data-action="signals-scan" disabled/);expect(waiting).not.toContain('Provider cooldown');
 });
 it('distinguishes verified preflight estimates from confirmed live fills and returns',()=>{
  const markup=signalsView({signals:[{...record(),expected_cost:.5,net_rr:2}]},false,'',{market:'',status:'',search:''},0);
  expect(markup).toContain('Estimated net R');expect(markup).toContain('Preflight costs');expect(markup).toContain('recorded verified broker preflight');expect(markup).toContain('not confirmed fills or returns');expect(markup).not.toContain('Modeled');expect(markup).not.toContain('fees and slippage are assumptions');
 });
 it('describes loaded-page filters and unavailable scanner data without invented records',()=>{
  const markup=signalsView(null,false,'Network unavailable',{market:'',status:'',search:''},0);
  expect(markup).toContain('No unanimously approved signals yet');expect(markup).toContain('Live-market research only');expect(markup).toContain('Network unavailable');expect(markup).not.toContain('data-signal-chart=');
 });
});
