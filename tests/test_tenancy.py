from fastapi.testclient import TestClient

from nexora.main import app
from nexora.security.identity import IdentityStore


client = TestClient(app)


def test_workspace_data_and_user_administration_are_isolated(tmp_path, monkeypatch):
    from nexora import main
    from nexora.api import routes

    identities = IdentityStore(str(tmp_path / "central.db"))
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(routes, "identity_store", identities)

    bootstrap = client.post("/api/v1/auth/bootstrap", json={
        "email": "default-admin@example.test", "password": "a-strong-default-admin-password"
    })
    assert bootstrap.status_code == 201
    default_token = bootstrap.json()["access_token"]
    default_headers = {"Authorization": f"Bearer {default_token}"}

    default_note = client.post("/api/v1/research/notes", headers=default_headers, json={
        "title": "Default private note", "body": "belongs to default workspace", "tags": []
    })
    assert default_note.status_code == 201

    created = client.post("/api/v1/workspaces", headers=default_headers, json={
        "name": "Research Tenant",
        "owner_email": "tenant-admin@example.test",
        "owner_password": "a-strong-tenant-admin-password"
    })
    assert created.status_code == 403
    assert created.json()["reason"] == "privileged_operation_requires_approval"
    created = identities.create_workspace(
        "Research Tenant", "tenant-admin@example.test",
        "a-strong-tenant-admin-password"
    )
    workspace_id = created["workspace"]["workspace_id"]
    assert workspace_id != "default"

    login = client.post("/api/v1/auth/login", json={
        "email": "tenant-admin@example.test",
        "password": "a-strong-tenant-admin-password"
    })
    assert login.status_code == 200
    tenant_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    tenant_notes = client.get("/api/v1/research/notes", headers=tenant_headers)
    assert tenant_notes.status_code == 200
    assert tenant_notes.json()["count"] == 0

    tenant_note = client.post("/api/v1/research/notes", headers=tenant_headers, json={
        "title": "Tenant private note", "body": "belongs to research tenant", "tags": []
    })
    assert tenant_note.status_code == 201

    default_notes = client.get("/api/v1/research/notes", headers=default_headers)
    default_titles = [item["title"] for item in default_notes.json()["items"]]
    assert "Default private note" in default_titles
    assert "Tenant private note" not in default_titles

    tenant_users = client.get("/api/v1/auth/users", headers=tenant_headers)
    default_users = client.get("/api/v1/auth/users", headers=default_headers)
    assert [item["email"] for item in tenant_users.json()["items"]] == ["tenant-admin@example.test"]
    assert [item["email"] for item in default_users.json()["items"]] == ["default-admin@example.test"]

    tenant_user_id = created["owner"]["user_id"]
    cross_tenant_role_change = client.patch(
        f"/api/v1/auth/users/{tenant_user_id}/role", headers=default_headers,
        json={"role": "viewer"}
    )
    assert cross_tenant_role_change.status_code == 403
    assert cross_tenant_role_change.json()["reason"] == "privileged_operation_requires_approval"
    assert identities.update_role(tenant_user_id, "viewer", workspace_id="default") is None

    current = client.get("/api/v1/workspaces/current", headers=tenant_headers)
    assert current.status_code == 200
    assert current.json()["workspace_id"] == workspace_id


def test_workspace_owner_password_is_unique_and_workspace_is_validated(tmp_path):
    import pytest

    identities = IdentityStore(str(tmp_path / "identity-workspaces.db"))
    identities.bootstrap("root@example.test", "a-strong-root-password-123")
    created = identities.create_workspace(
        "Tenant One", "owner-one@example.test", "a-strong-owner-password-123"
    )
    assert created["owner"]["workspace_id"] == created["workspace"]["workspace_id"]
    with pytest.raises(ValueError, match="already exists"):
        identities.create_workspace(
            "Tenant Two", "root@example.test", "a-strong-owner-password-456"
        )
    with pytest.raises(ValueError, match="Workspace not found"):
        identities.create_user("other@example.test", "a-strong-other-password-123",
                               workspace_id="../outside")
