import time

import pytest

from nexora.security.approvals import ApprovalStore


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
        approver_role="admin", mfa_verified=True,
    )
    assert approved["status"] == "approved"
    assert not store.consume(
        item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles",
        payload={"manifest": {"profile_id": "tampered", "version": 1}},
    )
    assert not store.consume(
        item["approval_id"], approver_id="other-reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload=payload,
    )
    assert store.consume(
        item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload=payload,
    )
    assert not store.consume(
        item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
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
            approver_role="admin", mfa_verified=True,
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
    with pytest.raises(PermissionError, match="administrator session verified with MFA"):
        store.decide(
            item["approval_id"], approver_id="reviewer", tenant_id="workspace-a",
            decision="approve", reason="Reviewed operation and impact.",
            approver_role=role, mfa_verified=mfa,
        )


def test_approval_cannot_cross_tenant_or_be_retargeted(tmp_path):
    store = ApprovalStore(str(tmp_path / "approvals.db"))
    item = store.create(
        requester_id="requester", tenant_id="workspace-a",
        method="POST", path="/api/v1/technology/profiles", payload={"name": "x"},
    )
    with pytest.raises(PermissionError):
        store.decide(
            item["approval_id"], approver_id="reviewer", tenant_id="workspace-b",
            decision="approve", reason="Reviewed change and impact.",
            approver_role="admin", mfa_verified=True,
        )
    with pytest.raises(ValueError):
        store.create(
            requester_id="requester", tenant_id="workspace-a",
            method="POST", path="/api/v1/security/approvals",
            payload={},
        )
