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
