"""Isolated native-SDK doubles. No HFM terminal, account or order is used."""
import asyncio
import builtins
import json
from pathlib import Path
import struct
import sys
import threading
import time
from types import ModuleType, SimpleNamespace

import pytest

from vtcore.brokers import BrokerError, MT5Broker, mt5_sdk_diagnostics, validate_mt5_terminal_path


class SharedTerminal:
    """Mimic the real SDK's GLOBAL account and terminal state."""
    __version__ = 'engineering-fixture'

    def __init__(self):
        self.current_login = 41
        self.connected = True
        self.initializations = 0
        self.shutdowns = 0
        self.error = (1, 'Success')
        self.threads = []
        self.fail_init = False
        self.account_missing = False
        self.positions_missing = False
        self.history_missing = False

    def record(self):
        self.threads.append(threading.get_ident())

    def initialize(self, *args, **kwargs):
        self.record()
        self.initializations += 1
        assert kwargs['timeout'] == 10000
        if self.fail_init:
            return False
        self.current_login = kwargs.get('login', self.current_login)
        return True

    def terminal_info(self):
        self.record()
        return SimpleNamespace(connected=self.connected)

    def last_error(self):
        self.record()
        return self.error

    def account_info(self):
        self.record()
        if self.account_missing:
            return None
        return SimpleNamespace(login=self.current_login, server='HFM-Real', currency='USD',
                               balance=1000, equity=1001, margin_free=950, margin=51, profit=1)

    def positions_get(self):
        self.record()
        return None if self.positions_missing else ()

    def history_deals_get(self, *args):
        self.record()
        return None if self.history_missing else ()

    def symbols_get(self):
        self.record()
        return [SimpleNamespace(name='EURUSD', currency_base='EUR', currency_profit='USD')]

    def shutdown(self):
        self.record()
        self.shutdowns += 1

    def order_send(self, *args):
        raise AssertionError('A read-only test attempted to submit an order')


@pytest.mark.asyncio
async def test_global_native_session_replacement_is_atomic_and_retired_adapter_cannot_shutdown():
    terminal = SharedTerminal()
    first = MT5Broker(login=101, module=terminal)
    replacement = MT5Broker(login=202, module=terminal)
    a, b = await asyncio.gather(first.account(), replacement.account())
    assert a['account_id'] == '101' and b['account_id'] == '202'
    with pytest.raises(BrokerError) as failure:
        await first.positions()
    assert failure.value.code == 'MT5_SESSION_REPLACED'
    assert terminal.initializations == 2
    await first.close()
    assert terminal.shutdowns == 0
    assert (await replacement.account())['account_id'] == '202'
    assert await replacement.positions() == []
    await replacement.close()
    assert terminal.shutdowns == 1
    assert len(set(terminal.threads)) == 1


@pytest.mark.asyncio
async def test_failed_replacement_invalidates_previous_account_instead_of_silent_reinitialization():
    terminal = SharedTerminal()
    first = MT5Broker(module=terminal)
    await first.account()
    terminal.fail_init = True
    terminal.error = (-6, 'private-user-account password=SHOULD_NEVER_LEAK')
    candidate = MT5Broker(login=987654321, password='secret', module=terminal)
    with pytest.raises(BrokerError) as failed:
        await candidate.account()
    public = failed.value.public()[1]
    assert public['code'] == 'MT5_AUTHENTICATION_FAILED'
    assert public['sdk_code'] == -6 and public['diagnostic_stage'] == 'authentication'
    assert public['retryable'] is False
    assert all(value not in json.dumps(public) for value in ('987654321', 'SHOULD_NEVER_LEAK', 'secret'))
    with pytest.raises(BrokerError) as old:
        await first.account()
    assert old.value.code == 'MT5_SESSION_REPLACED'
    await first.close()
    assert terminal.shutdowns == 0
    await candidate.close()
    assert candidate._password is None


