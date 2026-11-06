import {describe,it,expect} from 'vitest';
import {executionMode,liveSessionStatus} from '../src/execution-mode';
describe('server safety modes',()=>{
 it('shows the bootstrap execution lock without inventing an emergency',()=>{
  const mode=executionMode({emergency_stop:true,emergency_engaged:false,execution_locked:true,paper_enabled:true});
  expect(mode.warning).toBe(false);expect(mode.text).toContain('Read-only monitoring');expect(mode.text).not.toContain('paper');expect(mode.text).not.toContain('Emergency');
 });
 it('preserves explicit and legacy saved stops',()=>{
  expect(executionMode({emergency_stop:true,emergency_engaged:true,execution_locked:true}).warning).toBe(true);
  expect(executionMode({emergency_stop:true}).text).toContain('Emergency stop engaged');
 });
 it('distinguishes faults from ordinary monitoring',()=>{
  expect(executionMode({system_fault:true}).text).toContain('System fault');
  expect(executionMode({execution_locked:true,paper_enabled:false}).text).toContain('Read-only monitoring');
 });
});

describe('desktop live-session display boundary',()=>{
 it('handles a malformed or null server status without breaking authenticated navigation',()=>{
  for(const live of [null,undefined,false,'invalid']){const mode=executionMode(null as any,live as any);expect(mode.warning).toBe(false);expect(mode.text).toContain('Read-only monitoring');}
 });
 it('accepts only unexpired explicitly live authorization without blockers',()=>{
  expect(liveSessionStatus({mode:'LIVE',active:true,expires_at:101,blockers:[]},100).active).toBe(true);
  for(const live of [{mode:'LIVE',active:true,expires_at:99},{mode:'LIVE',active:true,expires_at:101,blockers:['Disconnected']},{mode:'PAPER_SIMULATION',active:true,expires_at:101},{mode:'LIVE',active:true},{mode:'LIVE',active:false,expires_at:101}])expect(liveSessionStatus(live,100).active).toBe(false);
 });
 it('handles unavailable status and never claims phone trading authorization',()=>{
  expect(liveSessionStatus(null as any).active).toBe(false);expect(liveSessionStatus({}).label).toContain('unavailable');expect(executionMode({}, {mode:'LIVE',active:true,expires_at:Date.now()/1000+100}).text).toContain('phone is read-only');expect(executionMode({}, {mode:'LIVE',active:true,expires_at:1}).text).toContain('expired');
 });
});
