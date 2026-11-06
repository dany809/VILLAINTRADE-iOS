"""Primary local desktop API. Launch: uvicorn final_app:app --host 127.0.0.1."""
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import os
import time

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field

from vtcore.runtime import Runtime, INTERVALS
from vtcore.security import SecurityError
from vtcore.execution import GatewayError
from vtcore.brokers import BrokerError
from vtcore.research19 import ResearchError
from vtcore.strategy import configuration, StrategyDataError
from vtcore.signals import SignalError

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Password(Body):
    password: str = Field(min_length=1, max_length=1024)
    totp: str | None = Field(default=None, max_length=6)


class DeviceCredential(Body):
    device_token: str = Field(min_length=40, max_length=128)


class AITest(Body):
    all_agents: bool = True


class Totp(Body):
    code: str = Field(pattern=r"^\d{6}$")


class Connection(Body):
    provider: str = Field(pattern=r"^(oanda|mt5)$")
    credentials: dict


class Watch(Body):
    market: str = Field(default="crypto", pattern=r"^(crypto|forex|gold|stocks)$")
    symbol: str = Field(default="So11111111111111111111111111111111111111112", min_length=1, max_length=80)
    timeframe: str = Field(default="5m", pattern=r"^(1m|5m|15m)$")


class LiveStart(Watch):
    acknowledge_live: bool = Field(default=False, strict=True)
    readiness_revision: str = Field(default="", max_length=64)


class AISettings(Body):
    provider: str = Field(pattern=r"^(openai|groq|ollama)$")
    model: str = Field(min_length=1, max_length=120)
    api_key: str = Field(default="", max_length=1024)
    requests_per_minute: int = Field(default=12,ge=1,le=120)
    max_tokens: int = Field(default=650,ge=128,le=2000)
    max_context_chars: int = Field(default=24000,ge=2000,le=100000)
    scan_interval_seconds: int = Field(default=60,ge=15,le=3600)


class ModelList(Body):
    provider: str = Field(pattern=r'^(openai|groq|ollama)$')
    api_key: str = Field(default='',max_length=1024)


class Historical(Watch):
    count: int = Field(default=1000, ge=100, le=10000)
    config: dict = Field(default_factory=dict)


class Emergency(Body):
    enabled: bool = True


class Message(Body):
    message: str = Field(min_length=1, max_length=2000)
    agent: str | None = Field(default=None,pattern=r'^(Alpha|Bravo|Charlie|Delta|Echo|Foxtrot)$')
    market: str | None = Field(default=None,pattern=r'^(crypto|forex|gold|stocks)$')
    symbol: str | None = Field(default=None,min_length=1,max_length=128)


class CouncilLimits(Body):
    max_calls: int = Field(default=12, ge=7, le=24, strict=True)
    max_tokens: int = Field(default=24000, ge=4000, le=96000, strict=True)
    max_seconds: int = Field(default=100, ge=20, le=180, strict=True)
    max_rounds: int = Field(default=2, ge=0, le=3, strict=True)
    concurrency: int = Field(default=2, ge=1, le=3, strict=True)


