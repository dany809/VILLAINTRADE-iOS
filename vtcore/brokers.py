"""Official broker adapters. No adapter retries a transaction submission.

OANDA v20 live REST and Windows MetaTrader5 Python terminal integration only.
Provider failures never create invented balances, fills or commission schedules.
"""
from __future__ import annotations
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from decimal import Decimal, InvalidOperation
from numbers import Real
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import struct
import sys
import weakref
import re
import time
from typing import Any
import httpx
from .mt5_time import MT5MarketClock, MT5TimeError
from .mt5_clock import to_utc, to_provider, next_bar_time, validate_policy, ClockPolicyError

FEED_ERRORS = {
    'BROKER_REQUIRED': (409, 'Connect a supported broker to load Forex or Gold prices and candles.', 'Open Wallet & Brokers and check that a live OANDA or MT5 account is connected.'),
    'INVALID_MARKET': (422, 'Choose Crypto, Forex, Gold or Stocks.', 'Select a supported market tab.'),
    'INVALID_SYMBOL': (422, 'The instrument format is not supported.', 'Crypto accepts SOLUSD, SOL/USD, a Solana mint, or pool:address. Forex and Gold use the exact broker instrument name.'),
    'UNSUPPORTED_TIMEFRAME': (422, 'The provider does not support this timeframe.', 'Choose 1m, 5m, 15m, 1h, 4h or 1d.'),
    'INSTRUMENT_UNAVAILABLE': (422, 'The provider could not find this instrument or pool.', 'Load the connected broker instrument list or choose a discovered Solana pool. Check broker suffixes and account permissions.'),
    'AMBIGUOUS_SYMBOL': (422, 'Several broker instruments match this name.', 'Load broker instruments and select the exact symbol, including its suffix.'),
    'MARKET_CLOSED': (503, 'The broker reports that this instrument is not currently tradeable.', 'Check the broker session, maintenance and account permissions. Historical candles may still be available.'),
    'PRICE_STALE': (503, 'The broker last tick is older than the live-price limit.', 'Check whether this instrument session is closed or the terminal feed is disconnected. Historical candles remain separate from live quotes.'),
    'PROVIDER_AUTH_FAILED': (503, 'The provider rejected the account credentials.', 'Reconnect the account with valid provider credentials. Your local application login is separate.'),
    'PROVIDER_ACCESS_DENIED': (503, 'The provider denied this market-data request.', 'Check provider permissions, regional availability, network filtering and market-data entitlements.'),
    'PROVIDER_RATE_LIMITED': (429, 'The market-data provider rate limit was reached.', 'Wait briefly and retry. Repeated requests are cached and coordinated; do not repeatedly click Load.'),
    'PROVIDER_UNREACHABLE': (503, 'The application could not reach the market-data provider.', 'Check this computer\'s internet access, proxy and firewall settings. Keep TLS certificate verification enabled.'),
    'PROVIDER_TLS_FAILED': (503, 'The provider TLS certificate could not be verified.', 'Check the computer clock and trusted certificates. A corporate TLS proxy may require its trusted CA; do not disable certificate verification.'),
    'PROVIDER_UNAVAILABLE': (503, 'The market-data provider is temporarily unavailable.', 'Retry after a short interval or use another explicitly selected provider instrument.'),
    'PROVIDER_DATA_INVALID': (503, 'The provider returned incomplete or invalid market data.', 'Check another instrument and run Check feed. No price or candles were invented.'),
    'CANDLES_UNAVAILABLE': (503, 'No completed historical candles were returned for this instrument.', 'Check the exact broker symbol, enable it in Market Watch and load its history. Newly created pools may not have candle history yet.'),
    'TERMINAL_UNAVAILABLE': (503, 'The MT5 terminal could not supply market data.', 'Check that the official Windows MT5 terminal is running, connected and has this symbol in Market Watch.'),
    'MT5_MODULE_MISSING': (503, 'The official MetaTrader5 Python module is missing.', 'Install the current VILLAINTRADE Windows release. A development Python installation does not repair the bundled application.'),
    'MT5_NATIVE_LOAD_FAILED': (503, 'The MetaTrader5 native module could not load in this backend.', 'Use the x64 Windows installer and run Broker Diagnostics. Repair the Microsoft Visual C++ x64 runtime if its native DLL dependencies are unavailable.'),
    'MT5_TERMINAL_MISSING': (503, 'The selected MT5 terminal executable was not found.', 'Select your installed terminal64.exe, usually C:\\Program Files\\HFM Metatrader 5\\terminal64.exe.'),
    'MT5_PATH_INVALID': (422, 'The MT5 terminal path is invalid.', 'Browse to a local terminal64.exe file; do not select a directory, shortcut, URL, network share or command line.'),
    'MT5_ARCHITECTURE_INVALID': (422, 'This terminal or backend is not Windows x64.', 'Select the 64-bit terminal64.exe and install the x64 VILLAINTRADE application.'),
    'MT5_TERMINAL_AMBIGUOUS': (409, 'Several MT5 installations are available.', 'Select the intended HFM terminal64.exe explicitly. VILLAINTRADE will not guess which account to attach.'),
    'MT5_INITIALIZATION_FAILED': (503, 'The official MT5 SDK could not initialize the selected terminal.', 'Open the selected terminal under the same Windows user, wait for it to finish updating, then run the read-only Broker Diagnostics test.'),
    'MT5_AUTHENTICATION_FAILED': (503, 'The MT5 terminal rejected the broker login.', 'Check the selected broker server and credentials in the terminal. Attaching an already signed-in terminal does not require resubmitting a password.'),
    'MT5_TERMINAL_DISCONNECTED': (503, 'The MT5 terminal is disconnected from its broker.', 'Check the terminal connection indicator and network. Monitoring resumes when the terminal reconnects; no orders are retried.'),
    'MT5_SDK_COMMUNICATION_FAILED': (503, 'Communication with the native MT5 terminal failed.', 'Verify that VILLAINTRADE and MT5 run as the same Windows user and privilege level. Reconnect the selected terminal after the bounded cooldown.'),
    'MT5_ACCOUNT_UNAVAILABLE': (503, 'The MT5 terminal returned no account information.', 'Sign in to the intended HFM account in the selected terminal and repeat the read-only connection test.'),
    'MT5_ACCOUNT_MISMATCH': (409, 'The attached MT5 account does not match the requested account.', 'Select and sign in to the intended account, then reconnect. Account identifiers are omitted from diagnostics.'),
    'MT5_ACCOUNT_CHANGED': (409, 'The terminal account changed after connection.', 'Reconnect explicitly to confirm the intended account. Existing account snapshots are not replaced with another account silently.'),
    'MT5_POSITIONS_UNAVAILABLE': (503, 'MT5 position synchronization failed.', 'Wait for the terminal to reconnect and run the read-only connection test. Missing positions are never treated as an empty account.'),
    'MT5_HISTORY_UNAVAILABLE': (503, 'MT5 deal history synchronization failed.', 'Open the terminal Account History tab, allow it to load, and repeat the read-only connection test.'),
    'MT5_SYMBOLS_UNAVAILABLE': (503, 'The terminal returned no instrument list.', 'Wait for terminal synchronization and check Market Watch in the selected terminal.'),
    'MT5_MARKET_DATA_UNAVAILABLE': (503, 'MT5 has not supplied a usable tick timestamp for this instrument.', 'The symbol may still be synchronizing after selection or its feed may be unavailable. Check the exact instrument in MT5 Market Watch and retry after quotes arrive. Other scanner candidates can continue; do not change the clock profile for a missing tick.'),
    'MT5_SESSION_REPLACED': (409, 'This MT5 connection was replaced by another connection.', 'Use the current connection or reconnect explicitly. An older adapter cannot reinitialize or shut down the active terminal.'),
    'MT5_CONNECTION_CLOSED': (409, 'This MT5 adapter is disconnected.', 'Reconnect the broker explicitly before monitoring resumes.'),
    'MT5_CLOCK_POLICY_CONFLICT': (409, 'Stored MT5 timestamp settings disagree.', 'Select one explicit clock interpretation for the verified account. Existing observations and settings were not rewritten.'),
    'MT5_CLOCK_POLICY_INVALID': (422, 'The selected MT5 market timestamp interpretation is invalid.', 'Choose UTC, the conservative HFM calendar profile, or the separately labeled legacy HFM EU profile. Verify Windows time and the affected feed before changing this setting.'),
    'MT5_TIMESTAMP_POLICY_CHANGE_BLOCKED': (409, 'The MT5 market timestamp interpretation cannot change during active trading analysis or unresolved positions.', 'Stop monitoring and resolve existing simulated positions and unresolved orders under their original timestamp interpretation before switching. Existing records are never rewritten.'),

}


VALIDATION_ERRORS = {
    'hfm_transition_time_unverified': ('The selected legacy HFM EU profile cannot resolve this transition wall time.', 'The legacy profile assumes a 01:00 UTC European transition; ambiguous or nonexistent wall times are rejected. This transition hour has not been verified against the broker.'),
    'hfm_transition_day_unverified': ('The exact HFM daylight-saving transition hour is not verified for this date.',
                                     'The selected HFM profile rejects the entire last Sunday of March and October rather than guessing an ambiguous or nonexistent time. Use a verified historical period outside that transition date.'),
    'timestamp_normalization_mismatch': ('The market timestamp conversion failed its integrity check.',
                                         'Report the safe Check feed diagnostic and selected timestamp setting. No replacement time was accepted.'),
    'number_invalid': ('The provider returned a missing, non-finite or out-of-range numeric value.',
                       'Compare the rejected field with the provider’s instrument or account response. A missing or zero price is not a usable quote; invalid account values are not replaced with defaults.'),
    'timestamp_invalid': ('The provider returned an invalid market timestamp.',
                          'Check feed identifies the timestamp failure. No timestamp was replaced with the computer receipt time.'),
    'timestamp_timezone_missing': ('The provider timestamp has no timezone.',
                                   'The feed must provide a timezone-aware timestamp; a timezone is not inferred.'),
    'timestamp_in_future': ('The provider market timestamp is ahead of this computer’s UTC clock.',
                            'Check provider_timestamp, observed_at and clock_skew_seconds. In Windows Date & time, verify automatic time and Sync now. If the clock is correct, report the MT5 timestamp discrepancy; do not shift timestamps or disable validation.'),
    'quote_crossed': ('The provider ask price is below its bid price.',
                      'Compare this instrument’s bid and ask in the terminal. The crossed quote is rejected; no replacement price was invented.'),
    'quote_shape_invalid': ('The provider tick is missing required quote or timestamp fields.',
                            'Run Check feed and report the safe diagnostic with the selected instrument. No price or timestamp was invented.'),
    'candle_shape_invalid': ('The provider candle response is incomplete or malformed.',
                             'The historical response is missing required candle fields or has an invalid series shape. Report the safe diagnostic and selected instrument.'),
    'candle_order_invalid': ('The provider candles contain duplicate or out-of-order timestamps.',
                             'The historical series is rejected rather than silently reordering or dropping conflicting observations.'),
    'candle_geometry_invalid': ('The provider candle high/low does not contain its open/close.',
                                'The historical prices fail OHLC validation. Compare the instrument history in MT5; invalid candles are not repaired with invented prices.'),
}
VALIDATION_FIELDS = frozenset(('bid', 'ask', 'timestamp', 'open', 'high', 'low', 'close', 'volume', 'candles'))


