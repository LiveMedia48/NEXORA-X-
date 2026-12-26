import sqlite3

from fastapi.testclient import TestClient

from nexora.main import app
from nexora.security.identity import IdentityStore


client = TestClient(app)


def test_email_verification_tokens_are_hashed_single_use_and_gate_login(tmp_path, monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "require_email_verification", True)
    identities = IdentityStore(str(tmp_path / "verify.db"))
    bootstrap = identities.bootstrap("bootstrap@example.test", "a-strong-bootstrap-password")
    assert bootstrap["user"]["email_verified"] is True

    created = identities.create_user(
        "new-user@example.test", "a-strong-new-user-password", "viewer", "default"
    )
    assert created["email_verified"] is False
    assert identities.login("new-user@example.test", "a-strong-new-user-password") == {
        "email_verification_required": True
    }

    verification = identities.create_email_verification_token("new-user@example.test")
    assert verification is not None
    with sqlite3.connect(identities.path) as db:
        stored_hash = db.execute("SELECT token_hash FROM email_verification_tokens").fetchone()[0]
    assert verification["token"] not in stored_hash
    assert identities.verify_email_token(verification["token"]) is True
    assert identities.verify_email_token(verification["token"]) is False
    login = identities.login("new-user@example.test", "a-strong-new-user-password")
    assert login and login["access_token"]


def test_email_verification_api_creates_unverified_user_and_confirms(monkeypatch, tmp_path):
    from nexora import main
    from nexora.api import routes
    from nexora.config import settings
    from nexora.security import email as email_service

    monkeypatch.setattr(settings, "require_email_verification", True)
    identities = IdentityStore(str(tmp_path / "verify-api.db"))
    bootstrap = identities.bootstrap("verify-admin@example.test", "a-strong-verify-admin-password")
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(routes, "identity_store", identities)
    monkeypatch.setattr(email_service, "smtp_configured", lambda: True)
    sent = []
    monkeypatch.setattr(email_service, "send_email_verification_email",
                        lambda recipient, token: sent.append((recipient, token)))
    headers = {"Authorization": f"Bearer {bootstrap['access_token']}"}

    blocked_user_write = client.post("/api/v1/auth/users", headers=headers, json={
        "email": "verify-new@example.test",
        "password": "a-strong-verify-new-password",
        "role": "viewer"
    })
    assert blocked_user_write.status_code == 403
    assert blocked_user_write.json()["reason"] == "privileged_operation_requires_approval"
    created = identities.create_user(
        "verify-new@example.test", "a-strong-verify-new-password", "viewer"
    )
    assert created["email_verified"] is False

    request = client.post("/api/v1/auth/email-verification/request", json={
        "email": "verify-new@example.test"
    })
    assert request.status_code == 200
    assert sent[0][0] == "verify-new@example.test"

    login = client.post("/api/v1/auth/login", json={
        "email": "verify-new@example.test",
        "password": "a-strong-verify-new-password"
    })
    assert login.status_code == 202
    assert login.json()["email_verification_required"] is True

    confirm = client.post("/api/v1/auth/email-verification/confirm", json={
        "token": sent[0][1]
    })
    assert confirm.status_code == 200

    verified_login = client.post("/api/v1/auth/login", json={
        "email": "verify-new@example.test",
        "password": "a-strong-verify-new-password"
    })
    assert verified_login.status_code == 200
