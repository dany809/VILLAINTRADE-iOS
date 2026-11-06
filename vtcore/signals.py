"""Read-only Signal Scout: measured setups and seven approvals, never orders.

The existing six-member council and execution contracts remain unchanged. The
seventh specialist independently reviews the same bounded evidence. Publication
is an immutable journal operation, not a broker submission.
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

from .agents import AI_ERROR_HINTS, ModelProvider, ModelUnavailable, _safe_evidence
from .brokers import BrokerError
from .council import account_scope, make_snapshot, read_run
from .council_protocol import NAMES
from .market import instruments_for_market
from .store import encode
from .strategy import analyze_strategy, configuration

MARKETS = ('forex', 'gold', 'stocks', 'crypto')
PERIODS = {'1m': 60, '5m': 300, '15m': 900}
DEFAULTS = {'markets': list(MARKETS), 'timeframe': '5m', 'batch_size': 4,
            'interval_seconds': 60, 'max_universe': 500}
SCOUT_ROLE = ('Signal Scout. Independently review this measured candidate for an '
              'informational live-account signal. Verify the exact instrument, '
              'source, completed strategy, entry/stop/target and documented costs. '
              'Approve only if all supplied deterministic checks pass. Missing '
              'evidence requires abstention. An approval cannot place an order. '
              'Do not invent an edge, probability, source observation or peer vote.')


class SignalError(ValueError):
    def __init__(self, reason, code='SIGNAL_BLOCKED'):
        super().__init__(reason)
        self.code = code


def _digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def _symbol(value):
    return (isinstance(value, str) and 0 < len(value.strip()) <= 80
            and not any(ord(c) < 32 for c in value))


def _number(value):
    return not isinstance(value, bool) and isinstance(value, (float, int)) and math.isfinite(value)


def _strategy_evidence(strategy):
    """Keep every technical gate in the council's bounded evidence snapshot.

    The original strategy contains long repeated liquidity-pool lists. Passing
    those verbatim consumes the council's leaf limit before risk is visible.
    Full measurements remain in the immutable signal; truncation is explicit.
    """
    result = {key: strategy.get(key) for key in ('valid', 'side', 'entry', 'stop_loss', 'take_profit',
              'invalidation_level', 'timestamp', 'setup_id', 'interpretation')}
    checks = {}
    for item in strategy.get('checks', [])[:8]:
        raw = encode(item.get('evidence', {}))
        measured = raw if len(raw) <= 200 else raw[:160]+' [truncated; full check retained]'
        checks['step_'+str(item.get('step'))] = encode({'passed': item.get('passed'),
            'name': item.get('name'), 'measured': measured})
    result['checks'] = checks
    return result


class SignalScanner:
    """One bounded worker, shared provider quotas, durable publication and cursor."""

    def __init__(self, runtime):
        self.runtime, self.store = runtime, runtime.store
        self.task = None
        self._status = 'paused'
        self._next_scan = None
        self._current = None
        self._review_started = False
        self._lifecycle = asyncio.Lock()
        self._stopping = False
        self._closed = False

    def config(self):
        saved = self.store.get('signals:config', {})
        return self._configuration(saved)

    @staticmethod
    def _configuration(changes, current=None):
        if not isinstance(changes, dict) or set(changes) - set(DEFAULTS):
            raise ValueError('Unknown Signal Scout configuration field')
        value = {**copy.deepcopy(DEFAULTS), **(current or {}), **changes}
        markets = value['markets']
        if (not isinstance(markets, list) or not 1 <= len(markets) <= 4
                or any(not isinstance(m, str) or m not in MARKETS for m in markets)
                or len(set(markets)) != len(markets)):
            raise ValueError('Choose one or more supported, distinct signal markets')
        if not isinstance(value['timeframe'], str) or value['timeframe'] not in PERIODS:
            raise ValueError('Signal timeframe must be 1m, 5m or 15m')
        for key, low, high in [('batch_size', 1, 8), ('interval_seconds', 15, 3600), ('max_universe', 1, 1000)]:
            if type(value[key]) is not int or not low <= value[key] <= high:
                raise ValueError(f'{key} must be an integer from {low} to {high}')
        return value

    def configure(self, changes):
        value = self._configuration(changes, self.config())
        self.store.set('signals:config', value)
        self.store.event('signal_configuration_changed', value)
        return value

    def _binding(self):
        # Hash private account/provider identity before storing or sending it.
        provider = self.runtime.ai_config()
        return _digest({'account': account_scope(self.store.get('account')),
                        'provider': self.store.get('connected_provider'),
                        'broker_present': self.runtime.broker is not None,
                        'clock': self.runtime.mt5_timestamp_basis(),
                        'history_clock': self.runtime.mt5_history_time_policy(),
                        'strategy': self.store.get('strategy', {}),
                        'execution_basis': 'live-account-v1', 'risk_limits': self.runtime.gateway.limits,
                        'scout': self.config(),
                        'model': _digest({k: provider.get(k) for k in ('provider', 'model', 'api_key')})})

    def _progress(self):
        progress = self.store.get('signals:progress', {'last_scan': None, 'last_error': None, 'last_candidate': None, 'cursor': 0,
            'coverage': {'eligible': 0, 'scanned': 0, 'blocked': 0, 'published': 0,
                         'discovered': 0, 'omitted': 0, 'cycle': 0, 'per_market': {}}})
        # Older releases used one field for ordinary withheld candidates and
        # worker faults. Reclassify the view without erasing diagnostic history.
        error = progress.get('last_error')
        if isinstance(error, dict) and not error.get('scope'):
            error = dict(error)
            error['scope'] = ('provider' if str(error.get('code', '')).startswith('AI_') else
                              'candidate' if error.get('symbol') and not error.get('error_type') else 'worker')
            progress['last_error'] = error
        if isinstance(error, dict) and error.get('scope') == 'candidate':
            if not progress.get('last_candidate'):
                progress['last_candidate'] = error
            progress['last_error'] = None
        return progress

    def summary(self):
        progress = self._progress()
        provider = ModelProvider(self.runtime.ai_config())
        cooldown = _safe_evidence(provider.cooldown_info())
        enabled = self.store.get('signals:enabled', False) is True
        running = self.task is not None and not self.task.done()
        status = self._status if running or not enabled else 'interrupted'
        return {'scout': {'agent_id': 7, 'name': 'Signal Scout', 'role': 'Cross-market opportunity discovery',
                         'status': status, 'enabled': enabled, 'running': running,
                         'last_scan': progress.get('last_scan'), 'next_scan': self._next_scan,
                         'last_error': progress.get('last_error'), 'last_candidate': progress.get('last_candidate'), 'cooldown': cooldown,
                         'current': copy.deepcopy(self._current), 'provider_configured': provider.configured},
                'coverage': progress['coverage'], 'config': self.config(),
                'diagnostics': self.store.get('signals:diagnostics', []),
                'mode': 'LIVE_RESEARCH', 'execution_authorized': False}

    def _public_record(self, record, binding=None, now=None):
        value = copy.deepcopy(record)
        binding = self._binding() if binding is None else binding
        now = time.time() if now is None else now
        if now < value['created_at']-2:
            value['status'] = 'invalidated'
            value['status_reason'] = 'This recorded approval is ahead of the current clock. Verify clock synchronization.'
        elif value.get('binding') != binding:
            value['status'] = 'invalidated'
            value['status_reason'] = 'Account, clock, strategy, model or evaluation settings changed after approval.'
        elif now >= value['expires_at']:
            value['status'] = 'expired'
            value['status_reason'] = 'Recorded approval has expired. View it as historical research.'
        else:
            value['status'] = 'active'
            value['status_reason'] = 'Seven approvals apply only to the recorded evidence and expiry.'
        value.pop('binding', None)
        return value

    def _verify_record(self, record, db, journal_id=None):
        """Bind the displayed levels and votes to their atomic audit commitment.

        Page reads verify only selected records, keeping large evidence histories
        out of the polling path. This detects damaged/edited record bytes; the
        existing journal integrity diagnostic verifies the complete hash chain.
        """
        if journal_id is None:
            row = db.execute("SELECT value FROM final_state WHERE key LIKE ?",
                             ('signals:published:%:'+record['id'],)).fetchone()
            journal_id = json.loads(row[0]).get('journal_id') if row else None
        row = db.execute('SELECT * FROM final_journal WHERE id=?', (journal_id,)).fetchone()
        try:
            payload = json.loads(row['payload']) if row else {}
            valid = (row is not None and row['kind'] == 'signal_published'
                     and payload.get('id') == record['id'] and payload.get('record_hash') == _digest(record)
                     and row['hash'] == _digest([row['timestamp'], row['kind'], row['payload'], row['previous_hash']]))
        except (TypeError, ValueError, KeyError):
            valid = False
        if not valid:
            raise SignalError('Recorded signal integrity could not be verified. Inspect diagnostics and restore a verified backup.',
                              'SIGNAL_RECORD_INTEGRITY')
        return record

    def state(self, limit=25, offset=0, market=None, status=None, search=''):
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 1000000:
            raise ValueError('Invalid signal page bounds')
        if market is not None and market not in MARKETS:
            raise ValueError('Unknown signal market')
        if status is not None and status not in ('active', 'expired', 'invalidated'):
            raise ValueError('Unknown signal status')
        if not isinstance(search, str) or len(search) > 80:
            raise ValueError('Signal search must be at most 80 characters')
        binding, now, matches, total = self._binding(), time.time(), [], 0
        # Chronological index keys make history durable without replacing old
        # records. Filters are applied before pagination, including expiry.
        with self.store.db() as db:
            rows = db.execute("SELECT value FROM final_state WHERE key LIKE 'signals:published:%' ORDER BY key DESC")
            for row in rows:
                metadata = json.loads(row[0])
                # Compact indexes avoid parsing seven votes/full strategy and
                # evidence for every historical signal on each UI refresh.
                # Retain readability of an earlier index containing only ID.
                if not {'market', 'symbol', 'binding', 'created_at', 'expires_at', 'mode'} <= metadata.keys():
                    stored = db.execute('SELECT value FROM final_state WHERE key=?', ('signals:record:'+metadata['id'],)).fetchone()
                    if not stored:
                        continue
                    metadata = json.loads(stored[0])
                if metadata.get('mode') != 'LIVE_RESEARCH':
                    continue  # Legacy simulation records remain untouched in the journal.
                selected = self._public_record(metadata, binding, now)
                if market and selected['market'] != market or status and selected['status'] != status:
                    continue
                if search.strip().casefold() not in (selected['symbol']+' '+selected['market']).casefold():
                    continue
                if offset <= total < offset + limit:
                    stored = db.execute('SELECT value FROM final_state WHERE key=?', ('signals:record:'+metadata['id'],)).fetchone()
                    if stored:
                        record = self._verify_record(json.loads(stored[0]), db, metadata.get('journal_id'))
                        matches.append(self._public_record(record, binding, now))
                total += 1
        return {**self.summary(), 'signals': matches, 'total': total, 'limit': limit, 'offset': offset}

    def detail(self, signal_id):
        if not isinstance(signal_id, str) or not re.fullmatch(r'[a-f0-9]{32}', signal_id):
            raise ValueError('Invalid signal identifier')
        with self.store.db() as db:
            row = db.execute('SELECT value FROM final_state WHERE key=?', ('signals:record:'+signal_id,)).fetchone()
            record = self._verify_record(json.loads(row[0]), db) if row else None
            if record and record.get('id') != signal_id:
                raise SignalError('Stored signal identity does not match the requested record.', 'SIGNAL_RECORD_INTEGRITY')
            return self._public_record(record) if record else None

    async def startup(self):
        self._closed = False
        if self.store.get('signals:enabled', False) is True:
            await self.start()

    async def start(self):
        async with self._lifecycle:
            if self._closed:
                return {'accepted': False, 'reason': 'The backend is shutting down.', **self.summary()}
            self.store.set('signals:enabled', True)
            if not self.task or self.task.done():
                self.task = asyncio.create_task(self._run(), name='signal-scout')
            return {'accepted': True, **self.summary()}

    async def pause(self):
        async with self._lifecycle:
            self.store.set('signals:enabled', False)
            await self._cancel_worker()
            return {'accepted': True, **self.summary()}

    def request_scan(self):
        if self._stopping or self._closed:
            return {'accepted': False, 'reason': 'Signal Scout is stopping; wait for shutdown to finish.', **self.summary()}
        if self.task and not self.task.done():
            return {'accepted': False, 'reason': 'Signal Scout already has one active scan worker.', **self.summary()}
        self.task = asyncio.create_task(self._run(), name='signal-scout-once')
        return {'accepted': True, **self.summary()}

    async def shutdown(self):
        async with self._lifecycle:
            self._closed = True
            await self._cancel_worker()

    async def _cancel_worker(self):
        self._stopping = True
        owned = self.task
        try:
            if owned and not owned.done():
                owned.cancel()
                await asyncio.gather(owned, return_exceptions=True)
            if self.task is owned:
                self.task = None
            self._status, self._next_scan, self._current = 'paused', None, None
        finally:
            self._stopping = False

    async def _run(self):
        try:
            while True:
                try:
                    await self.scan_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._diagnostic(None, exc)
                    self._status = 'error'
                if self.store.get('signals:enabled', False) is not True:
                    break
                cooldown = ModelProvider(self.runtime.ai_config()).cooldown_info()
                delay = max(self.config()['interval_seconds'], min(3600, cooldown.get('remaining_seconds', 0) or 0))
                self._status = 'cooldown' if cooldown.get('active') else 'waiting'
                self._next_scan = time.time() + delay
                await asyncio.sleep(delay)
        finally:
            self._status, self._next_scan, self._current = 'paused', None, None

    @staticmethod
    def _error(exc):
        if isinstance(exc, (BrokerError, ModelUnavailable)):
            value = exc.public()
            return _safe_evidence(value[1] if isinstance(value, tuple) else value)
        from .live_risk import LiveRiskError
        if isinstance(exc, (SignalError, LiveRiskError)):
            return {'code': getattr(exc, 'code', 'SIGNAL_RISK_REJECTED'), 'detail': str(exc)[:500]}
        return {'code': 'SIGNAL_SCAN_UNAVAILABLE', 'detail': 'Signal analysis unavailable; no signal or order was created.',
                'error_type': type(exc).__name__}

    def _diagnostic(self, watch, exc):
        from .live_risk import LiveRiskError
        scope = ('provider' if isinstance(exc, ModelUnavailable) else
                 'candidate' if watch and isinstance(exc, (BrokerError, SignalError, LiveRiskError)) else 'worker')
        diagnostic = _safe_evidence({'checked_at': time.time(), **(watch or {}),
                                    **self._error(exc), 'scope': scope})
        prior = self.store.get('signals:diagnostics', [])
        self.store.set('signals:diagnostics', (prior + [diagnostic])[-50:])
        progress = self._progress()
        progress['last_candidate' if scope == 'candidate' else 'last_error'] = diagnostic
        self.store.set('signals:progress', progress)
        return diagnostic

    def _clear_fault(self, scope):
        progress = self._progress()
        if isinstance(progress.get('last_error'), dict) and progress['last_error'].get('scope') == scope:
            progress['last_error'] = None
            self.store.set('signals:progress', progress)

    async def _universe(self):
        config, binding = self.config(), self._binding()
        cached = self.store.get('signals:catalog')
        if cached and cached.get('format_version') == 2 and cached.get('binding') == binding and 0 <= time.time()-cached['fetched_at'] < 300:
            return cached
        buckets = {market: {} for market in config['markets']}
        unavailable = []
        excluded = {}
        excluded_pairs = set()

        def add(market, symbol, source):
            if market in buckets and _symbol(symbol):
                buckets[market][symbol] = {'market': market, 'symbol': symbol, 'timeframe': config['timeframe'], 'catalog_source': source}

        broker = self.runtime.broker
        if broker:
            try:
                async with asyncio.timeout(20):
                    if hasattr(broker, 'instruments'):
                        rows = await broker.instruments()
                    elif hasattr(broker, '_get') and hasattr(broker, 'account_id'):
                        data = await broker._get('/accounts/'+broker.account_id+'/instruments')
                        rows = [{'symbol': row['name'], 'instrument_type': row.get('type')}
                                for row in data.get('instruments', [])]
                    else:
                        rows = []
                for market in buckets:
                    selected = (row for row in rows if isinstance(row, dict) and
                                (row.get('instrument_type') in ('CRYPTO', 'CRYPTOCURRENCY') or
                                 re.search(r'crypto|digital.?currenc', str(row.get('path', '')), re.I))) if market == 'crypto' else instruments_for_market(rows, market)
                    for row in selected:
                        # Existing public-crypto routing only delegates # broker
                        # symbols. Other contracts are unavailable, not remapped.
                        if market != 'crypto' or str(row.get('symbol', '')).startswith('#'):
                            mode = row.get('trade_mode')
                            if type(mode) is int and mode in (0, 3) and _symbol(row.get('symbol')):
                                excluded.setdefault((market, mode), set()).add(row['symbol'])
                                excluded_pairs.add((market, row['symbol']))
                                continue
                            add(market, row.get('symbol'), 'connected-broker')
            except Exception as exc:
                unavailable.append({'market': 'broker', **self._error(exc)})
        else:
            unavailable.extend({'market': m, 'code': 'BROKER_REQUIRED', 'detail': 'Connect a supported broker to discover this market.'}
                               for m in buckets if m != 'crypto')
        if 'crypto' in buckets:
            for symbol in ('SOLUSD', 'BTCUSD'):
                add('crypto', symbol, 'kraken-public')
            try:
                async with asyncio.timeout(15):
                    discovered = await self.runtime.market_service().discover('')
                for row in discovered:
                    if isinstance(row, dict):
                        add('crypto', row.get('instrument'), 'geckoterminal-solana')
            except Exception as exc:
                unavailable.append({'market': 'crypto', **self._error(exc)})
        for watch in self.store.get('watchlist', []):
            if not isinstance(watch, dict):
                continue
            market, symbol = watch.get('market'), watch.get('symbol')
            if market not in buckets or not _symbol(symbol):
                continue
            if market == 'crypto' and not symbol.startswith('#'):
                add(market, symbol, 'configured-public-crypto-watchlist')
            elif symbol in buckets[market]:
                add(market, symbol, 'verified-broker-watchlist')
            elif (market, symbol) in excluded_pairs:
                continue  # The explicit provider restriction is reported below.
            else:
                unavailable.append({'market': market, 'symbol': symbol, 'code': 'SIGNAL_CATALOG_MISMATCH',
                                    'detail': 'Configured instrument does not match this market in the provider catalog.'})
        if self.runtime.broker is not broker or self._binding() != binding:
            raise SignalError('Connection or settings changed during discovery.', 'SIGNAL_CONTEXT_CHANGED')
        for (market, mode), symbols in sorted(excluded.items()):
            unavailable.append({'market': market, 'code': 'SIGNAL_INSTRUMENT_DISABLED' if mode == 0 else 'SIGNAL_INSTRUMENT_CLOSE_ONLY',
                                'trade_mode': mode, 'count': len(symbols), 'symbols': sorted(symbols)[:20],
                                'omitted_symbols': max(0, len(symbols)-20),
                                'detail': 'Broker explicitly disables this contract.' if mode == 0 else
                                          'Broker permits closing existing positions only; new signal entries are unavailable.'})
        lists = {market: sorted(rows.values(), key=lambda row: row['symbol']) for market, rows in buckets.items()}
        rows, index = [], 0
        while len(rows) < config['max_universe']:
            additions = [values[index] for values in lists.values() if len(values) > index]
            if not additions:
                break
            rows.extend(additions[:config['max_universe']-len(rows)])
            index += 1
        eligible_count = sum(map(len, lists.values()))
        excluded_count = len(excluded_pairs)
        catalog = {'format_version': 2, 'rows': rows, 'binding': binding, 'fetched_at': time.time(),
                   'fingerprint': _digest(rows), 'discovered': eligible_count+excluded_count,
                   'omitted': max(0, eligible_count-len(rows)), 'excluded': excluded_count,
                   'excluded_per_market': {market: sum(1 for m, _ in excluded_pairs if m == market) for market in buckets},
                   'unavailable': unavailable}
        self.store.set('signals:catalog', catalog)
        return catalog

    async def scan_once(self):
        self._status, self._next_scan = 'scanning', None
        async with self.runtime.scan_lock:
            catalog = await self._universe()
        rows, config = catalog['rows'], self.config()
        progress = self._progress()
        coverage = progress['coverage']
        if progress.get('catalog') != catalog['fingerprint'] or progress.get('cursor', 0) == 0:
            coverage = {'eligible': len(rows), 'scanned': 0, 'blocked': 0, 'published': 0,
                        'discovered': catalog['discovered'], 'omitted': catalog['omitted'],
                        'cycle': coverage.get('cycle', 0)+1,
                        'per_market': {m: {'eligible': sum(r['market'] == m for r in rows), 'scanned': 0, 'blocked': 0, 'published': 0}
                                       for m in config['markets']}}
            progress.update(cursor=0, catalog=catalog['fingerprint'])
        coverage['unavailable'] = catalog['unavailable']
        coverage.update(discovered=catalog['discovered'], omitted=catalog['omitted'], excluded=catalog.get('excluded', 0))
        for market, counts in coverage['per_market'].items():
            counts['excluded'] = catalog.get('excluded_per_market', {}).get(market, 0)
        progress['coverage'] = coverage
        self.store.set('signals:progress', progress)
        reviewed = False
        worker_failed = False
        self._review_started = False
        start = min(progress.get('cursor', 0), len(rows))
        for index in range(start, min(len(rows), start+config['batch_size'])):
            watch = rows[index]
            self._current = {k: watch[k] for k in ('market', 'symbol', 'timeframe')}
            outcome = None
            try:
                async with self.runtime.scan_lock:
                    if self._binding() != catalog['binding']:
                        raise SignalError('Connection or settings changed. Rebuild scan coverage.', 'SIGNAL_CONTEXT_CHANGED')
                    outcome = await self._evaluate(watch, allow_review=not reviewed)
                reviewed = reviewed or outcome.get('reviewed', False)
                if outcome.get('published'):
                    coverage['published'] += 1
                    coverage['per_market'][watch['market']]['published'] += 1
                elif outcome.get('reason'):
                    self._diagnostic(watch, SignalError(outcome['reason'], outcome.get('code', 'SIGNAL_AWAITING_SETUP')))
                    coverage['blocked'] += 1
                    coverage['per_market'][watch['market']]['blocked'] += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                diagnostic = self._diagnostic(watch, exc)
                worker_failed = worker_failed or diagnostic['scope'] == 'worker'
                coverage['blocked'] += 1
                coverage['per_market'][watch['market']]['blocked'] += 1
            reviewed = reviewed or self._review_started
            coverage['scanned'] += 1
            coverage['per_market'][watch['market']]['scanned'] += 1
            progress = self._progress()
            progress.update(last_scan=time.time(), cursor=0 if index+1 == len(rows) else index+1, coverage=coverage)
            if outcome and outcome.get('published'):
                progress['last_error'] = None
                progress['last_candidate'] = None
            self.store.set('signals:progress', progress)
            await asyncio.sleep(0)
        self._current = None
        if not worker_failed:
            self._clear_fault('worker')
        await self.runtime.publish({'type': 'signals_changed', 'timestamp': time.time()})
        return self.summary()

    async def _quote(self, service, market, symbol):
        method = getattr(service, 'signal_quote', service.quote)
        return await method(market, symbol)

    async def _measure(self, watch):
        from .runtime import _latest_contiguous
        from .signal_risk import _observation as validate_signal_observation
        service = self.runtime.market_service()
        market, symbol, timeframe = watch['market'], watch['symbol'], watch['timeframe']
        async with asyncio.timeout(35):
            quote = await self._quote(service, market, symbol)
            validate_signal_observation(quote, market, symbol)
            # Unquoted instruments must not launch unused historical requests.
            # Once history begins, cancel and drain its peer on every failure or
            # cancellation before the scanner advances to another instrument.
            tasks = [asyncio.create_task(service.candles(market, symbol, '1h', count=100)),
                     asyncio.create_task(service.candles(market, symbol, timeframe, count=300))]
            try:
                high, low = await asyncio.gather(*tasks)
            except BaseException:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                raise
        cfg = configuration({**self.store.get('strategy', {}), 'market': market,
                             'higher_interval_seconds': 3600, 'lower_interval_seconds': PERIODS[timeframe]})
        strategy = analyze_strategy(_latest_contiguous(high, 3600), _latest_contiguous(low, PERIODS[timeframe]), cfg)
        return quote, strategy

    @staticmethod
    def _check_setup(strategy, timeframe):
        if strategy.get('valid') is not True or not strategy.get('setup_id'):
            raise SignalError('The configured completed-candle strategy has not qualified.', 'SIGNAL_AWAITING_SETUP')
        stamp = strategy.get('timestamp')
        if not _number(stamp) or not -2 <= time.time()-stamp <= 2*PERIODS[timeframe]:
            raise SignalError('Strategy confirmation is stale or in the future.', 'SIGNAL_EVIDENCE_STALE')

    async def _instrument(self, market, symbol):
        broker = self.runtime.broker
        if broker and (market != 'crypto' or symbol.startswith('#')):
            if not hasattr(broker, 'instrument'):
                raise SignalError('Verified instrument contract metadata is unavailable.', 'SIGNAL_INSTRUMENT_UNAVAILABLE')
            async with asyncio.timeout(20):
                spec = await broker.instrument(symbol)
            if (not isinstance(spec, dict) or
                    not {'unit_size', 'unit_step', 'min_units', 'quote_currency'} <= spec.keys()):
                raise SignalError('Verified broker contract economics are incomplete.', 'SIGNAL_INSTRUMENT_UNAVAILABLE')
            return spec
        return None

    @staticmethod
    def _votes(findings, scout):
        if (not isinstance(findings, list) or len(findings) != 6
                or any(not isinstance(v, dict) or type(v.get('agent_id')) is not int for v in findings)
                or {v['agent_id'] for v in findings} != set(range(1, 7))):
            raise SignalError('All six distinct council approvals are required.', 'SIGNAL_NOT_UNANIMOUS')
        votes = [*findings, scout]
        if any(v.get('approved') is not True or v.get('decision') != 'approve'
               or v.get('model_generated') is not True for v in votes):
            raise SignalError('Every specialist and Signal Scout must explicitly approve.', 'SIGNAL_NOT_UNANIMOUS')
        return [{key: _safe_evidence(v.get(key)) for key in ('agent_id', 'name', 'role', 'approved',
                 'decision', 'model_generated', 'reason', 'evidence_keys')} for v in sorted(votes, key=lambda v: v['agent_id'])]

    def _council(self, findings, context):
        run_ids = {v.get('council_run_id') for v in findings}
        if len(run_ids) != 1:
            raise SignalError('Council approvals belong to different discussions.', 'SIGNAL_NOT_UNANIMOUS')
        record = read_run(self.store, next(iter(run_ids)))
        result = (record or {}).get('result') or {}
        expected = make_snapshot({**context, 'recommendation_checks': {'risk_passed': True, 'hard_veto': False},
                                  'health': {**context.get('health', {}), 'audit_integrity': self.store.verify_journal()}})
        if (not record or result.get('status') != 'complete' or result.get('verdict') != 'BUY'
                or result.get('model_generated') is not True or record.get('failures') or result.get('unresolved')
                or result.get('snapshot_id') != expected['snapshot_id']
                or set(record.get('assessments', {})) != set(NAMES)
                or any(a.get('stance') != 'BUY' for a in record['assessments'].values())):
            raise SignalError('The recorded council did not unanimously validate this exact evidence.', 'SIGNAL_COUNCIL_INCOMPLETE')
        if not _number(result.get('valid_until')) or time.time() >= result['valid_until']:
            raise SignalError('Council approval expired before publication.', 'SIGNAL_APPROVAL_EXPIRED')
        return record

    async def _evaluate(self, watch, allow_review=True):
        from .live_risk import prepare_signal, refresh_signal
        market, symbol, timeframe = watch['market'], watch['symbol'], watch['timeframe']
        binding, broker = self._binding(), self.runtime.broker
        quote, strategy = await self._measure(watch)
        self._check_setup(strategy, timeframe)
        if self.runtime.broker is not None:
            await self.runtime.sync_account()
        spec = await self._instrument(market, symbol)
        prepared = await prepare_signal(self.runtime, strategy, quote, market, symbol, spec, timeframe=timeframe)
        fingerprint = _digest([binding, market, symbol, timeframe, strategy['setup_id']])
        if self.store.get('signals:dedup:'+fingerprint):
            return {'published': False, 'reviewed': False, 'id': self.store.get('signals:dedup:'+fingerprint), '_prepared': prepared, 'code': 'SIGNAL_ALREADY_RECORDED', 'reason': 'This exact setup and evaluation context already has a recorded signal.'}
        if not allow_review:
            return {'published': False, 'reviewed': False, 'code': 'SIGNAL_REVIEW_DEFERRED', 'reason': 'One candidate council per scan batch conserves shared model quota; this setup will be checked again.'}
        if self._binding() != binding or self.runtime.broker is not broker:
            raise SignalError('Evidence context changed before review.', 'SIGNAL_CONTEXT_CHANGED')
        preflight = {key: prepared['risk'].get(key) for key in ('passed', 'basis', 'costs_modeled',
                     'risk_amount', 'risk_fraction', 'net_rr', 'expected_cost', 'open_risk', 'open_notional')}
        preflight.update({key: prepared['order'].get(key) for key in ('entry', 'stop_loss', 'take_profit', 'units', 'unit_size')})
        research = self.store.get('backtest:'+market+':'+symbol)
        research_evidence = None
        if isinstance(research, dict):
            research_evidence = {k: research.get(k) for k in ('edge_established', 'source', 'bars', 'dataset_provenance')}
            research_evidence['summary_only'] = True
            for fold in ('training', 'out_of_sample'):
                if isinstance(research.get(fold), dict):
                    values = {k: research[fold][k] for k in ('trade_count', 'total_trades', 'net_pnl', 'profit_factor', 'win_rate') if k in research[fold]}
                    research_evidence[fold] = encode(values)[:320]
        # Account and exposure aggregates are explicit, not fabricated empty
        # positions. This leaves room for every technical gate and cost/risk
        # observation in the council's 100-leaf / 22-per-specialist budget.
        positions = [{'summary_only': True, 'count': len(prepared['positions']),
                      'open_risk': prepared['risk']['open_risk'],
                      'open_notional': prepared['risk']['open_notional']}]
        account = {k: prepared['account'].get(k) for k in ('source', 'currency', 'equity', 'simulated')}
        context = {'market': market, 'symbol': symbol, 'execution_mode': 'LIVE_RESEARCH',
                   'publication_only': True, 'quote': quote, 'strategy': _strategy_evidence(strategy),
                   'account': account, 'positions': positions,
                   'proposed_order': prepared['order'], 'preflight': preflight,
                   'risk_limits': prepared['risk_limits'], '_council_account_scope': prepared['scope_hash'],
                   'historical_research': research_evidence,
                   'execution_ready': True, 'blockers': [],
                   'health': {'audit_integrity': self.store.verify_journal() and self.runtime.gateway.verify_audit()}}
        provider = ModelProvider(self.runtime.ai_config())
        # Claim before inference: dissent, expiry and failures consume the same
        # batch allowance as a successful council, preventing quota storms.
        self._review_started = True
        async with asyncio.timeout(40):
            finding = await provider.infer(SCOUT_ROLE, context)
        self._clear_fault('provider')
        scout = {'agent_id': 7, 'name': 'Signal Scout', 'role': 'Cross-market opportunity discovery',
                 'approved': finding.get('decision') == 'approve', 'model_generated': True,
                 'decision': finding.get('decision'), 'reason': finding.get('reason'),
                 'evidence_keys': finding.get('evidence_keys', [])}
        if scout['approved'] is not True or not scout['evidence_keys'] or any(k not in context for k in scout['evidence_keys']):
            raise SignalError('Signal Scout withheld approval or supplied no valid evidence.', 'SIGNAL_SCOUT_ABSTAINED')
        self.runtime.network.provider = provider
        findings = await self.runtime.network.analyze(context)
        # Council safely converts unavailable specialist responses into failed
        # votes. Preserve the actual provider cause before the unanimity check:
        # an HTTP/quota failure is not an agent's evidence-based disagreement.
        run_ids = {finding.get('council_run_id') for finding in findings if isinstance(finding, dict)} if isinstance(findings, list) else set()
        if len(run_ids) == 1:
            recorded = read_run(self.store, next(iter(run_ids))) or {}
            for name, failure in recorded.get('failures', {}).items():
                if failure.get('code') in AI_ERROR_HINTS:
                    diagnostic = {**failure.get('diagnostic', {}), 'council_agent': name,
                                  'council_run_id': recorded.get('run_id')}
                    self._diagnostic(watch, ModelUnavailable('Council provider unavailable', failure['code'], diagnostic))
                    break
        votes = self._votes(findings, scout)
        council = self._council(findings, context)
        fresh_quote, fresh_strategy = await self._measure(watch)
        self._check_setup(fresh_strategy, timeframe)
        fields = ('setup_id', 'side', 'entry', 'stop_loss', 'take_profit', 'timestamp')
        if any(strategy.get(k) != fresh_strategy.get(k) for k in fields):
            raise SignalError('The completed strategy changed during deliberation.', 'SIGNAL_CONTEXT_CHANGED')
        if self._binding() != binding or self.runtime.broker is not broker:
            raise SignalError('Account, clock or configuration changed during deliberation.', 'SIGNAL_CONTEXT_CHANGED')
        if self.runtime.broker is not None:
            await self.runtime.sync_account()
        fresh_spec = await self._instrument(market, symbol)
        refreshed = await refresh_signal(self.runtime, prepared, fresh_quote, fresh_spec)
        if self._binding() != binding or self.runtime.broker is not broker:
            raise SignalError('Signal context changed during final verification.', 'SIGNAL_CONTEXT_CHANGED')
        order, risk, result = prepared['order'], prepared['risk'], council['result']
        now = time.time()
        expires = min(result['valid_until'], strategy['timestamp']+2*PERIODS[timeframe])
        if now >= expires:
            raise SignalError('Approval expired during final verification.', 'SIGNAL_APPROVAL_EXPIRED')
        entry, stop, target = order['entry'], order['stop_loss'], order['take_profit']
        record = {'id': uuid.uuid4().hex, 'market': market, 'symbol': symbol, 'provider': quote['source'],
                  'timeframe': timeframe, 'side': order['side'], 'entry': entry, 'stop': stop, 'target': target,
                  'rr': abs(target-entry)/abs(entry-stop), 'net_rr': order.get('net_rr', risk.get('net_rr')),
                  'expected_cost': risk.get('expected_cost'), 'cost_assumptions': order.get('cost_assumptions', {}),
                  'created_at': now, 'expires_at': expires, 'status': 'active', 'reason': result['reason'],
                  'evidence': _safe_evidence(council['snapshot']['evidence']), 'votes': votes,
                  'approval_count': 7, 'required_approvals': 7, 'council_run_id': result['run_id'],
                  'mode': 'LIVE_RESEARCH', 'execution_authorized': False,
                  'quote': _safe_evidence(quote), 'verified_quote': _safe_evidence(fresh_quote),
                  'strategy': _safe_evidence(strategy), 'risk': _safe_evidence(risk),
                  'publication_risk': _safe_evidence(refreshed['risk']), 'binding': binding, 'order': prepared['order'],
                  'limitations': ['Live-account research signal; publication alone does not submit an order.',
                                  'Seven roles share model infrastructure; agreement does not establish profitability.']}
        published = self._publish(record, fingerprint, binding, refreshed, fresh_quote, fresh_spec)
        if published:
            await self.runtime.publish({'type': 'signal_published', 'signal_id': record['id'], 'timestamp': now})
        return {'published': published, 'reviewed': True, 'id': record['id'], '_prepared': refreshed}

    def _publish(self, record, fingerprint, binding, prepared, fresh_quote, spec):
        from .live_risk import validate_signal
        if self._binding() != binding or time.time() >= record['expires_at']:
            raise SignalError('Approval context changed before storage.', 'SIGNAL_APPROVAL_EXPIRED')
        if not self.store.verify_journal() or not self.runtime.gateway.verify_audit():
            raise SignalError('Audit integrity prevents signal publication.', 'SIGNAL_AUDIT_BLOCKED')
        payload = {'id': record['id'], 'market': record['market'], 'symbol': record['symbol'],
                   'timeframe': record['timeframe'], 'side': record['side'], 'expires_at': record['expires_at'],
                   'approval_count': 7, 'council_run_id': record['council_run_id'], 'mode': 'LIVE_RESEARCH'}
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if self._binding() != binding:
                raise SignalError('Evaluation settings changed while reserving the journal.', 'SIGNAL_CONTEXT_CHANGED')
            # Recheck current exposure under the write reservation. This is
            # still read-only risk arithmetic, not an account-capacity hold.
            checked = validate_signal(self.runtime, prepared, fresh_quote, spec)
            record['publication_risk'] = _safe_evidence(checked['risk'])
            if time.time() >= record['expires_at']:
                raise SignalError('Approval expired while reserving the journal.', 'SIGNAL_APPROVAL_EXPIRED')
            if db.execute('SELECT 1 FROM final_state WHERE key=?', ('signals:dedup:'+fingerprint,)).fetchone():
                return False
            for key, value in [('signals:record:'+record['id'], record),
                               ('signals:dedup:'+fingerprint, record['id'])]:
                db.execute('INSERT INTO final_state(key,value) VALUES(?,?)', (key, encode(value)))
            # Same chained-journal format as Store.event, in this transaction so
            # a failed audit write cannot leave an unaudited published signal.
            row = db.execute('SELECT hash FROM final_journal ORDER BY id DESC LIMIT 1').fetchone()
            previous, stamp = row[0] if row else '0'*64, time.time()
            payload['record_hash'] = _digest(record)
            serialized = encode(payload)
            digest = hashlib.sha256(encode([stamp, 'signal_published', serialized, previous]).encode()).hexdigest()
            journal = db.execute('INSERT INTO final_journal(timestamp,kind,payload,previous_hash,hash) VALUES(?,?,?,?,?)',
                                 (stamp, 'signal_published', serialized, previous, digest))
            metadata = {k: record[k] for k in ('id', 'market', 'symbol', 'binding', 'created_at', 'expires_at', 'mode')}
            metadata['journal_id'] = journal.lastrowid
            db.execute('INSERT INTO final_state(key,value) VALUES(?,?)',
                       ('signals:published:'+str(int(record['created_at']*1000000)).zfill(20)+':'+record['id'], encode(metadata)))
        return True
