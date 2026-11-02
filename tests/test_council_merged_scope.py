"""Merged War Room account scoping; isolated stores and synthetic responses only."""
import json

import pytest

from vtcore.council import Council, make_snapshot
from vtcore.council_research import build_context
from vtcore.runtime import Runtime
from vtcore.agents import _safe_evidence


class ScopedModel:
    config = {'provider': 'fixture', 'model': 'scope-test'}

    def __init__(self):
        self.calls = []

    async def infer(self, role, context, *, budget=None):
        self.calls.append(context)
        if budget:
            budget.claim(100)
        return {'answer': 'Synthetic scope answer ' + str(len(self.calls)),
                'evidence_refs': [], 'limitations': ['Engineering fixture only']}


@pytest.mark.asyncio
async def test_redacted_warroom_context_preserves_private_account_cache_and_memory_scope(tmp_path):
    runtime = Runtime(tmp_path)
    model = ScopedModel()
    first_id, second_id = 'PRIVATE_SCOPE_FIXTURE_A', 'PRIVATE_SCOPE_FIXTURE_B'

    async def ask(account_id, question):
        runtime.store.set('account', {'account_id': account_id, 'source': 'fixture',
                                     'currency': 'USD', 'balance': 1000, 'equity': 1000})
        context = await build_context(runtime, question)
        assert account_id not in json.dumps(context)
        assert '_council_account_scope' not in _safe_evidence(context)
        snapshot = make_snapshot(context)
        assert '_council_account_scope' not in snapshot['source_context']
        result = await Council(runtime.store, model).run(context, agent='Delta')
        return snapshot, result

    first_snapshot, first = await ask(first_id, 'Explain your role')
    _, cached = await ask(first_id, 'Explain your role')
    assert cached['cached'] is True and cached['run_id'] == first['run_id']
    second_snapshot, second = await ask(second_id, 'Explain your role')
    assert second['run_id'] != first['run_id']
    assert first_snapshot['identity_scope'] != second_snapshot['identity_scope']
    assert len(model.calls) == 2 and model.calls[1]['conversation'] == []
    await ask(first_id, 'Explain your limits')
    history = model.calls[2]['conversation']
    assert [entry['answer'] for entry in history] == ['Synthetic scope answer 1']
    for private_id in (first_id, second_id):
        assert private_id not in json.dumps(model.calls)
        assert private_id not in json.dumps(runtime.store.events())
        for run in (first, second):
            assert private_id not in json.dumps(runtime.store.get('council:run:' + run['run_id']))
    assert runtime.store.verify_journal()


@pytest.mark.parametrize('scope', ['not-a-digest', '', 12, True, {}, 'A' * 64])
def test_invalid_internal_account_scope_is_rejected(scope):
    with pytest.raises(ValueError, match='account evidence scope'):
        make_snapshot({'_council_account_scope': scope})
