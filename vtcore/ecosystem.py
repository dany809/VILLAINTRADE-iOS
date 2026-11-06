"""Versioned, least-privilege cross-device API over the existing runtime.

The listener remains loopback-only. An explicitly configured HTTPS reverse proxy
is the only remote ingress. No signing keys or live-order endpoint is exported.
"""
from __future__ import annotations
import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import time
import uuid
from typing import Any
from fastapi import Depends, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from .security import SecurityError, _connect

PREFIX='/api/v1'
OPERATIONS=('warroom.message','agents.start','agents.stop','emergency.enable',
 'research.resume','research.pause','research.debate','paper.configure','paper.close','notifications.configure',
 'signals.start','signals.pause','signals.scan')
CATEGORIES=('signals','theses','research','risk','system','paper')
CAPABILITIES={'api_version':1,'shared_authoritative_backend':True,'research30':True,
 'signals':{'required_approvals':7,'read_only':True,'scanner_runs_on_backend':True},
 'mobile_live_order_submission':False,'mobile_credentials_management':False,
 'notifications':{'in_app':True,'apns_configured':False},
 'session_renewal':{'rotation':True,'absolute_lifetime_seconds':28800},
 'commands':list(OPERATIONS),'version_semantics':'Durable successful/attempted command and desktop configuration revision; market/account snapshots carry server_time and journal cursor.'}
CONTRACT={'name':'VILLAINTRADE shared API','version':'1.0.0','prefix':PREFIX,
 'snapshot':{'path':'/sync/snapshot','fields':['state','version','cursor','server_time','capabilities']},
 'commands':{'path':'/sync/commands','method':'POST','headers':['Authorization: Bearer <opaque session>','Idempotency-Key: <UUID>'],
 'body':{'operation':'one of capabilities.commands','payload':'operation-specific object','expected_version':'integer from snapshot'},
 'responses':{'200':'{result,version,cursor,replayed}','409':'STATE_CONFLICT, IDEMPOTENCY_CONFLICT, COMMAND_PENDING or recorded failure'},
 'retries':'Reuse identical idempotency key and payload after network loss. Never replace an uncertain key to force duplicate submission.'},
 'events':{'path':'/events','authentication':'First JSON frame {token,cursor?}; no token in URL','types':['snapshot','events','heartbeat'],
 'resume':'Cursor replays bounded actual journal events; refresh snapshot after a gap. Background clients should close socket.'},
 'authentication':{'login':'POST /auth/login {password,totp}; desktop enrollment must be complete','renew':'POST /auth/renew rotates token; original creation time caps chain at 8 hours','idle_timeout_seconds':1200},
 'historical_reports':{'path':'/research/backtests','method':'GET','fields':['items','scope','server_time'],'scope':'Up to 50 persisted sanitized summaries; historical research is not live profit.'},
 'signals':{'state':'GET /signals/state?limit=25&offset=0','detail':'GET /signals/{signal_id}',
 'commands':['signals.start','signals.pause','signals.scan'],'scope':'Seven recorded approvals; informational paper evaluation, never an order. Expired records remain historical.'},
 'notifications':{'get':'/notifications?cursor=0&paper_cursor=0','categories':list(CATEGORIES),'preferences_command':'notifications.configure {preferences:{category:boolean}}'},
 'capabilities':CAPABILITIES}

class Model(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class Login(Model):
    password:str=Field(min_length=1,max_length=1024)
    totp:str=Field(pattern=r'^\d{6}$')
class Command(Model):
    operation:str=Field(min_length=1,max_length=80)
    payload:dict[str,Any]=Field(default_factory=dict)
    expected_version:int=Field(ge=0,strict=True)

def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)

def local_origins():
    return {'http://127.0.0.1:8000','http://localhost:8000','http://127.0.0.1:'+os.getenv('VT_PORT','8000'),'http://localhost:'+os.getenv('VT_PORT','8000')}

def remote_origins():
    origins=set()
    for value in os.getenv('VT_REMOTE_ORIGINS','').split(','):
        value=value.strip()
        if value and (value=='capacitor://localhost' or re.fullmatch(r'https://[A-Za-z0-9.-]+(?::\d{1,5})?',value)):
            origins.add(value)
    return origins

