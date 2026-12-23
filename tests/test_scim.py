import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from nexora.config import settings
from nexora.main import app
from nexora.security.identity import IdentityStore


def test_scim_provisions_viewer_and_enforces_external_identity_uniqueness(tmp_path):
    identities = IdentityStore(str(tmp_path / "scim.db"))
    first = identities.provision_scim_user(
        "idp-user-001", "new.user@example.test", "New User", True
    )
    again = identities.provision_scim_user(
        "idp-user-001", "new.user@example.test", "Updated Name", True
    )
    assert first["id"] == again["id"]
    assert again["user"]["role"] == "viewer"
    assert again["user"]["email_verified"] is True
    assert again["display_name"] == "Updated Name"
    assert identities.count_scim_users() == 1

    with pytest.raises(ValueError, match="different account"):
        identities.provision_scim_user(
            "idp-user-001", "other.user@example.test", "Other User", True
        )


def test_scim_links_only_verified_existing_users_and_protects_last_admin(tmp_path):
    identities = IdentityStore(str(tmp_path / "scim-link.db"))
    admin = identities.bootstrap("admin@example.test", "a-strong-admin-password")
    linked = identities.provision_scim_user(
        "idp-admin-001", "admin@example.test", "Workspace Admin", True
    )
    assert linked["user"]["user_id"] == admin["user"]["user_id"]
    with pytest.raises(ValueError, match="last active workspace administrator"):
        identities.update_scim_user(linked["id"], active=False)

    with identities._db() as db:
        db.execute(
            "UPDATE users SET email_verified=0 WHERE email=?",
            ("unverified@example.test",),
        )
        db.execute(
            """INSERT INTO users(user_id,email,password_hash,password_salt,role,disabled,
               created_at,updated_at,workspace_id,email_verified)
               VALUES('unverified-user','unverified@example.test','hash','salt','viewer',0,
               '2026-12-23','2026-12-23','default',0)"""
        )
    with pytest.raises(PermissionError, match="email-verified"):
        identities.provision_scim_user(
            "idp-unverified-001", "unverified@example.test", "Unverified", True
        )


def test_scim_deactivation_revokes_sessions_and_workspace_scope(tmp_path):
    identities = IdentityStore(str(tmp_path / "scim-lifecycle.db"))
    created = identities.create_user(
        "managed@example.test", "a-strong-managed-password", "viewer"
    )
    session = identities.login("managed@example.test", "a-strong-managed-password")
    managed = identities.provision_scim_user(
        "external-managed-1", "managed@example.test", "Managed User", True
    )
    disabled = identities.update_scim_user(managed["id"], active=False)
    assert disabled["active"] is False
    assert identities.authenticate(session["access_token"]) is None
    assert identities.get_scim_user(managed["id"], "another-workspace") is None
    assert created["user_id"] == managed["user"]["user_id"]


def test_scim_api_requires_dedicated_token_and_supports_lifecycle(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "api_access_token", None)
    monkeypatch.setattr(settings, "scim_token", SecretStr("scim-test-token-" + "x" * 40))
    monkeypatch.setattr(settings, "scim_workspace_id", "default")
    client = TestClient(app)
    path = "/api/v1/scim/v2/Users"
    headers = {"Authorization": "Bearer " + settings.scim_token.get_secret_value()}
    config = client.get("/api/v1/scim/v2/ServiceProviderConfig", headers=headers)
    assert config.status_code == 200
    assert config.json()["patch"]["supported"] is True
    resource_types = client.get("/api/v1/scim/v2/ResourceTypes", headers=headers)
    assert resource_types.json()["Resources"][0]["id"] == "User"
    schemas = client.get("/api/v1/scim/v2/Schemas", headers=headers)
    assert schemas.json()["Resources"][0]["name"] == "User"
    unauthorized = client.get(path)
    assert unauthorized.status_code == 401
    wrong_token = client.get(path, headers={"Authorization": "Bearer invalid-scim-token"})
    assert wrong_token.status_code == 401

    created = client.post(path, headers=headers, json={
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "externalId": "scim-api-test-1",
        "userName": "scim.api.user@example.test",
        "displayName": "SCIM API User",
        "active": True,
    })
    assert created.status_code == 201
    assert created.headers["location"].endswith(created.json()["id"])
    body = created.json()
    assert body["userName"] == "scim.api.user@example.test"
    assert body["active"] is True

    listed = client.get(path, headers=headers, params={
        "filter": 'userName eq "scim.api.user@example.test"'
    })
    assert listed.status_code == 200
    assert listed.json()["totalResults"] == 1

    replaced = client.put(path + "/" + body["id"], headers=headers, json={
        "externalId": "scim-api-test-1",
        "userName": "scim.api.user@example.test",
        "displayName": "Replaced SCIM Name",
        "active": True,
    })
    assert replaced.status_code == 200
    assert replaced.json()["displayName"] == "Replaced SCIM Name"

    patched = client.patch(path + "/" + body["id"], headers=headers, json={
        "Operations": [{"op": "replace", "path": "active", "value": False}]
    })
    assert patched.status_code == 200
    assert patched.json()["active"] is False
    deleted = client.delete(path + "/" + body["id"], headers=headers)
    assert deleted.status_code == 204


def test_scim_token_requires_high_entropy_secret(monkeypatch):
    from nexora.main import validate_startup_security
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "scim_token", SecretStr("too-short"))
    with pytest.raises(RuntimeError, match="SCIM_TOKEN"):
        validate_startup_security()


def test_scim_api_is_disabled_without_configured_token(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "api_access_token", None)
    monkeypatch.setattr(settings, "scim_token", None)
    client = TestClient(app)
    response = client.get("/api/v1/scim/v2/Users")
    assert response.status_code == 503
