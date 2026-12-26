import hashlib
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from pydantic import SecretStr

from nexora import main
from nexora.config import settings
from nexora.security.approvals import ApprovalStore
from nexora.security.identity import IdentityStore
from nexora.security.zero_trust import ZeroTrustEngine
import nexora.api.approvals as approval_api


def test_privileged_mutation_requires_distinct_mfa_admin_and_exact_approval(tmp_path, monkeypatch):
    identities = IdentityStore(str(tmp_path / "identity.db"))
    requester = identities.bootstrap("requester@example.test", "requester-password-strong")
    identities.create_user("reviewer@example.test", "reviewer-password-strong", "admin")
    reviewer = identities.login("reviewer@example.test", "reviewer-password-strong")
    assert reviewer is not None

    with identities._db() as db:
        db.execute(
            "UPDATE api_sessions SET mfa_verified_at=? WHERE token_hash=?",
            (datetime.now(timezone.utc).isoformat(),
             hashlib.sha256(reviewer["access_token"].encode()).hexdigest()),
        )

    engine = ZeroTrustEngine(str(tmp_path / "zero-trust.db"))
    engine.register_device("requester-device", "default", "a1" * 32)
    engine.register_device("reviewer-device", "default", "b2" * 32)
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(main, "zero_trust_engine", engine)
    monkeypatch.setattr(approval_api, "approval_store",
                        ApprovalStore(str(tmp_path / "approvals.db")))
    monkeypatch.setattr(settings, "zero_trust_enforce_mtls", True)
    monkeypatch.setattr(settings, "trusted_proxy_ips", ["127.0.0.1"])
    monkeypatch.setattr(settings, "mtls_proxy_token",
                        SecretStr("proxy-authentication-token-for-tests-0123456789"))
    monkeypatch.setattr(main, "_is_trusted_proxy", lambda address: True)

    client = TestClient(main.app)

    def headers(token, fingerprint):
        return {
            "Authorization": f"Bearer {token}",
            "x-nexora-proxy-auth": "proxy-authentication-token-for-tests-0123456789",
            "x-nexora-client-cert-sha256": fingerprint,
        }

    path = "/api/v1/future/technologies/example/transition"
    payload = {"target": "approved"}
    requested = client.post(
        "/api/v1/security/approvals",
        headers=headers(requester["access_token"], "a1" * 32),
        json={"method": "POST", "path": path, "payload": payload},
    )
    assert requested.status_code == 201, requested.text
    approval_id = requested.json()["approval_id"]

    # The requester cannot approve their own request, even with an admin role.
    self_approval = client.post(
        f"/api/v1/security/approvals/{approval_id}/decision",
        headers=headers(requester["access_token"], "a1" * 32),
        json={"decision": "approve", "reason": "Reviewed and approved."},
    )
    assert self_approval.status_code == 403

    decision = client.post(
        f"/api/v1/security/approvals/{approval_id}/decision",
        headers=headers(reviewer["access_token"], "b2" * 32),
        json={"decision": "approve", "reason": "Reviewed impact and approved."},
    )
    assert decision.status_code == 200, decision.text

    altered = client.post(
        path, headers={**headers(reviewer["access_token"], "b2" * 32),
                       "x-nexora-approval-id": approval_id},
        json={"target": "rejected"},
    )
    assert altered.status_code == 403
    assert altered.json()["reason"] == "privileged_operation_requires_approval"

    executed = client.post(
        path, headers={**headers(reviewer["access_token"], "b2" * 32),
                       "x-nexora-approval-id": approval_id},
        json=payload,
    )
    assert executed.status_code not in {401, 403}, executed.text
    record = approval_api.approval_store.list(tenant_id="default")
    assert record[0]["status"] == "consumed"

    replay = client.post(
        path, headers={**headers(reviewer["access_token"], "b2" * 32),
                       "x-nexora-approval-id": approval_id},
        json=payload,
    )
    assert replay.status_code == 403
