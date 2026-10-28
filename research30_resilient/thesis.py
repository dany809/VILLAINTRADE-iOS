"""Transparent, testable *research hypotheses*, not orders or predictions.

A meme thesis concerns attention and demand rather than an intrinsically safe
asset. Profile copy and social links are self-reported promotion, not verified
virality. We distinguish interesting momentum from security clearance.
"""
from __future__ import annotations
from decimal import Decimal
from typing import Mapping, Any
from research.market_data import Evidence


def number(x, default=None):
    try:
        if x is None: return default
        val = float(x)
        if val != val or val in (float('inf'), float('-inf')): return default
        return val
    except (TypeError, ValueError, OverflowError):
        return default


def assess(e: Evidence, profile: Mapping[str, Any] | None = None) -> dict:
    profile = profile or {}
    liquidity = number(e.liquidity_usd, 0)
    h1vol = number(e.volume_h1_usd)
    h24vol = number(e.volume_h24_usd)
    h1 = number(e.change_h1_pct)
    h24 = number(e.change_h24_pct)
    buys, sells = e.buys_h1, e.sells_h1
    trades = (buys + sells) if isinstance(buys, int) and isinstance(sells, int) else None
    buy_share = buys / trades if trades else None
    turnover = h1vol / liquidity if liquidity > 0 and h1vol is not None else None
    description = str(profile.get('description') or '').strip()
    social_links = profile.get('links') or []
    # Social links/description are creator-controlled and may be fabricated.
    promotional_claim = bool(description or social_links)
    strengths, concerns, unknowns = [], [], []
    score = 0
    
    # Momentum hypothesis (25 max). A massive 1h jump is *not* automatically
    # more attractive: chase risk increases as momentum becomes extreme.
    if h1 is None: unknowns.append('One-hour price change missing')
    elif 5 <= h1 <= 60:
        score += 20; strengths.append('Constructive 1h momentum (5%-60%)')
    elif 0 < h1 < 5:
        score += 8; strengths.append('Positive but modest 1h momentum')
    elif h1 > 60:
        score += 5; concerns.append('1h pump may be overheated')
    elif h1 < -20:
        concerns.append('Sharp recent price decline')
    if h24 is None: unknowns.append('Daily trend unavailable')
    elif h24 > 0 and (h1 or 0) > 0:
        score += 5; strengths.append('1h and 24h directions agree')
    elif h24 < -40: concerns.append('Severe 24h decline')

    # Liquidity hypothesis (20 max), without pretending this predicts fills.
    if liquidity >= 100_000:
        score += 20; strengths.append('Liquidity at least $100k (provider-reported)')
    elif liquidity >= 30_000:
        score += 12; strengths.append('Some pool liquidity present')
    else: concerns.append('Thin pool liquidity / potential price impact')

    # Sustained visible activity (30 max), with anti-wash-trading caveat.
    if turnover is None: unknowns.append('1h volume-to-liquidity unavailable')
    elif 0.15 <= turnover <= 3:
        score += 18; strengths.append('Meaningful 1h volume relative to pool depth')
    elif turnover > 3:
        score += 8; concerns.append('Extreme turnover may reflect inorganic volume')
    elif turnover < .03:
        concerns.append('Low 1h turnover relative to pool liquidity')
    if trades is None: unknowns.append('1h buy/sell counts unavailable')
    elif trades >= 30 and buy_share is not None and .55 <= buy_share <= .85:
        score += 12; strengths.append('Buy-dominant activity with multiple transactions')
    elif trades >= 30 and buy_share is not None and buy_share > .85:
        score += 6; concerns.append('Unusually one-sided buy prints warrant verification')
    elif trades >= 30 and buy_share is not None and buy_share < .4:
        concerns.append('Selling dominates 1h transaction count')
    elif trades < 10:
        concerns.append('Insufficient transaction activity')

    # Narrative thesis (15 max). Creator-controlled metadata is only a *lead*.
    if promotional_claim:
        score += 5
        strengths.append('Narrative/profile exists (self-reported, not verified)')
    else: unknowns.append('Narrative/profile unavailable')
    if social_links:
        score += 5
        strengths.append('Social links listed (authenticity and traction unverified)')
    # A repeated signal across hours earns more than a one-shot sponsored pump.
    samples = int(profile.get('historic_samples', 0) or 0)
    if samples >= 4:
        score += 10; strengths.append('Multiple time-separated price observations')
    elif samples >= 2:
        score += 5; strengths.append('More than one observation collected')
    else: unknowns.append('Sustained attention not yet observed')

    # Never claim security verified from DEX pool/marketing data.
    unknowns.extend(['Mint/freeze authority and holder concentration not verified',
                     'Organic virality and bot/wash-trading activity not verified',
                     'Executable route, price impact and fee-adjusted returns not verified'])
    score = min(100, score)
    hard_flags = (h1 is not None and h1 <= -45 and buy_share is not None and buy_share < .4)
    good_activity = (trades is not None and trades >= 30 and
                     turnover is not None and turnover >= .15)
    if hard_flags:
        stance = 'FADE_OR_AVOID'
    elif (score >= 65 and good_activity and liquidity > 0
          and promotional_claim and samples >= 2
          and h1 is not None and h1 <= 80):
        stance = 'HIGH_INTEREST'
    elif score >= 35:
        stance = 'BUILDING_THESIS'
    else:
        stance = 'UNCONFIRMED'

    # These are six distinct research interpretations, NOT six LLM calls.
    agents = [
        {'name':'Alpha','lens':'Momentum','view':
            'MOMENTUM' if h1 is not None and 5 <= h1 <= 60 else
            'PUMP_RISK' if h1 is not None and h1 > 60 else
            'BEARISH' if h1 is not None and h1 < 0 else 'UNCERTAIN'},
        {'name':'Bravo','lens':'Drawdown & pool risk','view':
            'HIGH_RISK' if hard_flags else 'SPECULATIVE' if liquidity < 50_000 else 'RISK_UNVERIFIED'},
        {'name':'Charlie','lens':'Sustained participation','view':
            'BUY_PRESSURE' if good_activity and buy_share is not None and buy_share >= .55 else
            'SELL_PRESSURE' if buy_share is not None and buy_share < .4 else 'ACTIVITY_UNCLEAR'},
        {'name':'Delta','lens':'Token integrity','view':'SECURITY_UNVERIFIED'},
        {'name':'Echo','lens':'Liquidity & execution','view':
            'LIQUIDITY_PRESENT' if liquidity >= 100_000 else 'THIN_OR_UNVERIFIED'},
        {'name':'Foxtrot','lens':'Meme narrative','view':
            'NARRATIVE_CLAIM_PRESENT' if promotional_claim else 'NARRATIVE_UNVERIFIED'},
    ]
    classification={'HIGH_INTEREST':'STRONG THESIS','BUILDING_THESIS':'DEVELOPING THESIS','UNCONFIRMED':'INSUFFICIENT EVIDENCE','FADE_OR_AVOID':'BROKEN THESIS'}[stance]
    return {'classification':classification,'classification_source':'measured_rule_based_research_not_AI','growth_hypothesis':'If observed participation and liquidity persist and genuine demand develops, the attention-driven price trend may continue; future appreciation is unproven.',
            'invalidation_conditions':['A 1h decline of at least 45% together with sell-dominated transaction counts breaks the momentum hypothesis.','Sustained participation or liquidity deterioration weakens the thesis; liquidity risk alone does not prove the narrative false.','New manipulation, holder or authority evidence must be reviewed when available.'],
            'evidence_domains':{'narrative':'creator-reported profile only','organic_social_attention':None,'community_growth':None,'wallet_accumulation':None,'verified_smart_money':None,'holder_distribution':None,'catalysts':None,'market_cap_potential':None},
            'model_generated':False,'version':2, 'market':'solana-memecoin-research',
            'research_stance':stance, 'score':score,
            'guaranteed_outcome':False, 'execution_allowed':False,
            'thesis':'Meme attention + organic participation + liquidity + price persistence (unproven hypothesis)',
            'features':{'liquidity_usd':liquidity,'h1_volume_usd':h1vol,
                        'h24_volume_usd':h24vol,'h1_change_pct':h1,
                        'h24_change_pct':h24,'h1_transactions':trades,
                        'buy_share':round(buy_share,4) if buy_share is not None else None,
                        'volume_to_liquidity_h1':round(turnover,4) if turnover is not None else None,
                        'profile_claim_present':promotional_claim,
                        'sample_count':samples},
            'strengths':strengths,'concerns':concerns,'unknowns':unknowns,
            'rule_lenses':agents,'agents':agents,'agent_lenses_are_model_outputs':False,
            'disclaimer':'Opportunity ranking is not a buy recommendation; no proof of virality, safety or edge.'}