class BrokerError(RuntimeError):
    """Internal cause plus a fixed, credential-safe public diagnostic."""
    def __init__(self, message, *, code=None, provider_status=None, sdk_code=None, diagnostic_stage=None, retryable=None, retry_after=None,
                 validation_reason=None, validation_field=None, provider_timestamp=None, observed_at=None):
        super().__init__(message)
        if code is None:
            text = str(message)
            if text.startswith('Connect a supported broker'):
                code = 'BROKER_REQUIRED'
            elif text in ('Invalid symbol', 'Invalid Solana pool', 'Invalid Solana mint', 'Invalid Solana public key') or text.startswith('Crypto symbol must'):
                code = 'INVALID_SYMBOL'
            elif text == 'Unknown market':
                code = 'INVALID_MARKET'
            elif 'timeframe' in text.lower() or text == 'GeckoTerminal does not support requested aggregate':
                code = 'UNSUPPORTED_TIMEFRAME'
            elif text.startswith('MetaTrader5 ') or text in ('MT5 account unavailable', 'MT5 positions unavailable'):
                code = 'TERMINAL_UNAVAILABLE'
            elif text in ('Kraken instrument unavailable', 'No Solana base-token pool found', 'MT5 symbol unavailable', 'MT5 instrument unavailable', 'Instrument specifications unavailable'):
                code = 'INSTRUMENT_UNAVAILABLE'
            elif text in ('MT5 candles unavailable', 'Kraken candles unavailable'):
                code = 'CANDLES_UNAVAILABLE'
            else:
                code = 'PROVIDER_DATA_INVALID'
        self.code = code if code in FEED_ERRORS else 'PROVIDER_DATA_INVALID'
        self.provider_status = provider_status if isinstance(provider_status, int) and 100 <= provider_status <= 599 else None
        self.sdk_code = sdk_code if isinstance(sdk_code, int) and not isinstance(sdk_code, bool) else None
        self.diagnostic_stage = diagnostic_stage if diagnostic_stage in ('module', 'path', 'initialize', 'authentication', 'terminal', 'account_info', 'positions_get', 'history_deals_get', 'symbols_get', 'symbol_info_tick', 'sdk_call', 'session', 'quote_validation', 'candle_validation') else None
        self.retryable = retryable if isinstance(retryable, bool) else None
        self.retry_after = max(0.0, float(retry_after)) if isinstance(retry_after, (float, int)) and not isinstance(retry_after,bool) and math.isfinite(retry_after) else None
        self.retry_at = time.time() + self.retry_after if self.retry_after is not None else None
        # Only fixed validation enums and finite epoch values can cross the
        # public boundary. Never expose exception text, raw SDK rows or fields
        # named by a caller (which can contain account/credential information).
        self.validation_reason = validation_reason if isinstance(validation_reason,str) and validation_reason in VALIDATION_ERRORS else None
        self.validation_field = validation_field if isinstance(validation_field,str) and validation_field in VALIDATION_FIELDS else None
        self.provider_timestamp = None
        self.observed_at = None
        self.clock_context = None
        self.tick_context = None
        if self.validation_reason == 'timestamp_in_future':
            for key, value in (('provider_timestamp', provider_timestamp), ('observed_at', observed_at)):
                if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 < value < 253402300800:
                    setattr(self, key, float(value))

    def public(self):
        status, detail, hint = FEED_ERRORS[self.code]
        if self.code == 'PROVIDER_DATA_INVALID' and self.validation_reason:
            detail, hint = VALIDATION_ERRORS[self.validation_reason]
        value = {'detail': detail, 'code': self.code, 'hint': hint}
        if self.provider_status is not None:
            value['provider_status'] = self.provider_status
        for key in ('sdk_code', 'diagnostic_stage', 'retryable', 'retry_after', 'retry_at', 'validation_reason', 'validation_field', 'provider_timestamp', 'observed_at'):
            if getattr(self, key) is not None:
                value[key] = getattr(self, key)
        if self.provider_timestamp is not None and self.observed_at is not None:
            value['clock_skew_seconds'] = self.provider_timestamp - self.observed_at
        # Explicit SDK field names distinguish absent/zero raw event times from
        # the receipt clock. Do not serialize arbitrary native rows or strings.
        tick = self.tick_context
        if isinstance(tick, dict) and self.diagnostic_stage in ('quote_validation', 'symbol_info_tick'):
            for field, upper in (('sdk_tick_time', 253402300800), ('sdk_tick_time_msc', 253402300800000),
                                 ('tick_observed_at', 253402300800)):
                number = tick.get(field)
                if isinstance(number, Real) and not isinstance(number, bool):
                    try:
                        safe = float(number)
                    except (ValueError, TypeError, OverflowError):
                        continue
                    if math.isfinite(safe) and 0 <= safe < upper:
                        value[field] = safe
            if tick.get('tick_state') in ('empty', 'missing', 'received'):
                value['tick_state'] = tick['tick_state']
            attempts = tick.get('tick_read_attempts')
            if type(attempts) is int and 1 <= attempts <= 3:
                value['tick_read_attempts'] = attempts
        clock = self.clock_context
        if isinstance(clock, dict) and clock.get('timestamp_basis') in ('utc', 'hfm_server', 'hfm_server_eu'):
            value['timestamp_basis'] = clock['timestamp_basis']
            expected_policy = {'utc':'utc_v1','hfm_server':'hfm_server_calendar_v1','hfm_server_eu':'hfm_server_eu_legacy_v1'}[clock['timestamp_basis']]
            if clock.get('timestamp_policy') == expected_policy:
                value['timestamp_policy'] = expected_policy
            offset = clock.get('timestamp_offset_seconds')
            if isinstance(offset, int) and not isinstance(offset, bool) and offset in (0, 7200, 10800):
                value['timestamp_offset_seconds'] = offset
            raw = clock.get('provider_timestamp_raw')
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw) and 0 < raw < 253402300800:
                value['provider_timestamp_raw'] = float(raw)
            # A verified MT5 interpretation needs an actionable account-policy
            # diagnostic, not an assertion that the user's Windows clock is
            # wrong. Preserve the generic provider error for absent, malformed
            # or inconsistent provenance; never estimate an offset from age.
            if (self.code == 'PROVIDER_DATA_INVALID' and self.validation_reason == 'timestamp_in_future'
                    and self.diagnostic_stage in ('quote_validation', 'candle_validation')
                    and self.provider_timestamp is not None and self.observed_at is not None
                    and self.provider_timestamp > self.observed_at + 5
                    and value.get('timestamp_policy') == expected_policy):
                try:
                    metadata = MT5MarketClock(clock['timestamp_basis']).metadata(raw, self.provider_timestamp)
                except MT5TimeError:
                    metadata = None
                if metadata is not None and value.get('timestamp_offset_seconds') == metadata['timestamp_offset_seconds']:
                    label = {'utc':'UTC', 'hfm_server':'HFM calendar', 'hfm_server_eu':'legacy HFM EU'}[clock['timestamp_basis']]
                    value['detail'] = 'The MT5 market timestamp is ahead of its UTC observation time under the selected ' + label + ' interpretation.'
                    next_step = ('Choose HFM compatibility only after confirming this feed uses server time.'
                                 if clock['timestamp_basis'] == 'utc' else
                                 'Recheck this feed and the selected profile; do not apply another offset.')
                    value['hint'] = ('Open chart Tools > Broker timestamp settings, or Brokers > MT5 market timestamp interpretation. '
                                     'Compare provider_timestamp_raw, provider_timestamp and observed_at in Check feed. '
                                     + next_step + ' Future-time and stale-price validation remain enforced.')
        return status, value
class ExecutionUnknown(BrokerError):
    """Submission may have reached provider. Reconcile, never automatically retry."""

BASE58 = re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')
SYMBOL = re.compile(r'^#?[A-Za-z0-9_.\-/]{2,40}$')
TIMEFRAMES = {**{str(n)+'m':('M'+str(n),n*60) for n in (1,2,3,4,5,6,10,12,15,20,30)},
              **{str(n)+'h':('H'+str(n),n*3600) for n in (1,2,3,4,6,8,12)},
              '1d':('D',86400),'1w':('W',604800),'1M':('M',2678400)}

def finite(value: Any, name='number', *, positive=False, nonnegative=False) -> float:
    def invalid():
        return BrokerError('Invalid '+name, validation_reason='number_invalid', validation_field=name)
    if isinstance(value,bool):raise invalid()
    try:result=float(value)
    except (ValueError,TypeError,OverflowError):raise invalid() from None
    if not math.isfinite(result) or (positive and result<=0) or (nonnegative and result<0):raise invalid()
    return result

