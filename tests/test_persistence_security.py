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
    import pytest
    from nexora.main import validate_startup_security
    monkeypatch.setattr(settings, 'api_access_token', None)
    monkeypatch.setattr(settings, 'app_env', 'production')
    with pytest.raises(RuntimeError, match="API_ACCESS_TOKEN"):
        validate_startup_security()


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
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 14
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
    assert info["current_version"] == 14
    assert info["supported_version"] == 14
    assert [item["name"] for item in info["migrations"]] == ["initial_schema", "durable_agent_queue_leases", "multi_user_identity_and_sessions", "persistent_interval_scheduling", "workspace_isolation_and_totp_mfa", "secure_single_use_password_recovery", "ai_model_registry_and_evaluation_history", "optional_email_verification", "oidc_sso_identity_linking", "scim_user_provisioning", "scim_groups_and_memberships", "ai_model_lifecycle_governance", "ai_runtime_observability", "two_person_hardware_approvals"]

    second = SQLiteStore(path)
    assert second.schema_info()["migrations"] == info["migrations"]


def test_database_schema_status_api():
    response = client.get("/api/v1/system/database-schema")
    assert response.status_code == 200
    payload = response.json()
    assert payload["current_version"] == 14
    assert [item["name"] for item in payload["migrations"]] == ["initial_schema", "durable_agent_queue_leases", "multi_user_identity_and_sessions", "persistent_interval_scheduling", "workspace_isolation_and_totp_mfa", "secure_single_use_password_recovery", "ai_model_registry_and_evaluation_history", "optional_email_verification", "oidc_sso_identity_linking", "scim_user_provisioning", "scim_groups_and_memberships", "ai_model_lifecycle_governance", "ai_runtime_observability", "two_person_hardware_approvals"]


def test_non_ascii_bearer_token_returns_401_not_500(monkeypatch):
    import asyncio
    from starlette.requests import Request
    from nexora import main
    main._REQUEST_BUCKETS.clear()
    monkeypatch.setattr(settings, "api_access_token", "valid-ascii-token-0123456789012345")
    monkeypatch.setattr(settings, "app_env", "development")
    scope = {
        "type": "http", "method": "GET", "path": "/api/v1/capabilities",
        "query_string": b"", "headers": [
            (b"authorization", "Bearer മലയാളം".encode("utf-8"))
        ],
        "client": ("127.0.0.1", 12345), "server": ("testserver", 80),
        "scheme": "http", "root_path": "",
    }
    request = Request(scope)

    async def next_handler(_request):
        from starlette.responses import JSONResponse
        return JSONResponse({"unexpected": True})

    response = asyncio.run(main.protect_api(request, next_handler))
    assert response.status_code == 401
    main._REQUEST_BUCKETS.clear()


def test_production_app_disables_openapi_and_docs(monkeypatch):
    from nexora.main import create_app
    monkeypatch.setattr(settings, "app_env", "production")
    production_app = create_app()
    assert production_app.docs_url is None
    assert production_app.redoc_url is None
    assert production_app.openapi_url is None


def test_trusted_proxy_forwarded_ip_is_used_only_for_trusted_peer(monkeypatch):
    from types import SimpleNamespace
    from nexora import main
    monkeypatch.setattr(settings, "trusted_proxy_ips", ["10.0.0.0/8"])
    trusted = SimpleNamespace(client=SimpleNamespace(host="10.0.0.2"),
                              headers={"x-forwarded-for": "198.51.100.10, 10.0.0.1"})
    untrusted = SimpleNamespace(client=SimpleNamespace(host="203.0.113.9"),
                                headers={"x-forwarded-for": "198.51.100.10"})
    assert main._client_ip(trusted) == "198.51.100.10"
    assert main._client_ip(untrusted) == "203.0.113.9"


