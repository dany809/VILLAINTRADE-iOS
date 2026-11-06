import {describe,it,expect} from 'vitest';
import {groupedDiagnostics,scoutHealth,scoutCurrent,signalDiagnostics} from '../src/signal-diagnostics';
const diagnostic={scope:'candidate',market:'crypto',symbol:'#ALGOUSDr',provider:'mt5',timeframe:'5m',code:'PROVIDER_DATA_INVALID',validation_reason:'timestamp_invalid',detail:'The provider returned an invalid market timestamp.',hint:'Run Check feed for this exact instrument.',provider_timestamp_raw:0,checked_at:100};
describe('scoped mobile signal diagnostics',()=>{
 it('groups repeated checks, retains exact original records and separates distinct failure scopes',()=>{
  const rows=[diagnostic,{...diagnostic,checked_at:102},{...diagnostic,scope:'worker',checked_at:103},{...diagnostic,symbol:'#AIB',checked_at:104}];
  const result=groupedDiagnostics(rows);expect(result.total).toBe(4);expect(result.groups).toHaveLength(3);expect(result.groups.map(g=>g.latest.checked_at)).toEqual([104,103,102]);expect(result.groups[2].records).toEqual(rows.slice(0,2));
 });
 it('shows withheld candidates neutrally while genuine provider or worker failures remain errors',()=>{
  const candidate=scoutHealth({last_candidate:diagnostic});expect(candidate).toContain('Last withheld candidate');expect(candidate).not.toContain('notice error');expect(candidate).not.toContain('Scanner needs attention');expect(candidate).toContain('This candidate was not published');
  expect(scoutHealth({last_error:diagnostic})).toBe(candidate);
  const provider=scoutHealth({last_error:{...diagnostic,scope:'provider'},last_candidate:diagnostic});expect(provider).toContain('AI provider needs attention');expect(provider).toContain('notice error');expect(provider).not.toContain('Last withheld candidate');
  expect(scoutHealth({last_error:{scope:'worker',detail:'Fixture worker failed'}})).toContain('Scanner needs attention');
 });
 it('only reports active cooldown and authentic supplied status, never fabricated success or remediation',()=>{
  expect(scoutHealth({cooldown:{active:false,remaining_seconds:0}})).toBe('');
  expect(scoutHealth({cooldown:{active:true,remaining_seconds:7.2}})).toContain('8 seconds remaining');
  expect(scoutHealth({provider_configured:false,last_candidate:diagnostic})).toContain('AI provider is not configured');
  expect(scoutHealth({last_candidate:diagnostic})).not.toMatch(/shift timestamps|change.*offset|successful/i);
 });
 it('renders readable grouped records, safely escapes text and keeps technical originals collapsed',()=>{
  const malicious={...diagnostic,hint:'<img src=x onerror=alert(1)>',detail:'<script>bad()</script>'};
  const markup=signalDiagnostics({diagnostics:[malicious,malicious],coverage:{per_market:{crypto:{eligible:5,scanned:2}}}});
  const node=document.createElement('div');node.innerHTML=markup;
  expect(node.querySelectorAll('.signal-diagnostic')).toHaveLength(1);expect(node.querySelector('.signal-diagnostics-count')!.textContent).toContain('2 recorded checks · 1 distinct issue');expect(node.querySelector('img,script')).toBeNull();expect(node.querySelector('.signal-diagnostic pre')!.textContent).toBe(JSON.stringify([malicious,malicious],null,2));expect(node.querySelector('details[open]')).toBeNull();expect(node.textContent).toContain('timestamp_invalid');
 });
 it('handles missing diagnostics honestly and shows current instrument only for an active scan',()=>{
  expect(signalDiagnostics(null)).toContain('No withheld checks recorded');expect(scoutCurrent({})).toBe('');expect(scoutCurrent({status:'waiting',current:{symbol:'#AIB'}})).toBe('');
  expect(scoutCurrent({status:'scanning',current:{market:'stocks',symbol:'#AIB',timeframe:'5m'}})).toContain('Currently checking');
 });
});
