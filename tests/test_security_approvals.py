import time
from datetime import datetime, timedelta, timezone

import pytest

from nexora.security.approvals import ApprovalStore


def fresh_mfa():
    return datetime.now(timezone.utc).isoformat()


def test_approval_is_bound_to_exact_request_and_single_use(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    payload = {"manifest": {"profile_id": "example", "version": 1}}
    item = store.create(
        requester_id="requester", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload=payload,
    )
    approved = store.decide(
        item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
        decision="approve", reason="Reviewed change and verified impact.",
        approver_role="admin", mfa_verified=True, mfa_verified_at=fresh_mfa(),
    )
    assert approved["status"] == "approved"
    assert not store.consume(
        item["approval_id"], executor_id="reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles",
        payload={"manifest": {"profile_id": "tampered", "version": 1}},
    )
    assert not store.consume(
        item["approval_id"], executor_id="other-reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload=payload,
    )
    assert store.consume(
        item["approval_id"], executor_id="reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload=payload,
    )
    assert not store.consume(
        item["approval_id"], executor_id="reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload=payload,
    )


def test_requester_cannot_approve_own_request(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    item = store.create(
        requester_id="same-person", tenant_id="workspace-a",
        method="PATCH", path="/api/v1/ai/models/model-a",
        payload={"enabled": False},
    )
    with pytest.raises(PermissionError, match="cannot approve"):
        store.decide(
            item["approval_id"], approver_id="same-person", tenant_id="workspace-a",
            decision="approve", reason="I approve my own operation.",
            approver_role="admin", mfa_verified=True, mfa_verified_at=fresh_mfa(),
        )


@pytest.mark.parametrize(
    "role,mfa",
    [("operator", True), ("admin", False)],
)
def test_approval_requires_admin_with_mfa(tmp_path, role, mfa):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    item = store.create(
        requester_id="requester", tenant_id="workspace-a",
        method="DELETE", path="/api/v1/example/resource",
        payload={},
    )
    with pytest.raises(PermissionError, match="recent MFA-verified administrator session"):
        store.decide(
            item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
            decision="approve", reason="Reviewed operation and impact.",
            approver_role=role, mfa_verified=mfa, mfa_verified_at=fresh_mfa(),
        )


def test_approval_cannot_cross_tenant_or_be_retargeted(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    item = store.create(
        requester_id="requester", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload={"name": "x"},
    )
    assert store.decide(
        item["approval_id"], approver_id="reviewer", tenant_id="workspace-b",
        decision="approve", reason="Reviewed change and impact.",
        approver_role="admin", mfa_verified=True, mfa_verified_at=fresh_mfa(),
    ) is None
    with pytest.raises(ValueError):
        store.create(
            requester_id="requester", tenant_id="workspace-a",
            method="POST", path="/api/v1/security/approvals",
            payload={},
        )


def test_approval_requires_recent_mfa_step_up(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    item = store.create(
        requester_id="requester", tenant_id="workspace-a",
        method="POST", path="/api/v1/example/resource", payload={},
    )
    with pytest.raises(PermissionError, match="five minutes"):
        store.decide(
            item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
            decision="approve", reason="Reviewed operation and impact.",
            approver_role="admin", mfa_verified=True,
            mfa_verified_at=(datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),
        )


def test_scim_approval_is_bound_to_the_scim_service_executor(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    payload = {"externalId": "directory-user-1", "userName": "user@example.test"}
    path = "/api/v1/scim/v2/Users"
    item = store.create(
        requester_id="operator", tenant_id="workspace-a", method="POST",
        path=path, payload=payload, executor_id="scim-service",
    )
    assert item["executor_id"] == "scim-service"
    store.decide(
        item["approval_id"], approver_id="human-admin", tenant_id="workspace-a",
        decision="approve", reason="Reviewed the requested directory change.",
        approver_role="admin", mfa_verified=True, mfa_verified_at=fresh_mfa(),
    )
    assert not store.consume(
        item["approval_id"], executor_id="another-service", tenant_id="workspace-a",
        method="POST", path=path, payload=payload,
    )
    assert store.consume(
        item["approval_id"], executor_id="scim-service", tenant_id="workspace-a",
        method="POST", path=path, payload=payload,
    )


def test_approval_preview_redacts_credentials_and_bounds_payload(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    payload = {
        "email": "user@example.test",
        "password": "do-not-store-this-password",
        "api_key": "do-not-store-this-key",
        "metadata": {"display_name": "Reviewable", "access_token": "hidden"},
    }
    item = store.create(
        requester_id="requester", tenant_id="workspace-a",
        method="POST", path="/api/v1/auth/users", payload=payload,
    )
    preview = item["payload_preview"]
    assert preview["email"] == "user@example.test"
    assert preview["password"] == "[REDACTED]"
    assert preview["api_key"] == "[REDACTED]"
    assert preview["metadata"]["access_token"] == "[REDACTED]"
    assert "do-not-store-this" not in str(preview)
    assert len(item["payload_sha256"]) == 64
