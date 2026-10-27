"""Primary local desktop API. Launch: uvicorn final_app:app --host 127.0.0.1."""
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import os
import time

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field

from vtcore.runtime import Runtime, INTERVALS
from vtcore.security import SecurityError
from vtcore.execution import GatewayError
from vtcore.strategy import configuration, StrategyDataError

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Password(Body):
    password: str = Field(min_length=1, max_length=1024)
    totp: str | None = Field(default=None, max_length=6)


class Totp(Body):
    code: str = Field(pattern=r"^\d{6}$")


class Connection(Body):
    provider: str = Field(pattern=r"^(oanda|mt5)$")
    credentials: dict


class Watch(Body):
    market: str = Field(default="crypto", pattern=r"^(crypto|forex|gold)$")
    symbol: str = Field(default="So11111111111111111111111111111111111111112", min_length=1, max_length=80)
    timeframe: str = Field(default="5m", pattern=r"^(1m|5m|15m)$")


class AISettings(Body):
    provider: str = Field(pattern=r"^(openai|groq|ollama)$")
    model: str = Field(min_length=1, max_length=120)
    api_key: str = Field(default="", max_length=1024)


class Historical(Watch):
    count: int = Field(default=1000, ge=100, le=10000)
    config: dict = Field(default_factory=dict)


class Emergency(Body):
    enabled: bool = True


class Message(Body):
    message: str = Field(min_length=1, max_length=2000)