def timestamp(value: Any) -> float:
    try:
        if isinstance(value,str) and not value.replace('.','',1).isdigit():
            dt=datetime.fromisoformat(value.replace('Z','+00:00'))
            if dt.tzinfo is None or dt.utcoffset() is None:raise BrokerError('Timezone-aware provider timestamp required',validation_reason='timestamp_timezone_missing',validation_field='timestamp')
            result=finite(dt.timestamp(),'timestamp',positive=True)
        else: result=finite(value,'timestamp',positive=True)
    except (ValueError,TypeError,OverflowError):raise BrokerError('Invalid provider timestamp',validation_reason='timestamp_invalid',validation_field='timestamp') from None
    observed_at=time.time()
    if result>observed_at+5:raise BrokerError('Provider timestamp is in the future',validation_reason='timestamp_in_future',validation_field='timestamp',provider_timestamp=result,observed_at=observed_at)
    return result

def symbol_name(value: str) -> str:
    if not isinstance(value,str) or not SYMBOL.fullmatch(value):raise BrokerError('Invalid symbol')
    return value

def validate_quote(bid,ask,when,source,symbol,market,**extra):
    bid=finite(bid,'bid',positive=True);ask=finite(ask,'ask',positive=True)
    if ask<bid:raise BrokerError('Crossed provider quote',validation_reason='quote_crossed')
    stamp=timestamp(when)
    if time.time()-stamp>15:raise BrokerError('Stale broker quote',code='PRICE_STALE',provider_timestamp=stamp,observed_at=time.time())
    return {'market':market,'symbol':symbol,'bid':bid,'ask':ask,'price':(bid+ask)/2,'timestamp':stamp,'observed_at':time.time(),'source':source,'timestamp_verified':True,'executable':True,'observation_state':'provider_observation','data_kind':'market_observation',**extra}

def validate_candles(rows:list[dict],duration:int,*,now=None,include_forming=False) -> list[dict]:
    if not isinstance(rows, (list, tuple)) or isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise BrokerError('Invalid provider candle series',validation_reason='candle_shape_invalid',validation_field='candles')
    now=time.time() if now is None else now
    out=[];previous=0
    for raw in rows:
        if not isinstance(raw, dict) or any(k not in raw for k in ('timestamp','open','high','low','close','volume')):
            raise BrokerError('Incomplete provider candle',validation_reason='candle_shape_invalid',validation_field='candles')
        t=timestamp(raw['timestamp'])
        if t<=previous:raise BrokerError('Provider candles are duplicated or unordered',validation_reason='candle_order_invalid',validation_field='timestamp')
        previous=t
        closes=finite(raw.get('close_timestamp',t+duration),'candle close timestamp',positive=True)
        if closes<=t:raise BrokerError('Invalid candle close timestamp')
        if closes>now and not include_forming:continue
        row={'timestamp':t,**{k:finite(raw[k],k,positive=k!='volume',nonnegative=k=='volume') for k in ('open','high','low','close','volume')}}
        if row['low']>min(row['open'],row['close']) or row['high']<max(row['open'],row['close']) or row['low']>row['high']:raise BrokerError('Invalid provider OHLC geometry',validation_reason='candle_geometry_invalid',validation_field='candles')
        row['source']=raw.get('source','unknown');row['complete']=closes<=now
        row['data_kind']='historical_candle' if row['complete'] else 'forming_candle';row['observation_state']='provider_observation';row['observed_at']=now
        out.append(row)
    return out

class HTTPReader:
    """Bounded retries for idempotent reads; no hidden response/credential logging."""
    _cooldowns = {}
    def __init__(self,*,transport=None,headers=None):
        self.transport=transport;self.headers=headers or {}

    def _scope(self,url):
        parsed=httpx.URL(url)
        identity=hashlib.sha256(json.dumps(sorted((str(k).lower(),str(v)) for k,v in self.headers.items())).encode()).hexdigest()
        # Injected test transports have independent upstream state. Production
        # callers share origin/credential scope across reader instances.
        return (parsed.scheme,parsed.host,parsed.port,identity,self.transport)

    @staticmethod
    def _retry_delay(value,default):
        if isinstance(value,str) and len(value)<=128:
            try:
                delay=float(value)
                if math.isfinite(delay) and delay>=0:return delay
            except ValueError:pass
            try:
                stamp=parsedate_to_datetime(value)
                if stamp.tzinfo is not None:return max(0.,stamp.timestamp()-time.time())
            except (ValueError,TypeError,OverflowError):pass
        return default

    @staticmethod
    def _cooldown_failure(status,remaining):
        return BrokerError('Provider retry deadline has not elapsed',
                           code='PROVIDER_RATE_LIMITED' if status==429 else 'PROVIDER_UNAVAILABLE',
                           provider_status=status,retryable=True,retry_after=max(0.,remaining))

    async def request(self,method,url,*,safe=True,**kwargs):
        scope=self._scope(url)
        now=time.monotonic()
        for key,(until,_) in tuple(self._cooldowns.items()):
            if until<=now:self._cooldowns.pop(key,None)
        blocked=self._cooldowns.get(scope)
        if blocked:raise self._cooldown_failure(blocked[1],blocked[0]-now)
        if len(self._cooldowns)>=256:
            # Do not evict a still-active provider instruction and retry early.
            earliest=min(until for until,_ in self._cooldowns.values())
            raise self._cooldown_failure(429,earliest-now)
        attempts=3 if safe else 1
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(12.0),transport=self.transport,follow_redirects=False) as client:
                    response=await client.request(method,url,headers=self.headers,**kwargs)
                if response.status_code in (429,500,502,503,504):
                    delay=self._retry_delay(response.headers.get('retry-after'),1. if response.status_code==429 else 2**attempt*.25)
                    if response.status_code==429 or (safe and (delay>2 or attempt+1>=attempts)):
                        self._cooldowns[scope]=(time.monotonic()+delay,response.status_code)
                        raise self._cooldown_failure(response.status_code,delay)
                    if safe and attempt+1<attempts:
                        await asyncio.sleep(delay);continue
                if response.status_code>=400:
                    if not safe and response.status_code>=500:raise ExecutionUnknown('Provider server error after submission; reconciliation required')
                    code = ('PROVIDER_AUTH_FAILED' if response.status_code == 401 else
                            'PROVIDER_ACCESS_DENIED' if response.status_code == 403 else
                            'INSTRUMENT_UNAVAILABLE' if response.status_code == 404 else
                            'PROVIDER_RATE_LIMITED' if response.status_code == 429 else
                            'PROVIDER_UNAVAILABLE' if response.status_code >= 500 else 'PROVIDER_DATA_INVALID')
                    raise BrokerError('Provider HTTP '+str(response.status_code), code=code, provider_status=response.status_code)
                try:payload=response.json()
                except ValueError:
                    if not safe:raise ExecutionUnknown('Invalid provider submission response; reconciliation required') from None
                    raise BrokerError('Provider returned invalid JSON') from None
                if not isinstance(payload, dict):
                    if not safe:raise ExecutionUnknown('Invalid provider submission object; reconciliation required')
                    raise BrokerError('Provider returned an invalid response object')
                return payload
            except httpx.RequestError as exc:
                if not safe:raise ExecutionUnknown('Submission transport failed; reconciliation required') from None
                if attempt+1<attempts:await asyncio.sleep(.25*2**attempt);continue
                code = 'PROVIDER_TLS_FAILED' if 'CERTIFICATE_VERIFY_FAILED' in str(exc) else 'PROVIDER_UNREACHABLE'
                raise BrokerError('Provider network unavailable', code=code) from None
        raise BrokerError('Provider unavailable')

def _order(order):
    symbol=symbol_name(order.get('symbol',''))
    side=order.get('side')
    if side not in ('buy','sell'):raise BrokerError('Side must be buy or sell')
    size=finite(order.get('units',order.get('size')),'units',positive=True)
    stop=finite(order.get('stop_loss'),'stop_loss',positive=True)
    take=finite(order.get('take_profit'),'take_profit',positive=True)
    client=str(order.get('idempotency_key',order.get('client_id','')))
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}',client):raise BrokerError('Valid execution identity required')
    return symbol,side,size,stop,take,client


def _execution_authorized(check):
    """Recheck a controller grant at the actual provider-send boundary.

    No callback is sent to a provider or persisted. MT5 invokes this on its
    dedicated worker, so it must be synchronous and thread-safe/read-only.
    """
    if check is None:
        return
    import inspect
    from .execution import GatewayError
    if not callable(check):
        raise GatewayError('Live authorization check is unavailable.')
    result = check()
    if inspect.isawaitable(result):
        if inspect.iscoroutine(result): result.close()
        raise GatewayError('Live authorization check must be synchronous and read-only.')
    if result is not True:
        raise GatewayError('Live authorization expired or stopped before provider submission.')

