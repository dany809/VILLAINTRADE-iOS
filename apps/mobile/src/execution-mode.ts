/** New backends distinguish the bootstrap live lock from a real intervention.
 * Old backends remain conservative: a saved stop is treated as an emergency. */
export function executionMode(health: Record<string,unknown> = {}) {
  const emergency = typeof health.emergency_engaged === 'boolean'
    ? health.emergency_engaged : health.emergency_stop === true;
  if (emergency) return {warning:true,text:'Emergency stop engaged · new entries are blocked. Existing positions are not liquidated.'};
  if (health.system_fault === true) return {warning:true,text:'System fault · review broker reconciliation and audit diagnostics on desktop.'};
  if (health.execution_locked === true) return {warning:false,text:'Live execution locked · '+(health.paper_enabled === true?'paper simulation enabled.':'read-only monitoring available.')};
  return {warning:false,text:'Synchronized with your backend · research is not trade authorization.'};
}