class Phantom(Body):
    public_key: str = Field(pattern=r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def create_app(data_dir=None):
    runtime = Runtime(data_dir or os.getenv("VT_DATA_DIR", str(ROOT / "data")))

    @asynccontextmanager
    async def lifespan(app):
        await runtime.startup()
        yield
        await runtime.shutdown()

    app = FastAPI(title="VILLAINTRADE Integrated Desktop", version="1.0.0", lifespan=lifespan)
    app.state.runtime = runtime
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", "[::1]"])

    @app.middleware("http")
    async def local_controls(request: Request, call_next):
        import ipaddress
        peer = request.client.host if request.client else ""
        try:
            local_peer = ipaddress.ip_address(peer).is_loopback
        except ValueError:
            local_peer = peer == "testclient"
        if not local_peer:
            return JSONResponse({"detail": "Desktop API accepts loopback clients only"}, 403)
        origin = request.headers.get("origin")
        allowed = {"http://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:" + os.getenv("VT_PORT", "8000"), "http://localhost:" + os.getenv("VT_PORT", "8000")}
        if origin and origin not in allowed:
            return JSONResponse({"detail": "Untrusted request origin"}, 403)
        if request.method in {"POST", "PUT", "PATCH"}:
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 1_048_576:
                    return JSONResponse({"detail": "Request exceeds 1 MiB"}, 413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.exception_handler(SecurityError)
    async def auth_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 401)

    @app.exception_handler(GatewayError)
    async def gate_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 409)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Never echo submitted passwords, API tokens or rejected request bodies.
        return JSONResponse({"detail": "Invalid request fields", "fields": [".".join(str(p) for p in e["loc"]) for e in exc.errors()]}, 422)

    @app.exception_handler(StrategyDataError)
    async def strategy_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 422)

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
        return {"status": "running", "app": "VILLAINTRADE", "version": "1.0.0", "timestamp": time.time(), "setup_required": not status["configured"], "auth_configured": status["configured"], "live_execution_enabled": os.getenv("VT_ENABLE_LIVE_EXECUTION", "false").lower() == "true", "production_certified": False}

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

    @app.post(api + "/auth/logout")
    async def logout(token=Depends(session)):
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
        return {**runtime.state(), "auth": runtime.security.verify(token)}

    @app.get(api + "/warroom")
    async def warroom(token=Depends(session)):
        return {"messages": runtime.store.events(100)}

    @app.post(api + "/warroom/message")
    async def message(body: Message, token=Depends(session)):
        # User messages are journaled but never treated as execution instructions.
        import re
        if re.search(r"(?i)(private.?key|seed.?phrase|recovery.?phrase|api.?key|password)\s*[:=]", body.message) or re.search(r"\b[1-9A-HJ-NP-Za-km-z]{80,90}\b|\b0x[a-fA-F0-9]{64}\b", body.message):
            raise HTTPException(422, "Use secure settings for credentials; never enter private keys or recovery phrases")
        runtime.store.event("user_message", {"message": body.message, "timestamp": time.time()})
        queued = runtime.request_discussion(body.message)
        return {"stored": True, "discussion_queued": queued, "execution_authorized": False}

    @app.post(api + "/settings/ai")
    async def settings(body: AISettings, token=Depends(session)):
        runtime.security.credentials.set("ai", body.model_dump())
        runtime.store.event("ai_settings_changed", {"provider": body.provider, "model": body.model})
        return {"configured": True, "provider": body.provider, "model": body.model}

    @app.get(api + "/settings/ai")
    async def ai_status(token=Depends(session)):
        from vtcore.agents import ModelProvider
        config = runtime.ai_config()
        return {"provider": config.get("provider"), "model": config.get("model"), "configured": ModelProvider(config).configured}

    @app.post(api + "/accounts/connect")
    async def connect(body: Connection, token=Depends(session)):
        runtime.security.verify(token, require_2fa=True)
        runtime.gateway.emergency_stop(token, True)
        try:
            account = await runtime.connect(body.provider, body.credentials)
            await runtime.sync_account()
            return {"connected": True, "account": account}
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "Invalid provider configuration or account response") from None
        except Exception as exc:
            raise HTTPException(503, "Broker authentication/synchronization unavailable: " + type(exc).__name__) from None

    @app.post(api + "/accounts/disconnect")
    async def disconnect(token=Depends(session)):
        runtime.gateway.emergency_stop(token, True)
        await runtime.disconnect()
        return {"connected": False}

    @app.post(api + "/accounts/phantom")
    async def phantom(body: Phantom, token=Depends(session)):
        from vtcore.brokers import SolanaReadOnly
        reader = SolanaReadOnly()
        snapshot = await reader.account(body.public_key)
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
        except Exception as exc:
            raise HTTPException(503, "Live quote unavailable: " + type(exc).__name__) from None

    @app.get(api + "/markets/{market}/candles")
    async def candles(market: str, symbol: str, timeframe: str = "5m", token=Depends(session)):
        if timeframe not in INTERVALS:
            raise HTTPException(422, "Unsupported timeframe")
        try:
            rows = await runtime.market_service().candles(market, symbol, timeframe, count=300)
            return {"candles": rows, "market": market, "symbol": symbol, "timeframe": timeframe, "fetched_at": time.time(), "source": rows[0].get("source") if rows else None}
        except Exception as exc:
            raise HTTPException(503, "Historical candles unavailable: " + type(exc).__name__) from None

    @app.get(api + "/markets/crypto/discover")
    async def discover(query: str = "", token=Depends(session)):
        return {"tokens": await runtime.market_service().discover(query[:100])}

    @app.get(api + "/markets/crypto/token-risk")
    async def token_risk(mint: str, token=Depends(session)):
        from vtcore.brokers import SolanaReadOnly
        try:
            return await SolanaReadOnly().token_risk(mint)
        except Exception as exc:
            raise HTTPException(503, "Token authority metadata unavailable: " + type(exc).__name__) from None

    @app.post(api + "/research/backtest")
    async def historical(body: Historical, token=Depends(session)):
        from vtcore.backtest import backtest
        try:
            rows = await runtime.market_service().candles(body.market, body.symbol, body.timeframe, count=body.count)
        except Exception as exc:
            raise HTTPException(503, "Historical provider data unavailable: " + type(exc).__name__) from None
        # The UI submits strategy criteria; preserve identical 1h/low-timeframe
        # relationships in live scanning and historical evaluation.
        config = {"strategy": dict(body.config, market=body.market),
                  "higher_factor": 3600 // INTERVALS[body.timeframe],
                  "lower_interval_seconds": INTERVALS[body.timeframe]}
        for key in ("spread_bps", "fee_bps", "slippage_bps"):
            if key in body.config:
                config[key] = body.config[key]
        report = await asyncio.to_thread(backtest, rows, config)
        report.update(source=rows[0].get("source") if rows else None, market=body.market, symbol=body.symbol, fetched_at=time.time())
        runtime.store.set("backtest:" + body.market + ":" + body.symbol, report)
        runtime.store.remember(body.market, body.symbol, {"historical_backtest": report})
        return report

    @app.post(api + "/proposals/{proposal_id}/approve")
    async def approve(proposal_id: str, token=Depends(session)):
        if os.getenv("VT_ENABLE_LIVE_EXECUTION", "false").lower() != "true":
            raise HTTPException(409, "Live execution is disabled by installation configuration")
        if not runtime.broker:
            raise HTTPException(409, "A verified broker account is required")
        runtime.gateway.approve(proposal_id, token)
        result = await runtime.gateway.execute(proposal_id, token, runtime.broker)
        await runtime.sync_account()
        return result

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
        return runtime.gateway.emergency_stop(token, body.enabled)

    @app.get(api + "/audit")
    async def audit(token=Depends(session)):
        return {"operational": runtime.store.events(1000), "execution": runtime.gateway.events(1000), "integrity": runtime.store.verify_journal() and runtime.gateway.verify_audit()}

    @app.websocket(api + "/ws")
    async def websocket(ws: WebSocket):
        import ipaddress
        peer = ws.client.host if ws.client else ""
        try:
            local_peer = ipaddress.ip_address(peer).is_loopback
        except ValueError:
            local_peer = peer == "testclient"
        if not local_peer:
            await ws.close(code=1008)
            return
        origin = ws.headers.get("origin")
        if origin and origin not in {"http://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:" + os.getenv("VT_PORT", "8000"), "http://localhost:" + os.getenv("VT_PORT", "8000")}:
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

    app.mount("/assets", StaticFiles(directory=ROOT / "public" / "assets"), name="assets")
    return app


app = create_app()
