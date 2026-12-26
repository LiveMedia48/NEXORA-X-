from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from nexora.main import app
from nexora.security.identity import IdentityStore
from nexora.security.mfa import MFAService, generate_totp


client = TestClient(app)


def test_mfa_api_setup_challenge_login_and_disable(tmp_path, monkeypatch):
    from nexora import main
    from nexora.api import routes
    from nexora.config import settings

    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode()))
    identities = IdentityStore(str(tmp_path / "mfa-api.db"))
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(routes, "identity_store", identities)
    monkeypatch.setattr(routes, "mfa_service", MFAService(identities))

    bootstrap = client.post("/api/v1/auth/bootstrap", json={
        "email": "api-mfa@example.test", "password": "a-strong-password-for-mfa"
    })
    assert bootstrap.status_code == 201
    token = bootstrap.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    setup = client.post("/api/v1/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    confirm = client.post("/api/v1/auth/mfa/confirm", headers=headers, json={
        "code": generate_totp(secret)
    })
    assert confirm.status_code == 200
    recovery = confirm.json()["recovery_codes"]

    challenge = client.post("/api/v1/auth/login", json={
        "email": "api-mfa@example.test", "password": "a-strong-password-for-mfa"
    })
    assert challenge.status_code == 202
    assert challenge.json()["mfa_required"] is True

    login = client.post("/api/v1/auth/login", json={
        "email": "api-mfa@example.test", "password": "a-strong-password-for-mfa",
        "otp_code": generate_totp(secret)
    })
    assert login.status_code == 200
    login_token = login.json()["access_token"]
    assert identities.authenticate(login_token)["mfa_verified"] is True

    disabled = client.post("/api/v1/auth/mfa/disable", headers=headers, json={
        "password": "a-strong-password-for-mfa", "code": recovery[0]
    })
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.get("/api/v1/auth/me", headers={
        "Authorization": f"Bearer {login_token}"
    }).status_code == 401
