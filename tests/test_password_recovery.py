import sqlite3

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from nexora.main import app
from nexora.security.identity import IdentityStore


client = TestClient(app)


def test_password_reset_is_hashed_single_use_and_revokes_sessions(tmp_path):
    identities = IdentityStore(str(tmp_path / "reset.db"))
    login = identities.bootstrap("reset@example.test", "a-strong-original-password")
    user_id = login["user"]["user_id"]
    token_data = identities.create_password_reset_token("reset@example.test")
    assert token_data is not None

    with sqlite3.connect(identities.path) as db:
        stored = db.execute("SELECT token_hash FROM password_reset_tokens").fetchone()[0]
    assert token_data["token"] not in stored
    assert len(stored) == 64

    assert identities.reset_password(token_data["token"], "a-strong-new-password") is True
    assert identities.reset_password(token_data["token"], "another-strong-password") is False
    assert identities.authenticate(login["access_token"]) is None
    assert identities.login("reset@example.test", "a-strong-original-password") is None
    assert identities.login("reset@example.test", "a-strong-new-password")["user"]["user_id"] == user_id


def test_password_reset_request_has_cooldown_and_expiry(tmp_path):
    identities = IdentityStore(str(tmp_path / "reset-cooldown.db"))
    identities.bootstrap("cooldown@example.test", "a-strong-original-password")
    first = identities.create_password_reset_token("cooldown@example.test")
    assert first is not None
    assert identities.create_password_reset_token("cooldown@example.test") is None
    with identities._db() as db:
        db.execute("UPDATE password_reset_tokens SET expires_at='2000-01-01T00:00:00+00:00'")
    assert identities.reset_password(first["token"], "a-strong-new-password") is False


def test_password_reset_api_sends_mail_and_confirms_token(tmp_path, monkeypatch):
    from nexora import main
    from nexora.api import routes
    from nexora.config import settings
    from nexora.security import email as email_service

    identities = IdentityStore(str(tmp_path / "reset-api.db"))
    bootstrap = identities.bootstrap("api-reset@example.test", "a-strong-original-password")
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(routes, "identity_store", identities)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_from", "noreply@example.test")
    sent = []
    monkeypatch.setattr(email_service, "smtp_configured", lambda: True)
    monkeypatch.setattr(email_service, "send_password_reset_email",
                        lambda recipient, token: sent.append((recipient, token)))

    old_token = bootstrap["access_token"]
    request = client.post("/api/v1/auth/password-reset/request", json={
        "email": "api-reset@example.test"
    })
    assert request.status_code == 200
    assert request.json()["message"].startswith("If the account exists")
    assert sent and sent[0][0] == "api-reset@example.test"

    unknown = client.post("/api/v1/auth/password-reset/request", json={
        "email": "unknown@example.test"
    })
    assert unknown.status_code == 200
    assert unknown.json() == request.json()

    confirm = client.post("/api/v1/auth/password-reset/confirm", json={
        "token": sent[0][1], "new_password": "a-strong-new-password"
    })
    assert confirm.status_code == 200
    old_session = client.get("/api/v1/auth/me", headers={
        "Authorization": f"Bearer {old_token}"
    })
    assert old_session.status_code == 401

    new_login = client.post("/api/v1/auth/login", json={
        "email": "api-reset@example.test", "password": "a-strong-new-password"
    })
    assert new_login.status_code == 200