def access_error(connection,path):
    """Never trust forwarded headers from a non-loopback socket or unknown proxy."""
    peer=connection.client.host if connection.client else ''
    try:local=ipaddress.ip_address(peer).is_loopback
    except ValueError:local=peer=='testclient'
    if not local:return 'API accepts loopback connections only; configure the authenticated HTTPS proxy'
    origin=connection.headers.get('origin')
    forwarded=any(key in connection.headers for key in ('x-forwarded-proto','x-forwarded-host','x-forwarded-for','x-vt-proxy-token','forwarded'))
    remote=forwarded or bool(origin and origin not in local_origins())
    if not remote:return None
    if not path.startswith(PREFIX+'/'):return 'Remote access is restricted to the versioned mobile API'
    if os.getenv('VT_REMOTE_ENABLED','false').lower()!='true':return 'Remote access is disabled'
    secret=os.getenv('VT_REMOTE_PROXY_SECRET','')
    supplied=connection.headers.get('x-vt-proxy-token','')
    if len(secret)<32 or not hmac.compare_digest(secret,supplied):return 'Trusted HTTPS proxy verification failed'
    if connection.headers.get('x-forwarded-proto','').lower()!='https':return 'Authenticated HTTPS is required'
    if origin and origin not in remote_origins():return 'Untrusted remote request origin'
    return None

