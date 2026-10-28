"""Controlled provider/SQLite failures; no live model or market acceptance claim."""
import asyncio
import json
import threading
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from vtcore.agents import ModelProvider, ModelUnavailable
from research30.cli import _single_run_lock
from research30.core import Study
from research30_resilient import service


def model_response():
    return httpx.Response(200, json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps({
        'decision':'abstain','confidence':.5,'reason':'Fixture diagnostic only','evidence_keys':['diagnostic']})}}]})


@pytest.mark.asyncio
@pytest.mark.parametrize('dated', [False, True])
async def test_long_server_retry_after_is_a_cooldown_not_an_early_retry(monkeypatch, dated):
    calls=[]; sleeps=[]
    async def sleep(seconds): sleeps.append(seconds)
    monkeypatch.setattr('vtcore.agents.asyncio.sleep', sleep)
    delay=format_datetime(datetime.now(timezone.utc)+timedelta(seconds=180), usegmt=True) if dated else '180'
    def handle(request):
        calls.append(request)
        return httpx.Response(503, headers={'Retry-After':delay}, json={'error':{'message':'Temporary capacity shortage'}})
    transport=httpx.MockTransport(handle)
    provider=ModelProvider({'provider':'groq','model':'server-retry-test','api_key':'fixture'},transport)
    with pytest.raises(ModelUnavailable) as error:
        await provider.infer('Diagnostic',{'diagnostic':1})
    assert len(calls)==1 and sleeps==[]
    assert error.value.code=='AI_SERVER'
    assert 178 <= error.value.public()['retry_after_seconds'] <= 181
    # A separate model sharing the account must honor the same provider delay.
    other=ModelProvider({'provider':'groq','model':'another-model','api_key':'fixture'},transport)
    with pytest.raises(ModelUnavailable): await other.infer('Diagnostic',{'diagnostic':1})
    assert len(calls)==1


@pytest.mark.asyncio
async def test_implicit_and_explicit_openai_share_account_quota():
    calls=[]
    def handle(request):calls.append(request);return model_response()
    transport=httpx.MockTransport(handle)
    common={'model':'default-account-test','api_key':'fixture','requests_per_minute':1}
    await ModelProvider(common,transport).infer('One',{'diagnostic':1})
    with pytest.raises(ModelUnavailable) as error:
        await ModelProvider(dict(common,provider='openai'),transport).infer('Two',{'diagnostic':1})
    assert error.value.code=='AI_RATE_LIMIT' and len(calls)==1


@pytest.mark.asyncio
async def test_research_sqlite_work_does_not_block_event_loop_and_keeps_lease_on_cancel(tmp_path,monkeypatch):
    study=Study(tmp_path/'study.sqlite');study.start()
    entered=threading.Event();release=threading.Event();eventloop_active=[]
    real=service.ensure_tables
    def held(path):
        entered.set()
        if not release.wait(2):raise AssertionError('Research SQLite work blocked the async event loop')
        return real(path)
    monkeypatch.setattr(service,'ensure_tables',held)
    async def controller(task):
        assert await asyncio.to_thread(entered.wait,1)
        eventloop_active.append(True)
        task.cancel()
        await asyncio.sleep(.01)
        assert not task.done(), 'Collector released ownership while its write worker was still running'
        with pytest.raises(RuntimeError):
            with _single_run_lock(study.path):pass
        release.set()
    task=asyncio.create_task(service.scan_once(study))
    controller_task=asyncio.create_task(controller(task))
    try:
        with pytest.raises(asyncio.CancelledError):await task
        await controller_task
    finally:release.set()
    with _single_run_lock(study.path):pass
    assert eventloop_active==[True] and study.metadata()['mode']=='READ_ONLY'


@pytest.mark.asyncio
async def test_collector_second_cancel_cannot_release_pending_observation_write(tmp_path,monkeypatch):
    study=Study(tmp_path/'study.sqlite');study.start()
    entered=threading.Event();release=threading.Event();real=service._save_scan
    class Client:
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
    async def discover(*args,**kwargs):return {},{}
    async def quotes(*args,**kwargs):return {},{}
    def held(*args,**kwargs):
        entered.set()
        assert release.wait(2)
        return real(*args,**kwargs)
    monkeypatch.setattr(service,'client_factory',Client)
    monkeypatch.setattr(service,'discover',discover)
    monkeypatch.setattr(service,'quote_batches',quotes)
    monkeypatch.setattr(service,'_save_scan',held)
    task=asyncio.create_task(service.scan_once(study))
    try:
        assert await asyncio.to_thread(entered.wait,1)
        for _ in range(2):
            task.cancel();await asyncio.sleep(.01)
            assert not task.done()
            with pytest.raises(RuntimeError):
                with _single_run_lock(study.path):pass
        release.set()
        with pytest.raises(asyncio.CancelledError):await task
    finally:release.set()
    with _single_run_lock(study.path):pass
    with study._db() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE status='SCAN_OK'").fetchone()[0]==1
    assert study.health_check()['observations']==0


@pytest.mark.asyncio
@pytest.mark.parametrize('operation',['discovery','legacy_text'])
async def test_all_ai_transports_share_provider_advertised_server_cooldown(operation):
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(503,headers={'Retry-After':'180'},json={'error':{'message':'Temporary failure'}})
    transport=httpx.MockTransport(handler)
    provider=ModelProvider({'provider':'groq','model':'shared-cooldown','api_key':'fixture'},transport)
    with pytest.raises(ModelUnavailable) as error:
        if operation=='discovery':await provider.discover_models()
        else:await provider.complete_text([{'role':'user','content':'Read-only fixture'}])
    assert error.value.public()['retry_after_seconds']==180
    with pytest.raises(ModelUnavailable):
        await ModelProvider({'provider':'groq','model':'other','api_key':'fixture'},transport).infer('Test',{'diagnostic':1})
    assert len(calls)==1
