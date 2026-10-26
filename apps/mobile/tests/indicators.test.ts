import {describe,it,expect} from 'vitest';
import {moving,rsi,sampledDrawdown} from '../src/indicators';
describe('displayed-candle indicators',()=>{
 it('SMA has no values before its warmup',()=>expect(moving([1,2,3,4,5],3)).toEqual([null,null,2,3,4]));
 it('EMA seeds from mean and smooths subsequent closes',()=>expect(moving([1,2,3,7],3,true)).toEqual([null,null,2,4.5]));
 it('RSI increasing history is 100 after fourteen deltas',()=>{const values=rsi(Array.from({length:20},(_,i)=>i+1));expect(values.slice(0,14)).toEqual(Array(14).fill(null));expect(values.slice(14)).toEqual(Array(6).fill(100));});
 it('RSI flat history is neutral rather than a division error',()=>expect(rsi(Array(20).fill(5)).slice(14)).toEqual(Array(6).fill(50)));
 it('RSI declining history is zero',()=>expect(rsi(Array.from({length:20},(_,i)=>30-i)).slice(14)).toEqual(Array(6).fill(0)));
 it('sampled equity drawdown uses running peaks',()=>expect(sampledDrawdown([{equity:100},{equity:120},{equity:90},{equity:110}])).toBe(.25));
 it('missing/invalid equity never invents a drawdown',()=>{expect(sampledDrawdown([])).toBeNull();expect(sampledDrawdown([{equity:100}])).toBeNull();expect(sampledDrawdown([{equity:0},{equity:1}])).toBeNull();});
});
