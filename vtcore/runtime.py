"""Integrated account monitor, research memory and live six-agent pipeline."""
import asyncio
import hashlib
import json
import math
import os
import time
from decimal import Decimal, ROUND_FLOOR

from .agents import AgentNetwork, ModelProvider
from .store import Store
from .security import Security
from .execution import Gateway, GatewayError
from .performance import compute_performance
from .strategy import analyze_strategy, configuration, validate_candles

DEFAULT_WATCH = [
    {"market": "crypto", "symbol": "So11111111111111111111111111111111111111112", "timeframe": "5m"},
    {"market": "forex", "symbol": "EUR_USD", "timeframe": "5m"},
    {"market": "gold", "symbol": "XAU_USD", "timeframe": "5m"},
]
INTERVALS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


def _latest_contiguous(rows, interval):
    """Start after the newest session closure/outage; never fabricate gap bars."""
    canonical = validate_candles(rows, min_bars=1)
    for i in range(len(canonical) - 1, 0, -1):
        if abs(canonical[i]["timestamp"] - canonical[i - 1]["timestamp"] - interval) > max(.001, interval * .001):
            return rows[i:]
    return rows


def _finite_number(value, label, positive=True):
    if isinstance(value, bool):
        raise GatewayError(label + " must be a verified numeric value")
    number = float(value)
    if not math.isfinite(number) or (number <= 0 if positive else number < 0):
        raise GatewayError(label + " is outside valid bounds")
    return number


def _round_units(units, step):
    return float((Decimal(str(units)) / Decimal(str(step))).to_integral_value(rounding=ROUND_FLOOR) * Decimal(str(step)))


def _public_account(account):
    if not account:
        return None
    fields = {"account_id", "account_scope", "source", "timestamp", "currency", "balance", "equity", "free_margin", "available_margin",
              "used_margin", "margin_used", "unrealized_pnl", "unrealized_pnl_verified", "positions_verified", "open_risk_amount", "stale"}
    return {key: value for key, value in account.items() if key in fields}


def _public_positions(positions):
    fields = {"id", "position_id", "broker_position_id", "trade_id", "symbol", "side", "units", "volume", "entry", "entry_price", "current_price",
              "stop_loss", "take_profit", "unrealized_pnl", "swap", "risk_amount", "risk_verified", "notional_verified", "notional_account", "source", "timestamp", "currency"}
    return [{key: value for key, value in p.items() if key in fields} for p in positions if isinstance(p, dict)]


def _research_summary(report):
    if not isinstance(report, dict):
        return None
    fields = {"mode", "dataset_provenance", "dataset_sha256", "timestamp_provenance", "bars", "source", "market", "symbol", "fetched_at",
              "edge_established", "edge_assessment", "configuration", "strategy_configuration", "selection", "limitations", "assumptions"}
    summary = {key: value for key, value in report.items() if key in fields}
    for fold in ("training", "out_of_sample"):
        if isinstance(report.get(fold), dict):
            summary[fold] = {key: value for key, value in report[fold].items() if key != "trades"}
    return summary


