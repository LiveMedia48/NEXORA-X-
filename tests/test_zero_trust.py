import os
import stat
import time

import pytest

from nexora.security.zero_trust import ZeroTrustEngine


CERT = "ab" * 32


def make_engine(tmp_path):
    engine = ZeroTrustEngine(str(tmp_path / "zero-trust.db"))
    engine.register_device("device-a", "tenant-a", CERT)
    engine.register_session("session-a", "user-a", "tenant-a", "device-a",
                            time.time() + 300)
    return engine


def authorize(engine, **overrides):
    values = dict(
        subject_id="user-a", tenant_id="tenant-a", role="operator",
        session_id="session-a", device_id="device-a", cert_sha256=CERT,
        resource_tenant_id="tenant-a", action="write", risk_score=0,
    )
    values.update(overrides)
    return engine.authorize(**values)


def test_trusted_device_and_active_session_are_accepted(tmp_path):
    engine = make_engine(tmp_path)
    assert authorize(engine).allowed


def test_unknown_or_wrong_certificate_is_rejected(tmp_path):
    engine = make_engine(tmp_path)
    assert not engine.verify_device("device-a", "cd" * 32, "tenant-a")
    assert not authorize(engine, cert_sha256="cd" * 32).allowed
    assert not authorize(engine, device_id="unknown").allowed


def test_tenant_crossing_is_rejected(tmp_path):
    engine = make_engine(tmp_path)
    result = authorize(engine, resource_tenant_id="tenant-b")
    assert not result.allowed
    assert result.reason == "tenant_boundary_violation"


def test_least_privilege_and_sensitive_approval(tmp_path):
    engine = make_engine(tmp_path)
    assert not authorize(engine, role="viewer", action="write").allowed
    result = authorize(engine, role="admin", action="manage")
    assert not result.allowed
    assert result.reason == "privileged_operation_requires_approval"
    assert authorize(engine, role="admin", action="manage",
                     approval_granted=True).allowed


def test_device_revocation_revokes_all_device_sessions(tmp_path):
    engine = make_engine(tmp_path)
    assert engine.revoke_device("device-a")
    assert not authorize(engine).allowed
    assert not engine.session_is_active("session-a", "user-a", "tenant-a", "device-a")


def test_session_revocation_and_expiry(tmp_path):
    engine = make_engine(tmp_path)
    assert engine.revoke_session("session-a")
    assert not authorize(engine).allowed
    with pytest.raises(ValueError):
        engine.register_session("expired", "user-a", "tenant-a", "device-a",
                                time.time() - 1)


def test_replay_nonce_is_rejected(tmp_path):
    engine = make_engine(tmp_path)
    nonce = "unique-request-nonce-000001"
    assert engine.consume_nonce(nonce)
    assert not engine.consume_nonce(nonce)


def test_high_risk_request_is_blocked(tmp_path):
    engine = make_engine(tmp_path)
    result = authorize(engine, risk_score=95)
    assert not result.allowed
    assert result.reason == "high_risk_session_blocked"


def test_invalid_certificate_fingerprint_is_rejected(tmp_path):
    engine = make_engine(tmp_path)
    assert not engine.verify_device("device-a", "not-a-fingerprint", "tenant-a")
    with pytest.raises(ValueError):
        engine.register_device("bad", "tenant-a", "invalid")

def test_certificate_lookup_and_session_binding_are_device_specific(tmp_path):
    engine = make_engine(tmp_path)
    device = engine.get_device_identity(CERT)
    assert device == {"device_id": "device-a", "tenant_id": "tenant-a"}
    assert engine.bind_session("session-b", "user-b", "tenant-a", "device-a",
                               time.time() + 300)
    engine.register_device("device-b", "tenant-a", "cd" * 32)
    assert not engine.bind_session("session-b", "user-b", "tenant-a", "device-b",
                                   time.time() + 300)
    assert engine.get_device_identity("cd" * 32) == {
        "device_id": "device-b", "tenant_id": "tenant-a"
    }


def test_revoked_or_expired_session_cannot_be_rebound(tmp_path):
    engine = make_engine(tmp_path)
    assert engine.revoke_session("session-a")
    assert not engine.bind_session("session-a", "user-a", "tenant-a", "device-a",
                                   time.time() + 300)
    assert not engine.bind_session("expired", "user-a", "tenant-a", "device-a",
                                   time.time() - 1)


def test_device_identity_lookup_stops_after_device_revocation(tmp_path):
    engine = make_engine(tmp_path)
    assert engine.get_device_identity(CERT) is not None
    assert engine.revoke_device("device-a")
    assert engine.get_device_identity(CERT) is None


def test_certificate_rotation_replaces_identity_and_revokes_old_sessions(tmp_path):
    engine = make_engine(tmp_path)
    replacement = "ef" * 32
    assert engine.rotate_device_certificate("device-a", replacement)
    assert engine.get_device_identity(CERT) is None
    assert engine.get_device_identity(replacement) == {
        "device_id": "device-a", "tenant_id": "tenant-a"
    }
    assert not engine.session_is_active("session-a", "user-a", "tenant-a", "device-a")
    assert not engine.authorize(
        subject_id="user-a", tenant_id="tenant-a", role="operator",
        session_id="session-a", device_id="device-a", cert_sha256=replacement,
        resource_tenant_id="tenant-a", action="write",
    ).allowed


@pytest.mark.skipif(os.name == "nt", reason="NTFS ACLs are managed by Windows deployment policy")
def test_zero_trust_database_permissions_are_owner_only(tmp_path):
    path = tmp_path / "private" / "zero-trust.db"
    engine = ZeroTrustEngine(str(path))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
