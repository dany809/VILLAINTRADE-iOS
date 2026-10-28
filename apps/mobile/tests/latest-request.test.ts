import {describe,it,expect,vi} from 'vitest';
import {LatestRequest} from '../src/latest-request';
const deferred=<T>()=>{let finish!:(value:T)=>void;return {promise:new Promise<T>(resolve=>{finish=resolve;}),finish:(value:T)=>finish(value)};};
describe('current instrument request ownership',()=>{
 it('an older slow instrument cannot replace a newer chart selection',async()=>{const gate=new LatestRequest(),old=deferred<string>(),newer=deferred<string>();const a=gate.run('crypto:SOLUSD:5m',()=>old.promise),b=gate.run('gold:XAU_USD:5m',()=>newer.promise);newer.finish('gold');expect(await b).toEqual({current:true,value:'gold'});old.finish('SOL');expect(await a).toEqual({current:false,value:'SOL'});});
 it('deduplicates concurrent requests for the same selection',async()=>{const gate=new LatestRequest(),pending=deferred<string>(),fetcher=vi.fn(()=>pending.promise);const a=gate.run('same',fetcher),b=gate.run('same',fetcher);pending.finish('quote');expect((await a).current).toBe(true);expect((await b).current).toBe(true);expect(fetcher).toHaveBeenCalledOnce();});
 it('locking invalidates in-flight market data',async()=>{const gate=new LatestRequest(),pending=deferred<string>();const request=gate.run('same',()=>pending.promise);gate.invalidate();pending.finish('private');expect((await request).current).toBe(false);});
});