class Runtime:
    def __init__(self, data_dir):
        from pathlib import Path
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "villaintrade.sqlite"
        from .migrations import prepare_schema_migration
        prepare_schema_migration(self.data_dir, {'auth_devices', 'auth_device_sessions', 'auth_device_attempts'})
        self.store = Store(self.db_path)
        self.security = Security(self.db_path, self.data_dir)
        self.gateway = Gateway(self.db_path, self.security, execution_enabled=False)
        self._legacy_paper = None  # Historical compatibility only; never activated by the product.
        self.network = AgentNetwork(self.store, ModelProvider(self.ai_config()))
        self.broker = None
        self.task = None
        self.account_task = None
        self.scan_lock = asyncio.Lock()
        self.connection_lock = asyncio.Lock()
        self.account_diagnostic = None
        self.sync_tasks = set()
        self.last_error = None
        self.clients = set()
        self.message_tasks = set()
        self.account_error = None
        from .research19 import Research19
        self.research19=Research19(self)
        from .signals import SignalScanner
        self.signals = SignalScanner(self)
        from .live import LiveSession
        self.live = LiveSession(self)

    @property
    def paper(self):
        """Read historical ledgers for migration/testing, never a product mode."""
        if self._legacy_paper is None:
            from .paper import PaperEngine
            self._legacy_paper = PaperEngine(self.db_path)
        return self._legacy_paper

    def ai_config(self):
        saved=self.security.credentials.get('ai')
        if saved:return saved
        provider=os.getenv('VT_AI_PROVIDER') or 'groq'
        return {'provider':provider,'model':os.getenv('VT_AI_MODEL') or (os.getenv('GROQ_MODEL','') if provider=='groq' else ''),
                'api_key':os.getenv('VT_AI_API_KEY') or (os.getenv('GROQ_API_KEY','') if provider=='groq' else '')}

    def market_service(self):
        from .market import MarketService
        if not hasattr(self, '_market_service'):
            self._market_service=MarketService(broker=self.broker)
        self._market_service.broker=self.broker
        return self._market_service

    def paper_feed_scope(self, market, symbol):
        from .paper import PaperError
        if market == 'crypto' and not symbol.startswith('#'):
            return 'public-market-data'
        account = self.store.get('account') or {}
        if self.broker is None or self.account_error or not account.get('account_id') or not account.get('source'):
            raise PaperError('Verified broker account ownership is required for simulated broker instruments')
        identity = [account['source'], str(account['account_id']), account.get('currency')]
        return hashlib.sha256(json.dumps(identity, separators=(',', ':')).encode()).hexdigest()

    async def paper_quote(self, market, symbol):
        from .paper import PaperError
        broker, scope = self.broker, self.paper_feed_scope(market, symbol)
        quote = await self.market_service().quote(market, symbol)
        if broker is not self.broker or scope != self.paper_feed_scope(market, symbol):
            raise PaperError('Paper feed account changed during observation')
        return dict(quote, paper_feed_scope=scope)

    async def publish(self, event):
        for ws in tuple(self.clients):
            try:
                await asyncio.wait_for(ws.send_json(event), timeout=2)
            except Exception:
                self.clients.discard(ws)

    async def startup(self):
        await self.research19.boot()
        provider = self.store.get("connected_provider")
        if provider:
            credentials = self.security.credentials.get("broker." + provider)
            if credentials is not None:
                try:
                    await self.connect(provider, credentials, persist=False)
                except Exception:
                    self.account_error = "Saved broker connection unavailable; reconnect required"
        if self.store.get("monitor_enabled", False):
            await self.start()
        elif self.broker:
            self.ensure_account_monitor()
        await self.signals.startup()

    def ensure_account_monitor(self):
        if not self.account_task or self.account_task.done():
            self.account_task = asyncio.create_task(self._account_loop(), name="account-reconciliation")

    async def shutdown(self):
        self.live.stop(reason="Application shutdown; start again explicitly after restart")
        await self.live.drain()
        await self.signals.shutdown()
        await self.research19.close()
        for task in tuple(self.message_tasks):
            task.cancel()
        await asyncio.gather(*self.message_tasks, return_exceptions=True)
        for task in (self.task, self.account_task):
            if task:
                task.cancel()
        await asyncio.gather(*(t for t in (self.task, self.account_task) if t), return_exceptions=True)
        if self.broker and hasattr(self.broker, "close"):
            await self.broker.close()

    async def discuss(self, message, agent=None, subject=None):
        """Read-only research is separate from monitoring votes and execution."""
        from .council_research import build_context
        from .council import Council
        try:
            context=await build_context(self, message, subject)
            provider=ModelProvider(self.ai_config())
            await Council(self.store, provider, self.publish, tool=lambda _:build_context(self,message,subject)).run(context,agent)
        except Exception as exc:
            # Exception text may contain provider bodies or credentials.
            self.store.event("discussion_unavailable", {"error_type":type(exc).__name__,
                "reason":"Research unavailable; no trade authorization was created."})

    def request_discussion(self, message, agent=None, subject=None):
        # Bound concurrent inference requests independently of the market loop.
        if self.message_tasks:
            return False
        task = asyncio.create_task(self.discuss(message,agent=agent,subject=subject), name="warroom-research-discussion")
        self.message_tasks.add(task)
        task.add_done_callback(self.message_tasks.discard)
        return True

    async def connect(self, provider, credentials, persist=True):
        self.live.stop(reason="Broker connection changing")
        # A scan includes candle reads, contract sizing and the council round.
        # Do not replace its broker (or market clock interpretation) halfway
        # through that evidence. The lock order is scan, then connection.
        async with self.scan_lock:
            async with self.connection_lock:
                return await self._connect(provider, credentials, persist)

    def mt5_timestamp_basis(self):
        # Disconnect removes credentials, but must not remove the last policy:
        # otherwise disconnect/reconnect could bypass the position guard.
        previous = self.store.get('mt5_market_timestamp_basis')
        if previous is not None:
            return previous
        saved = self.security.credentials.get('broker.mt5') or {}
        if 'time_policy' in saved and 'market_timestamp_basis' not in saved:
            from .mt5_time import MT5MarketClock
            return MT5MarketClock.from_setting(saved['time_policy']).basis
        return saved.get('market_timestamp_basis', 'utc')

    def mt5_history_time_policy(self):
        # Preserve the independently confirmed history interpretation across
        # restart/disconnect, just as we preserve market interpretation.
        previous = self.store.get('mt5_history_time_policy')
        if previous is not None:
            return previous
        saved = self.security.credentials.get('broker.mt5') or {}
        return saved.get('history_time_policy', 'utc')

    def _check_mt5_timestamp_change(self, basis, *, history=None, restored_previous=None):
        from .brokers import BrokerError
        from .mt5_time import MT5MarketClock, MT5TimeError
        try:
            MT5MarketClock(basis)
        except MT5TimeError:
            raise BrokerError('Invalid market timestamp interpretation',
                              code='MT5_CLOCK_POLICY_INVALID', retryable=False) from None
        active = self._mt5_timestamp_active()
        current = getattr(self.broker, 'market_timestamp_basis', self.mt5_timestamp_basis())
        current_history = getattr(self.broker, 'history_time_policy', self.mt5_history_time_policy())
        if restored_previous is not None and self.broker is None:
            # A verified account-specific archive profile can supply missing
            # legacy state, but cannot override an established policy marker
            # or explicit encrypted connection setting.
            saved = self.security.credentials.get('broker.mt5') or {}
            if self.store.get('mt5_market_timestamp_basis') is None and not ({'market_timestamp_basis', 'time_policy'} & saved.keys()):
                current = restored_previous[0]
            if self.store.get('mt5_history_time_policy') is None and 'history_time_policy' not in saved:
                current_history = restored_previous[1]
        history_changed = history is not None and history != current_history
        if (basis != current or history_changed) and active:
            raise BrokerError('MT5 timestamp policy cannot change with active evidence',
                              code='MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED')

    def _mt5_timestamp_active(self, positions=None):
        if positions is None:
            positions = self.store.get('positions', [])
        return bool(self.store.get('monitor_enabled', False) or
                    (self.task and not self.task.done()) or positions or
                    self.live.state()['active'] or self.gateway.status()['unreconciled_orders'])

    async def set_mt5_time_policies(self, market, history, token):
        self.security.verify(token, require_fresh=True, require_2fa=True)
        from .brokers import MT5Broker, BrokerError
        from .mt5_time import MT5MarketClock, MT5TimeError
        from .mt5_clock import validate_policy, ClockPolicyError
        try:
            clock = MT5MarketClock.from_setting(market)
            validate_policy(history)
        except (MT5TimeError, ClockPolicyError):
            raise BrokerError('Invalid MT5 timestamp policy', code='MT5_CLOCK_POLICY_INVALID') from None
        async with self.scan_lock:
            async with self.connection_lock:
                broker = self.broker
                if not isinstance(broker, MT5Broker):
                    raise BrokerError('Connect the intended MT5 account first', code='BROKER_REQUIRED')
                self._check_mt5_timestamp_change(clock.basis, history=history)
                await broker.account()  # Revalidate server/login identity before persisting.
                self.security.verify(token, require_fresh=True, require_2fa=True)
                key = str(broker._account_identity)
                policies = self.store.get('mt5_time_policies', {})
                if not isinstance(policies, dict):
                    raise BrokerError('Invalid saved clock policy map', code='MT5_CLOCK_POLICY_CONFLICT')
                credentials = self.security.credentials.get('broker.mt5')
                # Keep both released configuration shapes consistent. No historical
                # observations, journal entries or paper positions are rewritten.
                if credentials is not None:
                    updated = dict(credentials, market_timestamp_basis=clock.basis,
                                   history_time_policy=history)
                    updated.pop('time_policy', None)
                    self.security.credentials.set('broker.mt5', updated)
                policies = {**policies, key:{'market':market, 'history':history}}
                self.store.set('mt5_time_policies', policies)
                self.store.set('mt5_market_timestamp_basis', clock.basis)
                self.store.set('mt5_history_time_policy', history)
                broker.set_time_policies(market, history)
                self.gateway.invalidate_pending(token, 'mt5_clock_policy_changed')
                self.store.event('mt5_clock_policy_changed', {'market':market, 'history':history})
                return {'saved':True, 'market':market, 'history':history,
                        'pending_proposals_invalidated':True}

    async def _connect(self, provider, credentials, persist=True):
        from .brokers import OandaBroker, MT5Broker
        if provider == "oanda":
            allowed = {"token", "account_id"}
            constructor = OandaBroker
        elif provider == "mt5":
            allowed = {"login", "password", "server", "path", "market_timestamp_basis", "time_policy", "history_time_policy"}
            constructor = MT5Broker
        else:
            raise ValueError("Supported account providers: oanda, mt5. MT4 requires a separately licensed bridge; Phantom is read-only here.")
        if set(credentials) - allowed:
            raise ValueError("Unsupported credential fields")
        explicit_market = 'market_timestamp_basis' in credentials or 'time_policy' in credentials
        policies = {}
        preflight_policy = None
        preflight_saved = False
        if provider == 'mt5':
            from .brokers import BrokerError
            from .mt5_time import MT5MarketClock, MT5TimeError
            from .mt5_clock import validate_policy, ClockPolicyError
            policies = self.store.get('mt5_time_policies', {})
            if not isinstance(policies, dict):
                raise BrokerError('Invalid saved clock policy map', code='MT5_CLOCK_POLICY_CONFLICT')
            # Resolve an existing owner's profile before touching the native
            # singleton. An unrelated map entry never authorizes skipping this
            # guard: candidate initialization would retire the working owner.
            identity = getattr(self.broker, '_account_identity', None)
            if identity is not None:
                requested_login = credentials.get('login')
                if requested_login is None:
                    requested_login = identity[0]
                try:
                    if isinstance(requested_login, bool) or int(requested_login) <= 0:
                        raise ValueError()
                    requested_login = str(int(requested_login))
                except (ValueError, TypeError, OverflowError):
                    raise BrokerError('MT5 login must be a positive integer', code='MT5_AUTHENTICATION_FAILED',
                                      diagnostic_stage='authentication', retryable=False) from None
                requested_identity = (requested_login,
                                      str(credentials.get('server') or identity[1]).casefold())
                known_identity = (str(identity[0]), str(identity[1]).casefold())
                same_path = not credentials.get('path') or credentials['path'] == getattr(self.broker, 'path', None)
                if requested_identity != known_identity or not same_path:
                    # The current account cannot establish a different terminal's
                    # stored profile. Explicit clock choices remain available;
                    # omitted choices must pass the conservative UTC preflight.
                    if policies and self._mt5_timestamp_active() and not (explicit_market and 'history_time_policy' in credentials):
                        raise BrokerError('The intended account clock profile cannot be confirmed while evidence is active',
                                          code='MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED')
                    preflight_policy = ('utc', 'utc')
                else:
                    saved_policy = policies.get(str(identity))
                    if saved_policy is None:
                        preflight_policy = ('utc', 'utc')
                    else:
                        try:
                            preflight_policy = (MT5MarketClock.from_setting(saved_policy['market']).basis,
                                                validate_policy(saved_policy['history']))
                            preflight_saved = True
                        except (KeyError, TypeError, MT5TimeError, ClockPolicyError):
                            raise BrokerError('Invalid saved clock policy', code='MT5_CLOCK_POLICY_CONFLICT') from None
        if provider == 'mt5' and explicit_market:
            from .mt5_time import MT5MarketClock, MT5TimeError
            try:
                chosen = MT5MarketClock.from_setting(credentials['time_policy']).basis if 'time_policy' in credentials else credentials['market_timestamp_basis']
            except MT5TimeError:
                from .brokers import BrokerError
                raise BrokerError('Invalid market clock setting', code='MT5_CLOCK_POLICY_INVALID') from None
            history = credentials.get('history_time_policy', preflight_policy[1] if preflight_policy else None)
            if not persist and preflight_saved:
                if chosen != preflight_policy[0] or ('history_time_policy' in credentials and history != preflight_policy[1]):
                    raise BrokerError('Saved clock settings disagree', code='MT5_CLOCK_POLICY_CONFLICT')
            self._check_mt5_timestamp_change(chosen, history=history)
        elif provider == 'mt5' and preflight_policy is not None:
            if not persist and preflight_saved and 'history_time_policy' in credentials and credentials['history_time_policy'] != preflight_policy[1]:
                raise BrokerError('Saved history clock settings disagree', code='MT5_CLOCK_POLICY_CONFLICT')
            self._check_mt5_timestamp_change(preflight_policy[0], history=credentials.get('history_time_policy', preflight_policy[1]))
        elif provider == 'mt5' and not policies:
            self._check_mt5_timestamp_change('utc', history=credentials.get('history_time_policy'))
        candidate = constructor(**credentials)
        # Confirm credentials against the provider before persisting connection.
        try:
            account, positions = await asyncio.gather(candidate.account(), candidate.positions())
            account = self._checked_account(account, positions)
            policy_key = None
            if provider == 'mt5' and getattr(candidate, '_account_identity', None) is not None:
                from .brokers import BrokerError
                from .mt5_time import MT5MarketClock, MT5TimeError
                from .mt5_clock import validate_policy, ClockPolicyError
                policy_key = str(candidate._account_identity)
                policies = self.store.get('mt5_time_policies', {})
                if not isinstance(policies, dict):
                    raise BrokerError('Invalid saved clock policy map', code='MT5_CLOCK_POLICY_CONFLICT')
                saved_policy = policies.get(policy_key)
                if saved_policy is not None:
                    try:
                        saved_clock = MT5MarketClock.from_setting(saved_policy['market'])
                        saved_history = validate_policy(saved_policy['history'])
                    except (KeyError, TypeError, MT5TimeError, ClockPolicyError):
                        raise BrokerError('Invalid saved clock policy', code='MT5_CLOCK_POLICY_CONFLICT') from None
                    # Startup restoration cannot silently choose between disagreeing
                    # released storage formats. An explicit authenticated connection
                    # can resolve the conflict, after the usual active-state guards.
                    if explicit_market and not persist and saved_clock.basis != candidate.market_timestamp_basis:
                        raise BrokerError('Saved market clock settings disagree', code='MT5_CLOCK_POLICY_CONFLICT')
                    if 'history_time_policy' in credentials and not persist and saved_history != candidate.history_time_policy:
                        raise BrokerError('Saved history clock settings disagree', code='MT5_CLOCK_POLICY_CONFLICT')
                    market = candidate.time_policy if explicit_market else saved_clock.setting
                    history = candidate.history_time_policy if 'history_time_policy' in credentials else saved_history
                    restored_previous = (saved_clock.basis, saved_history) if (not persist and self.broker is None) else None
                    self._check_mt5_timestamp_change(MT5MarketClock.from_setting(market).basis, history=history, restored_previous=restored_previous)
                    candidate.set_time_policies(market, history)
                else:
                    self._check_mt5_timestamp_change(candidate.market_timestamp_basis, history=candidate.history_time_policy)
            if persist:
                saved_credentials = dict(credentials)
                if provider == 'mt5' and 'time_policy' in saved_credentials:
                    saved_credentials['market_timestamp_basis'] = candidate.market_timestamp_basis
                    saved_credentials.pop('time_policy', None)
                self.security.credentials.set("broker." + provider, saved_credentials)
        except BaseException:
            if hasattr(candidate, "close"):
                await candidate.close()
            raise
        if self.broker and hasattr(self.broker, "close"):
            # MT5 adapter ownership is coordinated on the SDK's single worker;
            # a replaced owner cannot shut down the replacement's global session.
            await self.broker.close()
        self.broker = candidate
        self.store.set("connected_provider", provider)
        if provider == 'mt5':
            self.store.set('mt5_market_timestamp_basis', candidate.market_timestamp_basis)
            self.store.set('mt5_history_time_policy', candidate.history_time_policy)
            if policy_key is not None and persist:
                policies = self.store.get('mt5_time_policies', {})
                self.store.set('mt5_time_policies', {**policies, policy_key:{'market':candidate.time_policy, 'history':candidate.history_time_policy}})
        self._account_snapshot(account, positions)
        self.store.event("account_connected", {"provider": provider})
        self.ensure_account_monitor()
        return _public_account(account)

    @staticmethod
    def _checked_account(account, positions):
        if not isinstance(account, dict) or not account.get("account_id") or not account.get("source") or not isinstance(positions, list):
            raise ValueError("Account identity/source or position reconciliation is unavailable")
        if any(not isinstance(p, dict) for p in positions):
            raise ValueError("Invalid position record")
        account = dict(account)
        timestamp = account.get("timestamp")
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp <= 0 or timestamp > time.time() + 2:
            raise ValueError("Account timestamp is missing or invalid")
        for key in ("equity", "balance", "free_margin", "available_margin", "unrealized_pnl"):
            if account.get(key) is not None and (isinstance(account[key], bool) or not math.isfinite(float(account[key]))):
                raise ValueError("Account financial values must be finite")
        verified = all(p.get("risk_verified") is True for p in positions)
        if verified and any(isinstance(p.get("risk_amount"), bool) or not math.isfinite(float(p["risk_amount"])) or float(p["risk_amount"]) < 0 for p in positions):
            raise ValueError("Verified position risk must be finite and nonnegative")
        account["positions_verified"] = verified
        account["open_risk_amount"] = sum(float(p["risk_amount"]) for p in positions) if verified else None
        return _public_account(account)

    def _account_snapshot(self, account, positions):
        # Account exposure and its positions must be one atomic observation.
        account = self._checked_account(account, positions)
        from .store import encode
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for key, value in (("account", account), ("positions", _public_positions(positions))):
                db.execute('INSERT INTO final_state VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, encode(value)))
        # Record observed equity history without treating a breached risk limit
        # as a failed account connection. The live risk gate enforces the limit.
        equity = account.get('equity')
        if isinstance(equity, (int, float)) and not isinstance(equity, bool) and equity > 0 and -2 <= time.time()-account['timestamp'] <= 30 and account.get('currency'):
            try:
                self.gateway._drawdown(account, equity)
            except GatewayError:
                pass
        self.account_error = None
        self.account_diagnostic = None

    async def sync_account(self):
        async def serialized():
            async with self.connection_lock:
                await self._sync_account()
        task = asyncio.create_task(serialized(), name='broker-read-only-sync')
        self.sync_tasks.add(task)
        try:
            await task
        except asyncio.CancelledError:
            # Disconnect cancels the in-flight observation before closing its
            # adapter; cancelling the owning monitor still propagates normally.
            if asyncio.current_task().cancelling():
                raise
        finally:
            self.sync_tasks.discard(task)

    async def _sync_account(self):
        broker = self.broker
        if not broker:
            return
        try:
            account, positions, history = await asyncio.gather(broker.account(), broker.positions(), broker.history())
            if self.broker is not broker:
                return  # Disconnected/replaced while this read was in flight.
            self._account_snapshot(account, positions)
            self.store.set("position_history", history)
        except Exception as exc:
            if self.broker is not broker:
                return
            from .brokers import BrokerError
            self.account_diagnostic = exc.public()[1] if isinstance(exc, BrokerError) else {'code': 'ACCOUNT_SYNC_FAILED', 'detail': 'Account synchronization failed; retry the read-only broker diagnostic. ' + type(exc).__name__}
            self.account_error = self.account_diagnostic['detail']
            self.store.event("account_sync_failed", {"error_type": type(exc).__name__, "diagnostic": self.account_diagnostic})

    async def sync_phantom(self):
        """Refresh public account evidence only; no signing material is accepted."""
        phantom = self.store.get("phantom")
        if not isinstance(phantom, dict) or not phantom.get("public_key"):
            return
        def still_connected():
            current = self.store.get("phantom")
            return isinstance(current, dict) and current.get("public_key") == phantom["public_key"]
        try:
            from .brokers import SolanaReadOnly
            snapshot = await SolanaReadOnly().account(phantom["public_key"])
            if not still_connected():
                return
            stamp = snapshot.get("timestamp") if isinstance(snapshot, dict) else None
            if (not isinstance(snapshot, dict) or not snapshot.get("source") or isinstance(stamp, bool)
                    or not isinstance(stamp, (float, int)) or not math.isfinite(stamp)
                    or not -2 <= time.time() - stamp <= 30):
                raise ValueError("Public wallet observation has no fresh source timestamp")
            self.store.set("phantom", {"public_key": phantom["public_key"], "balance": snapshot,
                                      "signing": "user_wallet_only", "ownership_verified": False, "stale": False})
        except Exception as exc:
            if not still_connected():
                return
            self.store.set("phantom", dict(phantom, stale=True, error="Public Solana observation unavailable"))
            self.store.event("readonly_wallet_sync_failed", {"error_type": type(exc).__name__})

    async def disconnect(self):
        self.live.stop(reason="Broker disconnected")
        reads = tuple(self.sync_tasks)
        for task in reads:
            task.cancel()
        if reads:
            await asyncio.gather(*reads, return_exceptions=True)
        async with self.scan_lock:
            async with self.connection_lock:
                await self._disconnect()

    async def _disconnect(self):
        provider = self.store.get("connected_provider")
        if self.broker and hasattr(self.broker, "close"):
            await self.broker.close()
        self.broker = None
        self.store.set("connected_provider", None)
        self.store.set("account", None)
        self.store.set("positions", [])
        if provider:
            self.security.credentials.delete("broker." + provider)
        self.store.event("account_disconnected", {"provider": provider})

    async def start(self, watch=None):
        # A concurrent connect must finish its clock-policy validation before
        # monitoring becomes enabled and can consume the replacement feed.
        async with self.connection_lock:
            return await self._start(watch)

    async def _start(self, watch=None):
        if watch:
            current = self.store.get("watchlist", [])
            current = [x for x in current if (x["market"], x["symbol"]) != (watch["market"], watch["symbol"])] + [watch]
            self.store.set("watchlist", current)
        self.store.set("monitor_enabled", True)
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self._loop(), name="six-agent-research")
        if not self.account_task or self.account_task.done():
            self.account_task = asyncio.create_task(self._account_loop(), name="account-reconciliation")
        return {"monitoring": True, "watchlist": self.store.get("watchlist", DEFAULT_WATCH)}

    async def stop(self):
        self.store.set("monitor_enabled", False)
        # Stopping analysis must not strand open simulated positions or stop
        # read-only reconciliation of a connected account.
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        if not self.broker:
            if self.account_task:
                self.account_task.cancel()
                await asyncio.gather(self.account_task, return_exceptions=True)
        for agent in self.network.statuses:
            agent["status"] = "inactive"
        return {"monitoring": False}

    async def _account_loop(self):
        while True:
            await asyncio.gather(self.sync_account(), self.sync_phantom())
            await asyncio.sleep(10)

    async def _loop(self):
        while True:
            for watch in self.store.get("watchlist", DEFAULT_WATCH):
                try:
                    await self.scan(watch)
                    self.last_error = None
                except Exception as exc:
                    from .brokers import BrokerError
                    diagnostic=exc.public()[1] if isinstance(exc,BrokerError) else {'code':'ANALYSIS_UNAVAILABLE','detail':'Analysis unavailable: '+type(exc).__name__}
                    self.last_error=diagnostic['code']+': '+diagnostic['detail']
                    self.store.event("analysis_unavailable", {"market": watch["market"], "symbol": watch["symbol"], "error_type": type(exc).__name__,"diagnostic":diagnostic})
                    self.store.set("desk:" + watch["market"], {"symbol": watch["symbol"], "error": self.last_error, "timestamp": time.time()})
            self.store.set("last_cycle", time.time())
            await self.publish({"type": "state_changed", "timestamp": time.time()})
            await asyncio.sleep(self.ai_config().get('scan_interval_seconds',60))

    async def scan(self, watch):
        async with self.scan_lock:
            analysis_started = time.time()
            market, symbol = watch["market"], watch["symbol"]
            timeframe = watch.get("timeframe", "5m")
            if timeframe not in {"1m", "5m", "15m"}:
                raise ValueError("Scanning lower timeframe must be 1m, 5m or 15m")
            service = self.market_service()
            observed_broker = self.broker
            quote, high, low = await asyncio.gather(service.quote(market, symbol), service.candles(market, symbol, "1h", count=100), service.candles(market, symbol, timeframe, count=300))
            cfg = configuration(dict(self.store.get("strategy", {}), market=market, higher_interval_seconds=3600, lower_interval_seconds=INTERVALS[timeframe]))
            result = analyze_strategy(_latest_contiguous(high, 3600), _latest_contiguous(low, INTERVALS[timeframe]), cfg)
            self.store.set("desk:" + market, {"quote": quote, "strategy": result, "symbol": symbol, "timestamp": time.time()})
            account = self.store.get("account")
            reasons = []
            order = None
            setup_scope = None
            if account and result.get("setup_id"):
                scope = [account.get("source"), account.get("account_id"), market, symbol, result["setup_id"]]
                setup_scope = "proposed_setup:" + hashlib.sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()
                if self.store.get(setup_scope):
                    reasons.append("This account/instrument strategy setup already has a proposal")
            if not result["valid"]:
                reasons.append("Custom strategy confirmations are incomplete")
            confirmation_age = time.time() - float(result["timestamp"])
            if confirmation_age < -2 or confirmation_age > INTERVALS[timeframe] * 2:
                reasons.append("Latest closed strategy candle is stale or has a future timestamp")
            if not account or self.account_error:
                reasons.append("Live account is unavailable or stale")
            if quote.get("executable") is not True:
                reasons.append("Market source is not an executable broker quote")
            if self.gateway.status()["emergency_stop"]:
                reasons.append("Execution emergency stop is active")
            if not self.store.verify_journal() or not self.gateway.verify_audit():
                reasons.append("Audit integrity check failed")
            if not reasons:
                try:
                    if not hasattr(self.broker, "instrument"):
                        raise GatewayError("Verified broker contract size and quantity increments are unavailable")
                    metadata = await self.broker.instrument(symbol)
                    if metadata.get("quote_currency") != account.get("currency"):
                        raise GatewayError("Verified quote-to-account currency sizing is unavailable")
                    unit_size = _finite_number(metadata.get("unit_size"), "Contract unit size")
                    step = _finite_number(metadata.get("unit_step"), "Quantity increment")
                    minimum = _finite_number(metadata.get("min_units"), "Minimum quantity")
                    maximum = _finite_number(metadata.get("max_units"), "Maximum quantity")
                    if minimum > maximum:
                        raise GatewayError("Broker quantity bounds are inconsistent")
                    executable_price = _finite_number(quote.get("ask" if result["side"] == "buy" else "bid"), "Executable price")
                    distance = abs(executable_price - float(result["stop_loss"]))
                    loss_per_unit = _finite_number(distance * unit_size, "Stop risk per contract unit")
                    risk_budget = _finite_number(account["equity"], "Account equity") * min(cfg["risk_fraction"], .005)
                    units = _round_units(min(risk_budget / loss_per_unit, maximum), step)
                    if units < minimum:
                        raise GatewayError("Risk budget is below the broker minimum quantity")
                    order = {"market": market, "symbol": symbol, "side": result["side"], "entry": result["entry"], "stop_loss": result["stop_loss"], "take_profit": result["take_profit"], "units": units, "setup_id": result.get("setup_id"), "strategy_timestamp": result.get("timestamp"),
                             "strategy_timeframe_seconds": INTERVALS[timeframe], "analysis_timestamp": analysis_started,
                             "unit_size": unit_size, "quote_currency": metadata["quote_currency"]}
                    if not hasattr(self.broker, "preflight"):
                        raise GatewayError("Provider commission, margin and contract economics are unverified")
                    for _ in range(3):
                        economics = await self.broker.preflight(order)
                        order.update(economics)
                        if order.get("unit_size", unit_size) != unit_size:
                            raise GatewayError("Broker contract economics changed during sizing")
                        if order.get("costs_verified") is not True:
                            raise GatewayError("Verified transaction costs are required before live execution")
                        cost = _finite_number(order.get("expected_cost"), "Expected transaction costs", positive=False)
                        if order["units"] * loss_per_unit + cost <= risk_budget + 1e-9:
                            break
                        reduced = _round_units((risk_budget - cost) / loss_per_unit, step)
                        if reduced < minimum or reduced >= order["units"]:
                            raise GatewayError("Verified costs exceed the configured risk budget")
                        order["units"] = reduced
                    else:
                        raise GatewayError("Cost-aware broker sizing did not converge")
                    risk_with_cost = order["units"] * loss_per_unit + cost
                    if risk_with_cost > risk_budget + 1e-9:
                        raise GatewayError("Verified order risk exceeds the configured risk budget")
                    reward = abs(float(result["take_profit"]) - executable_price) * order["units"] * unit_size
                    if (reward - cost) / risk_with_cost < cfg["min_rr"]:
                        raise GatewayError("Verified transaction costs invalidate the minimum net risk/reward")
                    # Independent arithmetic; no model-provided sizes or costs are accepted.
                    self.gateway._risk(order, quote, account)
                except Exception as exc:
                    reasons.append(str(exc) if isinstance(exc, GatewayError) else "Verified trade economics unavailable")
            research = self.store.get("backtest:" + market + ":" + symbol)
            memories = self.store.memories(market, symbol, 2)
            for memory in memories:
                if "historical_backtest" in memory["report"]:
                    memory["report"]["historical_backtest"] = _research_summary(memory["report"]["historical_backtest"])
            context = {"market": market, "symbol": symbol, "quote": quote, "strategy": result, "research30":self.research19.evidence(symbol) if market=="crypto" else None, "account": _public_account(account),
                       "positions": _public_positions(self.store.get("positions", [])), "historical_research": _research_summary(research),
                       "phantom_readonly": self.store.get("phantom"),
                       "memory": memories, "risk_limits": self.gateway.limits,
                       "execution_ready": not reasons, "blockers": reasons, "proposed_order": order,
                       "health": {"audit_integrity": self.store.verify_journal(), "account_error": self.account_error}}
            # Limit model context: raw price history, account passwords and signer material never enter prompts.
            if result.get('valid') is not True:
                for agent in self.network.statuses:agent['status']='awaiting_setup'
                return {'strategy':result,'agents':[],'blockers':reasons,'ai_deferred':'No qualifying setup; model quota conserved'}
            self.network.provider = ModelProvider(self.ai_config())
            self.network.on_event = lambda msg: self.publish({"type": "agent_message", "data": msg})
            findings = await self.network.analyze(context)
            unanimous = (len(findings) == 6 and {f.get("agent_id") for f in findings} == set(range(1, 7))
                         and all(f.get("approved") is True and f.get("decision") == "approve" for f in findings))
            if not reasons and unanimous:
                try:
                    # Recompute against newly read completed candles; model votes
                    # cannot silently migrate to a new candle, setup or order.
                    fresh_quote, fresh_account, positions, fresh_high, fresh_low = await asyncio.gather(
                        self.broker.quote(market, symbol), self.broker.account(), self.broker.positions(),
                        service.candles(market, symbol, "1h", count=100), service.candles(market, symbol, timeframe, count=300))
                    fresh_result = analyze_strategy(_latest_contiguous(fresh_high, 3600), _latest_contiguous(fresh_low, INTERVALS[timeframe]), cfg)
                    approved_fields = ("setup_id", "side", "entry", "stop_loss", "take_profit", "timestamp")
                    if fresh_result.get("valid") is not True or any(fresh_result.get(k) != result.get(k) for k in approved_fields):
                        raise GatewayError("Strategy changed during agent analysis; a fresh consensus is required")
                    if time.time() - analysis_started > 120:
                        raise GatewayError("Agent analysis expired; fresh evidence and consensus are required")
                    if any(fresh_account.get(k) != account.get(k) for k in ("account_id", "source", "currency")):
                        raise GatewayError("Connected account identity changed during analysis; a fresh consensus is required")
                    self._account_snapshot(fresh_account, positions)
                    proposal = self.gateway.create_proposal(order, findings, fresh_quote, self.store.get("account"))
                    if setup_scope:
                        self.store.set(setup_scope, proposal["id"])
                    self.store.event("proposal_created", {"id": proposal["id"], "symbol": symbol})
                except Exception as exc:
                    reason = str(exc) if isinstance(exc, GatewayError) else "Fresh broker/strategy verification unavailable: " + type(exc).__name__
                    reasons.append(reason)
                    self.store.event("proposal_blocked", {"reason": reason, "symbol": symbol})
            return {"strategy": result, "agents": findings, "blockers": reasons}

    async def paper_scan(self,watch,quote,result,service,cfg):
        from .paper import PaperError
        market,symbol,timeframe=watch['market'],watch['symbol'],watch.get('timeframe','5m')
        stamp = result.get('timestamp')
        if result.get('valid') is True and (isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not math.isfinite(stamp) or not -2 <= time.time() - stamp <= 2 * INTERVALS[timeframe]):
            return {'strategy': result, 'agents': [], 'blockers': ['Paper confirmation is stale or has an invalid timestamp'], 'paper': True}
        self.store.set('desk:'+market,{'quote':quote,'strategy':result,'symbol':symbol,'mode':'PAPER_SIMULATION','timestamp':time.time()})
        self.paper.mark(market,symbol,quote)
        if self.gateway.status().get('emergency_engaged'):
            return {'strategy': result, 'agents': [], 'blockers': ['Explicit emergency stop is engaged'], 'paper': True}
        if not self.store.verify_journal() or not self.gateway.verify_audit() or self.gateway.status().get('system_fault'):
            return {'strategy': result, 'agents': [], 'blockers': ['Audit integrity or unreconciled execution requires attention before new paper entries'], 'paper': True}
        if result.get('valid') is not True:
            for a in self.network.statuses:a['status']='awaiting_setup'
            return {'strategy':result,'agents':[],'ai_deferred':'No qualifying setup','paper':True}
        try:
            paper_broker = self.broker if self.broker and (market!='crypto' or symbol.startswith('#')) else None
            spec=await paper_broker.instrument(symbol) if paper_broker else None
            order=self.paper.prepare(result,quote,market,symbol,spec)
            recorded = self.paper.recorded_signal(order)
            if recorded:
                return {'strategy': result, 'agents': [], 'paper': True, 'ai_deferred': 'Setup already recorded in the paper ledger', 'position_id': recorded}
            thesis=self.research19.evidence(symbol)
            if thesis:order['research30']={'mint':thesis['mint'],'scored_utc':thesis['scored_utc'],'classification':thesis['rule_assessment'].get('classification')}
        except Exception as exc:
            self.store.event('paper_order_blocked',{'error_type':type(exc).__name__})
            return {'strategy':result,'agents':[],'blockers':['Paper risk or contract validation failed'],'paper':True}
        state=self.paper.state();started=time.time()
        context={'market':market,'symbol':symbol,'execution_mode':'PAPER_SIMULATION','quote':quote,'strategy':result,'research30':self.research19.evidence(symbol),
                 'account':{'source':'isolated-paper-ledger','balance':state['balance'],'equity':state['equity'],'currency':'USD','simulated':True},
                 'positions':state['positions'],'proposed_order':order,'historical_research':_research_summary(self.store.get('backtest:'+market+':'+symbol)),
                 'execution_ready':True,'risk_limits':state['config'],'blockers':[]}
        self.network.provider=ModelProvider(self.ai_config())
        self.network.on_event=lambda msg:self.publish({'type':'agent_message','data':msg})
        approved_strategy = configuration(dict(cfg, market=market, higher_interval_seconds=3600, lower_interval_seconds=INTERVALS[timeframe]))
        votes=await self.network.analyze(context)
        current_strategy = configuration(dict(self.store.get('strategy', {}), market=market,
                                              higher_interval_seconds=3600, lower_interval_seconds=INTERVALS[timeframe]))
        if current_strategy != approved_strategy:
            raise PaperError('Strategy configuration changed during paper consensus; request a fresh review')
        if len(votes)==6 and all(v.get('approved') is True for v in votes):
            if paper_broker is not None and self.broker is not paper_broker:
                raise PaperError('Connected broker changed during paper consensus; request fresh evidence')
            fresh,high,low=await asyncio.gather(service.quote(market,symbol),service.candles(market,symbol,'1h',100),service.candles(market,symbol,timeframe,300))
            if 'paper_feed_scope' in quote:
                fresh = dict(fresh, paper_feed_scope=self.paper_feed_scope(market, symbol))
            check=analyze_strategy(_latest_contiguous(high,3600),_latest_contiguous(low,INTERVALS[timeframe]),cfg)
            fields=('setup_id','side','entry','stop_loss','take_profit','timestamp')
            if paper_broker is not None and self.broker is not paper_broker:
                raise PaperError('Connected broker changed during paper confirmation; request fresh evidence')
            if not self.store.verify_journal() or not self.gateway.verify_audit() or self.gateway.status().get('system_fault'):
                raise PaperError('Audit integrity or execution state changed during paper consensus')
            if self.gateway.status().get('emergency_engaged') or time.time()-started>120 or not -2 <= time.time()-float(check.get('timestamp',0)) <= 2*INTERVALS[timeframe] or check.get('valid') is not True or any(check.get(k)!=result.get(k) for k in fields):raise PaperError('Paper setup changed during consensus')
            current_strategy = configuration(dict(self.store.get('strategy', {}), market=market,
                                                  higher_interval_seconds=3600, lower_interval_seconds=INTERVALS[timeframe]))
            if current_strategy != approved_strategy:
                raise PaperError('Strategy configuration changed during paper confirmation; request a fresh review')
            order['strategy_timeframe'] = timeframe
            order['strategy_configuration_sha256'] = hashlib.sha256(json.dumps(approved_strategy, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            self.store.event('paper_order_recorded',self.paper.submit(order,votes,fresh))
        return {'strategy':result,'agents':votes,'paper':True}

    def state(self):
        gate = self.gateway.status()
        live = self.live.state()
        gate["execution_locked"] = not live["active"]
        if not live["active"]:
            gate["execution_lock_reason"] = live["reason"]
        operational_audit = self.store.verify_journal()
        proposals = self.gateway.list_proposals()
        provider = ModelProvider(self.ai_config())
        history = self.store.get("position_history", [])
        account = self.store.get("account")
        connected = self.broker is not None
        if account:
            account = dict(account, stale=not connected or bool(self.account_error) or time.time() - account.get("timestamp", 0) > 30)
        return {"agents": self.network.statuses, "account": account, "positions": self.store.get("positions", []),
                "position_history": history, "proposals": proposals,
                "executions": [p for p in proposals if p["state"] in {"filled", "submitted", "rejected", "unknown", "submitting"}],
                "health": {**gate, "monitoring": bool(self.task and not self.task.done()), "account_monitoring": bool(self.account_task and not self.account_task.done()), "system_fault": gate.get("system_fault", False) or not operational_audit or bool(self.account_error), "monitoring_operational": not bool(self.account_error), "live_execution_enabled": live["active"], "provider_configured": provider.configured, "ai_cooldown":getattr(provider,"cooldown_info",lambda:{"active":False})(), "last_cycle": self.store.get("last_cycle"), "error": self.last_error, "audit_integrity": gate["audit_integrity"] and operational_audit},
                "warroom": self.store.events(100), "connection": {"provider": self.store.get("connected_provider"), "market_timestamp_basis": self.mt5_timestamp_basis(), "health": "disconnected" if not connected else "error" if self.account_error else "connected", "error": self.account_error, "diagnostic": self.account_diagnostic},
                "markets": {m: self.store.get("desk:" + m) for m in ("crypto", "forex", "gold", "stocks")},
                "performance": compute_performance(history, account), "live": live,
                "research30":self.research19.status(),"strategy": configuration(self.store.get("strategy", {})), "watchlist": self.store.get("watchlist", DEFAULT_WATCH), "phantom": self.store.get("phantom"),
                "signals": self.signals.summary()}