class OandaBroker:
    """OANDA live v20 account. Token stays inside this adapter only."""
    base='https://api-fxtrade.oanda.com/v3'
    source='oanda-v20-live'
    def __init__(self,token,account_id,*,transport=None):
        if not token or not re.fullmatch(r'[0-9-]{5,40}',str(account_id)):raise BrokerError('OANDA token and account identifier required')
        self.account_id=str(account_id);self.http=HTTPReader(transport=transport,headers={'Authorization':'Bearer '+token,'Accept-Datetime-Format':'RFC3339'})
    async def _get(self,path,params=None):return await self.http.request('GET',self.base+path,params=params)
    async def account(self):
        payload=await self._get('/accounts/'+self.account_id+'/summary');a=payload.get('account',{})
        if not isinstance(a,dict) or a.get('id') != self.account_id or not isinstance(a.get('currency'),str) or not a['currency']:
            raise BrokerError('Provider account identity is missing or inconsistent')
        scope=hashlib.sha256(json.dumps([self.source,self.base,self.account_id,a['currency']],separators=(',',':')).encode()).hexdigest()
        return {'account_id':str(a.get('id',self.account_id)),'account_scope':scope,'currency':a.get('currency'),'balance':finite(a.get('balance'),'balance'),'equity':finite(a.get('NAV'),'equity'),'available_margin':finite(a.get('marginAvailable'),'available_margin'),'free_margin':finite(a.get('marginAvailable'),'available_margin'),'margin_used':finite(a.get('marginUsed'),'margin_used',nonnegative=True),'unrealized_pnl':finite(a.get('unrealizedPL'),'unrealized_pnl'),'unrealized_pnl_verified':True,'source':self.source,'timestamp':time.time(),'positions_verified':False,'open_risk_amount':None}
    async def positions(self):
        p=await self._get('/accounts/'+self.account_id+'/openPositions')
        if not isinstance(p.get('positions'),list):raise BrokerError('Provider position synchronization is incomplete')
        out=[]
        for row in p.get('positions',[]):
            for side in ('long','short'):
                leg=row.get(side,{})
                units=finite(leg.get('units',0),'units')
                if units:
                    out.append({'symbol':row.get('instrument'),'side':'buy' if side=='long' else 'sell','units':abs(units),'entry':finite(leg.get('averagePrice'),'entry',positive=True),'unrealized_pnl':finite(leg.get('unrealizedPL',0),'unrealized_pnl'),'source':self.source,'timestamp':time.time(),'stop_loss':None,'risk_verified':False})
        return out
    async def quote(self,market,symbol):
        symbol=symbol_name(symbol).replace('/','_')
        p=await self._get('/accounts/'+self.account_id+'/pricing',{'instruments':symbol})
        rows=p.get('prices',[])
        if len(rows)!=1 or rows[0].get('instrument')!=symbol:raise BrokerError('Instrument unavailable',code='INSTRUMENT_UNAVAILABLE')
        if rows[0].get('status')!='tradeable':raise BrokerError('Instrument not tradeable',code='MARKET_CLOSED')
        row=rows[0]
        try:return validate_quote(row['bids'][0]['price'],row['asks'][0]['price'],row['time'],self.source,symbol,market)
        except (KeyError,IndexError):raise BrokerError('Provider quote incomplete') from None
    async def candles(self,market,symbol,timeframe='1m',count=300):
        if timeframe not in TIMEFRAMES:raise BrokerError('Unsupported timeframe')
        symbol=symbol_name(symbol).replace('/','_');granularity,duration=TIMEFRAMES[timeframe]
        p=await self._get('/instruments/'+symbol+'/candles',{'count':max(2,min(5000,int(count))),'granularity':granularity,'price':'M'})
        rows=[]
        for r in p.get('candles',[]):
            if r.get('complete'):
                m=r.get('mid',{});rows.append({'timestamp':timestamp(r['time']),'open':m.get('o'),'high':m.get('h'),'low':m.get('l'),'close':m.get('c'),'volume':r.get('volume'),'source':self.source})
        return validate_candles(rows,duration)
    async def instrument(self,symbol):
        symbol=symbol_name(symbol).replace('/','_')
        p=await self._get('/accounts/'+self.account_id+'/instruments',{'instruments':symbol})
        rows=p.get('instruments',[])
        if len(rows)!=1 or rows[0].get('name')!=symbol:raise BrokerError('Instrument specifications unavailable')
        row=rows[0];account=await self.account()
        return {'unit_size':1.0,'unit_step':10.0**-int(row.get('tradeUnitsPrecision',0)),'min_units':finite(row.get('minimumTradeSize'),'minimumTradeSize',positive=True),'max_units':finite(row.get('maximumOrderUnits'),'maximumOrderUnits',positive=True),'quote_currency':symbol.split('_')[-1],'account_currency':account['currency'],'margin_rate':finite(row.get('marginRate'),'marginRate',positive=True),'digits':int(row.get('displayPrecision',5)),'commission':row.get('commission'),'source':self.source,'timestamp':time.time()}
    async def preflight(self,order):
        spec=await self.instrument(order['symbol']);quote=await self.quote(order.get('market','forex'),order['symbol']);account=await self.account()
        size=finite(order.get('units',order.get('size')),'units',positive=True)
        same=spec['quote_currency']==account['currency']
        # Provider commission schedules can include minimum/unitsTraded. OANDA
        # financing, minimum commission and account-specific costs are not inferred.
        return {**spec,'costs_verified':False,'expected_cost':None,'margin_verified':same,'margin_required':size*quote['ask']*spec['margin_rate'] if same else None,'quote_to_account_rate':1.0 if same else None,'reason':'Account-specific commission/financing and transaction costs require verified schedule; execution blocked','timestamp':time.time()}
    async def execute(self,order,*,authorization_check=None):
        _execution_authorized(authorization_check)
        symbol,side,size,stop,take,client=_order(order);symbol=symbol.replace('/','_')
        quote=await self.quote(order.get('market','forex'),symbol)
        _execution_authorized(authorization_check)
        if time.time()-quote['timestamp']>15:raise BrokerError('Stale broker quote')
        spec=await self.instrument(symbol)
        _execution_authorized(authorization_check)
        if size<spec['min_units'] or size>spec['max_units'] or abs(size/spec['unit_step']-round(size/spec['unit_step']))>1e-7:raise BrokerError('OANDA quantity outside instrument limits')
        precision=spec['digits']
        if precision<0 or precision>12:raise BrokerError('Invalid provider price precision')
        if abs(stop-round(stop,precision))>1e-12 or abs(take-round(take,precision))>1e-12:raise BrokerError('Protective prices exceed instrument precision')
        if not ((side=='buy' and stop<quote['bid']<quote['ask']<take) or (side=='sell' and take<quote['bid']<quote['ask']<stop)):raise BrokerError('Stop/take prices invalid for current quote')
        slippage=finite(order.get('max_slippage_bps',20),'max_slippage_bps',nonnegative=True)
        if slippage>100:raise BrokerError('Adapter slippage exceeds hard limit')
        approved=finite(order.get('entry'),'approved entry',positive=True)
        raw_bound=approved*(1+slippage/10000 if side=='buy' else 1-slippage/10000)
        # Quantize towards the approved price, never expand the allowed range.
        scale=10**precision
        bound=(math.floor(raw_bound*scale) if side=='buy' else math.ceil(raw_bound*scale))/scale
        if (side=='buy' and quote['ask']>bound) or (side=='sell' and quote['bid']<bound):raise BrokerError('Current quote exceeds approved price bound')
        payload={'order':{'type':'MARKET','instrument':symbol,'units':str(size if side=='buy' else -size),'timeInForce':'FOK','positionFill':'DEFAULT','priceBound':format(bound,'.'+str(precision)+'f'),'clientExtensions':{'id':client},'stopLossOnFill':{'price':format(stop,'.'+str(precision)+'f'),'timeInForce':'GTC'},'takeProfitOnFill':{'price':format(take,'.'+str(precision)+'f'),'timeInForce':'GTC'}}}
        _execution_authorized(authorization_check)
        p=await self.http.request('POST',self.base+'/accounts/'+self.account_id+'/orders',safe=False,json=payload)
        if 'orderFillTransaction' in p:
            f=p['orderFillTransaction'];return {'status':'filled','broker_order_id':str(f.get('orderID',f.get('id'))),'client_id':client,'filled_units':abs(finite(f.get('units'),'units')),'filled_price':finite(f.get('price'),'price',positive=True),'timestamp':timestamp(f.get('time')),'source':self.source,'fees':None,'commission':finite(f['commission'],'commission') if f.get('commission') is not None else None,'realized_pnl':finite(f['pl'],'pl') if f.get('pl') is not None else None,'pnl_verified':False,'costs_verified':False}
        if 'orderRejectTransaction' in p or 'orderCancelTransaction' in p:return {'status':'rejected','client_id':client,'source':self.source,'timestamp':time.time()}
        raise ExecutionUnknown('No fill/reject confirmation returned; reconcile provider account')
    async def history(self):
        p=await self._get('/accounts/'+self.account_id+'/transactions',{'pageSize':1000})
        # OANDA returns pages as absolute official URLs. Do not follow arbitrary
        # external URLs from a provider response or expand beyond one bounded page.
        pages=p.get('pages',[])
        rows=[]
        if pages:
            url=pages[-1]
            prefix=self.base+'/accounts/'+self.account_id+'/transactions/'
            if not isinstance(url,str) or not url.startswith(prefix):raise BrokerError('Unexpected transaction page URL')
            p=await self.http.request('GET',url);rows=p.get('transactions',[])
        else:rows=p.get('transactions',[])
        out=[]
        for r in rows:
            if r.get('type')!='ORDER_FILL':continue
            units=finite(r.get('units'),'units');cid=r.get('clientOrderID') or r.get('clientExtensions',{}).get('id')
            if not cid:continue
            out.append({'client_id':cid,'broker_order_id':str(r.get('orderID',r.get('id'))),'status':'filled','symbol':r.get('instrument'),'side':'buy' if units>0 else 'sell','units':abs(units),'filled_units':abs(units),'timestamp':timestamp(r['time']),'filled_price':finite(r.get('price'),'price',positive=True),'event_id':str(r.get('id')),'account_id':self.account_id,'pnl_currency':None,'realized_pnl':finite(r['pl'],'pl') if 'pl' in r else None,'fees':None,'commission':finite(r['commission'],'commission') if 'commission' in r else None,'pnl_verified':False,'costs_verified':False,'source':self.source})
        return out

# The official SDK has process-global IPC state. An instance lock alone cannot
# protect it: a candidate connection can replace the terminal while an older
# adapter polls or shuts it down. Execute initialization AND the requested read
# atomically on the same dedicated native worker, with an explicit session owner.
_MT5_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vt-mt5-sdk")
_MT5_SESSIONS = weakref.WeakKeyDictionary()


async def _mt5_sdk_call(fn, *args, **kwargs):
    loop = asyncio.get_running_loop()
    # Shield the native operation: a UI cancellation must not cancel queued
    # cleanup or pretend to interrupt a running native IPC call.
    future = loop.run_in_executor(_MT5_EXECUTOR, partial(fn, *args, **kwargs))
    future.add_done_callback(lambda done: done.exception() if not done.cancelled() else None)
    return await asyncio.shield(future)


def _mt5_last_code(module):
    """Called only on the SDK worker. Never expose native free-form error text."""
    try:
        value = module.last_error()[0]
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    except Exception:
        return None


def _load_mt5_module():
    try:
        import MetaTrader5 as mt5
    except ModuleNotFoundError as exc:
        code = 'MT5_MODULE_MISSING' if exc.name == 'MetaTrader5' else 'MT5_NATIVE_LOAD_FAILED'
        raise BrokerError('Official MT5 module unavailable', code=code, diagnostic_stage='module', retryable=False) from None
    except (ImportError, OSError, RuntimeError):
        raise BrokerError('Official MT5 native module unavailable', code='MT5_NATIVE_LOAD_FAILED', diagnostic_stage='module', retryable=False) from None
    if struct.calcsize('P') != 8:
        raise BrokerError('MT5 requires x64 process', code='MT5_ARCHITECTURE_INVALID', diagnostic_stage='module', retryable=False)
    return mt5


