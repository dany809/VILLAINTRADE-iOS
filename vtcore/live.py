"""Explicit, short-lived live-order authorization over the existing gateway.

No credentials or grant survive a restart. Readiness only reads providers. The
worker may submit only the selected instrument, seven recorded real-model votes,
a fresh unchanged strategy and verified economics. Stop never liquidates an
account and never retries an uncertain broker outcome.
"""
from __future__ import annotations
import asyncio
import hashlib
import json
import math
import secrets
import time
from .execution import GatewayError
from .security import SecurityError, _connect
from .store import encode


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def subject(value):
    if (not isinstance(value, dict) or set(value)-{'market','symbol','timeframe'}
            or value.get('market') not in ('forex','gold','stocks','crypto')
            or value.get('timeframe') not in ('1m','5m','15m')
            or not isinstance(value.get('symbol'), str) or not 1 <= len(value['symbol'].strip()) <= 80
            or any(ord(c)<32 for c in value['symbol'])):
        raise GatewayError('Choose an exact broker instrument and a 1m, 5m or 15m confirmation timeframe.')
    return {**value, 'symbol': value['symbol'].strip()}


class LiveSession:
    def __init__(self, runtime):
        self.runtime = runtime
        self.task = None
        self._grant = None
        self._generation = 0
        self._epoch = secrets.token_hex(32)
        self._start_lock = asyncio.Lock()
        self._blockers = []
        self.reason = 'Stopped. Live orders require an explicit Start after fresh password and two-factor authentication.'
        self._last_outcome = None

    def state(self):
        grant = self._grant
        active = False
        if grant:
            try:
                self._valid(grant['generation'])
                with _connect(self.runtime.db_path) as db:
                    self.runtime.security._verify_in(db, grant['token'], require_2fa=True, require_fresh=True)
                active = True
            except (GatewayError, SecurityError, ValueError, KeyError):
                pass
        return {'mode':'LIVE', 'active':active, 'expires_at':grant['expires_at'] if grant else None,
                'subject':dict(grant['subject']) if grant else None,
                'reason':self.reason if not grant or active else 'Authorization expired or its account, settings or session changed. Start again with fresh authentication.',
                'blockers':list(self._blockers), 'requires_fresh_auth':True,
                'maximum_session_seconds':300, 'required_approvals':7,
                'restart_resumes_trading':False, 'stop_closes_positions':False,
                'last_outcome':self._last_outcome}

    def _valid(self, generation):
        grant = self._grant
        if (not grant or generation != self._generation or time.time() >= grant['expires_at']
                or grant['broker'] is not self.runtime.broker
                or grant['binding'] != self.runtime.signals._binding()):
            raise GatewayError('Live authorization expired, stopped or changed account/settings. Start again explicitly.')
        # SQLite reads above may release the GIL on the MT5 worker. Recheck
        # the in-memory grant after them so a concurrent Stop wins.
        if (self._grant is not grant or generation != self._generation
                or not self.runtime.gateway.execution_enabled or time.time() >= grant['expires_at']):
            raise GatewayError('Live execution is stopped or authorization expired.')
        return True

    def readiness_revision(self, watch):
        # An opaque process-scoped capability revision, never a trading grant.
        # Stop invalidates even a Start request still queued in HTTP middleware.
        return digest([self._epoch,self._generation,subject(watch),self.runtime.signals._binding()])

    async def readiness(self, watch):
        watch = subject(watch)
        runtime, blockers, checks = self.runtime, [], {}
        def block(code, detail, hint=None):
            blockers.append({k:v for k,v in {'code':code,'detail':detail,'hint':hint}.items() if v is not None})
        gate = runtime.gateway.status()
        if gate['emergency_engaged']:
            block('LIVE_EMERGENCY_STOP','Emergency stop is engaged. Resume separately with fresh authentication.')
        if gate['system_fault'] or not runtime.store.verify_journal():
            block('LIVE_SYSTEM_FAULT','Resolve audit integrity and uncertain orders before starting.')
        from .agents import ModelProvider
        provider = ModelProvider(runtime.ai_config())
        test = runtime.store.get('ai_provider_test', {})
        config = runtime.ai_config()
        tested = (test.get('all_six_models_responded') is True and test.get('structured_output_valid') is True
                  and test.get('provider') == config.get('provider') and test.get('model') == config.get('model')
                  and test.get('configuration_hash') == digest(config)
                  and isinstance(test.get('tested_at'), (int,float)) and not isinstance(test.get('tested_at'),bool)
                  and 0 <= time.time()-test['tested_at'] <= 86400)
        checks['ai'] = {'configured':provider.configured,'six_provider_responses_verified':tested}
        if not provider.configured or not tested:
            block('LIVE_AI_TEST_REQUIRED','Run Test AI Provider for all six specialists with the current model before Start.', 'Each signal still requires a new Scout and six-specialist approval.')
        broker = runtime.broker
        if broker is None:
            block('LIVE_BROKER_REQUIRED','Connect the intended broker account before starting.')
        else:
            try:
                async with asyncio.timeout(30):
                    async with runtime.connection_lock:
                        if any(not callable(getattr(broker,name,None)) for name in ('account','positions','quote','instrument','preflight','execute')):
                            raise GatewayError('Connected adapter lacks required live account, quote, contract, cost or execution capabilities.')
                        if broker is not runtime.broker:
                            raise GatewayError('Broker changed during readiness checks.')
                        account, positions, quote, spec = await asyncio.gather(broker.account(), broker.positions(),
                            broker.quote(watch['market'],watch['symbol']), broker.instrument(watch['symbol']))
                        if broker is not runtime.broker:
                            raise GatewayError('Broker changed during readiness checks.')
                        runtime._account_snapshot(account, positions)
                        from .live_risk import inspect_capacity
                        checks['capacity'] = inspect_capacity(runtime, watch['market'], watch['symbol'], watch['timeframe'], quote, spec)
                        runtime.gateway._fresh(account,30,'Account')
                        runtime.gateway._fresh(quote,15,'Quote')
                        if quote.get('executable') is not True or quote.get('symbol') != watch['symbol']:
                            raise GatewayError('An executable quote for the exact selected instrument is required.')
                        checks['account']={'source':account.get('source'), 'currency':account.get('currency'),
                                           'positions_verified':all(p.get('risk_verified') is True for p in positions)}
                        checks['instrument']={'symbol':watch['symbol'],'source':spec.get('source'),
                                              'execution_mode':spec.get('execution_mode')}
                        checks['quote']={'source':quote.get('source'),'timestamp':quote.get('timestamp')}
                        if not all(p.get('risk_verified') is True for p in positions):
                            block('LIVE_EXPOSURE_UNVERIFIED','One or more existing positions has unverified stop risk or currency conversion.')
                        if spec.get('quote_currency') != account.get('currency'):
                            block('LIVE_CONVERSION_UNVERIFIED','Verified quote-to-account currency conversion is unavailable for this instrument.')
                        if spec.get('source') == 'metatrader5-terminal' and spec.get('execution_mode') not in (0,1):
                            block('LIVE_PRICE_BOUND_UNSUPPORTED','This MT5 execution mode cannot enforce the approved price-deviation bound.', 'This adapter currently supports Request or Instant execution only; Market/Exchange modes are unavailable for live submission.')
                        # A read-only minimum-volume probe. This is not an order,
                        # strategy, quote invention or call to order_send/check.
                        units = float(spec['min_units'])
                        if not math.isfinite(units) or units <= 0:
                            raise GatewayError('Broker minimum order quantity is invalid.')
                        probe = {'market':watch['market'],'symbol':watch['symbol'],'side':'buy','units':units}
                        economics = await broker.preflight(probe)
                        checks['economics']={k:economics.get(k) for k in ('source','costs_verified','margin_verified','commission_verified','financing_verified','expected_cost','margin_required')}
                        if economics.get('costs_verified') is not True:
                            block('LIVE_COSTS_UNVERIFIED','The broker adapter has not verified this account’s commission, financing and total transaction costs.', 'Native MT5 margin/contract data alone does not establish these costs. Start remains blocked until a supported verified cost source is available.')
                        if economics.get('margin_verified') is not True:
                            block('LIVE_MARGIN_UNVERIFIED','The broker did not supply a verified margin requirement.')
                        if broker is not runtime.broker:
                            raise GatewayError('Broker changed during readiness checks.')
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                from .brokers import BrokerError
                if isinstance(exc, BrokerError):
                    public=exc.public()[1];block(public['code'],public['detail'],public.get('hint'))
                elif hasattr(exc, 'code') and type(exc).__name__ == 'LiveRiskError':
                    block(exc.code,str(exc),getattr(exc,'hint',None))
                elif isinstance(exc, GatewayError):
                    block('LIVE_READINESS_BLOCKED',str(exc))
                else:
                    block('LIVE_PROVIDER_CHECK_FAILED','Read-only broker readiness checks failed ('+type(exc).__name__+'). Run Broker Diagnostics.')
        self._blockers=blockers
        return {'ready':not blockers,'blockers':blockers,'checks':checks,**watch,'checked_at':time.time(),'readiness_revision':self.readiness_revision(watch),'live':self.state()}

    async def start(self, watch, token, *, acknowledge_live=False, readiness_revision=None):
        if acknowledge_live is not True:
            raise GatewayError('Explicit acknowledgement that Start can submit real-money orders is required.')
        watch=subject(watch)
        async with self._start_lock:
            self.runtime.security.verify(token, require_2fa=True, require_fresh=True)
            if not isinstance(readiness_revision,str) or not secrets.compare_digest(readiness_revision,self.readiness_revision(watch)):
                raise GatewayError('Readiness changed or Stop invalidated this request. Check readiness again before a new Start.')
            if self._grant or (self.task and not self.task.done()):
                raise GatewayError('A live session is already active or draining. Stop and wait for its outcome first.')
            generation=self._generation
            result=await self.readiness(watch)
            if generation != self._generation or not secrets.compare_digest(readiness_revision,self.readiness_revision(watch)):
                raise GatewayError('Stop was requested while checking readiness. No session was started.')
            if not result['ready']:
                self.reason='Start blocked. Resolve the listed readiness checks.'
                return {'started':False,**result}
            session=self.runtime.security.verify(token,require_2fa=True,require_fresh=True)
            with _connect(self.runtime.db_path) as db:
                row=db.execute('SELECT created,expires FROM auth_sessions WHERE hash=?',(session['session_id'],)).fetchone()
            expiry=min(row['created']+300,row['expires'])
            if expiry-time.time()<5:
                raise SecurityError('Sign in again with password and two-factor authentication before starting.')
            gate=self.runtime.gateway.status()
            if gate['emergency_engaged'] or gate['system_fault']:
                raise GatewayError('Emergency or execution state changed during readiness checks.')
            if gate['bootstrap_order_lock']:
                self.runtime.gateway.emergency_stop(token,False)
            self._generation+=1
            try:
                # Commit authorization intent before exposing an enabled gateway.
                # If disk/audit/task creation fails, no live grant survives.
                self.runtime.store.event('live_session_started',{'subject':watch,'expires_at':expiry,'account_scope':digest(self.runtime.gateway._account_identity(self.runtime.store.get('account',{})))})
                self._grant={'token':token,'subject':watch,'broker':self.runtime.broker,'expires_at':expiry,
                             'binding':self.runtime.signals._binding(),'generation':self._generation,'proposals':set()}
                self.runtime.gateway.execution_enabled=True
                self.reason='Live session active for the selected instrument. Every order requires seven recorded approvals and fresh risk checks.'
                self.task=asyncio.create_task(self._run(self._generation),name='authorized-live-session')
            except BaseException:
                self._generation+=1
                self._grant=None
                self.runtime.gateway.execution_enabled=False
                self.reason='Start failed before a running session was established. Resolve diagnostics and authenticate again.'
                raise
            return {'started':True,'ready':True,**self.state()}

    def stop(self, token=None, *, reason='Stopped by user. Existing broker positions remain open.'):
        if token is not None:
            self.runtime.security.verify(token)
        grant=self._grant
        self._generation+=1
        self._grant=None
        self.runtime.gateway.execution_enabled=False
        self.reason=reason
        if grant:
            # Cancel only this session's not-yet-submitted proposals. Durable
            # submitting/submitted/unknown records retain their true outcome.
            with _connect(self.runtime.db_path) as db:
                db.execute('BEGIN IMMEDIATE')
                for proposal in grant['proposals']:
                    db.execute("UPDATE gate_proposals SET state='cancelled',updated=? WHERE id=? AND state IN ('pending','approved')",(time.time(),proposal))
                self.runtime.gateway._audit(db,'live_session_stopped',payload={'reason':reason,'in_flight_may_complete':True})
            self.runtime.store.event('live_session_stopped',{'reason':reason})
        return self.state()

    async def drain(self):
        if self.task and not self.task.done():
            # Do not cancel a broker call with an ambiguous financial outcome.
            try:
                await asyncio.wait_for(asyncio.shield(self.task),timeout=35)
            except asyncio.TimeoutError:
                self.task.cancel()
                await asyncio.gather(self.task,return_exceptions=True)

    async def _run(self, generation):
        try:
            while self._valid(generation):
                grant=self._grant
                self.runtime.security.verify(grant['token'],require_2fa=True,require_fresh=True)
                async with self.runtime.scan_lock:
                    self._valid(generation)
                    from .signals import SignalError
                    from .live_risk import LiveRiskError
                    try:
                        result=await self.runtime.signals._evaluate(grant['subject'])
                        self._valid(generation)
                        if result.get('id'):
                            await self._submit(result['id'],result.get('_prepared'),generation)
                    except SignalError as exc:
                        self._last_outcome={'status':'withheld','code':exc.code,'detail':str(exc),'timestamp':time.time()}
                        self.runtime.signals._diagnostic(grant['subject'],exc)
                # Short interruptible waits make Stop responsive without
                # cancelling any in-flight broker operation.
                deadline=time.monotonic()+max(15,self.runtime.ai_config().get('scan_interval_seconds',60))
                while time.monotonic()<deadline:
                    self._valid(generation)
                    await asyncio.sleep(min(.25,max(0,deadline-time.monotonic())))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Expected insufficient strategy/evidence stops this short session;
            # no invented approval or automatic execution retry follows.
            from .signals import SignalError
            detail=str(exc) if isinstance(exc,(GatewayError,SecurityError,SignalError)) else 'Live evaluation unavailable ('+type(exc).__name__+'). Check readiness and diagnostics.'
            if self._grant and generation==self._generation:
                self._last_outcome={'status':'blocked','detail':detail,'timestamp':time.time()}
        finally:
            if self._grant and generation==self._generation:
                self.stop(reason=(self._last_outcome or {}).get('detail','Live authorization ended. Start again explicitly.'))
            await self.runtime.publish({'type':'state_changed','timestamp':time.time()})

    async def _submit(self, signal_id, prepared, generation):
        from .live_risk import refresh_signal
        from .council import read_run
        self._valid(generation)
        if not isinstance(prepared,dict):
            raise GatewayError('Fresh live-account signal evidence is required.')
        record=self.runtime.signals.detail(signal_id)
        if not record or record.get('mode')!='LIVE_RESEARCH' or record.get('status')!='active' or record.get('execution_authorized') is not False:
            raise GatewayError('Only a current verified live-account signal can reach execution.')
        grant=self._grant
        if any(record.get(k)!=grant['subject'][k] for k in ('market','symbol','timeframe')):
            raise GatewayError('Signal is outside the explicitly authorized instrument/timeframe.')
        votes=record.get('votes',[])
        if len(votes)!=7 or {v.get('agent_id') for v in votes}!=set(range(1,8)) or any(v.get('approved') is not True or v.get('decision')!='approve' or v.get('model_generated') is not True or not v.get('evidence_keys') for v in votes):
            raise GatewayError('Seven distinct genuine model approvals are required.')
        council=read_run(self.runtime.store,record.get('council_run_id')) or {}
        outcome=council.get('result',{})
        if (outcome.get('status')!='complete' or outcome.get('verdict')!='BUY' or outcome.get('model_generated') is not True or council.get('failures') or outcome.get('unresolved') or outcome.get('valid_until',0)<=time.time()):
            raise GatewayError('Stored council provenance is unavailable, rejected or expired.')
        original=record.get('order') or {}
        fields=('market','symbol','side','entry','stop_loss','take_profit','units','unit_size','quote_currency','expected_cost','margin_required','setup_id')
        if any(prepared['order'].get(k)!=original.get(k) for k in fields):
            raise GatewayError('Trade economics changed after the recorded approval. A fresh consensus is required.')
        async with self.runtime.connection_lock:
            self._valid(generation)
            broker=grant['broker']
            quote,spec,account,positions=await asyncio.gather(broker.quote(record['market'],record['symbol']),broker.instrument(record['symbol']),broker.account(),broker.positions())
            self._valid(generation)
            self.runtime._account_snapshot(account,positions)
            fresh=await refresh_signal(self.runtime,prepared,quote,spec)
            self._valid(generation)
            if time.time()>=record['expires_at']:
                raise GatewayError('Signal expired before order preparation.')
            order=dict(original,signal_id=signal_id,analysis_timestamp=original.get('analysis_timestamp'),strategy_timeframe_seconds={'1m':60,'5m':300,'15m':900}[record['timeframe']])
            account=self.runtime.store.get('account')
            setup_key='live:setup:'+digest([self.runtime.gateway._account_identity(account),order['market'],order['symbol'],order['setup_id']])
            if self.runtime.store.get(setup_key):
                return  # Durable dedup survives restarts and uncertain outcomes.
            proposal=self.runtime.gateway.create_proposal(order,[v for v in votes if v['agent_id']!=7],quote,account,positions=positions)
            grant['proposals'].add(proposal['id'])
            with self.runtime.store.db() as db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('SELECT 1 FROM final_state WHERE key=?',(setup_key,)).fetchone():
                    raise GatewayError('This account and setup already has a submission reservation.')
                db.execute('INSERT INTO final_state VALUES(?,?)',(setup_key,encode({'proposal_id':proposal['id'],'signal_id':signal_id,'reserved_at':time.time()})))
            self._valid(generation)
            self.runtime.gateway.approve(proposal['id'],grant['token'])
            result=await self.runtime.gateway.execute(proposal['id'],grant['token'],broker,authorization_check=lambda:self._valid(generation) and time.time()<record['expires_at'])
            self._last_outcome={'status':result.get('state',result.get('status','unresolved')),'proposal_id':proposal['id'],'signal_id':signal_id,'timestamp':time.time()}
            # Do not continue after one submitted order under a short grant.
            # Reconcile its actual outcome before a new explicit Start.
            self.stop(reason='Order attempt recorded. Inspect broker outcome before starting another session.')
