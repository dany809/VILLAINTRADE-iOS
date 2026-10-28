import {describe,it,expect} from 'vitest';
import {executionMode} from '../src/execution-mode';
describe('server safety modes',()=>{
 it('shows the bootstrap execution lock without inventing an emergency',()=>{
  const mode=executionMode({emergency_stop:true,emergency_engaged:false,execution_locked:true,paper_enabled:true});
  expect(mode.warning).toBe(false);expect(mode.text).toContain('paper simulation enabled');expect(mode.text).not.toContain('Emergency');
 });
 it('preserves explicit and legacy saved stops',()=>{
  expect(executionMode({emergency_stop:true,emergency_engaged:true,execution_locked:true}).warning).toBe(true);
  expect(executionMode({emergency_stop:true}).text).toContain('Emergency stop engaged');
 });
 it('distinguishes faults from ordinary monitoring',()=>{
  expect(executionMode({system_fault:true}).text).toContain('System fault');
  expect(executionMode({execution_locked:true,paper_enabled:false}).text).toContain('read-only monitoring');
 });
});
