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


def test_ai_settings_load_from_env_file(tmp_path):
    from nexora.config import Settings
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENAI_API_KEY=example-secret-token\nOLLAMA_MODEL=local-test-model\n",
        encoding="utf-8",
    )
    configured = Settings(_env_file=str(env_file))
    assert configured.openai_api_key.get_secret_value() == "example-secret-token"
    assert configured.ollama_model == "local-test-model"


def test_unauthorized_api_response_has_security_headers(monkeypatch):
    from nexora import main
    main._REQUEST_BUCKETS.clear()
    monkeypatch.setattr(settings, "api_access_token", "test-token")
    monkeypatch.setattr(settings, "app_env", "development")
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 401
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    main._REQUEST_BUCKETS.clear()


def test_sqlite_memory_store_and_schema_version(tmp_path):
    memory_store = SQLiteStore(":memory:")
    memory_store.create_note("memory", "shared cache", [], "2026-12-23T00:00:00Z")
    assert memory_store.list_notes()[0]["title"] == "memory"

    file_store = SQLiteStore(str(tmp_path / "schema.db"))
    with file_store._connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_sqlite_rejects_future_schema_version(tmp_path):
    import sqlite3
    import pytest
    path = tmp_path / "future.db"
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError):
        SQLiteStore(str(path))



def test_sqlite_schema_migration_history_persists_once(tmp_path):
    path = str(tmp_path / "migrations.db")
    first = SQLiteStore(path)
    info = first.schema_info()
    assert info["current_version"] == 1
    assert info["supported_version"] == 1
    assert [item["name"] for item in info["migrations"]] == ["initial_schema"]

    second = SQLiteStore(path)
    assert second.schema_info()["migrations"] == info["migrations"]


def test_database_schema_status_api():
    response = client.get("/api/v1/system/database-schema")
    assert response.status_code == 200
    payload = response.json()
    assert payload["current_version"] == 1
    assert payload["migrations"][0]["name"] == "initial_schema"
