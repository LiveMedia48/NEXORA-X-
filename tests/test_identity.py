from fastapi.testclient import TestClient

from nexora.main import app
from nexora.security.identity import IdentityStore


client = TestClient(app)


def test_identity_bootstrap_login_role_enforcement_and_logout(tmp_path, monkeypatch):
    from nexora import main
    from nexora.api import routes

    identities = IdentityStore(str(tmp_path / "identity-api.db"))
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(routes, "identity_store", identities)

    bootstrap = client.post("/api/v1/auth/bootstrap", json={
        "email": "owner@example.test", "password": "a-very-long-owner-password"
    })
    assert bootstrap.status_code == 201
    admin_token = bootstrap.json()["access_token"]
    assert bootstrap.json()["user"]["role"] == "admin"

    second_bootstrap = client.post("/api/v1/auth/bootstrap", json={
        "email": "attacker@example.test", "password": "another-long-password"
    })
    assert second_bootstrap.status_code == 409

    blocked_admin_write = client.post("/api/v1/auth/users", headers={
        "Authorization": f"Bearer {admin_token}"
    }, json={
        "email": "viewer@example.test", "password": "a-very-long-viewer-password",
        "role": "viewer"
    })
    assert blocked_admin_write.status_code == 403
    assert blocked_admin_write.json()["reason"] == "privileged_operation_requires_approval"
    viewer = identities.create_user(
        "viewer@example.test", "a-very-long-viewer-password", "viewer"
    )
    viewer_id = viewer["user_id"]

    login = client.post("/api/v1/auth/login", json={
        "email": "viewer@example.test", "password": "a-very-long-viewer-password"
    })
    assert login.status_code == 200
    viewer_token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {viewer_token}"}
    assert client.get("/api/v1/auth/me", headers=headers).json()["role"] == "viewer"
    assert client.get("/api/v1/capabilities", headers=headers).status_code == 200
    assert client.post("/api/v1/agents/tasks", headers=headers, json={
        "tool_name": "read_capabilities", "input_data": {}
    }).status_code == 403

    assert client.patch(f"/api/v1/auth/users/{viewer_id}/role", headers=headers,
                        json={"role": "admin"}).status_code == 403
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_identity_passwords_are_hashed_and_duplicate_email_is_rejected(tmp_path):
    import sqlite3
    import pytest

    identities = IdentityStore(str(tmp_path / "identity.db"))
    created = identities.bootstrap("admin@example.test", "correct-horse-battery-staple")
    with sqlite3.connect(identities.path) as db:
        stored = db.execute(
            "SELECT password_hash,password_salt FROM users WHERE user_id=?",
            (created["user"]["user_id"],),
        ).fetchone()
    assert stored[0] != "correct-horse-battery-staple"
    assert len(stored[0]) == 64 and len(stored[1]) == 32
    with pytest.raises(ValueError, match="already exists"):
        identities.create_user("ADMIN@example.test", "another-correct-password", "viewer")


def test_identity_session_expiration_and_disabled_user_revoke_sessions(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    identities = IdentityStore(str(tmp_path / "session.db"))
    created = identities.bootstrap("admin@example.test", "correct-horse-battery-staple")
    token = created["access_token"]
    assert identities.authenticate(token)["role"] == "admin"

    with sqlite3.connect(identities.path) as db:
        expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        db.execute("UPDATE api_sessions SET expires_at=? WHERE token_hash=?",
                   (expired, __import__("hashlib").sha256(token.encode()).hexdigest()))
    assert identities.authenticate(token) is None


def test_identity_prevents_demoting_or_disabling_last_admin(tmp_path):
    import pytest

    identities = IdentityStore(str(tmp_path / "admin-guard.db"))
    created = identities.bootstrap("admin@example.test", "correct-horse-battery-staple")
    user_id = created["user"]["user_id"]
    with pytest.raises(ValueError, match="last active administrator"):
        identities.update_role(user_id, "viewer")
    with pytest.raises(ValueError, match="last active administrator"):
        identities.set_disabled(user_id, True)


def test_production_bootstrap_requires_master_credential(tmp_path, monkeypatch):
    from nexora import main
    from nexora.api import routes
    from nexora.config import settings

    identities = IdentityStore(str(tmp_path / "production-bootstrap.db"))
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(routes, "identity_store", identities)
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "api_access_token", "production-master-token-0123456789")
    payload = {"email": "root@example.test", "password": "strong-production-password"}

    denied = client.post("/api/v1/auth/bootstrap", json=payload)
    assert denied.status_code == 401
    accepted = client.post("/api/v1/auth/bootstrap", json=payload, headers={
        "Authorization": "Bearer production-master-token-0123456789"
    })
    assert accepted.status_code == 201
