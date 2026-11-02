"""Catalog classification and authenticated API regressions; no real terminal."""
import copy
import importlib
import time
from types import SimpleNamespace as NS

import httpx
import pytest

from vtcore.brokers import BrokerError, MT5Broker
from vtcore.market import instruments_for_market
from vtcore.security import totp_code


def instrument(symbol='EURUSD.r', base='EUR', quote='USD', mode=0, **extra):
    return {'symbol': symbol, 'base_currency': base, 'quote_currency': quote,
            'calculation_mode': mode, 'source': 'metatrader5-terminal', **extra}


@pytest.mark.parametrize('mode', [0, 2, 4, 5, None])
def test_fiat_pairs_keep_exact_suffix_and_supported_fx_cfd_modes(mode):
    row = instrument(mode=mode)
    before = copy.deepcopy(row)
    assert instruments_for_market([row], 'forex') == [before]
    assert row == before


@pytest.mark.parametrize('row', [
    instrument('#Baidu', '', 'USD', 2),
    instrument('#Baidu', 'USD', 'USD', 32),
    instrument('BTCUSD', 'BTC', 'USD', 2),
    instrument('XAUUSD', 'XAU', 'USD', 0),
    instrument('XAGUSD', 'XAG', 'USD', 2),
    instrument('EURUSD', 'BTC', 'USD', 0),
    instrument('EURUSD', 'EUR', 'USD', 32),
    instrument('EURUSD', 'EUR', 'USD', 3),
    instrument('EURUSD', 'EUR', 'USD', 1),
    instrument('EURUSD', 'EUR', 'USD', 999),
    instrument('EURUSD', 'EUR', 'USD', True),
    instrument('EURUSD', 'EUR', 'USD', '0'),
    instrument('EURUSD', 'EUR', 'USD', instrument_type='CFD'),
    {'symbol': 'EURUSD'},
    {'symbol': 'EURUSD', 'calculation_mode': 0},
    {'symbol': 'EURUSD', 'base_currency': 'EUR'},
    {'symbol': 'EUR_USD', 'instrument_type': 'CURRENCY', 'base_currency': 'BTC', 'quote_currency': 'USD'},
    {'symbol': 'EUR_USD'},
    {'symbol': 'EUR_USD', 'instrument_type': 'CFD'},
    {'symbol': 'BTC_USD', 'instrument_type': 'CURRENCY'},
    {'symbol': 'XAU_USD', 'instrument_type': 'CURRENCY'},
])
def test_forex_omits_stock_crypto_metals_unknown_and_contradictory_metadata(row):
    assert instruments_for_market([row], 'forex') == []


def test_offshore_renminbi_and_case_normalization_preserve_provider_name():
    row = instrument('USDCNH.pro', ' usd ', 'cnh', 2)
    assert instruments_for_market([row], 'forex')[0]['symbol'] == 'USDCNH.pro'


def test_oanda_currency_type_and_exact_pair_identifier_are_required():
    rows = [{'symbol': 'EUR_USD', 'instrument_type': 'CURRENCY'},
            {'symbol': 'USD_CNH', 'instrument_type': 'CURRENCY'},
            {'symbol': 'SPX500_USD', 'instrument_type': 'CFD'},
            {'symbol': 'EURUSD', 'instrument_type': 'CURRENCY'}]
    assert [r['symbol'] for r in instruments_for_market(rows, 'forex')] == ['EUR_USD', 'USD_CNH']


def test_gold_retains_legacy_names_and_accepts_explicit_base_currency():
    rows = [instrument('XAUUSD.r', 'XAU'), instrument('GOLD.r', 'XAU'),
            instrument('PreciousContract', 'XAU'), instrument(),
            instrument('XAGUSD', 'XAG')]
    assert [r['symbol'] for r in instruments_for_market(rows, 'gold')] == [
        'XAUUSD.r', 'GOLD.r', 'PreciousContract']
    assert instruments_for_market(rows, 'crypto') == rows


def test_unknown_catalog_rows_are_not_guessed_and_bad_catalog_fails():
    assert instruments_for_market([None, 'EURUSD', {}, {'symbol': 9}], 'forex') == []
    with pytest.raises(BrokerError):
        instruments_for_market({}, 'forex')
    with pytest.raises(BrokerError):
        instruments_for_market([], 'unsupported-market')


class Catalog:
    def __init__(self, rows):
        self.rows, self.reads = rows, 0

    async def instruments(self):
        self.reads += 1
        return self.rows


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('VT_DATA_DIR', str(tmp_path / 'module-data'))
    for key in ('VT_ENABLE_LIVE_EXECUTION', 'VT_REMOTE_ENABLED', 'VT_REMOTE_PROXY_SECRET', 'VT_REMOTE_ORIGINS'):
        monkeypatch.delenv(key, raising=False)
    return importlib.import_module('final_app').create_app(tmp_path / 'app')