class Ecosystem:
    def __init__(self,runtime):
        self.runtime=runtime;self.lock=asyncio.Lock();self.emergency_lock=asyncio.Lock()
        with runtime.store.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS ecosystem_meta(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL);
            INSERT OR IGNORE INTO ecosystem_meta VALUES(1,0);
            CREATE TABLE IF NOT EXISTS ecosystem_commands(key TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,operation TEXT NOT NULL,state TEXT NOT NULL,response_json TEXT,status INTEGER,created REAL NOT NULL,completed REAL);''')
    def version(self):
        with self.runtime.store.db() as db:return db.execute('SELECT version FROM ecosystem_meta WHERE id=1').fetchone()[0]
    def bump(self):
        with self.runtime.store.db() as db:
            db.execute('UPDATE ecosystem_meta SET version=version+1 WHERE id=1')
            return db.execute('SELECT version FROM ecosystem_meta WHERE id=1').fetchone()[0]
    def cursor(self):
        with self.runtime.store.db() as db:return db.execute('SELECT COALESCE(max(id),0) FROM final_journal').fetchone()[0]
    def snapshot(self,token):
        self.runtime.security.verify(token,require_2fa=True)
        # Capture conservative watermarks before threaded reads. A concurrent
        # write must never label older state with the write's newer revision,
        # or advance event replay beyond records the snapshot could have seen.
        observed_at=time.time();version=self.version();cursor=self.cursor()
        state=self.runtime.state()
        auth=self.runtime.security.verify(token,require_2fa=True)
        return {'state':{**state,'auth':auth},'version':version,'cursor':cursor,'server_time':observed_at,'capabilities':CAPABILITIES}
    def events(self,cursor=0,limit=200):
        with self.runtime.store.db() as db:
            rows=db.execute('SELECT id,timestamp,kind,payload FROM final_journal WHERE id>? ORDER BY id LIMIT ?',(cursor,min(500,max(1,limit)))).fetchall()
        return [self.runtime.store.decode_event(row) for row in rows]
    def preferences(self):
        return dict.fromkeys(CATEGORIES,True)|self.runtime.store.get('notification_preferences',{})
    def notifications(self,cursor=0,paper_cursor=0):
        settings=self.preferences();items=[];events=self.events(cursor)
        kinds={'signal_published':'signals','proposal_created':'signals','proposal_blocked':'risk','agent_message':'theses','research19_ai_failed':'research','research19_recovery_blocked':'research','research19_replay_blocked':'research','account_sync_failed':'system','account_connected':'system','account_disconnected':'system','paper_order_blocked':'paper','paper_mark_unavailable':'paper','analysis_unavailable':'system','journal_payload_unavailable':'system'}
        for event in events:
            category=kinds.get(event['kind'])
            if event['kind']=='agent_message' and isinstance(event['payload'],dict) and (event['payload'].get('diagnostic_code') or event['payload'].get('model_generated') is False):category='system'
            if category and settings[category]:items.append({'id':'journal:'+str(event['id']),'category':category,'kind':event['kind'],'timestamp':event['timestamp'],'payload':event['payload'],'source':'backend-operational-journal'})
        with self.runtime.paper.db() as db:
            paper=db.execute('SELECT id,timestamp,event,payload FROM final_paper_journal WHERE id>? ORDER BY id LIMIT 200',(paper_cursor,)).fetchall()
        paper=[self.runtime.store.decode_event(row,kind_field='event',invalid_kind='paper_journal_payload_unavailable') for row in paper]
        for row in paper:
            category='system' if row.get('payload_valid') is False else 'paper'
            if settings[category] and row['event']!='configuration':items.append({'id':'paper:'+str(row['id']),'category':category,'kind':row['event'],'timestamp':row['timestamp'],'payload':row['payload'],'source':'backend-paper-journal','simulated':True})
        payload_errors=sum(row.get('payload_valid') is False for row in [*events,*paper])
        research=self.runtime.research19.status()
        if settings['research'] and research.get('phase') in ('NO_VALID_QUOTES','NO_RECENT_QUOTES','STALE_OBSERVER','ERROR','RESEARCH_HEALTH_UNAVAILABLE'):
            health=research.get('health',{});stamp=health.get('last_completed_scan_utc') or health.get('last_heartbeat_utc')
            identifier=hashlib.sha256(canonical([research['phase'],health.get('last_completed_scan_utc'),health.get('error')]).encode()).hexdigest()[:24]
            items.append({'id':'research:'+identifier,'category':'research','kind':'research_health','timestamp':stamp,'payload':{'phase':research['phase'],'message':'Collector health requires attention; heartbeat and valid quotes are distinct.'},'source':'backend-research-checkpoint'})
        return {'items':items,'cursor':events[-1]['id'] if events else cursor,'paper_cursor':paper[-1]['id'] if paper else paper_cursor,'preferences':settings,'server_time':time.time(),'push_delivery':'not_configured','has_more':len(events)==200 or len(paper)==200,'journal_payload_errors':payload_errors,'data_integrity_attention_required':payload_errors>0}
    def renew(self,token):
        self.runtime.security.verify(token,require_2fa=True)
        now=time.time();old=hashlib.sha256(token.encode()).hexdigest();new=secrets.token_urlsafe(48)
        with _connect(self.runtime.security.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM auth_sessions WHERE hash=?',(old,)).fetchone()
            if not row or row['revoked'] or row['expires']<=now or row['last_used']<now-1200 or not row['two_factor'] or now>=row['created']+28800:raise SecurityError('Session renewal requires a fresh password and two-factor login.')
            expires=min(now+self.runtime.security.session_seconds,row['created']+28800)
            db.execute('UPDATE auth_sessions SET revoked=1 WHERE hash=?',(old,))
            db.execute('INSERT INTO auth_sessions VALUES(?,?,?,?,?,0)',(hashlib.sha256(new.encode()).hexdigest(),row['created'],expires,now,1))
        return {'token':new,'expires_at':expires,'absolute_expires_at':row['created']+28800,'two_factor':True}
    @staticmethod
    def fields(payload,allowed,required=()):
        if set(payload)-set(allowed) or any(k not in payload for k in required):raise HTTPException(422,'Invalid command fields')
    async def dispatch(self,operation,payload,token):
        runtime=self.runtime
        if operation=='warroom.message':
            self.fields(payload,('message','agent'),('message',));message=payload['message'];agent=payload.get('agent')
            if not isinstance(message,str) or not 1<=len(message.strip())<=2000 or (agent is not None and agent not in ('Alpha','Bravo','Charlie','Delta','Echo','Foxtrot')):raise HTTPException(422,'Invalid message or specialist')
            if re.search(r'(?i)(private.?key|seed.?phrase|recovery.?phrase|api.?key|password)\s*[:=]',message) or re.search(r'\b[1-9A-HJ-NP-Za-km-z]{80,90}\b|\b0x[a-fA-F0-9]{64}\b',message):raise HTTPException(422,'Never enter credentials or wallet secrets into conversation')
            runtime.store.event('user_message',{'message':message,'timestamp':time.time(),'source':'mobile'})
            return {'stored':True,'discussion_queued':runtime.request_discussion(message,agent=agent),'execution_authorized':False}
        if operation=='agents.start':
            self.fields(payload,('market','symbol','timeframe'))
            if payload:
                if payload.get('market','crypto') not in ('crypto','forex','gold') or payload.get('timeframe','5m') not in ('1m','5m','15m') or not isinstance(payload.get('symbol',''),str) or not 1<=len(payload.get('symbol',''))<=80:raise HTTPException(422,'Invalid monitoring instrument')
            return await runtime.start(payload or None)
        if operation=='agents.stop':self.fields(payload,());return await runtime.stop()
        if operation in ('signals.start','signals.pause','signals.scan'):
            self.fields(payload,())
            if operation=='signals.start':return await runtime.signals.start()
            if operation=='signals.pause':return await runtime.signals.pause()
            return runtime.signals.request_scan()
        if operation=='emergency.enable':
            self.fields(payload,());runtime.paper.configure({'enabled':False});return runtime.gateway.emergency_stop(token,True)
        if operation=='research.resume':self.fields(payload,());return await runtime.research19.start()
        if operation=='research.pause':self.fields(payload,());return await runtime.research19.pause()
        if operation=='research.debate':
            self.fields(payload,('mint',),('mint',));mint=payload['mint']
            if not isinstance(mint,str) or not re.fullmatch(r'[1-9A-HJ-NP-Za-km-z]{32,44}',mint):raise HTTPException(422,'Invalid Solana mint')
            return runtime.research19.queue_assessment(mint)
        if operation=='paper.configure':
            self.fields(payload,('config',),('config',))
            if isinstance(payload['config'],dict) and payload['config'].get('enabled') is True and runtime.gateway.status().get('emergency_engaged'):
                raise HTTPException(409,'Explicit emergency stop is engaged; reset it on the authenticated desktop first.')
            result=runtime.paper.configure(payload['config'])
            if result['enabled']:await runtime.start()
            return result
        if operation=='paper.close':
            self.fields(payload,('position_id',),('position_id',));position_id=payload['position_id']
            if not isinstance(position_id,str) or not 1<=len(position_id)<=128:raise HTTPException(422,'Invalid paper position')
            position=next((p for p in runtime.paper.state()['positions'] if p['id']==position_id),None)
            if not position:raise HTTPException(404,'Paper position not found')
            order=position['order'];quote=await runtime.market_service().quote(order['market'],order['symbol'])
            runtime.paper.mark(order['market'],order['symbol'],quote,close_id=position_id)
            return runtime.paper.state()
        if operation=='notifications.configure':
            self.fields(payload,('preferences',),('preferences',));prefs=payload['preferences']
            if not isinstance(prefs,dict) or set(prefs)-set(CATEGORIES) or any(not isinstance(v,bool) for v in prefs.values()):raise HTTPException(422,'Invalid notification preferences')
            result=self.preferences()|prefs;runtime.store.set('notification_preferences',result);return result
        raise HTTPException(422,'Unsupported command; mobile live execution is unavailable')
    async def command(self,body,key,token):
        self.runtime.security.verify(token,require_2fa=True)
        try:
            if str(uuid.UUID(key))!=key.lower():raise ValueError()
        except (ValueError,TypeError,AttributeError):raise HTTPException(422,'Idempotency-Key must be a canonical UUID') from None
        if body.operation not in OPERATIONS:raise HTTPException(422,'Unsupported command; no mobile live execution is exported')
        key=key.lower()
        fingerprint=hashlib.sha256(canonical([body.operation,body.payload]).encode()).hexdigest()
        async with (self.emergency_lock if body.operation == "emergency.enable" else self.lock):
            # A session may have expired or been revoked while this request
            # waited behind another command. No queued operation starts then.
            self.runtime.security.verify(token,require_2fa=True)
            with self.runtime.store.db() as db:
                db.execute('BEGIN IMMEDIATE')
                previous=db.execute('SELECT * FROM ecosystem_commands WHERE key=?',(key,)).fetchone()
                if previous:
                    if previous['fingerprint']!=fingerprint:raise HTTPException(409,detail={'code':'IDEMPOTENCY_CONFLICT','message':'This key belongs to a different command'})
                    if previous['state']!='completed':raise HTTPException(409,detail={'code':'COMMAND_PENDING','message':'Outcome uncertain or still pending. Refresh state; do not submit a new key to force repetition.'})
                    result=json.loads(previous['response_json']);result['replayed']=True
                    return JSONResponse(result,status_code=previous['status'])
                version=db.execute('SELECT version FROM ecosystem_meta WHERE id=1').fetchone()[0]
                if body.operation!='emergency.enable' and body.expected_version!=version:raise HTTPException(409,detail={'code':'STATE_CONFLICT','version':version,'message':'Refresh state before changing controls'})
                db.execute('INSERT INTO ecosystem_commands VALUES(?,?,?,?,?,?,?,?)',(key,fingerprint,body.operation,'pending',None,None,time.time(),None))
            status=200
            try:
                result=await self.dispatch(body.operation,body.payload,token)
            except HTTPException as exc:status=exc.status_code;result={'detail':exc.detail}
            except (ValueError,SecurityError) as exc:status=409;result={'detail':str(exc)}
            except asyncio.CancelledError:raise
            except Exception:
                # A partially applied command must never be automatically repeated.
                self.runtime.store.event('ecosystem_command_uncertain',{'operation':body.operation,'key_hash':hashlib.sha256(key.encode()).hexdigest()})
                raise HTTPException(409,detail={'code':'COMMAND_PENDING','message':'Command could not be confirmed. Refresh and inspect its outcome before further action.'}) from None
            version=self.bump();envelope={'result':result,'version':version,'cursor':self.cursor(),'replayed':False}
            with self.runtime.store.db() as db:db.execute('UPDATE ecosystem_commands SET state=?,response_json=?,status=?,completed=? WHERE key=?',('completed',canonical(envelope),status,time.time(),key))
            return JSONResponse(envelope,status_code=status)


def install_ecosystem(app,runtime):
    service=Ecosystem(runtime);app.state.ecosystem=service
    async def authorized(authorization:str=Header(default='')):
        if not authorization.startswith('Bearer '):raise SecurityError('Authentication required.')
        token=authorization[7:];runtime.security.verify(token,require_2fa=True);return token
    @app.get(PREFIX+'/contract')
    async def contract():return CONTRACT
    @app.get(PREFIX+'/health')
    async def health():return {'app':'VILLAINTRADE','api_version':1,'status':'running','server_time':time.time(),'requires_two_factor':True,'remote_enabled':os.getenv('VT_REMOTE_ENABLED','false').lower()=='true','capabilities':CAPABILITIES}
    @app.post(PREFIX+'/auth/login')
    async def login(body:Login):
        if not runtime.security.status()['two_factor_enabled']:raise HTTPException(403,'Complete password and two-factor enrollment in the desktop application before mobile login')
        return await asyncio.to_thread(runtime.security.login,body.password,body.totp)
    @app.post(PREFIX+'/auth/logout')
    async def logout(token=Depends(authorized)):runtime.security.logout(token);return {'logged_out':True}
    @app.post(PREFIX+'/auth/renew')
    async def renew(token=Depends(authorized)):return service.renew(token)
    @app.get(PREFIX+'/sync/snapshot')
    async def snapshot(token=Depends(authorized)):
        result=await asyncio.to_thread(service.snapshot,token)
        runtime.security.verify(token,require_2fa=True)
        return result
    @app.post(PREFIX+'/sync/commands')
    async def command(body:Command,idempotency_key:str=Header(default=''),token=Depends(authorized)):return await service.command(body,idempotency_key,token)
    @app.get(PREFIX+'/research/backtests')
    async def backtests(token=Depends(authorized)):
        from .runtime import _research_summary
        with runtime.store.db() as db:
            rows=db.execute("SELECT key,value FROM final_state WHERE key LIKE 'backtest:%' ORDER BY rowid DESC LIMIT 50").fetchall()
        items=[]
        for row in rows:
            try:summary=_research_summary(json.loads(row['value']))
            except (ValueError,TypeError):continue
            if summary is not None:items.append({**summary,'storage_key':row['key']})
        return {'items':items,'scope':'Up to 50 persisted backtest summaries by stored insertion order; historical research is not live profit. Trade arrays and private fields are excluded.','server_time':time.time()}
    @app.get(PREFIX+'/notifications')
    async def notifications(cursor:int=Query(default=0,ge=0,le=9007199254740991),paper_cursor:int=Query(default=0,ge=0,le=9007199254740991),token=Depends(authorized)):
        if cursor<0 or paper_cursor<0:raise HTTPException(422,'Cursors must be nonnegative')
        return service.notifications(cursor,paper_cursor)
    @app.get(PREFIX+'/signals/state')
    async def signals_state(limit:int=Query(default=25,ge=1,le=100),offset:int=Query(default=0,ge=0,le=1000000),token=Depends(authorized)):
        result=await asyncio.to_thread(runtime.signals.state,limit=limit,offset=offset)
        runtime.security.verify(token,require_2fa=True)
        return result
    @app.get(PREFIX+'/signals/{signal_id}')
    async def signal_detail(signal_id:str,token=Depends(authorized)):
        if not re.fullmatch(r'[a-f0-9]{32}',signal_id):raise HTTPException(422,'Invalid signal identifier')
        result=await asyncio.to_thread(runtime.signals.detail,signal_id)
        runtime.security.verify(token,require_2fa=True)
        if result is None:raise HTTPException(404,'Signal not found')
        return result
    reads={'/state','/warroom','/strategy','/paper','/research30/state','/research30/outcomes','/research30/token/{mint}/observations','/services/availability','/auth/sessions','/markets/{market}/quote','/markets/{market}/candles','/markets/{market}/instruments','/markets/{market}/diagnostics','/markets/crypto/discover','/markets/crypto/token-risk'}
    public={'/auth/status'}
    for route in tuple(app.routes):
        if isinstance(route,APIRoute) and route.path.startswith('/api/final/') and 'GET' in route.methods:
            path=route.path[len('/api/final'):]
            if path in reads or path in public:
                app.add_api_route(PREFIX+path,route.endpoint,methods=['GET'],name=route.name+'_v1',dependencies=[] if path in public else [Depends(authorized)])
    async def send_snapshot(ws,token):
        snapshot=await asyncio.to_thread(service.snapshot,token)
        runtime.security.verify(token,require_2fa=True)
        await ws.send_json({'type':'snapshot','data':snapshot})

    @app.websocket(PREFIX+'/events')
    async def events(ws:WebSocket):
        if access_error(ws,ws.url.path):await ws.close(code=1008);return
        await ws.accept()
        try:
            credentials=await asyncio.wait_for(ws.receive_json(),timeout=5)
            if not isinstance(credentials,dict):raise SecurityError('Invalid authentication frame')
            token=credentials.get('token','');runtime.security.verify(token,require_2fa=True)
            cursor=credentials.get('cursor',0)
            if isinstance(cursor,bool) or not isinstance(cursor,int) or not 0<=cursor<=9007199254740991:raise SecurityError('Invalid event cursor')
            await send_snapshot(ws,token)
            last_snapshot=time.monotonic()
            while True:
                runtime.security.verify(token,require_2fa=True)
                batch=service.events(cursor)
                if batch:
                    cursor=batch[-1]['id'];await ws.send_json({'type':'events','events':batch,'cursor':cursor,'version':service.version(),'server_time':time.time()})
                if time.monotonic()-last_snapshot>=15:
                    await send_snapshot(ws,token);last_snapshot=time.monotonic()
                try:
                    message=await asyncio.wait_for(ws.receive_json(),timeout=5)
                    runtime.security.verify(token,require_2fa=True)
                    if not isinstance(message,dict) or message.get('type') not in ('ping','sync'):raise SecurityError('Unsupported stream message')
                    if message.get('type')=='sync':await send_snapshot(ws,token)
                    else:await ws.send_json({'type':'heartbeat','cursor':cursor,'version':service.version(),'server_time':time.time()})
                except asyncio.TimeoutError:
                    runtime.security.verify(token,require_2fa=True)
                    await ws.send_json({'type':'heartbeat','cursor':cursor,'version':service.version(),'server_time':time.time()})
        except (WebSocketDisconnect,SecurityError,ValueError,TypeError,asyncio.TimeoutError):
            try:await ws.close(code=1008)
            except RuntimeError:pass
    return service