class Phantom(Body):
    public_key: str = Field(pattern=r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def create_app(data_dir=None):
    runtime = Runtime(data_dir or os.getenv("VT_DATA_DIR", str(ROOT / "data")))

    @asynccontextmanager
    async def lifespan(app):
        await runtime.startup()
        yield
        await runtime.shutdown()

    app = FastAPI(title="VILLAINTRADE Integrated Desktop", version="21.2.0", lifespan=lifespan)
    app.state.runtime = runtime
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", "[::1]"])

    @app.middleware("http")
    async def local_controls(request: Request, call_next):
        from vtcore.ecosystem import access_error, local_origins, remote_origins
        error = access_error(request, request.url.path)
        if error:
            return JSONResponse({"detail": error}, 403)
        origin = request.headers.get("origin")
        if request.method == "OPTIONS" and request.url.path.startswith("/api/v1/"):
            if not origin or origin not in local_origins() | remote_origins():
                return JSONResponse({"detail":"Untrusted preflight origin"},403)
            return Response(status_code=204,headers={"Access-Control-Allow-Origin":origin,"Access-Control-Allow-Methods":"GET, POST, OPTIONS","Access-Control-Allow-Headers":"Authorization, Content-Type, Idempotency-Key","Access-Control-Max-Age":"600","Vary":"Origin"})
        if request.method in {"POST", "PUT", "PATCH"}:
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 1_048_576:
                    return JSONResponse({"detail": "Request exceeds 1 MiB"}, 413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        ecosystem=getattr(app.state,"ecosystem",None)
        desktop_change=request.method in {"POST","PUT","PATCH","DELETE"} and request.url.path.startswith("/api/final/") and not request.url.path.startswith("/api/final/auth/") and request.url.path not in {"/api/final/settings/ai/models","/api/final/settings/ai/test"}
        urgent_stop = request.url.path == "/api/final/live/stop" and request.method == "POST"
        if request.url.path == "/api/final/emergency" and request.method == "POST":
            try:
                import json
                payload = json.loads(request._body)
                urgent_stop = isinstance(payload, dict) and payload.get("enabled", True) is True
            except (ValueError, TypeError):
                pass
        if ecosystem and desktop_change and not urgent_stop:
            async with ecosystem.lock:
                response=await call_next(request)
                if response.status_code<400:ecosystem.bump()
        else:
            response=await call_next(request)
            if ecosystem and urgent_stop and response.status_code < 400:
                ecosystem.bump()
        if origin and request.url.path.startswith("/api/v1/"):
            response.headers.update({"Access-Control-Allow-Origin":origin,"Vary":"Origin"})
        if ecosystem:response.headers["X-VT-State-Version"]=str(ecosystem.version())
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.exception_handler(SecurityError)
    async def auth_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 401)

    @app.exception_handler(GatewayError)
    async def gate_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 409)

    @app.exception_handler(SignalError)
    async def signal_error(request, exc):
        return JSONResponse({"detail": str(exc), "code": exc.code}, 409)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Never echo submitted passwords, API tokens or rejected request bodies.
        return JSONResponse({"detail": "Invalid request fields", "fields": [".".join(str(p) for p in e["loc"]) for e in exc.errors()]}, 422)

    @app.exception_handler(StrategyDataError)
    async def strategy_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(BrokerError)
    async def provider_error(request,exc):
        status,body=exc.public()
        return JSONResponse(body,status)

    @app.exception_handler(ResearchError)
    async def research_error(request,exc):return JSONResponse({'detail':str(exc),'code':'RESEARCH30_CONTROL_BLOCKED'},409)

    async def session(authorization: str = Header(default="")):
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "Authentication required")
        token = authorization[7:]
        await asyncio.to_thread(runtime.security.verify, token)
        return token

    api = "/api/final"

    @app.get(api + "/health")
    async def health():
        status = runtime.security.status()
        return {"status": "running", "app": "VILLAINTRADE", "version": "21.2.0", "research30_integrated":True, "timestamp": time.time(), "setup_required": not status["configured"], "auth_configured": status["configured"], "live_execution_enabled": runtime.live.state()["active"], "production_certified": False}

    @app.get(api + "/auth/status")
    async def auth_status():
        status = runtime.security.status()
        return {**status, "initialized": status["configured"], "totp_enabled": status["two_factor_enabled"]}

    @app.post(api + "/auth/setup")
    async def setup(body: Password):
        return await asyncio.to_thread(runtime.security.setup, body.password)

    @app.post(api + "/auth/login")
    async def login(body: Password):
        return await asyncio.to_thread(runtime.security.login, body.password, body.totp)

    @app.post(api + "/auth/device/enroll")
    async def device_enroll(token=Depends(session)):
        result = await asyncio.to_thread(runtime.security.enroll_device, token)
        runtime.store.event('remembered_device_enrolled', {'expires_at': result['expires_at']})
        return result

    @app.post(api + "/auth/device/unlock")
    async def device_unlock(body: DeviceCredential):
        return await asyncio.to_thread(runtime.security.unlock_device, body.device_token)

    @app.post(api + "/auth/device/revoke")
    async def device_revoke(body: DeviceCredential, token=Depends(session)):
        result = await asyncio.to_thread(runtime.security.revoke_device, token, body.device_token)
        runtime.store.event('remembered_device_revoked', {})
        return result

    @app.post(api + "/auth/logout")
    async def logout(token=Depends(session)):
        runtime.live.stop(token, reason="Signed out. Live authorization revoked.")
        runtime.security.logout(token)
        return {"logged_out": True}

    @app.post(api + "/auth/totp/confirm")
    async def confirm(body: Totp, token=Depends(session)):
        return runtime.security.enable_totp(token, body.code)

    @app.post(api + "/auth/totp/enroll")
    async def enrollment(token=Depends(session)):
        return runtime.security.enrollment(token)

    @app.get(api + "/auth/sessions")
    async def sessions(token=Depends(session)):
        return runtime.security.sessions(token)

    @app.post(api + "/auth/sessions/{session_id}/revoke")
    async def revoke_one(session_id: str, token=Depends(session)):
        runtime.security.revoke_session(token, session_id)
        return {"revoked": True}

    @app.post(api + "/auth/sessions/revoke")
    async def revoke(token=Depends(session)):
        runtime.security.revoke_all(token)
        return {"revoked": True}

    @app.get(api + "/state")
    async def state(token=Depends(session)):
        return {**await asyncio.to_thread(runtime.state), "auth": runtime.security.verify(token)}

    @app.get(api + "/signals/state")
    async def signals_state(limit: int = Query(default=25, ge=1, le=100),
                            offset: int = Query(default=0, ge=0, le=1000000),
                            market: str | None = Query(default=None, pattern=r"^(crypto|forex|gold|stocks)$"),
                            status: str | None = Query(default=None, pattern=r"^(active|expired|invalidated)$"),
                            search: str = Query(default="", max_length=80), token=Depends(session)):
        result = await asyncio.to_thread(runtime.signals.state, limit=limit, offset=offset, market=market, status=status, search=search)
        runtime.security.verify(token)
        return result

    @app.put(api + "/signals/config")
    async def signals_config(body: dict, token=Depends(session)):
        try:
            return runtime.signals.configure(body)
        except ValueError:
            raise HTTPException(422, "Invalid Signal Scout configuration. Use the supported markets and bounded scan settings.") from None

    @app.post(api + "/signals/start")
    async def signals_start(token=Depends(session)):
        return await runtime.signals.start()

    @app.post(api + "/signals/pause")
    async def signals_pause(token=Depends(session)):
        return await runtime.signals.pause()

    @app.post(api + "/signals/scan")
    async def signals_scan(token=Depends(session)):
        return runtime.signals.request_scan()

    @app.get(api + "/signals/{signal_id}")
    async def signal_detail(signal_id: str, token=Depends(session)):
        try:
            record = await asyncio.to_thread(runtime.signals.detail, signal_id)
        except SignalError:
            raise
        except ValueError:
            record = None
        runtime.security.verify(token)
        if record is None:
            raise HTTPException(404, "Signal was not found in this workspace.")
        return record

    @app.get(api + "/warroom")
    async def warroom(token=Depends(session)):
        return {"messages": runtime.store.events(100)}

    @app.get(api + "/council/limits")
    async def council_limits(token=Depends(session)):
        return CouncilLimits(**runtime.store.get('council_limits',{})).model_dump()

    @app.put(api + "/council/limits")
    async def save_council_limits(body: CouncilLimits, token=Depends(session)):
        runtime.security.verify(token,require_fresh=True,require_2fa=runtime.security.status()['two_factor_enabled'])
        values=body.model_dump()
        runtime.store.set('council_limits',values)
        runtime.store.event('council_limits_changed',values)
        return values

    @app.get(api + "/council/decisions/{run_id}")
    async def council_decision(run_id: str, token=Depends(session)):
        from vtcore.council import read_run
        record=await asyncio.to_thread(read_run,runtime.store,run_id)
        if record is None:raise HTTPException(404,"Council decision not found")
        return record

    @app.post(api + "/warroom/message")
    async def message(body: Message, token=Depends(session)):
        # User messages are journaled but never treated as execution instructions.
        import re
        if re.search(r"(?i)(private.?key|seed.?phrase|recovery.?phrase|api.?key|password)\s*[:=]", body.message) or re.search(r"\b[1-9A-HJ-NP-Za-km-z]{80,90}\b|\b0x[a-fA-F0-9]{64}\b", body.message):
            raise HTTPException(422, "Use secure settings for credentials; never enter private keys or recovery phrases")
        runtime.store.event("user_message", {"message": body.message, "timestamp": time.time()})
        if (body.market is None)!=(body.symbol is None):raise HTTPException(422,'Supply both market and exact symbol, or neither.')
        subject={'market':body.market,'symbol':body.symbol} if body.market else None
        queued = runtime.request_discussion(body.message,agent=body.agent,subject=subject)
        return {"stored": True, "discussion_queued": queued, "execution_authorized": False}

    @app.post(api + "/settings/ai")
    async def settings(body: AISettings, token=Depends(session)):
        runtime.security.verify(token, require_fresh=True, require_2fa=runtime.security.status()["two_factor_enabled"])
        config=body.model_dump()
        old=runtime.ai_config()
        saved=runtime.security.credentials.get('ai.'+body.provider) or {}
        if not config['api_key']:
            config['api_key']=old.get('api_key','') if old.get('provider')==body.provider else saved.get('api_key','')
            if not config['api_key'] and body.provider=='groq':config['api_key']=os.getenv('GROQ_API_KEY','')
        runtime.security.credentials.set('ai.'+body.provider,config)
        runtime.security.credentials.set("ai", config)
        runtime.store.event("ai_settings_changed", {"provider": body.provider, "model": body.model})
        return {"configured": True, "provider": body.provider, "model": body.model}

    @app.get(api + "/settings/ai")
    async def ai_status(token=Depends(session)):
        from vtcore.agents import ModelProvider
        config = runtime.ai_config()
        return {"provider": config.get("provider"), "model": config.get("model"), "configured": ModelProvider(config).configured,
                "key_saved":bool(config.get('api_key')),"cooldown":ModelProvider(config).cooldown_info(),
                "requests_per_minute":config.get('requests_per_minute',12),"max_tokens":config.get('max_tokens',650),"scan_interval_seconds":config.get('scan_interval_seconds',60)}

    @app.post(api + '/settings/ai/test')
    async def test_ai(body: AITest | None = None, token=Depends(session)):
        from vtcore.agents import ModelProvider, ModelUnavailable
        provider = ModelProvider(runtime.ai_config())
        try:
            result = await provider.test_connection(all_agents=body.all_agents if body else True)
            runtime.store.set('ai_provider_test', {'provider': result['provider'], 'model': result['model'],
                              'tested_at': result['tested_at'], 'all_six_models_responded': result['all_six_models_responded'],
                              'structured_output_valid': result['structured_output_valid'], 'configuration_hash': __import__('vtcore.live', fromlist=['digest']).digest(runtime.ai_config())})
            runtime.store.event('ai_provider_verified', {'provider': result['provider'], 'model': result['model'], 'all_six': result['all_six_models_responded']})
            return result
        except ModelUnavailable as exc:
            diagnostic = exc.public()
            return JSONResponse({'ok': False, **diagnostic, 'detail': diagnostic['message'], 'cooldown': provider.cooldown_info(), 'execution_authorized': False}, 429 if diagnostic.get('http_status') == 429 else 503)

    @app.post(api+'/settings/ai/models')
    async def models(body: ModelList, token=Depends(session)):
        from vtcore.agents import ModelProvider, ModelUnavailable
        saved = runtime.security.credentials.get('ai.'+body.provider) or (runtime.ai_config() if runtime.ai_config().get('provider')==body.provider else {})
        config = dict(saved, provider=body.provider, api_key=body.api_key or saved.get('api_key','') or (os.getenv('GROQ_API_KEY','') if body.provider=='groq' else ''))
        try:
            return await ModelProvider(config).discover_models()
        except ModelUnavailable as exc:
            diagnostic = exc.public()
            return JSONResponse({'ok': False, **diagnostic, 'detail': diagnostic['message']}, 429 if diagnostic.get('http_status') == 429 else 503)

    @app.get(api+'/services/availability')
    async def services(token=Depends(session)):
        from vtcore.services import mt5_availability
        config=runtime.ai_config()
        return {'mt5':mt5_availability(),'ai':{'provider':config.get('provider'),'model':config.get('model'),'key_saved':bool(config.get('api_key'))},'broker_connected':runtime.broker is not None}

    @app.post(api + "/accounts/connect")
    async def connect(body: Connection, token=Depends(session)):
        runtime.security.verify(token, require_2fa=True)
        runtime.security.verify(token, require_fresh=True, require_2fa=True)
        try:
            account = await runtime.connect(body.provider, body.credentials)
            # A rejected configuration/clock-policy change has not replaced the
            # account and must not cancel its proposals. The release's gateway
            # remains hard-locked against live execution throughout connection.
            runtime.gateway.invalidate_pending(token, 'broker_connect')
            await runtime.sync_account()
            return {"connected": True, "account": account, "synchronized": not bool(runtime.account_error), "diagnostic": runtime.account_diagnostic}
        except BrokerError as exc:
            runtime.account_diagnostic = exc.public()[1]
            raise
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "Invalid provider configuration or account response") from None
        except Exception as exc:
            raise HTTPException(503, "Broker authentication/synchronization unavailable: " + type(exc).__name__) from None

    @app.post(api + "/accounts/disconnect")
    async def disconnect(token=Depends(session)):
        runtime.gateway.invalidate_pending(token, 'broker_disconnect')
        await runtime.disconnect()
        return {"connected": False}

    @app.post(api + '/accounts/diagnostics')
    async def broker_diagnostics(token=Depends(session)):
        from vtcore.brokers import mt5_sdk_diagnostics
        async with runtime.connection_lock:
            if runtime.broker and hasattr(runtime.broker, 'diagnostics'):
                result = await runtime.broker.diagnostics()
                return {**result, 'live_execution_enabled': runtime.live.state()['active']}
            return {'status': 'not_connected', 'last_connection_diagnostic': runtime.account_diagnostic,
                    'sdk': await mt5_sdk_diagnostics(), 'live_execution_enabled': runtime.live.state()['active'],
                    'message': 'Attach the intended signed-in terminal, then run the read-only connection test.'}

    @app.post(api + "/accounts/phantom")
    async def phantom(body: Phantom, token=Depends(session)):
        from vtcore.wallet import public_wallet_snapshot
        snapshot = await public_wallet_snapshot(body.public_key)
        runtime.store.set("phantom", {"public_key": body.public_key, "balance": snapshot, "signing": "user_wallet_only", "ownership_verified": False})
        return {"connected": True, "snapshot": snapshot, "execution_supported": False, "ownership_verified": False}

    @app.post(api + "/accounts/phantom/disconnect")
    async def disconnect_phantom(token=Depends(session)):
        runtime.store.set("phantom", None)
        runtime.store.event("public_wallet_disconnected", {})
        return {"connected": False}

    @app.post(api + "/agents/start")
    async def start(body: Watch | None = None, token=Depends(session)):
        return await runtime.start(body.model_dump() if body else None)

    @app.post(api + "/agents/stop")
    async def stop(token=Depends(session)):
        return await runtime.stop()

    @app.get(api + '/live/readiness')
    async def live_readiness(market: str, symbol: str, timeframe: str = '5m', token=Depends(session)):
        return await runtime.live.readiness({'market':market,'symbol':symbol,'timeframe':timeframe})

    @app.post(api + '/live/start')
    async def live_start(body: LiveStart, token=Depends(session)):
        result = await runtime.live.start(body.model_dump(exclude={'acknowledge_live','readiness_revision'}), token,
                                          acknowledge_live=body.acknowledge_live, readiness_revision=body.readiness_revision)
        if not result.get('started'):
            return JSONResponse(result, status_code=409)
        return result

    @app.post(api + '/live/stop')
    async def live_stop(token=Depends(session)):
        return runtime.live.stop(token)

    # Obsolete clients receive an explicit retirement response. Historical
    # ledger tables remain untouched; they cannot be activated behind live UI.
    @app.get(api + '/paper')
    @app.put(api + '/paper/config')
    @app.post(api + '/paper/positions/{position_id}/close')
    async def retired_simulation(position_id: str | None = None, token=Depends(session)):
        raise HTTPException(410, 'Simulation controls have been retired. Upgrade this client to the live workspace. Existing historical records are preserved.')

    @app.get(api + "/strategy")
    async def strategy(token=Depends(session)):
        return configuration(runtime.store.get("strategy", {}))

    @app.put(api + "/strategy")
    async def save_strategy(body: dict, token=Depends(session)):
        config = configuration(body)
        runtime.store.set("strategy", config)
        runtime.store.event("strategy_configuration_changed", {"configuration": config})
        return config

    @app.get(api + "/markets/{market}/quote")
    async def quote(market: str, symbol: str, token=Depends(session)):
        try:
            return await runtime.market_service().quote(market, symbol)
        except BrokerError:
            raise
        except Exception as exc:
            raise BrokerError('Quote response invalid',code='PROVIDER_DATA_INVALID') from None

    @app.get(api + "/markets/{market}/candles")
    async def candles(market: str, symbol: str, timeframe: str = "5m", token=Depends(session)):
        from vtcore.brokers import TIMEFRAMES
        if timeframe not in TIMEFRAMES:
            raise HTTPException(422, "Unsupported timeframe")
        try:
            rows = await runtime.market_service().candles(market, symbol, timeframe, count=300)
            return {"candles": rows, "market": market, "symbol": symbol, "timeframe": timeframe, "fetched_at": time.time(), "source": rows[0].get("source") if rows else None}
        except BrokerError:
            raise
        except Exception as exc:
            raise BrokerError('Candle response invalid',code='PROVIDER_DATA_INVALID') from None

    @app.get(api + "/markets/crypto/discover")
    async def discover(query: str = "", token=Depends(session)):
        return {"tokens": await runtime.market_service().discover(query[:100])}

    @app.get(api + '/markets/{market}/instruments')
    async def instruments(market:str,token=Depends(session)):
        from vtcore.market import instruments_for_market
        if market not in ('crypto','forex','gold','stocks'):raise HTTPException(422,'Unknown market')
        if market=='crypto' and not runtime.broker:
            return {'provider':'public-crypto','instruments':[{'symbol':'SOLUSD','description':'Kraken SOL / USD exchange spot'},{'symbol':'BTCUSD','description':'Kraken BTC / USD exchange spot'}]}
        if not runtime.broker:raise BrokerError('Connect a supported broker',code='BROKER_REQUIRED')
        if hasattr(runtime.broker,'instruments'):
            rows=await runtime.broker.instruments()
        else:
            p=await runtime.broker._get('/accounts/'+runtime.broker.account_id+'/instruments')
            rows=[{'symbol':r['name'],'description':r.get('displayName',r['name']),
                   'instrument_type':r.get('type')} for r in p.get('instruments',[])]
        return {'provider':runtime.store.get('connected_provider'),
                'instruments':instruments_for_market(rows,market)}

    @app.get(api + '/markets/{market}/chart-candles')
    async def chart_candles(market:str,symbol:str,timeframe:str='5m',token=Depends(session)):
        from vtcore.brokers import MT5Broker,TIMEFRAMES
        if market not in ('crypto','forex','gold','stocks') or timeframe not in TIMEFRAMES:
            raise HTTPException(422,'Unsupported chart market or timeframe')
        if isinstance(runtime.broker,MT5Broker) and (market!='crypto' or symbol.startswith('#')):
            rows=await runtime.broker.candles(market,symbol,timeframe,count=600,include_forming=True)
        else:rows=await runtime.market_service().candles(market,symbol,timeframe,count=600)
        return {'candles':rows,'market':market,'symbol':symbol,'timeframe':timeframe,
                'display_only':True,'source':rows[0].get('source') if rows else None,'fetched_at':time.time()}

    @app.get(api + '/markets/{market}/depth')
    async def market_depth(market:str,symbol:str,token=Depends(session)):
        if market not in ('crypto','forex','gold','stocks'):raise HTTPException(422,'Unknown market')
        if not runtime.broker or not hasattr(runtime.broker,'depth'):
            raise HTTPException(409,'The connected provider does not supply native depth')
        return await runtime.broker.depth(symbol)

    @app.get(api + '/markets/{market}/last-observation')
    async def last_observation(market:str,symbol:str,token=Depends(session)):
        if market not in ('crypto','forex','gold','stocks'):raise HTTPException(422,'Unknown market')
        if not runtime.broker or not hasattr(runtime.broker,'quote_snapshot'):
            raise HTTPException(409,'Display-only broker snapshot is not supported by the current connection')
        return await runtime.broker.quote_snapshot(market,symbol)

    @app.get(api + '/settings/mt5-time')
    async def mt5_time_settings(token=Depends(session)):
        from vtcore.brokers import MT5Broker
        b=runtime.broker
        market_allowed=['utc','hfm-server-calendar','hfm-server-eu']
        return {'connected':isinstance(b,MT5Broker),'market':getattr(b,'time_policy','utc'),
                'history':getattr(b,'history_time_policy','utc'),
                'allowed':market_allowed,'allowed_market':market_allowed,
                'allowed_history':['utc','hfm-server-eu'],'default':'utc','auto_detect':False,
                'legacy_eu_transition_verified':False}

    @app.put(api + '/settings/mt5-time')
    async def set_mt5_time_settings(body:dict,token=Depends(session)):
        runtime.security.verify(token,require_fresh=True,require_2fa=True)
        if set(body)!={'market','history','measured_shift_confirmed'} or body.get('market') not in ('utc','hfm-server-calendar','hfm-server-eu') or body.get('history') not in ('utc','hfm-server-eu'):
            raise HTTPException(422,'Specify supported market and history policies')
        if (body['market']!='utc' or body['history']!='utc') and body.get('measured_shift_confirmed') is not True:
            raise HTTPException(422,'Confirm the measured broker-clock offset before enabling compatibility mode')
        return await runtime.set_mt5_time_policies(body['market'],body['history'],token)

    @app.get(api + '/markets/{market}/diagnostics')
    async def feed_diagnostics(market:str,symbol:str,timeframe:str='5m',token=Depends(session)):
        service=runtime.market_service()
        async def check(kind,operation):
            try:
                data=await asyncio.wait_for(operation,timeout=40)
                return (kind,{'ok':True,'data':data} if kind=='quote' else {'ok':True,'count':len(data),'last_timestamp':data[-1]['timestamp'] if data else None})
            except BrokerError as exc:
                return kind,{'ok':False,'error':exc.public()[1]}
            except Exception:
                return kind,{'ok':False,'error':{'code':'PROVIDER_UNAVAILABLE','detail':'Provider request failed; no credentials or raw provider response included.'}}
        results=await asyncio.gather(check('quote',service.quote(market,symbol)),check('candles',service.candles(market,symbol,timeframe,100)))
        return {'market':market,'symbol':symbol,'timeframe':timeframe,'provider':runtime.store.get('connected_provider') if market!='crypto' or symbol.startswith('#') else 'public-crypto','checks':dict(results),'checked_at':time.time()}

    @app.get(api + "/markets/crypto/token-risk")
    async def token_risk(mint: str, token=Depends(session)):
        from vtcore.brokers import SolanaReadOnly
        try:
            return await SolanaReadOnly().token_risk(mint)
        except Exception as exc:
            raise HTTPException(503, "Token authority metadata unavailable: " + type(exc).__name__) from None

    @app.get(api+'/research/journal')
    async def research_journal(token=Depends(session)):
        from vtcore.research_view import snapshot
        return await asyncio.to_thread(snapshot,ROOT)

    @app.get(api+'/research30/state')
    async def research30_state(token=Depends(session)):
        return {**await asyncio.to_thread(runtime.research19.status),'theses':await asyncio.to_thread(runtime.research19.theses),'assessments':await asyncio.to_thread(runtime.research19.assessments)}
    @app.post(api+'/research30/start')
    async def research30_start(body:dict,token=Depends(session)):
        if set(body)-{'path'} or (body.get('path') is not None and (not isinstance(body['path'],str) or len(body['path'])>2048)):raise HTTPException(422,'Invalid research path')
        return await runtime.research19.start(body.get('path') or None)
    @app.post(api+'/research30/resume')
    async def research30_resume(token=Depends(session)):return await runtime.research19.start()
    @app.post(api+'/research30/pause')
    async def research30_pause(token=Depends(session)):return await runtime.research19.pause()
    @app.get(api+'/research30/outcomes')
    async def research30_outcomes(token=Depends(session)):return await asyncio.to_thread(runtime.research19.outcomes)
    @app.get(api+'/research30/token/{mint}/observations')
    async def research30_observations(mint:str,token=Depends(session)):return {'mint':mint,'observations':runtime.research19.observations(mint),'sampled_observations_not_trades':True}
    @app.post(api+'/research30/token/{mint}/debate')
    async def research30_debate(mint:str,token=Depends(session)):return runtime.research19.queue_assessment(mint)
    @app.post(api+'/research30/token/{mint}/scan')
    async def research30_scan(mint:str,token=Depends(session)):
        if not runtime.research19.evidence(mint):raise ResearchError('No preserved thesis for this mint')
        return await runtime.start({'market':'crypto','symbol':mint,'timeframe':'5m','source':'research30-manual'})

    @app.get(api + "/research/backtest")
    async def saved_historical(market: str, symbol: str, timeframe: str = '5m', token=Depends(session)):
        if market not in ('crypto', 'forex', 'gold', 'stocks') or timeframe not in ('1m', '5m', '15m') or not 1 <= len(symbol) <= 80:
            raise HTTPException(422, 'Select an exact supported research instrument and timeframe')
        key = 'backtest:' + market + ':' + symbol
        report = runtime.store.get(key + ':' + timeframe)
        latest = runtime.store.get(key)
        if report is None and latest and latest.get('timeframe') == timeframe:
            report = latest
        status = 'exact' if report else 'not_found'
        if report is None and latest and not latest.get('timeframe'):
            report, status = latest, 'legacy_unverified_timeframe'
        return {'selection': {'market': market, 'symbol': symbol, 'timeframe': timeframe},
                'status': status, 'report': report,
                'matches_saved_strategy': (report.get('strategy_configuration') == configuration(dict(runtime.store.get('strategy', {}), market=market, higher_interval_seconds=3600, lower_interval_seconds=INTERVALS[timeframe]))) if report and report.get('strategy_configuration') else None,
                'cost_policy': {'research': 'strategy_assumptions', 'live': 'verified_broker_economics', 'automatically_synchronized': False}}

    @app.post(api + "/research/backtest")
    async def historical(body: Historical, token=Depends(session)):
        from vtcore.backtest import backtest
        from vtcore.mt5_time import market_timestamp_provenance, MT5TimeError
        try:
            rows = await runtime.market_service().candles(body.market, body.symbol, body.timeframe, count=body.count)
        except BrokerError:
            raise
        except Exception as exc:
            raise BrokerError('History response invalid',code='PROVIDER_DATA_INVALID') from None
        # Preserve the selected clock interpretation before the backtester
        # validates canonical OHLCV rows and intentionally strips adapter fields.
        # Existing reports and their normalized dataset digests are untouched.
        try:
            timestamp_provenance = market_timestamp_provenance(rows)
        except MT5TimeError:
            raise BrokerError('History timestamp provenance is inconsistent',
                              validation_reason='timestamp_normalization_mismatch',
                              validation_field='timestamp') from None
        # The UI submits strategy criteria; preserve identical 1h/low-timeframe
        # relationships in live scanning and historical evaluation.
        config = {"strategy": dict(body.config, market=body.market),
                  "higher_factor": 3600 // INTERVALS[body.timeframe],
                  "lower_interval_seconds": INTERVALS[body.timeframe]}
        for key in ("spread_bps", "fee_bps", "slippage_bps", "risk_fraction"):
            if key in body.config:
                config[key] = body.config[key]
        report = await asyncio.to_thread(backtest, rows, config)
        report.update(source=rows[0].get("source") if rows else None, market=body.market, symbol=body.symbol, timeframe=body.timeframe, fetched_at=time.time())
        if timestamp_provenance is not None:
            report['timestamp_provenance'] = timestamp_provenance
        key = "backtest:" + body.market + ":" + body.symbol
        old = runtime.store.get(key)
        if old and not old.get('timeframe') and not runtime.store.get(key + ':legacy'):
            runtime.store.set(key + ':legacy', old)
        runtime.store.set(key + ':' + body.timeframe, report)
        runtime.store.set(key, report)
        runtime.store.remember(body.market, body.symbol, {"historical_backtest": report})
        return report

    @app.post(api + "/proposals/{proposal_id}/approve")
    async def approve(proposal_id: str, token=Depends(session)):
        raise HTTPException(409, "Use the explicitly authorized live session. A proposal alone cannot bypass the seven-agent signal and fresh risk checks.")

    @app.post(api + "/proposals/{proposal_id}/reject")
    async def reject(proposal_id: str, token=Depends(session)):
        return runtime.gateway.reject(proposal_id, token)

    @app.post(api + "/proposals/{proposal_id}/reconcile")
    async def reconcile(proposal_id: str, token=Depends(session)):
        if not runtime.broker:
            raise HTTPException(409, "Connect the original broker account before reconciliation")
        result = await runtime.gateway.reconcile(proposal_id, token, runtime.broker)
        await runtime.sync_account()
        return result

    @app.post(api + "/emergency")
    async def emergency(body: Emergency, token=Depends(session)):
        if body.enabled:runtime.live.stop(token, reason='Emergency stop engaged')
        return runtime.gateway.emergency_stop(token, body.enabled)

    @app.get(api + "/audit")
    async def audit(token=Depends(session)):
        return {"operational": runtime.store.events(1000), "execution": runtime.gateway.events(1000), "integrity": runtime.store.verify_journal() and runtime.gateway.verify_audit()}

    @app.websocket(api + "/ws")
    async def websocket(ws: WebSocket):
        from vtcore.ecosystem import access_error
        if access_error(ws,ws.url.path):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            credentials = await asyncio.wait_for(ws.receive_json(), timeout=5)
            token = credentials.get("token", "")
            runtime.security.verify(token)
            runtime.clients.add(ws)
            await ws.send_json({"type": "state", "data": runtime.state()})
            while True:
                await asyncio.wait_for(ws.receive_text(), timeout=60)
                runtime.security.verify(token)
                await ws.send_json({"type": "heartbeat", "timestamp": time.time()})
        except Exception:
            await ws.close(code=1008)
        finally:
            runtime.clients.discard(ws)

    @app.get("/")
    async def index():
        return FileResponse(ROOT / "public" / "final.html")

    @app.get("/legacy")
    async def legacy():
        return JSONResponse({"message": "Original interfaces and research code are preserved in the source archive. Use the integrated home screen for live operations.", "source": "index.html", "v11_renderer": "/assets/v11-worlds.js"})

    from vtcore.wallet import install_wallet_routes
    install_wallet_routes(app, runtime, session)
    from vtcore.ecosystem import install_ecosystem
    install_ecosystem(app,runtime)

    app.mount("/assets", StaticFiles(directory=ROOT / "public" / "assets"), name="assets")
    mobile=ROOT / "apps" / "mobile" / "dist"
    if mobile.is_dir():app.mount("/mobile",StaticFiles(directory=mobile,html=True),name="mobile-preview")
    return app


app = create_app()
