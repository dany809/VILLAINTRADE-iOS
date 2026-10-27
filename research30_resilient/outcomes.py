"""As-of bounded prospective sampled outcomes, never actual execution PnL.
Retrospectively reconstructed labels are excluded from prospective success.
Missing quotes and changed pools remain visible in denominator coverage. Sampled
extrema do not represent the true unobserved intraperiod highs and lows.
"""
from __future__ import annotations
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
import json,math
from .service import db_connect
from research30.core import parse_time

HORIZONS=((1,'1h',45),(6,'6h',90),(24,'24h',180),(168,'7d',360))
UPWARD_STANCES={'HIGH_INTEREST','BUILDING_THESIS','STRONG THESIS','DEVELOPING THESIS','STRONG_THESIS','DEVELOPING_THESIS'}
CLASSIFICATIONS={'HIGH_INTEREST':'STRONG THESIS','BUILDING_THESIS':'DEVELOPING THESIS',
 'UNCONFIRMED':'INSUFFICIENT EVIDENCE','FADE_OR_AVOID':'BROKEN THESIS'}

def _positive_price(value):
 if isinstance(value,bool):return None
 try:number=float(value)
 except (ValueError,TypeError,OverflowError):return None
 return number if math.isfinite(number) and number>0 else None

def _new_group():
 return {label:{'observed':[],'pending':0,'missing':0,'pool_changed':0,'mfe':[],'mae':[]} for _,label,_ in HORIZONS}

def _change(value,initial):
 result=100*(value/initial-1)
 return result if math.isfinite(result) else None

def evaluate_sampled_outcomes(path,asof=None):
 asof=asof or datetime.now(timezone.utc)
 if asof.tzinfo is None or asof.utcoffset() is None:raise ValueError('Timezone-aware asof timestamp required')
 first,excluded,invalid={},Counter(),Counter()
 with db_connect(path) as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research19_theses'").fetchone():return {}
  scores=list(db.execute('SELECT mint,scored_utc,bucket_utc,pair,stance,score,content_json FROM research19_theses ORDER BY scored_utc,bucket_utc'))
  quotes=list(db.execute('SELECT id,mint,seen_utc,bucket_utc,price_usd,pair FROM observations ORDER BY seen_utc,id'))
 observations=defaultdict(list)
 for observation_id,mint,seen,bucket,price,pair in quotes:
  try:stamp=parse_time(seen)
  except (ValueError,TypeError,OverflowError):continue
  price=_positive_price(price)
  if stamp<=asof and price is not None:observations[mint].append((stamp,bucket,price,pair,observation_id))
 groups=defaultdict(_new_group)
 for mint,seen,bucket,pair,stance,score,raw in scores:
  try:start=parse_time(seen);detail=json.loads(raw)
  except (ValueError,TypeError,OverflowError):invalid[stance]+=1;continue
  if start>asof:continue
  if not isinstance(detail,dict):invalid[stance]+=1;continue
  derivation=str(detail.get('derivation','')).lower()
  if detail.get('retrospective') is True or 'reconstruct' in derivation or 'retrospect' in derivation:
   excluded[stance]+=1;groups[stance];continue
  key=(mint,stance)
  if key in first:continue
  candidates=[q for q in observations[mint] if q[1]==bucket and q[3]==pair and q[0]<=start]
  if detail.get('observation_id') is not None:
   identifier=detail['observation_id']
   if isinstance(identifier,bool) or not isinstance(identifier,int):invalid[stance]+=1;groups[stance];continue
   candidates=[q for q in candidates if q[4]==identifier]
  if not candidates:invalid[stance]+=1;groups[stance];continue
  baseline=candidates[-1]
  if detail.get('evidence_observed_utc') is not None:
   try:evidence_time=parse_time(detail['evidence_observed_utc'])
   except (ValueError,TypeError,OverflowError):invalid[stance]+=1;groups[stance];continue
   if evidence_time!=baseline[0]:invalid[stance]+=1;groups[stance];continue
  # New integrations may attach an exact persisted source quote anchor.
  if detail.get('baseline_price_usd') is not None:
   explicit=_positive_price(detail['baseline_price_usd'])
   if explicit is None or not math.isclose(explicit,baseline[2],rel_tol=1e-9,abs_tol=0):invalid[stance]+=1;groups[stance];continue
  first[key]=(start,baseline[2],pair,score)
 for (mint,stance),(start,initial,pair,_) in first.items():
  rows=observations[mint]
  for horizon,label,tolerance in HORIZONS:
   target=start+timedelta(hours=horizon);window_end=target+timedelta(minutes=tolerance)
   window=[q for q in rows if target<=q[0]<=min(window_end,asof)]
   match=next((q for q in window if q[3]==pair),None);result=groups[stance][label]
   if match:
    endpoint=_change(match[2],initial)
    if endpoint is None:result['missing']+=1;continue
    result['observed'].append(endpoint)
    path=[_change(q[2],initial) for q in rows if start<q[0]<=min(target,asof) and q[3]==pair]
    path=[value for value in path if value is not None]
    if path:result['mfe'].append(max([0.0]+path));result['mae'].append(min([0.0]+path))
   elif asof<window_end:result['pending']+=1
   elif window:result['pool_changed']+=1
   else:result['missing']+=1
 output={}
 for stance,horizons in groups.items():
  output[stance]={}
  for label,data in horizons.items():
   observed=data['observed'];positives=sum(x>0 for x in observed);matched=len(observed)
   unknown=data['missing']+data['pool_changed'];matured=matched+unknown
   fraction=positives/matched if matched else None
   output[stance][label]={
    'samples_eligible':matured+data['pending'],'pair_matched':matched,'pending':data['pending'],'missing':data['missing'],'pool_changed':data['pool_changed'],
    'positive_fraction':round(fraction,3) if fraction is not None else None,
    'success_rate_among_observed':round(fraction,3) if fraction is not None else None,
    'false_positive_rate_among_observed':round(1-fraction,3) if matched and stance in UPWARD_STANCES else None,
    'positive_count':positives,'nonpositive_count':matched-positives,'matured_denominator_including_missing':matured,
    'coverage_fraction_of_matured':round(matched/matured,4) if matured else None,
    'positive_fraction_lower_bound_all_matured':round(positives/matured,4) if matured else None,
    'positive_fraction_upper_bound_all_matured':round((positives+unknown)/matured,4) if matured else None,
    'mean_raw_price_change_pct':round(sum(observed)/matched,3) if matched else None,
    'sampled_excursion_count':len(data['mfe']),
    'mean_sampled_mfe_pct':round(sum(data['mfe'])/len(data['mfe']),3) if data['mfe'] else None,
    'mean_sampled_mae_pct':round(sum(data['mae'])/len(data['mae']),3) if data['mae'] else None,
    'excluded_retrospective_labels':excluded[stance],'excluded_invalid_labels_or_baselines':invalid[stance],
    'horizon_label':label,'excursions_full_path_verified':False,'returns_are_trade_pnl':False,
    'classification':CLASSIFICATIONS.get(stance,stance),
    'metric_scope':'First prospective stance per mint; positive means raw endpoint change >0. Missing outcomes remain unknown; sampled extrema omit unobserved intraperiod moves.'}
 return output
