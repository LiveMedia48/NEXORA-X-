import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from pydantic import SecretStr

from nexora.config import settings
from nexora.main import app
from nexora.security.identity import IdentityStore, identity_store
from nexora.security.approvals import ApprovalStore
import nexora.api.approvals as approval_api


def approved_scim_headers(store, headers, method, path, payload):
    approval = store.create(
        requester_id="scim-change-requester", tenant_id="default",
        method=method, path=path, payload=payload, executor_id="scim-service",
    )
    store.decide(
        approval["approval_id"], approver_id="human-admin-reviewer",
        tenant_id="default", decision="approve",
        reason="Reviewed the directory provisioning operation.",
        approver_role="admin", mfa_verified=True,
        mfa_verified_at=datetime.now(timezone.utc).isoformat(),
    )
    return {**headers, "x-nexora-approval-id": approval["approval_id"]}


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


def test_scim_api_requires_dedicated_token_and_supports_lifecycle(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "api_access_token", None)
    monkeypatch.setattr(settings, "scim_token", SecretStr("scim-test-token-" + "x" * 40))
    monkeypatch.setattr(settings, "scim_workspace_id", "default")
    client = TestClient(app)
    store = ApprovalStore(str(tmp_path / "scim-approvals.db"))
    monkeypatch.setattr(approval_api, "approval_store", store)
    path = "/api/v1/scim/v2/Users"
    headers = {"Authorization": "Bearer " + settings.scim_token.get_secret_value()}
    config = client.get("/api/v1/scim/v2/ServiceProviderConfig", headers=headers)
    assert config.status_code == 200
    assert config.json()["patch"]["supported"] is True
    resource_types = client.get("/api/v1/scim/v2/ResourceTypes", headers=headers)
    assert resource_types.json()["totalResults"] == 2
    assert {item["id"] for item in resource_types.json()["Resources"]} == {"User", "Group"}
    schemas = client.get("/api/v1/scim/v2/Schemas", headers=headers)
    assert {item["name"] for item in schemas.json()["Resources"]} == {"User", "Group"}
    unauthorized = client.get(path)
    assert unauthorized.status_code == 401
    wrong_token = client.get(path, headers={"Authorization": "Bearer invalid-scim-token"})
    assert wrong_token.status_code == 401

    create_payload = {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "externalId": "scim-api-test-1",
        "userName": "scim.api.user@example.test",
        "displayName": "SCIM API User",
        "active": True,
    }
    created = client.post(path, headers=approved_scim_headers(
        store, headers, "POST", path, create_payload
    ), json=create_payload)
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

    replace_path = path + "/" + body["id"]
    replace_payload = {
        "externalId": "scim-api-test-1",
        "userName": "scim.api.user@example.test",
        "displayName": "Replaced SCIM Name",
        "active": True,
    }
    replaced = client.put(replace_path, headers=approved_scim_headers(
        store, headers, "PUT", replace_path, replace_payload
    ), json=replace_payload)
    assert replaced.status_code == 200
    assert replaced.json()["displayName"] == "Replaced SCIM Name"

    patch_path = path + "/" + body["id"]
    patch_payload = {"Operations": [{"op": "replace", "path": "active", "value": False}]}
    patched = client.patch(patch_path, headers=approved_scim_headers(
        store, headers, "PATCH", patch_path, patch_payload
    ), json=patch_payload)
    assert patched.status_code == 200
    assert patched.json()["active"] is False
    delete_path = path + "/" + body["id"]
    deleted = client.delete(delete_path, headers=approved_scim_headers(
        store, headers, "DELETE", delete_path, {}
    ))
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



def test_scim_groups_manage_workspace_scoped_memberships(tmp_path):
    identities = IdentityStore(str(tmp_path / "scim-groups.db"))
    user_a = identities.provision_scim_user("group-user-a", "a@example.test")
    user_b = identities.provision_scim_user("group-user-b", "b@example.test")
    group = identities.create_scim_group(
        "department-engineering", "Engineering", [user_a["id"]]
    )
    assert len(group["members"]) == 1
    assert group["members"][0]["value"] == user_a["id"]

    updated = identities.update_scim_group(
        group["id"], display_name="Platform Engineering",
        add_members=[user_b["id"]], remove_members=[user_a["id"]],
    )
    assert updated["display_name"] == "Platform Engineering"
    assert [item["value"] for item in updated["members"]] == [user_b["id"]]

    replaced = identities.update_scim_group(
        group["id"], replace_members=[user_a["id"], user_b["id"]]
    )
    assert len(replaced["members"]) == 2
    with pytest.raises(ValueError, match="provisioned user"):
        identities.update_scim_group(group["id"], add_members=["not-in-this-workspace"])
    assert identities.count_scim_groups() == 1
    assert identities.delete_scim_group(group["id"]) is True
    assert identities.get_scim_group(group["id"]) is None


