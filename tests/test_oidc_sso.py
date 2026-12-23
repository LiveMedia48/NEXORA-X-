import asyncio
from types import SimpleNamespace

import pytest
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request

from nexora.main import create_app
from nexora.security.identity import IdentityStore


def test_oidc_login_links_verified_account_and_provisions_viewer(tmp_path):
    identities = IdentityStore(str(tmp_path / "oidc.db"))
    local = identities.bootstrap("existing@example.test", "a-strong-existing-password")

    first = identities.login_oidc(
        "https://idp.example.test", "subject-existing",
        "existing@example.test", True
    )
    second = identities.login_oidc(
        "https://idp.example.test/", "subject-existing",
        "existing@example.test", True
    )
    assert first["user"]["user_id"] == local["user"]["user_id"]
    assert second["user"]["user_id"] == local["user"]["user_id"]
    assert identities.authenticate(first["access_token"]) is not None

    created = identities.login_oidc(
        "https://idp.example.test", "subject-new",
        "new-sso-user@example.test", True
    )
    assert created["user"]["role"] == "viewer"
    assert created["user"]["workspace_id"] == "default"
    assert created["user"]["email_verified"] is True

    with pytest.raises(PermissionError, match="did not verify"):
        identities.login_oidc(
            "https://idp.example.test", "subject-unverified",
            "unverified@example.test", False
        )


def test_oidc_does_not_bypass_local_totp(tmp_path):
    identities = IdentityStore(str(tmp_path / "oidc-mfa.db"))
    local = identities.bootstrap("mfa@example.test", "a-strong-existing-password")
    with identities._db() as db:
        db.execute(
            """INSERT INTO user_mfa(user_id,encrypted_secret,enabled,created_at,updated_at)
               VALUES(?, 'test-encrypted-secret', 1, '2026-12-23T00:00:00+00:00',
                      '2026-12-23T00:00:00+00:00')""",
            (local["user"]["user_id"],)
        )
    with pytest.raises(PermissionError, match="MFA-authenticated"):
        identities.login_oidc(
            "https://idp.example.test", "subject-mfa",
            "mfa@example.test", True, idp_mfa=False
        )
    result = identities.login_oidc(
        "https://idp.example.test", "subject-mfa",
        "mfa@example.test", True, idp_mfa=True
    )
    assert result["user"]["user_id"] == local["user"]["user_id"]


def test_oidc_callback_uses_verified_claims_and_returns_fragment_token(monkeypatch, tmp_path):
    from nexora.api import routes
    from nexora.config import settings

    identities = IdentityStore(str(tmp_path / "oidc-callback.db"))
    monkeypatch.setattr(routes, "identity_store", identities)
    monkeypatch.setattr(settings, "oidc_issuer", "https://idp.example.test")
    monkeypatch.setattr(settings, "oidc_default_workspace_id", "default")
    monkeypatch.setattr(routes, "identity_store", identities)

    class FakeClient:
        async def authorize_access_token(self, request):
            return {"userinfo": {
                "iss": "https://idp.example.test",
                "sub": "subject-123",
                "email": "callback@example.test",
                "email_verified": True,
                "amr": ["pwd", "mfa"],
            }}

    monkeypatch.setattr("nexora.security.oidc.oidc_configured", lambda: True)
    monkeypatch.setattr("nexora.security.oidc.create_oidc_client", lambda: FakeClient())
    scope = {"type": "http", "method": "GET", "path": "/api/v1/auth/oidc/callback",
             "headers": [], "query_string": b"", "server": ("test", 80),
             "client": ("127.0.0.1", 1234), "scheme": "http", "session": {"state": "test"}}
    request = Request(scope)
    response = asyncio.run(routes.oidc_callback(request))
    assert response.status_code == 303
    assert "#oidc_access_token=" in response.headers["location"]
    assert request.session == {}


def test_create_app_installs_signed_session_middleware(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "session_secret", __import__("pydantic").SecretStr("s" * 40))
    monkeypatch.setattr(settings, "app_env", "production")
    application = create_app()
    middleware = [item for item in application.user_middleware
                  if item.cls is SessionMiddleware]
    assert len(middleware) == 1
    assert middleware[0].kwargs["https_only"] is True


def test_oidc_client_registers_discovery_metadata(monkeypatch):
    from pydantic import SecretStr
    from nexora.config import settings
    from nexora.security.oidc import create_oidc_client, oidc_configured

    monkeypatch.setattr(settings, "oidc_issuer", "https://idp.example.test")
    monkeypatch.setattr(settings, "oidc_client_id", "nexora-client")
    monkeypatch.setattr(settings, "oidc_client_secret", SecretStr("client-secret"))
    monkeypatch.setattr(settings, "oidc_redirect_uri",
                        "https://nexora.example.test/api/v1/auth/oidc/callback")
    monkeypatch.setattr(settings, "session_secret", SecretStr("s" * 40))
    assert oidc_configured()
    client = create_oidc_client()
    assert client.client_id == "nexora-client"
    assert client.client_secret == "client-secret"
