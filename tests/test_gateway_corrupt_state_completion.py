"""Corrupt execution records remain visible as faults, never invented outcomes."""
import json
import pytest

from vtcore.execution import GatewayError
from vtcore.security import _connect


@pytest.fixture
def fixture():
    import test_final_execution as existing
    case=existing.GatewayTests();case.setUp()
    try:yield case
    finally:case.tearDown()


@pytest.mark.parametrize('payload', ['not-json', 'null', '[]'])
def test_invalid_audit_payload_reports_fault_without_hiding_dashboard_or_rewriting_data(fixture,payload):
    case=fixture
    with _connect(case.path) as db:db.execute('UPDATE gate_events SET payload=? WHERE seq=1',(payload,))
    status=case.gateway.status()
    assert status['system_fault'] and status['audit_integrity'] is False
    records=case.gateway.events()
    assert any(row['kind']=='execution_payload_unavailable' for row in records)
    assert payload not in json.dumps([row['payload'] for row in records])
    with _connect(case.path) as db:
        assert db.execute('SELECT payload FROM gate_events WHERE seq=1').fetchone()[0]==payload


@pytest.mark.parametrize('payload', ['not-json', 'null', '{}', '0', '"false"'])
def test_unreadable_emergency_record_locks_execution_and_is_not_silently_reset(fixture,payload):
    case=fixture
    with _connect(case.path) as db:db.execute("UPDATE gate_state SET value=? WHERE key='emergency'",(payload,))
    status=case.gateway.status()
    assert status['emergency_stop'] is True and status['emergency_state_valid'] is False
    assert status['system_fault'] is True
    with pytest.raises(GatewayError,match='unreadable'):case.proposal(False)
    with _connect(case.path) as db:
        assert db.execute("SELECT value FROM gate_state WHERE key='emergency'").fetchone()[0]==payload


@pytest.mark.parametrize('field,payload',[('order_json','not-json'),('decisions_json','{}'),('account_json','null'),('quote_json','[]'),('result_json','0')])
def test_invalid_proposal_is_visible_but_never_read_as_a_confirmed_order(fixture,field,payload):
    case=fixture;proposal=case.proposal(False)
    with _connect(case.path) as db:db.execute(f'UPDATE gate_proposals SET {field}=? WHERE id=?',(payload,proposal['id']))
    status=case.gateway.status()
    assert status['system_fault'] and status['proposal_data_valid'] is False
    rows=case.gateway.list_proposals()
    assert rows[0]['state']=='integrity_error' and rows[0]['data_unavailable'] is True
    assert rows[0]['order']=={} and rows[0]['result'] is None
    assert payload not in json.dumps(rows[0]['reason'])
    with _connect(case.path) as db:
        assert db.execute(f'SELECT {field} FROM gate_proposals WHERE id=?',(proposal['id'],)).fetchone()[0]==payload