def test_scim_group_api_create_patch_list_and_delete(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "api_access_token", None)
    monkeypatch.setattr(settings, "scim_token", SecretStr("scim-group-api-token-" + "x" * 32))
    monkeypatch.setattr(settings, "scim_workspace_id", "default")
    monkeypatch.setattr(settings, "scim_role_mapping", '{"group-api-team-1":"operator"}')
    client = TestClient(app)
    store = ApprovalStore(str(tmp_path / "scim-group-approvals.db"))
    monkeypatch.setattr(approval_api, "approval_store", store)
    headers = {"Authorization": "Bearer " + settings.scim_token.get_secret_value()}
    users_path = "/api/v1/scim/v2/Users"
    user_payload = {
        "externalId": "group-api-user-1",
        "userName": "group.api.user@example.test",
        "displayName": "Group API User",
    }
    user = client.post(users_path, headers=approved_scim_headers(
        store, headers, "POST", users_path, user_payload
    ), json=user_payload).json()

    groups_path = "/api/v1/scim/v2/Groups"
    group_payload = {
        "externalId": "group-api-team-1",
        "displayName": "Operations",
        "members": [{"value": user["id"], "type": "User"}],
    }
    created = client.post(groups_path, headers=approved_scim_headers(
        store, headers, "POST", groups_path, group_payload
    ), json=group_payload)
    assert created.status_code == 201
    assert created.headers["location"].endswith(created.json()["id"])
    group = created.json()
    assert group["members"][0]["value"] == user["id"]
    assert identity_store.get_scim_user(user["id"])["user"]["role"] == "operator"

    listed = client.get(groups_path, headers=headers)
    assert listed.status_code == 200
    assert listed.json()["totalResults"] >= 1
    filtered = client.get(groups_path, headers=headers, params={
        "filter": 'displayName eq "Operations"'
    })
    assert filtered.status_code == 200
    assert filtered.json()["totalResults"] == 1

    patch_group_path = groups_path + "/" + group["id"]
    patch_group_payload = {
        "Operations": [
            {"op": "replace", "path": "displayName", "value": "Operations Team"},
            {"op": "remove", "path": f'members[value eq "{user["id"]}"]'},
        ]
    }
    patched = client.patch(patch_group_path, headers=approved_scim_headers(
        store, headers, "PATCH", patch_group_path, patch_group_payload
    ), json=patch_group_payload)
    assert patched.status_code == 200
    assert patched.json()["displayName"] == "Operations Team"
    assert patched.json()["members"] == []
    assert identity_store.get_scim_user(user["id"])["user"]["role"] == "viewer"
    delete_group_path = groups_path + "/" + group["id"]
    assert client.delete(delete_group_path, headers=approved_scim_headers(
        store, headers, "DELETE", delete_group_path, {}
    )).status_code == 204



def test_scim_group_role_mapping_is_explicit_and_recomputed_transactionally(tmp_path):
    identities = IdentityStore(str(tmp_path / "scim-role-mapping.db"))
    identities.bootstrap("workspace.owner@example.test", "a-strong-owner-password")
    operator = identities.provision_scim_user(
        "role-map-operator", "operator@example.test", "Operator"
    )
    group = identities.create_scim_group(
        "group-operators", "Operators", [operator["id"]],
        role_mapping={"group-operators": "operator"},
    )
    assert identities.get_scim_user(operator["id"])["user"]["role"] == "operator"

    admin_group = identities.create_scim_group(
        "group-admins", "Platform Admins", [operator["id"]],
        role_mapping={"group-operators": "operator", "group-admins": "admin"},
    )
    assert identities.get_scim_user(operator["id"])["user"]["role"] == "admin"

    identities.delete_scim_group(
        admin_group["id"], role_mapping={"group-operators": "operator", "group-admins": "admin"}
    )
    assert identities.get_scim_user(operator["id"])["user"]["role"] == "operator"

    identities.delete_scim_group(
        group["id"], role_mapping={"group-operators": "operator", "group-admins": "admin"}
    )
    assert identities.get_scim_user(operator["id"])["user"]["role"] == "viewer"


def test_scim_role_mapping_cannot_remove_last_active_admin(tmp_path):
    identities = IdentityStore(str(tmp_path / "scim-role-admin.db"))
    admin = identities.bootstrap("only-admin@example.test", "a-strong-owner-password")
    linked = identities.provision_scim_user(
        "only-admin-idp", "only-admin@example.test", "Only Admin"
    )
    group = identities.create_scim_group(
        "only-admin-group", "NEXORA Admins", [linked["id"]],
        role_mapping={"only-admin-group": "admin"},
    )
    assert group["members"]
    with pytest.raises(ValueError, match="last active workspace administrator"):
        identities.delete_scim_group(
            group["id"], role_mapping={"only-admin-group": "admin"}
        )
    assert identities.get_scim_group(group["id"]) is not None
    assert identities.get_scim_user(linked["id"])["user"]["role"] == "admin"
    assert admin["user"]["role"] == "admin"



def test_scim_role_mapping_configuration_is_json_and_role_allowlisted(monkeypatch):
    from nexora.main import validate_startup_security
    monkeypatch.setattr(settings, "scim_token", SecretStr("role-map-token-" + "x" * 40))
    monkeypatch.setattr(settings, "scim_workspace_id", "default")
    monkeypatch.setattr(settings, "scim_role_mapping",
                        '{"group-operators":"operator","group-admins":"admin"}')
    assert settings.scim_role_mapping_data() == {
        "group-operators": "operator", "group-admins": "admin"
    }
    validate_startup_security()

    monkeypatch.setattr(settings, "scim_role_mapping", '{"group-admins":"root"}')
    with pytest.raises(RuntimeError, match="viewer, operator or admin"):
        validate_startup_security()

    monkeypatch.setattr(settings, "scim_token", None)
    monkeypatch.setattr(settings, "scim_role_mapping", '{"group-admins":"admin"}')
    with pytest.raises(RuntimeError, match="requires SCIM_TOKEN"):
        validate_startup_security()