async def mt5_sdk_diagnostics():
    """Actual native import inside this process; never initializes a terminal."""
    def probe():
        base = {'read_only': True, 'frozen': bool(getattr(sys, 'frozen', False)),
                'python_version': platform.python_version(), 'process_bits': struct.calcsize('P') * 8,
                'platform': platform.system()}
        try:
            module = _load_mt5_module()
            return {**base, 'native_loaded': True, 'sdk_version': str(getattr(module, '__version__', 'unknown'))[:64],
                    'code': None, 'terminal_connected': None,
                    'message': 'Native SDK imported in this backend; terminal authentication was not tested.'}
        except BrokerError as exc:
            return {**base, 'native_loaded': False, **exc.public()[1]}
    return await _mt5_sdk_call(probe)


def validate_mt5_terminal_path(value):
    """Accept a local, real Windows x64 terminal executable, never shell input."""
    if not isinstance(value, str) or not value.strip() or len(value) > 4096 or '\x00' in value:
        raise BrokerError('Invalid MT5 executable path', code='MT5_PATH_INVALID', diagnostic_stage='path', retryable=False)
    value = value.strip()
    path = Path(value)
    if value.startswith(('\\\\', '//')) or not path.is_absolute() or path.name.lower() != 'terminal64.exe':
        code = 'MT5_ARCHITECTURE_INVALID' if path.name.lower() == 'terminal.exe' else 'MT5_PATH_INVALID'
        raise BrokerError('Invalid MT5 executable selection', code=code, diagnostic_stage='path', retryable=False)
    try:
        path = path.resolve(strict=True)
        if not path.is_file():
            raise BrokerError('MT5 executable is not a file', code='MT5_PATH_INVALID', diagnostic_stage='path', retryable=False)
        with path.open('rb') as handle:
            header = handle.read(64)
            if len(header) != 64 or header[:2] != b'MZ':
                raise BrokerError('MT5 executable is not a PE file', code='MT5_PATH_INVALID', diagnostic_stage='path', retryable=False)
            offset = int.from_bytes(header[60:64], 'little')
            if offset < 64 or offset > 16 * 1024 * 1024:
                raise BrokerError('MT5 executable has an invalid PE header', code='MT5_PATH_INVALID', diagnostic_stage='path', retryable=False)
            handle.seek(offset)
            pe = handle.read(6)
            if pe[:4] != b'PE\0\0':
                raise BrokerError('MT5 executable has no PE header', code='MT5_PATH_INVALID', diagnostic_stage='path', retryable=False)
            if pe[4:6] != b'\x64\x86':
                raise BrokerError('MT5 executable is not x64', code='MT5_ARCHITECTURE_INVALID', diagnostic_stage='path', retryable=False)
    except FileNotFoundError:
        raise BrokerError('MT5 executable missing', code='MT5_TERMINAL_MISSING', diagnostic_stage='path', retryable=False) from None
    except OSError:
        raise BrokerError('MT5 executable unreadable', code='MT5_PATH_INVALID', diagnostic_stage='path', retryable=False) from None
    return str(path)


_CLOCK_UNSET = object()