@pytest.mark.asyncio
async def test_disconnected_terminal_recovers_without_reinitialization_storm():
    terminal = SharedTerminal()
    broker = MT5Broker(module=terminal)
    await broker.account()
    terminal.connected = False
    for _ in range(5):
        with pytest.raises(BrokerError) as failure:
            await broker.account()
        assert failure.value.code == 'MT5_TERMINAL_DISCONNECTED'
    terminal.connected = True
    assert (await broker.account())['balance'] == 1000
    assert terminal.initializations == 1
    await broker.close()


@pytest.mark.asyncio
async def test_native_ipc_failure_cooldown_preserves_error_and_reconnects_once():
    terminal = SharedTerminal()
    broker = MT5Broker(module=terminal)
    await broker.account()
    terminal.account_missing = True
    terminal.error = (-10004, 'IPC secret/path/account details')
    with pytest.raises(BrokerError) as failure:
        await broker.account()
    assert failure.value.code == 'MT5_SDK_COMMUNICATION_FAILED'
    with pytest.raises(BrokerError) as cooldown:
        await broker.positions()
    assert cooldown.value.code == 'MT5_SDK_COMMUNICATION_FAILED'
    assert cooldown.value.public()[1]['retry_after'] > 0
    assert terminal.initializations == 1
    terminal.account_missing = False
    terminal.error = (1, 'Success')
    broker._retry_at = 0
    assert await broker.positions() == []
    assert terminal.initializations == 2
    await broker.close()
    assert len(set(terminal.threads)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('operation,flag,code', [
    ('account', 'account_missing', 'MT5_ACCOUNT_UNAVAILABLE'),
    ('positions', 'positions_missing', 'MT5_POSITIONS_UNAVAILABLE'),
    ('history', 'history_missing', 'MT5_HISTORY_UNAVAILABLE'),
])
async def test_missing_native_results_are_not_empty_verified_financial_data(operation, flag, code):
    terminal = SharedTerminal()
    terminal.error = (-4, 'no private data returned')
    setattr(terminal, flag, True)
    broker = MT5Broker(module=terminal)
    with pytest.raises(BrokerError) as failure:
        await getattr(broker, operation)()
    assert failure.value.code == code
    assert failure.value.public()[1]['sdk_code'] == -4
    await broker.close()


@pytest.mark.asyncio
async def test_readonly_diagnostics_counts_records_without_identity_or_credentials():
    terminal = SharedTerminal()
    broker = MT5Broker(login=912345678, password='password-never-in-diagnostics', server='HFM-Real', module=terminal)
    diagnostic = await broker.diagnostics()
    assert diagnostic['status'] == 'connected' and diagnostic['read_only'] is True
    assert [entry['name'] for entry in diagnostic['checks']] == ['account', 'positions', 'history', 'instruments']
    assert all(entry['status'] == 'passed' for entry in diagnostic['checks'])
    assert '912345678' not in json.dumps(diagnostic)
    assert 'password-never-in-diagnostics' not in json.dumps(diagnostic)
    assert diagnostic['initialization_count'] == 1
    await broker.close()


@pytest.mark.asyncio
async def test_account_changed_in_terminal_requires_explicit_reconnection():
    terminal = SharedTerminal()
    broker = MT5Broker(module=terminal)
    await broker.account()
    terminal.current_login = 72
    with pytest.raises(BrokerError) as failure:
        await broker.account()
    assert failure.value.code == 'MT5_ACCOUNT_CHANGED'
    assert '72' not in json.dumps(failure.value.public()[1])
    await broker.close()


@pytest.mark.asyncio
async def test_explicit_account_identity_is_verified_against_native_result():
    class WrongAccount(SharedTerminal):
        def account_info(self):
            row = super().account_info()
            row.login = 456
            return row
    broker = MT5Broker(login=123, module=WrongAccount())
    with pytest.raises(BrokerError) as failure:
        await broker.account()
    assert failure.value.code == 'MT5_ACCOUNT_MISMATCH'
    await broker.close()


def pe_file(directory, *, machine=b'\x64\x86', name='terminal64.exe'):
    p = directory / name
    header = bytearray(64)
    header[:2] = b'MZ'
    header[60:64] = struct.pack('<I', 64)
    p.write_bytes(header + b'PE\0\0' + machine)
    return p


def test_terminal_path_validation_checks_actual_pe_architecture_and_file(tmp_path):
    correct = pe_file(tmp_path)
    assert validate_mt5_terminal_path(str(correct)) == str(correct.resolve())
    missing = tmp_path / 'missing' / 'terminal64.exe'
    with pytest.raises(BrokerError) as failure:
        validate_mt5_terminal_path(str(missing))
    assert failure.value.code == 'MT5_TERMINAL_MISSING'
    pe_file(tmp_path, machine=b'\x4c\x01')
    with pytest.raises(BrokerError) as failure:
        validate_mt5_terminal_path(str(correct))
    assert failure.value.code == 'MT5_ARCHITECTURE_INVALID'
    correct.write_text('not a real terminal')
    with pytest.raises(BrokerError) as failure:
        validate_mt5_terminal_path(str(correct))
    assert failure.value.code == 'MT5_PATH_INVALID'


@pytest.mark.parametrize('value', [None, '', 'terminal64.exe', 'https://broker/terminal64.exe',
                                   '//server/share/terminal64.exe', 'C:\\MT5\\terminal64.exe --password=bad',
                                   'C:\\MT5\\terminal.exe', '\x00terminal64.exe'])
def test_terminal_selection_refuses_commands_urls_shares_and_32bit_paths(value):
    with pytest.raises(BrokerError):
        validate_mt5_terminal_path(value)


@pytest.mark.asyncio
async def test_native_import_probe_distinguishes_missing_package(monkeypatch):
    monkeypatch.setitem(sys.modules, 'MetaTrader5', None)
    result = await mt5_sdk_diagnostics()
    assert result['native_loaded'] is False and result['code'] == 'MT5_MODULE_MISSING'
    assert result['read_only'] is True


@pytest.mark.asyncio
async def test_native_import_probe_distinguishes_dll_failure_without_leaking_details(monkeypatch):
    original = builtins.__import__
    def broken(name, *args, **kwargs):
        if name == 'MetaTrader5':
            raise ImportError('DLL load failed: secret-account-private-path')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', broken)
    result = await mt5_sdk_diagnostics()
    assert result['native_loaded'] is False and result['code'] == 'MT5_NATIVE_LOAD_FAILED'
    assert 'secret-account-private-path' not in json.dumps(result)


@pytest.mark.asyncio
async def test_native_import_probe_does_not_initialize_or_sign_into_terminal(monkeypatch):
    module = ModuleType('MetaTrader5')
    module.__version__ = 'fixture-only'
    module.initialize = lambda *args, **kwargs: pytest.fail('Native import probe must not initialize')
    monkeypatch.setitem(sys.modules, 'MetaTrader5', module)
    result = await mt5_sdk_diagnostics()
    assert result['native_loaded'] and result['sdk_version'] == 'fixture-only'
    assert result['terminal_connected'] is None


@pytest.mark.asyncio
async def test_cancellation_does_not_move_native_cleanup_to_another_thread():
    class SlowTerminal(SharedTerminal):
        def initialize(self, *args, **kwargs):
            time.sleep(.04)
            return super().initialize(*args, **kwargs)
    terminal = SlowTerminal()
    broker = MT5Broker(module=terminal)
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(broker.account(), timeout=.01)
    await broker.close()
    replacement = MT5Broker(module=terminal)
    assert await replacement.positions() == []
    assert terminal.shutdowns == 1
    await replacement.close()
    assert terminal.shutdowns == 2 and len(set(terminal.threads)) == 1