def test_sensitive_settings_load_from_secret_files(tmp_path):
    from nexora.config import Settings
    (tmp_path / "api_access_token").write_text("file-backed-api-token-12345678901234567890", encoding="utf-8")
    (tmp_path / "openai_api_key").write_text("file-backed-provider-key", encoding="utf-8")
    configured = Settings(_env_file=None, _secrets_dir=tmp_path)
    assert configured.api_access_token == "file-backed-api-token-12345678901234567890"
    assert configured.openai_api_key.get_secret_value() == "file-backed-provider-key"


def test_environment_settings_override_secret_files(tmp_path, monkeypatch):
    from nexora.config import Settings
    (tmp_path / "api_access_token").write_text("file-backed-api-token-12345678901234567890", encoding="utf-8")
    monkeypatch.setenv("API_ACCESS_TOKEN", "environment-api-token-12345678901234567890")
    configured = Settings(_env_file=None, _secrets_dir=tmp_path)
    assert configured.api_access_token == "environment-api-token-12345678901234567890"



def test_empty_environment_values_do_not_shadow_secret_files(tmp_path, monkeypatch):
    from nexora.config import Settings
    (tmp_path / "api_access_token").write_text(
        "file-backed-api-token-12345678901234567890", encoding="utf-8"
    )
    monkeypatch.setenv("API_ACCESS_TOKEN", "")
    configured = Settings(_env_file=None, _secrets_dir=tmp_path)
    assert configured.api_access_token == "file-backed-api-token-12345678901234567890"



def test_two_person_hardware_approval_is_atomic_persistent_and_one_time(tmp_path):
    from datetime import datetime, timedelta, timezone
    import pytest

    path = str(tmp_path / "hardware-approvals.db")
    first = SQLiteStore(path)
    now = datetime.now(timezone.utc)
    record = {
        "approval_id": "approval-two-person-1",
        "device_id": "plc-main",
        "operation": "write_registers",
        "payload": {"address": 10, "values": [1]},
        "requested_by": "operator-1",
        "requested_by_email": "operator@example.invalid",
        "requested_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=15)).isoformat(),
    }
    created = first.create_hardware_approval(record)
    assert created["status"] == "pending"
    with pytest.raises(PermissionError, match="requester"):
        first.review_hardware_approval(record["approval_id"], "operator-1", True, "self approval")
    with pytest.raises(ValueError, match="review reason"):
        first.review_hardware_approval(record["approval_id"], "admin-2", True, "   ")
    approved = first.review_hardware_approval(record["approval_id"], "admin-2", True, "checked on isolated bench")
    assert approved["status"] == "approved"
    with pytest.raises(PermissionError, match="approving administrator"):
        first.claim_hardware_approval(record["approval_id"], "admin-3")
    claimed = first.claim_hardware_approval(record["approval_id"], "admin-2")
    assert claimed["status"] == "executing"
    with pytest.raises(ValueError, match="approved and unused"):
        first.claim_hardware_approval(record["approval_id"], "admin-2")
    assert first.finish_hardware_approval(record["approval_id"], True, {"executed": True})
    restarted = SQLiteStore(path)
    persisted = restarted.get_hardware_approval(record["approval_id"])
    assert persisted["status"] == "executed"
    assert persisted["result"] == {"executed": True}


def test_two_person_hardware_approval_expires_and_cannot_be_reused(tmp_path):
    from datetime import datetime, timedelta, timezone
    path = str(tmp_path / "expired-approval.db")
    store = SQLiteStore(path)
    now = datetime.now(timezone.utc)
    record = {
        "approval_id": "approval-expired-1",
        "device_id": "plc-main",
        "operation": "write_registers",
        "payload": {"address": 10, "values": [1]},
        "requested_by": "operator-1",
        "requested_by_email": "operator@example.invalid",
        "requested_at": (now - timedelta(minutes=20)).isoformat(),
        "expires_at": (now - timedelta(minutes=5)).isoformat(),
    }
    store.create_hardware_approval(record)
    expired = store.review_hardware_approval(record["approval_id"], "admin-2", True, "late review")
    assert expired["status"] == "expired"
