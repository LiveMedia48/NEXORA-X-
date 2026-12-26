import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from nexora import main
from nexora.config import settings
from nexora.security.identity import IdentityStore
from nexora.security.zero_trust import ZeroTrustEngine


client = TestClient(main.app)
PROXY_TOKEN = "proxy-authentication-token-for-tests-0123456789"
CERT_A = "a1" * 32
CERT_B = "b2" * 32


@pytest.fixture
def mtls_environment(tmp_path, monkeypatch):
    identities = IdentityStore(str(tmp_path / "identity.db"))
    account = identities.bootstrap("device-user@example.test", "a-strong-test-password")
    engine = ZeroTrustEngine(str(tmp_path / "zero-trust.db"))
    monkeypatch.setattr(main, "identity_store", identities)
    monkeypatch.setattr(main, "zero_trust_engine", engine)
    monkeypatch.setattr(settings, "zero_trust_enforce_mtls", True)
    monkeypatch.setattr(settings, "trusted_proxy_ips", ["127.0.0.1"])
    monkeypatch.setattr(settings, "mtls_proxy_token", SecretStr(PROXY_TOKEN))
    monkeypatch.setattr(main, "_is_trusted_proxy", lambda address: True)
    return identities, engine, account["access_token"]


def request_headers(token, fingerprint=None, proxy_token=PROXY_TOKEN):
    headers = {
        "Authorization": f"Bearer {token}",
        "x-nexora-proxy-auth": proxy_token,
    }
    if fingerprint is not None:
        headers["x-nexora-client-cert-sha256"] = fingerprint
    return headers


def test_mtls_enforcement_rejects_missing_or_untrusted_proxy_certificate(mtls_environment):
    _, _, token = mtls_environment
    assert client.get("/api/v1/capabilities",
                      headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_A, "wrong-proxy-token")).status_code == 401
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, "not-a-fingerprint")).status_code == 401


def test_mtls_enforcement_accepts_only_enrolled_workspace_device(mtls_environment):
    _, engine, token = mtls_environment
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_A)).status_code == 403
    engine.register_device("workstation-01", "default", CERT_A)
    response = client.get("/api/v1/capabilities",
                          headers=request_headers(token, CERT_A))
    assert response.status_code == 200


def test_mtls_device_certificate_is_bound_to_one_identity_session(mtls_environment):
    _, engine, token = mtls_environment
    engine.register_device("workstation-01", "default", CERT_A)
    engine.register_device("workstation-02", "default", CERT_B)
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_A)).status_code == 200
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_B)).status_code == 403


def test_mtls_device_revocation_immediately_blocks_bound_session(mtls_environment):
    _, engine, token = mtls_environment
    engine.register_device("workstation-01", "default", CERT_A)
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_A)).status_code == 200
    assert engine.revoke_device("workstation-01")
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_A)).status_code == 403


def test_mtls_certificate_from_other_workspace_is_rejected(mtls_environment):
    _, engine, token = mtls_environment
    engine.register_device("foreign-device", "tenant-other", CERT_A)
    assert client.get("/api/v1/capabilities",
                      headers=request_headers(token, CERT_A)).status_code == 403

def test_privileged_admin_route_fails_closed_without_approval(mtls_environment):
    _, engine, token = mtls_environment
    engine.register_device("workstation-admin", "default", CERT_A)
    headers = request_headers(token, CERT_A)
    assert client.get("/api/v1/auth/users", headers=headers).status_code == 200
    response = client.post("/api/v1/auth/users",
                           headers=headers,
                           json={"email": "new-user@example.test",
                                 "password": "a-strong-new-user-password",
                                 "role": "viewer"})
    assert response.status_code == 403
    assert response.json()["reason"] == "privileged_operation_requires_approval"

def test_governance_and_research_admin_mutations_require_approval(mtls_environment):
    _, engine, token = mtls_environment
    engine.register_device("workstation-admin", "default", CERT_A)
    headers = request_headers(token, CERT_A)
    paths = [
        ("/api/v1/technology/profiles", {"manifest": {"profile_id": "example"}}),
        ("/api/v1/future/technologies/example/transition", {"target": "approved"}),
        ("/api/v1/platform/research/claims/example/assess", {
            "status": "supported", "rationale": "Evidence reviewed for this test."
        }),
        ("/api/v1/platform/evolution/candidates/example/transition", {
            "target": "approved", "reason": "Reviewed evidence and approval."
        }),
    ]
    for path, payload in paths:
        response = client.post(path, headers=headers, json=payload)
        assert response.status_code == 403, (path, response.text)
        assert response.json()["reason"] == "privileged_operation_requires_approval"
