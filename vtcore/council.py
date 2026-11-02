"""Evidence-grounded, bounded council orchestration, with no order-submission API.

Messages here are explicit application communications, not hidden chain-of-thought.
All persisted states use the existing SQLite store and hash-chained journal.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import re
import time
import uuid

from .agents import ModelUnavailable, _safe_evidence
from .council_protocol import NAMES, PROFILES, Budget, BudgetExceeded, validate

VERSION = 'council-v1'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def account_scope(account):
    """Bind private identity before redaction without retaining its raw fields."""
    if account is not None and not isinstance(account, dict):
        raise ValueError('Invalid account evidence')
    account = account or {}
    return digest({key: account.get(key) for key in ('account_id', 'source', 'currency')})


def number(value):
    return not isinstance(value, bool) and isinstance(value, (int,float)) and math.isfinite(value)


def is_analysis(context):
    question = context.get('user_question', '')
    if context.get('council_mode') == 'question': return False
    if context.get('council_mode') == 'analysis': return True
    # A question about how the team works is not a six-agent trading proposal,
    # even when its wording contains 'trade', 'buy' or 'approve'.
    if re.search(r'^\s*(?:explain\b|who\b|how\b|what\b.*?\b(?:role|job|need|mean|work)\b|why\s+(?:did|do)\b)',question,re.I):return False
    return bool(context.get('asset_research') or re.search(
        r'\b(analy[sz]e|buy|sell|trade|entry|invest|evaluate|worth|bullish|bearish)\b', question, re.I))


def make_snapshot(context, now=None):
    """Only explicit provider observations; memory and peer conclusions are excluded."""
    now = time.time() if now is None else now
    clean = _safe_evidence(context)
    material = {k: clean.get(k) for k in (
        'market','symbol','asset_resolution','quote','strategy','account','positions',
        'historical_research','asset_research','health','preflight','recommendation_checks',
        'execution_mode','risk_limits','proposed_order','blockers','research30')}
    def stable(value):
        if isinstance(value,dict):
            return {k:stable(v) for k,v in value.items() if k not in ('retrieved_at','observed_at','cache_age_seconds','idempotency_key')}
        if isinstance(value,list):return [stable(v) for v in value]
        return value
    # Account binding participates in identity without exposing raw identifiers to
    # model prompts, persisted evidence or public diagnostics.
    identity_scope = context.get('_council_account_scope')
    if identity_scope is None:
        identity_scope = account_scope(context.get('account'))
    elif not isinstance(identity_scope, str) or not re.fullmatch('[a-f0-9]{64}', identity_scope):
        raise ValueError('Invalid account evidence scope')
    snapshot_id = digest([stable(material),identity_scope])
    records = []
    def visit(path, value, source=None, stamp=None, depth=0):
        if len(records) >= 100 or depth > 6: return
        if isinstance(value, dict):
            source = value.get('source') or source
            stamp = value.get('timestamp', stamp)
            for k, v in value.items():
                # Observation-retrieval times must never be confused with event times.
                if k in ('retrieved_at','observed_at','cache_age_seconds','memory','preceding_agents'): continue
                visit(path+'.'+k if path else k, v, source, stamp, depth+1)
        elif isinstance(value, list):
            for i, v in enumerate(value[:12]): visit(path+'.'+str(i),v,source,stamp,depth+1)
        elif value is None or isinstance(value,(str,bool,int,float)):
            if number(value) or value is None or isinstance(value,(str,bool)):
                records.append({'evidence_ref': 'e'+str(len(records)).zfill(3), 'path': path,
                                'value': canonical(value if not isinstance(value,str) else value[:350]),
                                'source': source or 'application-state',
                                'event_time': stamp if number(stamp) else None,
                                'availability': 'unavailable' if value is None else 'available'})
    for key, value in material.items(): visit(key, value)
    quote = material.get('quote') or {}
    stamp = quote.get('timestamp')
    verified = quote.get('timestamp_verified') is True and number(stamp) and -5 <= now-stamp <= 15
    resolution = material.get('asset_resolution') or {}
    identity_ok = resolution.get('state') not in ('unresolved','ambiguous') and material.get('symbol') not in (None,'unselected','multiple_requested')
    requested=str(material.get('symbol') or '')
    reported=quote.get('research_subject') or quote.get('symbol')
    normalize=lambda text:str(text).replace('/','').replace('_','').casefold()
    if reported and normalize(reported)!=normalize(requested):identity_ok=False
    # A different base mint is never an acceptable source for the selected mint.
    selected_pool=(material.get('asset_research') or {}).get('selected_pool') or {}
    if selected_pool.get('base_mint') and selected_pool['base_mint']!=requested:identity_ok=False
    return {'snapshot_id': snapshot_id, 'identity_scope':identity_scope, 'created_at': now,
            'asset': {'market': str(material.get('market') or 'unselected'), 'symbol': str(material.get('symbol') or 'unselected')},
            'evidence': records, 'quote_verified': bool(verified),
            'quote_time': stamp if number(stamp) else None,
            'asset_verified': bool(identity_ok),
            'source_context': material}


def controls(snapshot, now=None):
    """A model cannot turn missing prerequisites or stale evidence into BUY/HOLD/EXIT.

    execution_ready is intentionally not an evidence fact or an analysis prerequisite.
    Live execution authorization remains exclusively in the existing gateway.
    """
    now = time.time() if now is None else now
    c = snapshot['source_context']
    quote = c.get('quote') or {}
    stamp = quote.get('timestamp')
    stale = not (quote.get('timestamp_verified') is True and number(stamp) and -5 <= now-stamp <= 15)
    blockers = []
    if not snapshot['asset_verified']: blockers.append('Requested asset identity is not verified.')
    if stale: blockers.append('No fresh, verified market timestamp is available.')
    if (c.get('strategy') or {}).get('valid') is not True: blockers.append('The configured entry strategy has not qualified.')
    checks = c.get('recommendation_checks') or {}
    if checks.get('risk_passed') is not True: blockers.append('Deterministic sizing and risk checks are not verified for this recommendation.')
    if c.get('execution_mode') != 'PAPER_SIMULATION' and (c.get('historical_research') or {}).get('edge_established') is not True:
        blockers.append('A statistically supported edge is not established in the supplied research.')
    if (c.get('health') or {}).get('audit_integrity') is not True: blockers.append('Audit continuity is not verified.')
    if checks.get('hard_veto') is True: blockers.append('An independent hard risk limit blocks this trade.')
    positions = c.get('positions') or []
    valid_position = any(isinstance(p,dict) and p.get('symbol')==snapshot['asset']['symbol']
                         and number(p.get('timestamp')) and -5 <= now-p['timestamp'] <= 15
                         and (c.get('account') or {}).get('positions_verified') is True for p in positions)
    return {'blockers':blockers,'stale':stale,'position_verified':valid_position,'risk_passed':checks.get('risk_passed') is True}


class Council:
    def __init__(self, store, provider, publish=None, limits=None, tool=None):
        self.store, self.provider, self.publish, self.tool = store, provider, publish, tool
        self.budget = Budget.configured(limits or store.get('council_limits',{}))
        self.messages = []
        self.assessments = {}
        self.failures = {}
        self.snapshot = None
        self.run_id = None
        self.semaphore = asyncio.Semaphore(self.budget.concurrency)
        self.mode = 'analysis'
        self.question = ''
        self.tool_used = False

    async def event(self, kind, payload):
        if kind=='council_result':
            # One explicit projection for existing native clients which only render
            # agent_message. Not a seventh inference or a fabricated extra reply.
            name=payload.get('agent') or 'Foxtrot'
            index=NAMES.index(name) if name in NAMES else 5
            symbol=(payload.get('asset') or {}).get('symbol','unselected')
            heading=(symbol+' · '+str(payload.get('verdict'))+'\n') if payload.get('verdict') else ''
            self.store.event('agent_message',{
                'agent_id':index+1,'name':PROFILES[index][0],'role':PROFILES[index][0],
                'message_kind':'council_projection','council_run_id':payload['run_id'],
                'source_kind':'council_result','research_only':True,'execution_authorized':False,
                'model_generated':payload.get('model_generated') is True,'decision':'abstain',
                'reason':heading+(payload.get('answer') or payload.get('reason') or 'Council unavailable.'),
                'timestamp':payload.get('created_at'), 'evidence_keys':[]})
        self.store.event(kind,payload)
        if self.publish: await self.publish({'type':kind,'data':payload})

    def save(self, status='running', result=None):
        record = {'run_id':self.run_id,'version':VERSION,'status':status,'snapshot':self.snapshot,
                  'messages':self.messages,'assessments':self.assessments,'failures':self.failures,
                  'budget':self.budget.public(),'question':self.question,'mode':self.mode,
                  'result':result,'updated_at':time.time()}
        self.store.set('council:run:'+self.run_id, record)

    def add_message(self, sender, kind, content, *, recipient='council', refs=None, reply_to=None,
                    material=False, round_no=0, payload=None):
        message = {'message_ref': self.run_id+':m'+str(len(self.messages)+1), 'sender':sender,
                   'recipient':recipient, 'kind':kind, 'content':content, 'evidence_refs':refs or [],
                   'reply_to':reply_to, 'material':material, 'round':round_no,
                   'snapshot_id':self.snapshot['snapshot_id'],'created_at':time.time(),
                   'model_generated':sender in NAMES, 'payload':payload}
        self.messages.append(message)
        self.save()
        # Brief journal record; full bounded explicit messages remain in the stored run.
        self.store.event('council_message', {k:message[k] for k in (
            'message_ref','sender','recipient','kind','reply_to','material','round','snapshot_id','created_at')})
        return message

    def view(self, agent, phase, delivered=None):
        index = NAMES.index(agent)
        priorities = PROFILES[index][2]
        common = ('market','symbol','quote','strategy.valid','health.audit_integrity')
        entries = sorted(self.snapshot['evidence'],key=lambda e:(not e['path'].startswith(priorities),not e['path'].startswith(common),e['path']))
        # Prioritize relevant specialist observations without hiding the shared snapshot identity.
        selected = entries[:22]
        by_ref = {e['evidence_ref']:e for e in self.snapshot['evidence']}
        delivered = delivered or []
        board = []
        if phase in ('review','synthesis'):
            for message in self.messages:
                if message['kind'] in ('assessment','revision','question','objection','evidence_request','response'):
                    board.append({k:message[k] for k in ('message_ref','sender','recipient','kind','content','evidence_refs','reply_to','material')})
            # Include only short actual messages, never fabricate a conversation.
            board = board[-30:]
            for msg in [*board,*delivered]:
                for ref in msg.get('evidence_refs',[]):
                    if ref in by_ref and all(e['evidence_ref']!=ref for e in selected): selected.append(by_ref[ref])
        memory_key = 'council:memory:'+digest([agent,self.snapshot['asset'],self.snapshot['identity_scope']])
        memory = self.store.get(memory_key, [])[-2:]
        recent = self.store.get('council:conversation:'+digest([agent,self.snapshot['asset'],self.snapshot['identity_scope']]), [])[-2:]
        return {'request_kind':'council_v1','phase':phase,'agent':agent,
                'snapshot_id':self.snapshot['snapshot_id'],'asset':self.snapshot['asset'],
                'user_question':self.question,'evidence':selected[:60],
                'execution_mode':self.snapshot['source_context'].get('execution_mode') or 'RESEARCH_ONLY',
                'evidence_time':{'snapshot_at':self.snapshot['created_at'],'quote_time':self.snapshot['quote_time'],
                                 'freshness_verified':not controls(self.snapshot)['stale']},
                'prior_memory_not_current_evidence':memory,
                'conversation':recent if phase=='question' else [],
                'board':board, 'delivered':delivered,
                'unresolved_message_refs':[m['message_ref'] for m in self.unresolved()] if phase=='synthesis' else [],
                'execution_authorized':False}

    async def ask(self, agent, phase, delivered=None):
        async with self.semaphore:
            if self.budget.logical_calls >= self.budget.max_calls or self.budget.remaining() <= 0:
                raise BudgetExceeded('Council deliberation budget exhausted')
            self.budget.logical_calls += 1
            ctx = self.view(agent,phase,delivered)
            async with asyncio.timeout(self.budget.remaining()):
                result = await self.provider.infer(PROFILES[NAMES.index(agent)][1],ctx,budget=self.budget)
            return validate(_safe_evidence(result),ctx)

    def failure(self, agent, exc):
        code = exc.code if isinstance(exc,ModelUnavailable) else 'COUNCIL_BUDGET' if isinstance(exc,(BudgetExceeded,TimeoutError)) else 'COUNCIL_INVALID_RESPONSE'
        self.failures[agent] = {'code':code,'message':'Specialist unavailable; no result was invented.',
                                'diagnostic':_safe_evidence(exc.public()) if isinstance(exc,ModelUnavailable) else {'code':code}}
        self.add_message('system','unavailable',agent+': '+code,recipient=agent)

    async def assessment(self, agent, phase='initial', delivered=None, round_no=0):
        try:
            result = await self.ask(agent,phase,delivered)
            prior = self.assessments.get(agent)
            self.assessments[agent] = result
            self.failures.pop(agent,None)
            refs = list(dict.fromkeys(r for c in result['claims'] for r in c['evidence_refs']))
            self.add_message(agent,'assessment' if phase=='initial' else 'revision',result['summary'],
                             refs=refs,round_no=round_no,payload={**result,'prior_stance':prior.get('stance') if prior else None})
            for response in result['responses']:
                addressed=next(m for m in self.messages if m['message_ref']==response['message_ref'])
                # A responder's assertion does not silently close someone else's material objection.
                self.add_message(agent,'response',response['answer'],refs=response['evidence_refs'],
                                 reply_to=response['message_ref'],recipient=addressed['sender'],material=addressed['material'],round_no=round_no,payload={'disposition':response['disposition']})
            for question in result['questions']:
                self.add_message(agent,question['kind'],question['content'],recipient=question['to'],
                                 refs=question['evidence_refs'],material=question['material'],round_no=round_no)
        except asyncio.CancelledError: raise
        except Exception as exc: self.failure(agent,exc)

    def unanswered(self):
        answered = {m['reply_to'] for m in self.messages if m['kind']=='response'}
        return [m for m in self.messages if m['kind'] in ('question','objection','evidence_request') and m['message_ref'] not in answered]

    def unresolved(self):
        responses=[m for m in self.messages if m['kind']=='response']
        unresolved=[]
        for item in self.messages:
            if item['kind'] not in ('objection','evidence_request','question') or not item['material']:continue
            replies=[m for m in responses if m['reply_to']==item['message_ref']
                     and (m.get('payload') or {}).get('disposition')=='resolved' and m['evidence_refs']]
            # Require the challenger to acknowledge a sourced answer, not merely
            # the challenged specialist to declare its own answer sufficient.
            accepted=any(any(ack['reply_to']==reply['message_ref'] and ack['sender']==item['sender']
                             and (ack.get('payload') or {}).get('disposition')=='resolved' and ack['evidence_refs']
                             for ack in responses) for reply in replies)
            if not accepted:unresolved.append(item)
        return unresolved

    async def run(self, context, agent=None):
        from .council_protocol import PROFILES
        self.question = _safe_evidence(context.get('user_question','Evaluate the current candidate using the supplied evidence.'))
        self.mode = 'analysis' if agent is None and is_analysis(context) else 'question'
        try:self.snapshot = make_snapshot(context)
        except (ValueError,TypeError,ModelUnavailable):
            self.snapshot=make_snapshot({'market':'unavailable','symbol':'unselected'})
            self.run_id=uuid.uuid4().hex
            self.failures['evidence']={'code':'COUNCIL_INVALID_EVIDENCE','message':'Evidence failed validation before any provider call.'}
            result={'run_id':self.run_id,'asset':self.snapshot['asset'],'verdict':'UNAVAILABLE','status':'unavailable',
                    'reason':'Supplied evidence is invalid. No model request or order was made.',
                    'created_at':time.time(),'valid_until':time.time(),'execution_authorized':False,'model_generated':False,'mode':self.mode}
            self.save('unavailable',result);await self.event('council_result',result);return result
        provider_identity = {k:getattr(self.provider,'config',{}).get(k) for k in ('provider','model')}
        fingerprint = digest([VERSION,self.snapshot['snapshot_id'],self.question,agent,self.mode,provider_identity])
        cached = self.store.get('council:cache:'+fingerprint)
        if cached:
            if cached.get('status')=='running':
                # request_discussion enforces one live task; a persisted orphan is not re-executed.
                record = self.store.get('council:run:'+cached['run_id'])
                if record:
                    result = {'run_id':cached['run_id'],'verdict':'UNAVAILABLE','status':'interrupted',
                              'asset':self.snapshot['asset'],'reason':'Previous discussion was interrupted. Send a new request after reviewing it.',
                              'execution_authorized':False,'created_at':time.time(),'valid_until':time.time(),
                              'mode':self.mode,'model_generated':False,'snapshot_id':self.snapshot['snapshot_id']}
                    record.update(status='interrupted',result=result)
                    self.store.set('council:run:'+cached['run_id'],record)
                    self.store.set('council:cache:'+fingerprint,{'status':'interrupted','run_id':cached['run_id'],'expires_at':time.time()+5})
                    await self.event('council_result',result)
                    return result
            if cached.get('expires_at',0)>time.time():
                record = self.store.get('council:run:'+cached['run_id'])
                if record and record.get('result'):
                    prior=copy.deepcopy(record['result'])
                    if prior.get('verdict')=='BUY' and controls(self.snapshot)['blockers']:
                        prior.update(verdict='WAIT',status='stale',reason='Cached assessment is historical; fresh checks are required.')
                    return {**prior,'cached':True}
        self.run_id = uuid.uuid4().hex
        self.store.set('council:cache:'+fingerprint,{'status':'running','run_id':self.run_id})
        self.save()
        await self.event('council_started',{'run_id':self.run_id,'asset':self.snapshot['asset'],'mode':self.mode,'created_at':time.time()})
        try:
            if self.mode=='question':
                selected = agent or 'Foxtrot'
                try:
                    answer = await self.ask(selected,'question')
                    self.add_message(selected,'answer',answer['answer'],refs=answer['evidence_refs'],payload=answer)
                    result = {'verdict':None,'status':'complete','answer':answer['answer'], 'reason':answer['answer'],
                              'limitations':answer['limitations'],'agent':selected,'model_generated':True}
                    key = 'council:conversation:'+digest([selected,self.snapshot['asset'],self.snapshot['identity_scope']])
                    self.store.set(key, (self.store.get(key,[])+[{'at':time.time(),'question':self.question[:400],
                                                              'answer':answer['answer'][:600]}])[-4:])
                except Exception as exc:
                    self.failure(selected,exc)
                    result = {'verdict':'UNAVAILABLE','status':'unavailable','reason':'Research answer unavailable; check provider status.', 'model_generated':False}
            else:
                # Snapshot and views are frozen for all six initial assessments. No peer leak.
                await asyncio.gather(*(self.assessment(name) for name in NAMES))
                # Echo always reviews the actual independent board, even when everyone agrees.
                # This invites scrutiny, not a scripted argument.
                if max(self.budget.calls,self.budget.logical_calls)<self.budget.max_calls-1:
                    delivered=[{k:m[k] for k in ('message_ref','sender','recipient','kind','content','evidence_refs','material')}
                               for m in self.unanswered() if m['recipient']=='Echo'][:6]
                    await self.assessment('Echo','review',delivered,1)
                else:self.failure('Echo',BudgetExceeded('Adversarial review budget unavailable'))
                for round_no in range(1,self.budget.max_rounds+1):
                    answered={m['reply_to'] for m in self.messages if m['kind']=='response'}
                    feedback=[m for m in self.messages if m['kind']=='response' and m['recipient'] in NAMES and m['message_ref'] not in answered]
                    pending = self.unanswered()+feedback
                    if not pending: break
                    # Reserve one provider call for synthesis; prioritize material challenges.
                    targets = list(dict.fromkeys(m['recipient'] for m in sorted(pending,key=lambda m:not m['material'])))
                    for target in targets:
                        if max(self.budget.calls,self.budget.logical_calls)>=self.budget.max_calls-1: break
                        delivered = [{k:m[k] for k in ('message_ref','sender','recipient','kind','content','evidence_refs','material')}
                                     for m in pending if m['recipient']==target][:6]
                        await self.assessment(target,'review',delivered,round_no)
                    # Read-only evidence requests can request one additional snapshot; never mix versions.
                    requests = [m for m in self.unresolved() if m['kind']=='evidence_request']
                    if requests and self.tool and not self.tool_used and self.budget.remaining()>5:
                        self.tool_used = True
                        try:
                            async with asyncio.timeout(min(12,self.budget.remaining())):
                                checked = make_snapshot(await self.tool(context))
                            if checked['snapshot_id']!=self.snapshot['snapshot_id']:
                                self.add_message('system','snapshot_changed','New provider observations differ; this discussion is not reused as a fresh decision.')
                                self.failures['evidence']={'code':'SNAPSHOT_CHANGED','message':'Evidence changed; request a new analysis.'}
                            else:
                                self.add_message('system','tool_result','Read-only refresh returned the same evidence snapshot; no additional evidence was invented.')
                        except Exception:
                            self.add_message('system','tool_unavailable','Requested read-only evidence refresh was unavailable; unknowns remain.')
                try:
                    synthesis = await self.ask('Foxtrot','synthesis')
                    self.add_message('Foxtrot','synthesis',synthesis['reason'],refs=synthesis['evidence_refs'],payload=synthesis)
                    result = self.finalize(synthesis)
                except Exception as exc:
                    self.failure('Foxtrot',exc)
                    result = {'verdict':'UNAVAILABLE','status':'incomplete','reason':'The council could not complete a validated synthesis. No approval was granted.','model_generated':False}
            now = time.time()
            # Recheck quote age at publication, not just before slow provider calls.
            if result.get('verdict')=='BUY' and controls(self.snapshot,now)['blockers']:
                result.update(verdict='WAIT',status='stale',reason='Evidence or checks expired during deliberation.',blockers=controls(self.snapshot,now)['blockers'])
            result.update(run_id=self.run_id,asset=self.snapshot['asset'],snapshot_id=self.snapshot['snapshot_id'],
                          mode=self.mode,scope='paper' if self.snapshot['source_context'].get('execution_mode')=='PAPER_SIMULATION' else 'research',created_at=now,execution_authorized=False,
                          valid_until=min(now+30,(self.snapshot['quote_time'] or now)+15) if self.mode=='analysis' else now+300,
                          source_time=self.snapshot['quote_time'],freshness='unverified_or_stale' if controls(self.snapshot)['stale'] else 'verified',budget=self.budget.public(),
                          agents=[{'name':n,'role':PROFILES[i][0],'stance':self.assessments.get(n,{}).get('stance','UNAVAILABLE'),
                                   'summary':self.assessments.get(n,{}).get('summary',self.failures.get(n,{}).get('message','Not requested'))}
                                  for i,n in enumerate(NAMES)] if self.mode=='analysis' else [])
            summaries=[a['summary'].strip().casefold() for a in self.assessments.values()]
            result['quality']={'distinct_summaries':len(set(summaries)),'specialists_responded':len(self.assessments),
                'challenges':sum(m['kind']=='objection' for m in self.messages),
                'actual_responses':sum(m['kind']=='response' for m in self.messages),
                'revisions':sum(m['kind']=='revision' and m['payload']['prior_stance']!=m['payload']['stance'] for m in self.messages),
                'unresolved_material':len(self.unresolved()),'semantic_factuality_guaranteed':False}
            self.save(result['status'],result)
            self.store.set('council:cache:'+fingerprint,{'status':result['status'],'run_id':self.run_id,'expires_at':now+30})
            for name, assessment in self.assessments.items():
                key = 'council:memory:'+digest([name,self.snapshot['asset'],self.snapshot['identity_scope']])
                prior = self.store.get(key,[])
                self.store.set(key,(prior+[{'at':now,'run_id':self.run_id,'snapshot_id':self.snapshot['snapshot_id'],
                                           'stance':assessment['stance'],'summary':assessment['summary'][:300],
                                           'type':'prior_opinion_not_current_evidence'}])[-4:])
            await self.event('council_result',result)
            return result
        except asyncio.CancelledError:
            self.save('interrupted')
            self.store.set('council:cache:'+fingerprint,{'status':'running','run_id':self.run_id})
            raise
        except Exception:
            result = {'run_id':self.run_id,'asset':self.snapshot['asset'],'verdict':'UNAVAILABLE','status':'unavailable',
                      'reason':'Council processing failed; no recommendation or execution was authorized.',
                      'execution_authorized':False,'created_at':time.time(),'valid_until':time.time(),'mode':self.mode,'model_generated':False}
            self.save('unavailable',result)
            self.store.set('council:cache:'+fingerprint,{'status':'unavailable','run_id':self.run_id,'expires_at':time.time()+15})
            await self.event('council_result',result)
            return result

    def finalize(self, synthesis):
        check = controls(self.snapshot)
        result = {**synthesis,'status':'complete','model_generated':True,'blockers':check['blockers'],
                  'unresolved':[m['message_ref'] for m in self.unresolved()]}
        if self.failures or len(self.assessments)!=6:
            result.update(verdict='UNAVAILABLE',status='incomplete',reason='One or more specialists are unavailable; the discussion is incomplete.')
        elif result['verdict']=='BUY' and (check['blockers'] or result['unresolved'] or any(a['stance']!='BUY' for a in self.assessments.values())):
            result.update(verdict='WAIT',reason='The positive thesis has unresolved evidence, dissent or deterministic requirements. '+synthesis['reason'])
        elif result['verdict'] in ('HOLD','EXIT') and not check['position_verified']:
            result.update(verdict='WAIT',reason='No fresh verified position is available for a HOLD or EXIT recommendation.')
        return result


def read_run(store, run_id):
    if not isinstance(run_id,str) or not re.fullmatch('[a-f0-9]{32}',run_id): return None
    record = store.get('council:run:'+run_id)
    if not record: return None
    result = copy.deepcopy(record)
    if result.get('result') and result['result'].get('valid_until',0)<time.time():
        result['result']['stale'] = True
    return result