class MT5Broker:
    """Official local MT5 integration with one process-global native session.

    Replacement is deliberate. A retired adapter can neither reinitialize nor
    shut down a newer session. Credentials stay in the encrypted broker layer.
    Read reconnection is bounded; transaction submissions are never retried.
    """
    source = 'metatrader5-terminal'

    def __init__(self, login=None, password=None, server=None, path=None, market_timestamp_basis=_CLOCK_UNSET, *, module=None, time_policy=_CLOCK_UNSET, history_time_policy='utc'):
        try:
            clock = MT5MarketClock('utc' if market_timestamp_basis is _CLOCK_UNSET else market_timestamp_basis)
            if time_policy is not _CLOCK_UNSET:
                selected = MT5MarketClock.from_setting(time_policy)
                if market_timestamp_basis is not _CLOCK_UNSET and selected != clock:
                    raise BrokerError('Conflicting market clock settings', code='MT5_CLOCK_POLICY_CONFLICT')
                clock = selected
            history = validate_policy(history_time_policy)
        except (MT5TimeError, ClockPolicyError):
            raise BrokerError('Invalid market timestamp interpretation', code='MT5_CLOCK_POLICY_INVALID', retryable=False) from None
        self._clock_policies = (clock, history)
        self.login = login
        self._password = password
        self.server = server
        self.path = path or None
        self._module = module
        self._injected_module = module is not None
        self._lock = asyncio.Lock()
        self._ready = False
        self._closed = False
        self._replaced = False
        self._account_identity = None
        self._selection = 'explicit' if path else 'sdk_auto_attach'
        self._last_sdk_code = None
        self._retry_at = 0.0
        self._initializations = 0
        self._last_failure = None
        self._inflight = None

    @property
    def _market_clock(self):
        return self._clock_policies[0]

    @property
    def market_timestamp_basis(self):
        return self._market_clock.basis

    @property
    def time_policy(self):
        return self._market_clock.setting

    @property
    def history_time_policy(self):
        return self._clock_policies[1]

    def set_time_policies(self, market, history='utc'):
        # Runtime owns authorization, serialization and open-position guards.
        # Assign the immutable pair once; readers snapshot it before awaiting.
        try:
            pair = (MT5MarketClock.from_setting(market), validate_policy(history))
        except (MT5TimeError, ClockPolicyError):
            raise BrokerError('Invalid market timestamp interpretation', code='MT5_CLOCK_POLICY_INVALID', retryable=False) from None
        self._clock_policies = pair

    def _market_time(self, raw, clock=None):
        clock = clock or self._market_clock
        try:
            stamp = clock.normalize(raw)
            metadata = clock.metadata(raw, stamp)
            return stamp, {**metadata, 'raw_provider_timestamp':metadata['provider_timestamp_raw'],
                           'requested_timestamp_policy':clock.setting}
        except MT5TimeError as exc:
            error = BrokerError('Invalid MT5 market timestamp', validation_reason=exc.reason,
                                validation_field='timestamp')
            error.clock_context = {'timestamp_basis': clock.basis, 'timestamp_policy': clock.policy}
            raise error from None

    def _worker_module(self):
        if self._module is None:
            self._module = _load_mt5_module()
        return self._module

    def _worker_failure(self, code, stage, *, retryable=False, retry_after=None):
        self._last_sdk_code = _mt5_last_code(self._module)
        if self._last_sdk_code == -6:
            code = 'MT5_AUTHENTICATION_FAILED'
            stage = 'authentication'
            retryable = False
        elif self._last_sdk_code in (-10000, -10001, -10002, -10003, -10004, -10005):
            code = 'MT5_SDK_COMMUNICATION_FAILED'
            retryable = True
            # The next idempotent read may reconnect, once, after a cooldown.
            # The worker serializes that reinitialization with all other calls.
            self._ready = False
            self._retry_at = time.monotonic() + 1.0
            retry_after = 1.0
        error = BrokerError('MT5 ' + stage + ' failed', code=code,
                            sdk_code=self._last_sdk_code, diagnostic_stage=stage,
                            retryable=retryable, retry_after=retry_after)
        self._last_failure = error
        return error

    def _worker_initialize(self, module):
        if self._closed:
            raise BrokerError('MT5 adapter closed', code='MT5_CONNECTION_CLOSED', diagnostic_stage='session', retryable=False)
        state = _MT5_SESSIONS.get(module)
        owner = state() if state is not None else None
        if self._replaced or (self._ready and owner is not self):
            self._ready = False
            raise BrokerError('MT5 session replaced', code='MT5_SESSION_REPLACED', diagnostic_stage='session', retryable=False)
        if self._ready:
            return
        if time.monotonic() < self._retry_at:
            error = self._last_failure
            raise BrokerError('MT5 reconnect cooldown', code=error.code if error else 'MT5_SDK_COMMUNICATION_FAILED',
                              sdk_code=self._last_sdk_code, diagnostic_stage=error.diagnostic_stage if error else 'session',
                              retryable=error.retryable if error else True, retry_after=self._retry_at-time.monotonic())
        options = {'timeout': 10000}
        if self.login is not None:
            try:
                if isinstance(self.login, bool) or int(self.login) <= 0:
                    raise ValueError()
                options['login'] = int(self.login)
            except (ValueError, TypeError, OverflowError):
                raise BrokerError('MT5 login must be a positive integer', code='MT5_AUTHENTICATION_FAILED', diagnostic_stage='authentication', retryable=False) from None
        if self._password:
            options['password'] = self._password
        if self.server:
            options['server'] = self.server
        if self.path:
            self.path = validate_mt5_terminal_path(self.path)
        elif not self._injected_module and os.name == 'nt':
            from .services import mt5_availability
            paths = mt5_availability()['terminal_paths']
            if len(paths) > 1:
                raise BrokerError('Explicit MT5 installation required', code='MT5_TERMINAL_AMBIGUOUS', diagnostic_stage='path', retryable=False)
            if len(paths) == 1:
                self.path = validate_mt5_terminal_path(paths[0])
                self._selection = 'single_installation'
        # initialize can replace IPC state even when it fails. Invalidate the
        # previous owner first, so it cannot unknowingly poll another account.
        if owner is not None and owner is not self:
            owner._ready = False
            owner._replaced = True
        _MT5_SESSIONS[module] = weakref.ref(self)
        try:
            self._initializations += 1
            ok = module.initialize(*([self.path] if self.path else []), **options)
        except Exception:
            self._retry_at = time.monotonic() + 1.0
            raise self._worker_failure('MT5_INITIALIZATION_FAILED', 'initialize', retryable=True, retry_after=1.0) from None
        if not ok:
            self._retry_at = time.monotonic() + 1.0
            raise self._worker_failure('MT5_INITIALIZATION_FAILED', 'initialize', retryable=True, retry_after=1.0)
        self._ready = True
        self._retry_at = 0.0
        self._last_failure = None

    def _worker_call(self, name, args, kwargs, authorization_check=None):
        module = self._worker_module()
        self._worker_initialize(module)
        # The terminal normally reconnects itself. Do not repeatedly shut down
        # or reinitialize a valid IPC session because the broker is offline.
        terminal_fn = getattr(module, 'terminal_info', None)
        if callable(terminal_fn):
            try:
                terminal = terminal_fn()
            except Exception:
                raise self._worker_failure('MT5_SDK_COMMUNICATION_FAILED', 'terminal', retryable=True) from None
            if terminal is None:
                raise self._worker_failure('MT5_SDK_COMMUNICATION_FAILED', 'terminal', retryable=True)
            if getattr(terminal, 'connected', None) is False:
                raise BrokerError('MT5 terminal disconnected', code='MT5_TERMINAL_DISCONNECTED',
                                  sdk_code=_mt5_last_code(module), diagnostic_stage='terminal', retryable=True, retry_after=2.0)
        fn = getattr(module, name, None)
        if not callable(fn):
            raise BrokerError('MT5 SDK function unavailable', code='MT5_NATIVE_LOAD_FAILED', diagnostic_stage='module', retryable=False)
        # Account selection can change in the terminal UI independently of this
        # adapter. Validate on the same worker around each observation: a prior
        # account poll does not authorize reading another account's positions.
        if name != 'account_info':
            self._worker_check_identity(module)
        if name == 'order_send':
            # Queue time and native initialization may outlive an ephemeral
            # grant. Recheck on this owning worker immediately before the send.
            _execution_authorized(authorization_check)
        try:
            result = fn(*args, **kwargs)
        except Exception:
            raise self._worker_failure('MT5_SDK_COMMUNICATION_FAILED', 'sdk_call', retryable=name != 'order_send') from None
        failure_codes = {'account_info': 'MT5_ACCOUNT_UNAVAILABLE', 'positions_get': 'MT5_POSITIONS_UNAVAILABLE',
                         'history_deals_get': 'MT5_HISTORY_UNAVAILABLE', 'symbols_get': 'MT5_SYMBOLS_UNAVAILABLE',
                         'symbol_info_tick': 'MT5_MARKET_DATA_UNAVAILABLE'}
        if result is None and name in failure_codes:
            raise self._worker_failure(failure_codes[name], name, retryable=True)
        self._worker_check_identity(module, result if name == 'account_info' else None)
        return result

    def _worker_check_identity(self, module, account=None):
        if account is None:
            try:
                account = module.account_info()
            except Exception:
                raise self._worker_failure('MT5_ACCOUNT_UNAVAILABLE', 'account_info', retryable=True) from None
        if account is None or getattr(account, 'login', None) is None:
            raise self._worker_failure('MT5_ACCOUNT_UNAVAILABLE', 'account_info', retryable=True)
        identity = (str(account.login), str(getattr(account, 'server', '')))
        if (self.login is not None and identity[0] != str(int(self.login))) or (self.server and identity[1].casefold() != str(self.server).casefold()):
            raise BrokerError('MT5 account identity mismatch', code='MT5_ACCOUNT_MISMATCH', diagnostic_stage='account_info', retryable=False)
        if self._account_identity is not None and identity != self._account_identity:
            raise BrokerError('MT5 account changed', code='MT5_ACCOUNT_CHANGED', diagnostic_stage='account_info', retryable=False)
        self._account_identity = identity

    async def _call(self, name, *args, authorization_check=None, **kwargs):
        async with self._lock:
            if self._inflight is not None and not self._inflight.done():
                raise BrokerError('MT5 previous native request is still running', code='MT5_SDK_COMMUNICATION_FAILED',
                                  diagnostic_stage='sdk_call', retryable=True, retry_after=2.0)
            task = asyncio.create_task(_mt5_sdk_call(self._worker_call, name, args, kwargs, authorization_check))
            task.add_done_callback(lambda done: done.exception() if not done.cancelled() else None)
            self._inflight = task
            try:
                return await asyncio.wait_for(asyncio.shield(task), timeout=20)
            except asyncio.TimeoutError:
                raise BrokerError('MT5 native request timed out', code='MT5_SDK_COMMUNICATION_FAILED',
                                  diagnostic_stage='sdk_call', retryable=True, retry_after=2.0) from None

    def _worker_close(self):
        self._closed = True
        module = self._module
        state = _MT5_SESSIONS.get(module) if module is not None else None
        owner = state() if state is not None else None
        if owner is self:
            try:
                shutdown = getattr(module, 'shutdown', None)
                if callable(shutdown):
                    shutdown()
            finally:
                _MT5_SESSIONS.pop(module, None)
        self._ready = False
        self._password = None

    async def close(self):
        async with self._lock:
            try:
                await asyncio.wait_for(_mt5_sdk_call(self._worker_close), timeout=20)
            except Exception:
                # Credentials are forgotten even if the native process stalled.
                self._ready = False
                self._password = None
                self._closed = True

    async def diagnostics(self):
        """Authenticated callers get safe read-only probes, never account IDs."""
        result = {'provider': 'mt5', 'read_only': True, 'source': self.source,
                  'market_timestamp_basis': self.market_timestamp_basis,
                  'market_timestamp_policy': self._market_clock.policy,
                  'history_timestamp_basis': 'sdk_utc_unmodified' if self.history_time_policy=='utc' else 'hfm_server_eu_explicit',
                  'market_time_setting': self.time_policy, 'history_time_setting': self.history_time_policy,
                  'frozen': bool(getattr(sys, 'frozen', False)), 'process_bits': struct.calcsize('P') * 8,
                  'terminal_selection': self._selection, 'checks': [], 'status': 'connected'}
        operations = [('account', self.account), ('positions', self.positions),
                      ('history', self.history), ('instruments', self.instruments)]
        for name, operation in operations:
            try:
                data = await operation()
                check = {'name': name, 'status': 'passed'}
                if isinstance(data, list):
                    check['count'] = len(data)
                result['checks'].append(check)
            except BrokerError as exc:
                result['checks'].append({'name': name, 'status': 'failed', **exc.public()[1]})
                result['status'] = 'failed'
                # Missing authentication/session/native libraries cannot be
                # repaired by hammering three more terminal calls.
                if exc.code not in ('MT5_HISTORY_UNAVAILABLE', 'MT5_SYMBOLS_UNAVAILABLE', 'MT5_POSITIONS_UNAVAILABLE'):
                    break
        result['terminal_selection'] = self._selection
        result['sdk_version'] = str(getattr(self._module, '__version__', 'unknown'))[:64]
        result['initialization_count'] = self._initializations
        result['sdk_code'] = self._last_sdk_code
        return result

    async def account(self):
        a=await self._call('account_info')
        # Numeric logins are not globally unique across MT5 broker servers.
        # Bind the official SDK account identity without exposing server names.
        scope=hashlib.sha256(json.dumps([self.source,str(a.login),a.currency,str(getattr(a,'server',''))],separators=(',',':')).encode()).hexdigest()
        return {'account_id':str(a.login),'account_scope':scope,'currency':a.currency,'balance':finite(a.balance,'balance'),'equity':finite(a.equity,'equity'),'available_margin':finite(a.margin_free,'available_margin'),'free_margin':finite(a.margin_free,'free_margin'),'margin_used':finite(a.margin,'margin_used',nonnegative=True),'unrealized_pnl':finite(a.profit,'profit'),'unrealized_pnl_verified':True,'source':self.source,'timestamp':time.time(),'positions_verified':False,'open_risk_amount':None}
    async def positions(self):
        rows=await self._call('positions_get')
        if rows is None:raise BrokerError('MT5 positions unavailable')
        return [{'broker_position_id':str(r.ticket),'symbol':r.symbol,'side':'buy' if r.type==0 else 'sell','units':finite(r.volume,'volume',positive=True),'entry':finite(r.price_open,'entry',positive=True),'stop_loss':finite(r.sl,'stop_loss',nonnegative=True) or None,'take_profit':finite(r.tp,'take_profit',nonnegative=True) or None,'unrealized_pnl':finite(r.profit,'profit'),'swap':finite(r.swap,'swap'),'source':self.source,'timestamp':time.time()} for r in rows]
    async def instruments(self):
        rows=await self._call('symbols_get')
        if rows is None:raise BrokerError('MT5 symbols unavailable',code='TERMINAL_UNAVAILABLE')
        return [{'symbol':r.name,'name':r.name,'description':getattr(r,'description',''),
                 'base_currency':getattr(r,'currency_base',''),'quote_currency':getattr(r,'currency_profit',''),
                 'path':getattr(r,'path',''),
                 'trade_mode':getattr(r,'trade_mode',None) if type(getattr(r,'trade_mode',None)) is int and 0<=r.trade_mode<=4 else None,
                 'calculation_mode':getattr(r,'trade_calc_mode',None) if isinstance(getattr(r,'trade_calc_mode',None),int) and not isinstance(getattr(r,'trade_calc_mode',None),bool) else None,
                 'source':self.source} for r in rows if isinstance(getattr(r,'name',None),str)][:5000]
    async def resolve_symbol(self,symbol):
        requested=symbol_name(symbol)
        info=await self._call('symbol_info',requested)
        if info is not None:return requested
        compact=re.sub(r'[/_\-]','',requested).upper()
        rows=await self.instruments()
        exact=[r['symbol'] for r in rows if r['symbol'].upper()==compact]
        if len(exact)==1:return exact[0]
        candidates=[r['symbol'] for r in rows if r['symbol'].upper().startswith(compact)]
        if len(candidates)==1:return candidates[0]
        raise BrokerError('MT5 symbol resolution failed',code='AMBIGUOUS_SYMBOL' if candidates else 'INSTRUMENT_UNAVAILABLE')

    async def _selected_tick(self, symbol, policy):
        """Bounded idempotent read after Market Watch subscription.

        symbol_select does not guarantee the first tick has arrived. Retry only
        absent or exact-zero native event clocks; malformed, stale or future
        observations still go through the normal strict validators once.
        """
        last_error = None
        for attempt in range(3):
            try:
                tick = await self._call('symbol_info_tick', symbol)
            except BrokerError as exc:
                if exc.code != 'MT5_MARKET_DATA_UNAVAILABLE':
                    raise
                last_error, tick = exc, None
            seconds, millis = getattr(tick, 'time', None), getattr(tick, 'time_msc', 0)
            zero = lambda value: isinstance(value, Real) and not isinstance(value, bool) and value == 0
            empty = tick is not None and zero(seconds) and zero(millis)
            context = {'sdk_tick_time': seconds, 'sdk_tick_time_msc': getattr(tick, 'time_msc', None),
                       'tick_observed_at': time.time(), 'tick_state': 'missing' if tick is None else 'empty' if empty else 'received',
                       'tick_read_attempts': attempt+1}
            if tick is not None and not empty:
                return tick, context
            if attempt < 2:
                await asyncio.sleep((.1, .25)[attempt])
        error = BrokerError('MT5 symbol has no observed event clock', code='MT5_MARKET_DATA_UNAVAILABLE',
                            diagnostic_stage='symbol_info_tick', sdk_code=last_error.sdk_code if last_error else None,
                            retryable=True, retry_after=2)
        error.tick_context = context
        error.clock_context = {'timestamp_basis': policy.basis, 'timestamp_policy': policy.policy}
        raise error

    @staticmethod
    def _tick_time(tick):
        # Only an actual numeric zero (or an absent legacy SDK attribute) means
        # use the seconds field. Falsy malformed values are not fallback signals.
        millis = getattr(tick, 'time_msc', 0)
        if isinstance(millis, bool) or not isinstance(millis, Real):
            raise BrokerError('Invalid native millisecond field', validation_reason='number_invalid', validation_field='timestamp')
        millis = finite(millis, 'timestamp', nonnegative=True)
        return millis/1000 if millis > 0 else tick.time

    async def quote_snapshot(self,market,symbol):
        """Display-only last observation. Never substitutes for quote()/execution."""
        requested=symbol
        policy=self._market_clock
        symbol=await self.resolve_symbol(symbol)
        if not await self._call('symbol_select',symbol,True):raise BrokerError('MT5 symbol unavailable')
        tick,tick_context=await self._selected_tick(symbol,policy)
        clock=None
        try:
            raw=self._tick_time(tick)
            stamp,clock=self._market_time(raw,policy);stamp=timestamp(stamp);observed=time.time()
            bid=finite(tick.bid,'bid',positive=True);ask=finite(tick.ask,'ask',positive=True)
            if ask<bid:raise BrokerError('Crossed provider quote',validation_reason='quote_crossed')
        except BrokerError as exc:
            exc.diagnostic_stage='quote_validation'
            exc.tick_context=tick_context
            if clock is not None:exc.clock_context=clock
            raise
        except (AttributeError,TypeError,ValueError):
            raise BrokerError('Invalid MT5 tick fields',validation_reason='quote_shape_invalid') from None
        age=observed-stamp
        return {'market':market,'symbol':requested,'provider_symbol':symbol,'bid':bid,'ask':ask,
                'price':(bid+ask)/2,'timestamp':stamp,'raw_provider_timestamp':raw,'observed_at':observed,
                **clock,'quote_age_seconds':age,'timestamp_verified':True,
                'source':self.source,'executable':False,'display_only':True,
                'observation_state':'last_known' if age>15 else 'provider_observation',
                'data_kind':'historical_quote' if age>15 else 'market_observation',
                'session_state':'unknown','terminal_connected':True,
                'message':'Last known broker quote, not a live executable price. Session closure is not inferred from age.' if age>15 else 'Display observation only; execution must request a fresh validated quote.'}

    async def quote(self,market,symbol):
        requested=symbol
        policy=self._market_clock
        symbol=await self.resolve_symbol(symbol)
        if not await self._call('symbol_select',symbol,True):raise BrokerError('MT5 symbol unavailable')
        r,tick_context=await self._selected_tick(symbol,policy)
        clock = None
        try:
            raw=self._tick_time(r)
            when, clock = self._market_time(raw,policy)
            return validate_quote(r.bid,r.ask,when,self.source,requested,market,provider_symbol=symbol,**clock)
        except BrokerError as exc:
            exc.diagnostic_stage='quote_validation'
            exc.tick_context=tick_context
            if clock is not None:exc.clock_context=clock
            raise
        except (KeyError,IndexError,TypeError,ValueError,AttributeError):
            error=BrokerError('Invalid MT5 tick fields',validation_reason='quote_shape_invalid',diagnostic_stage='quote_validation')
            error.tick_context=tick_context
            raise error from None
    async def candles(self,market,symbol,timeframe='1m',count=300,*,include_forming=False):
        policy=self._market_clock
        if timeframe not in TIMEFRAMES:raise BrokerError('Unsupported timeframe')
        symbol=await self.resolve_symbol(symbol)
        if not await self._call('symbol_select',symbol,True):raise BrokerError('MT5 symbol unavailable',code='INSTRUMENT_UNAVAILABLE')
        # Ensure module initialized before accessing TIMEFRAME constants.
        await self.account()
        gran,duration=TIMEFRAMES[timeframe];constant=getattr(self._module,'TIMEFRAME_'+({'D':'D1','W':'W1','M':'MN1'}.get(gran,gran)),None)
        if constant is None:raise BrokerError('MT5 timeframe unavailable')
        for attempt in range(3):
            rows=await self._call('copy_rates_from_pos',symbol,constant,0 if include_forming else 1,max(2,min(5000,int(count))))
            if rows is not None and len(rows):break
            if attempt<2:await asyncio.sleep(.25*2**attempt)
        if rows is None or len(rows)==0:raise BrokerError('MT5 candles unavailable',code='CANDLES_UNAVAILABLE')
        clock = None
        try:
            candles=[];provenance={}
            for r in rows:
                when, clock = self._market_time(r['time'],policy)
                closes, _ = self._market_time(next_bar_time(r['time'],timeframe,duration),policy)
                candles.append({'timestamp':when,'close_timestamp':closes,'open':r['open'],'high':r['high'],'low':r['low'],'close':r['close'],'volume':r['tick_volume'],'source':self.source})
                provenance[when]=clock
            try:
                checked=validate_candles(candles,duration,include_forming=include_forming)
            except BrokerError as exc:
                # Timestamp errors identify the actual failing candle rather
                # than incorrectly attaching the final row's clock metadata.
                stamp=exc.provider_timestamp
                if stamp in provenance:exc.clock_context=provenance[stamp]
                raise
            return [{**row,**provenance[row['timestamp']],'volume_kind':'tick_volume'} for row in checked]
        except BrokerError as exc:
            exc.diagnostic_stage='candle_validation'
            raise
        except (KeyError,IndexError,TypeError,ValueError,AttributeError):
            raise BrokerError('Invalid MT5 candle fields',validation_reason='candle_shape_invalid',validation_field='candles',diagnostic_stage='candle_validation') from None
    async def depth(self,symbol):
        """Read a bounded native book snapshot; never manufacture order liquidity."""
        symbol=await self.resolve_symbol(symbol)
        if not callable(getattr(self._module,'market_book_add',None)):
            raise BrokerError('Native order book API unavailable',code='INSTRUMENT_UNAVAILABLE')
        subscribed=await self._call('market_book_add',symbol)
        if not subscribed:
            raise BrokerError('Broker does not provide depth for this instrument',code='INSTRUMENT_UNAVAILABLE')
        try:
            book=await self._call('market_book_get',symbol)
            if not book:raise BrokerError('No broker order book levels',code='MT5_MARKET_DATA_UNAVAILABLE')
            levels=[]
            for row in book[:200]:
                kind=int(row.type)
                volume=getattr(row,'volume_dbl',None)
                if volume is None:volume=getattr(row,'volume',None)
                levels.append({'side':'ask' if kind in (1,3) else 'bid' if kind in (2,4) else 'unknown',
                               'type':kind,'price':finite(row.price,'book price',nonnegative=True),
                               'volume':finite(volume,'book volume',nonnegative=True)})
            return {'symbol':symbol,'levels':levels,'source':self.source,'observed_at':time.time(),
                    'timestamp':None,'timestamp_verified':False,'executable':False}
        finally:
            await self._call('market_book_release',symbol)

    async def instrument(self,symbol):
        symbol=await self.resolve_symbol(symbol);r=await self._call('symbol_info',symbol);account=await self.account()
        if r is None:raise BrokerError('MT5 instrument unavailable')
        return {'provider_symbol':symbol,'unit_size':finite(r.trade_contract_size,'contract_size',positive=True),'unit_step':finite(r.volume_step,'volume_step',positive=True),'min_units':finite(r.volume_min,'volume_min',positive=True),'max_units':finite(r.volume_max,'volume_max',positive=True),'quote_currency':r.currency_profit,'account_currency':account['currency'],'digits':int(r.digits),'point':finite(r.point,'point',positive=True),'execution_mode':getattr(r,'trade_exemode',None),'filling_mode':getattr(r,'filling_mode',None),'source':self.source,'timestamp':time.time()}
    async def preflight(self,order):
        spec=await self.instrument(order['symbol']);quote=await self.quote(order.get('market','forex'),order['symbol']);size=finite(order.get('units',order.get('size')),'units',positive=True)
        if order.get('side') not in ('buy','sell'):raise BrokerError('Side must be buy or sell')
        margin=await self._call('order_calc_margin',0 if order['side']=='buy' else 1,spec['provider_symbol'],size,quote['ask'] if order['side']=='buy' else quote['bid'])
        same=spec['quote_currency']==spec['account_currency']
        economics={'spread_quote':quote['ask']-quote['bid'],
                   'spread_cost_account':None,
                   'commission_verified':False,'commission_account':None,'financing_verified':False,
                   'gross_stop_loss_account':None,'gross_target_profit_account':None,
                   'profit_calculation_source':None}
        # The official SDK calculates PnL in account currency for the selected
        # contract. This is a read, not order_check/order_send, and does not
        # establish commission, financing or an execution guarantee.
        if callable(getattr(self._module,'order_calc_profit',None)):
            entry=quote['ask'] if order['side']=='buy' else quote['bid']
            spread=await self._call('order_calc_profit',0 if order['side']=='buy' else 1,spec['provider_symbol'],size,entry,quote['bid'] if order['side']=='buy' else quote['ask'])
            if spread is not None:
                economics['spread_cost_account']=-finite(spread,'SDK spread cost')
            for field,key,sign in (('stop_loss','gross_stop_loss_account',-1),('take_profit','gross_target_profit_account',1)):
                if order.get(field) is None:continue
                value=await self._call('order_calc_profit',0 if order['side']=='buy' else 1,spec['provider_symbol'],size,entry,finite(order[field],field,positive=True))
                if value is not None:
                    economics[key]=sign*finite(value,'SDK account-currency profit')
                    economics['profit_calculation_source']='MetaTrader5.order_calc_profit'
        return {**spec,**economics,'costs_verified':False,'expected_cost':None,'margin_verified':margin is not None,'margin_required':finite(margin,'margin_required',nonnegative=True) if margin is not None else None,'quote_to_account_rate':1.0 if same else None,'reason':'Native contract, margin and gross PnL calculations exclude account-specific commission/financing; verified total transaction cost is unavailable','timestamp':time.time()}
    async def execute(self,order,*,authorization_check=None):
        _execution_authorized(authorization_check)
        symbol,side,size,stop,take,client=_order(order)
        if len(client)>31:raise BrokerError('MT5 client identity must fit 31-character terminal comment')
        spec=await self.instrument(symbol)
        _execution_authorized(authorization_check)
        quote=await self.quote(order.get('market','forex'),symbol)
        _execution_authorized(authorization_check)
        if order.get('provider_symbol') and order['provider_symbol']!=spec['provider_symbol']:raise BrokerError('Instrument mapping changed after approval')
        if time.time()-quote['timestamp']>15:raise BrokerError('Stale broker quote')
        if size<spec['min_units'] or size>spec['max_units'] or abs(size/spec['unit_step']-round(size/spec['unit_step']))>1e-7:raise BrokerError('MT5 volume outside instrument limits')
        # Market/exchange execution may ignore deviation. A broker-enforceable
        # approved price bound cannot be guaranteed through this terminal path.
        if spec['execution_mode'] not in (0,1):raise BrokerError('MT5 execution mode cannot enforce approved price deviation')
        slippage=finite(order.get('max_slippage_bps',20),'max_slippage_bps',nonnegative=True)
        if slippage>100:raise BrokerError('Adapter slippage exceeds hard limit')
        approved=finite(order.get('entry'),'approved entry',positive=True)
        price=quote['ask'] if side=='buy' else quote['bid']
        bound=approved*(1+slippage/10000 if side=='buy' else 1-slippage/10000)
        remaining=(bound-price) if side=='buy' else (price-bound)
        if remaining<0:raise BrokerError('MT5 quote exceeds approved price bound')
        deviation=min(10,max(0,math.floor(remaining/spec['point'])))
        if abs(stop-round(stop,spec['digits']))>1e-12 or abs(take-round(take,spec['digits']))>1e-12:raise BrokerError('Protective prices exceed instrument precision')
        if not ((side=='buy' and stop<quote['bid']<quote['ask']<take) or (side=='sell' and take<quote['bid']<quote['ask']<stop)):raise BrokerError('Invalid MT5 protective prices')
        mt5=self._module
        request={'action':getattr(mt5,'TRADE_ACTION_DEAL',1),'symbol':spec['provider_symbol'],'volume':size,'type':getattr(mt5,'ORDER_TYPE_BUY',0) if side=='buy' else getattr(mt5,'ORDER_TYPE_SELL',1),'price':quote['ask'] if side=='buy' else quote['bid'],'sl':round(stop,spec['digits']),'tp':round(take,spec['digits']),'deviation':deviation,'type_time':getattr(mt5,'ORDER_TIME_GTC',0),'comment':client[:31]}
        # No automatic retry and no fallback to unprotected orders.
        _execution_authorized(authorization_check)
        try:result=await self._call('order_send',request,authorization_check=authorization_check)
        except BrokerError:raise ExecutionUnknown('MT5 submission failed ambiguously; reconcile terminal history') from None
        if result is None:raise ExecutionUnknown('MT5 returned no submission result; reconciliation required')
        code=result.retcode
        if code==getattr(mt5,'TRADE_RETCODE_DONE',10009):return {'status':'filled','broker_order_id':str(result.order),'client_id':client,'filled_units':finite(result.volume,'volume',positive=True),'filled_price':finite(result.price,'price',positive=True),'timestamp':time.time(),'source':self.source}
        if code in (getattr(mt5,'TRADE_RETCODE_PLACED',10008),getattr(mt5,'TRADE_RETCODE_DONE_PARTIAL',10010)):return {'status':'submitted','broker_order_id':str(result.order),'client_id':client,'timestamp':time.time(),'source':self.source}
        if code in (10012,10031):raise ExecutionUnknown('MT5 timeout/connection result; reconcile before retry')
        return {'status':'rejected','broker_order_id':str(getattr(result,'order','')),'client_id':client,'provider_code':int(code),'timestamp':time.time(),'source':self.source}
    async def history(self):
        history_policy=self.history_time_policy
        end=datetime.now(timezone.utc);start=datetime.fromtimestamp(time.time()-30*86400,timezone.utc)
        query_start=datetime.fromtimestamp(to_provider(start.timestamp(),history_policy),timezone.utc)
        query_end=datetime.fromtimestamp(to_provider(end.timestamp(),history_policy),timezone.utc)
        rows=await self._call('history_deals_get',query_start,query_end)
        if rows is None:raise BrokerError('MT5 history unavailable')
        # Read the account through the same identity guard. Account-level
        # currency and identifier are never inferred from a symbol suffix.
        account=await self.account()
        out=[]
        for r in rows:
            # MetaTrader DEAL_TYPE values. Deposits/withdrawals (BALANCE),
            # credit, bonus and corrections are cash/account adjustments, not
            # invented trading profit. Preserve them as explicit non-PnL events.
            trade=r.type in (0,1)
            cash=r.type in (2,3,5,6)
            charge=r.type in (4,7,8,9,10,11,12,15,16,17)
            raw_stamp=r.time_msc/1000 if getattr(r,'time_msc',0) else r.time
            stamp=timestamp(to_utc(raw_stamp,history_policy))
            event={'event_id':str(r.ticket),'broker_order_id':str(r.order),'client_id':str(r.comment),
                   'account_id':account['account_id'],'currency':account['currency'],'pnl_currency':account['currency'],
                   'timestamp':stamp,'raw_provider_timestamp':float(raw_stamp),'history_timestamp_policy':history_policy,'source':self.source,'deal_type':int(r.type),'history_window_start':start.timestamp(),
                   'history_window_end':end.timestamp(),'scope':'reported MT5 deal cash effects within trailing 30 days'}
            if cash:
                event.update(event_type='account_adjustment',amount=finite(r.profit,'account adjustment'),pnl_excluded=True)
            else:
                event.update(event_type='deal' if trade else 'account_charge' if charge else 'unclassified_deal',
                             realized_pnl=finite(r.profit,'profit'),commission=finite(r.commission,'commission'),
                             swap=finite(r.swap,'swap'),pnl_verified=True,costs_verified=False,net_pnl_verified=False)
                fee=getattr(r,'fee',None)
                if fee is not None and (trade or charge):
                    event['fee']=finite(fee,'fee')
                    event['realized_net_pnl']=math.fsum((event['realized_pnl'],event['commission'],event['swap'],event['fee']))
                    finite(event['realized_net_pnl'],'realized net cash effect')
                    event['net_pnl_verified']=True
                    event['costs_verified']=True
                    event['pnl_basis']='Actual signed profit + commission + swap + fee reported for this deal; separate charges are separate events'
            if trade:
                event.update(status='filled',symbol=r.symbol,side='buy' if r.type==0 else 'sell',
                             units=finite(r.volume,'volume',positive=True),filled_units=finite(r.volume,'volume',positive=True),
                             filled_price=finite(r.price,'price',positive=True),position_id=str(getattr(r,'position_id','')),
                             deal_entry=getattr(r,'entry',None))
            out.append(event)
        return out

