from fastapi.testclient import TestClient

from nexora.main import app
from nexora.config import settings
from nexora.storage.sqlite import SQLiteStore

client = TestClient(app)


def test_agent_task_history_is_persistent(tmp_path):
    path = str(tmp_path / 'tasks.db')
    first = SQLiteStore(path)
    record = {
        'task_id': 'task-persist-test',
        'agent_name': 'pytest',
        'tool_name': 'read_capabilities',
        'input_data': {},
        'status': 'completed',
        'created_at': '2026-12-23T00:00:00+00:00',
        'result': {'items': []},
        'error': None,
    }
    first.create_task(record)
    restarted_store = SQLiteStore(path)
    assert restarted_store.get_task('task-persist-test')['status'] == 'completed'
    assert restarted_store.list_tasks(5)[0]['task_id'] == 'task-persist-test'


def test_api_requires_bearer_token_when_configured(monkeypatch):
    monkeypatch.setattr(settings, 'api_access_token', 'test-token')
    monkeypatch.setattr(settings, 'app_env', 'development')
    denied = client.get('/api/v1/capabilities')
    assert denied.status_code == 401
    accepted = client.get('/api/v1/capabilities',
                          headers={'Authorization': 'Bearer test-token'})
    assert accepted.status_code == 200


def test_production_mode_rejects_missing_api_token(monkeypatch):
    monkeypatch.setattr(settings, 'api_access_token', None)
    monkeypatch.setattr(settings, 'app_env', 'production')
    response = client.get('/api/v1/capabilities')
    assert response.status_code == 503


def test_audit_events_are_persistent(tmp_path):
    path = str(tmp_path / "audit.db")
    first = SQLiteStore(path)
    event = {
        "event_id": "audit-persist-test",
        "timestamp": "2026-12-23T00:00:00+00:00",
        "actor": "pytest",
        "action": "test",
        "resource": "storage",
        "outcome": "success",
        "details": {"safe": True},
    }
    first.create_audit_event(event)
    restarted_store = SQLiteStore(path)
    assert restarted_store.list_audit_events(10)[0]["event_id"] == "audit-persist-test"