async def authenticate(client, *, mobile=False):
    password = 'catalog-isolated-test-password-2026'
    setup = await client.post('/api/final/auth/setup', json={'password': password})
    assert setup.status_code == 200
    login = await client.post('/api/final/auth/login', json={'password': password})
    assert login.status_code == 200
    headers = {'Authorization': 'Bearer ' + login.json()['token']}
    if mobile:
        counter = int(time.time() // 30)
        confirm = await client.post('/api/final/auth/totp/confirm', headers=headers,
                                    json={'code': totp_code(setup.json()['secret'], counter)})
        assert confirm.status_code == 200
        login = await client.post('/api/v1/auth/login', json={
            'password': password, 'totp': totp_code(setup.json()['secret'], counter + 1)})
        assert login.status_code == 200
        headers = {'Authorization': 'Bearer ' + login.json()['token']}
    return headers


@pytest.mark.asyncio
@pytest.mark.parametrize('mobile', [False, True])
async def test_authenticated_desktop_and_mobile_catalogs_filter_403_symbol_terminal(app, mobile):
    rows = [instrument(), instrument('XAUUSD.r', 'XAU')]
    rows.extend(instrument('#Baidu' + str(i), '', 'USD', 2) for i in range(401))
    broker = Catalog(rows)
    app.state.runtime.broker = broker
    app.state.runtime.store.set('connected_provider', 'mt5')
    prefix = '/api/v1' if mobile else '/api/final'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8000') as client:
        assert (await client.get(prefix + '/markets/forex/instruments')).status_code == 401
        assert broker.reads == 0
        headers = await authenticate(client, mobile=mobile)
        forex = await client.get(prefix + '/markets/forex/instruments', headers=headers)
        assert forex.status_code == 200
        assert forex.json()['provider'] == 'mt5'
        assert [r['symbol'] for r in forex.json()['instruments']] == ['EURUSD.r']
        gold = await client.get(prefix + '/markets/gold/instruments', headers=headers)
        assert gold.status_code == 200
        assert [r['symbol'] for r in gold.json()['instruments']] == ['XAUUSD.r']
        crypto = await client.get(prefix + '/markets/crypto/instruments', headers=headers)
        assert crypto.status_code == 200 and len(crypto.json()['instruments']) == 403
        assert (await client.post(prefix + '/auth/logout', headers=headers)).status_code == 200
        reads = broker.reads
        assert (await client.get(prefix + '/markets/forex/instruments', headers=headers)).status_code == 401
        assert broker.reads == reads


@pytest.mark.asyncio
async def test_oanda_official_type_survives_api_adaptation(app):
    class OandaCatalog:
        account_id = 'isolated-catalog-fixture'

        async def _get(self, path):
            assert path == '/accounts/' + self.account_id + '/instruments'
            return {'instruments': [{'name': 'EUR_USD', 'displayName': 'EUR/USD', 'type': 'CURRENCY'},
                                    {'name': 'XAU_USD', 'displayName': 'Gold', 'type': 'METAL'},
                                    {'name': 'SPX500_USD', 'type': 'CFD'}]}

    app.state.runtime.broker = OandaCatalog()
    app.state.runtime.store.set('connected_provider', 'oanda')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8000') as client:
        headers = await authenticate(client)
        response = await client.get('/api/final/markets/forex/instruments', headers=headers)
        assert response.status_code == 200
        assert response.json()['instruments'] == [
            {'symbol': 'EUR_USD', 'description': 'EUR/USD', 'instrument_type': 'CURRENCY'}]
        response = await client.get('/api/final/markets/gold/instruments', headers=headers)
        assert response.status_code == 200
        assert [r['symbol'] for r in response.json()['instruments']] == ['XAU_USD']


@pytest.mark.asyncio
async def test_native_catalog_carries_official_calculation_mode_and_currencies():
    class Terminal:
        def initialize(self, **kwargs): return True
        def shutdown(self): pass
        def account_info(self): return NS(login=1, server='isolated-fixture')
        def symbols_get(self):
            return (NS(name='EURUSD.r', description='Euro / US Dollar', currency_base='EUR',
                       currency_profit='USD', trade_calc_mode=0),
                    NS(name='#Baidu', description='Stock CFD', currency_base='',
                       currency_profit='USD', trade_calc_mode=2))

    broker = MT5Broker(module=Terminal())
    try:
        rows = await broker.instruments()
        assert rows[0]['calculation_mode'] == 0
        assert rows[1]['calculation_mode'] == 2
        assert [r['symbol'] for r in instruments_for_market(rows, 'forex')] == ['EURUSD.r']
    finally:
        await broker.close()