class SolanaReadOnly:
    """Public RPC account observation only; never accepts private key material."""
    def __init__(self,rpc_url='https://api.mainnet-beta.solana.com',*,transport=None):
        if not isinstance(rpc_url,str) or not rpc_url.startswith('https://'):raise BrokerError('HTTPS Solana RPC required')
        self.rpc_url=rpc_url;self.http=HTTPReader(transport=transport)
    async def _rpc(self,method,params):
        p=await self.http.request('POST',self.rpc_url,json={'jsonrpc':'2.0','id':1,'method':method,'params':params})
        if 'error' in p or 'result' not in p:raise BrokerError('Solana RPC observation unavailable')
        return p['result']
    async def account(self,public_key):
        if not isinstance(public_key,str) or not BASE58.fullmatch(public_key):raise BrokerError('Invalid Solana public key')
        r=await self._rpc('getBalance',[public_key,{'commitment':'confirmed'}])
        lamports=r.get('value')
        if isinstance(lamports,bool) or not isinstance(lamports,int) or lamports<0:raise BrokerError('Invalid Solana balance response')
        return {'account_id':public_key,'public_key':public_key,'balance':lamports/1e9,'currency':'SOL','lamports':lamports,'slot':r.get('context',{}).get('slot'),'source':'solana-rpc-confirmed','timestamp':time.time(),'observed_at':time.time(),'timestamp_verified':False,'read_only':True,'equity':None,'available_margin':None}
    async def balance(self,public_key):return await self.account(public_key)
    async def token_risk(self,mint):
        if not isinstance(mint,str) or not BASE58.fullmatch(mint):raise BrokerError('Invalid Solana mint')
        r=await self._rpc('getAccountInfo',[mint,{'encoding':'jsonParsed','commitment':'confirmed'}])
        account=r.get('value') or {};data=account.get('data',{})
        parsed=data.get('parsed',{}) if isinstance(data,dict) else {}
        if parsed.get('type')!='mint':raise BrokerError('Mint account metadata unavailable')
        info=parsed.get('info',{})
        return {'mint':mint,'mint_authority':info.get('mintAuthority'),'freeze_authority':info.get('freezeAuthority'),'supply_raw':str(info.get('supply')),'decimals':info.get('decimals'),'owner':account.get('owner'),'source':'solana-rpc-confirmed','timestamp':time.time(),'assessment':'Authority metadata only; does not establish token safety or sellability'}
