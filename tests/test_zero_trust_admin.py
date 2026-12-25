from datetime import datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from nexora.security.zero_trust import ZeroTrustEngine
from nexora.security.zero_trust_admin import audit_log, certificate_fingerprint, main


def make_certificate(path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NEXORA test device")])
    now = datetime.utcnow()
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return certificate


def test_certificate_fingerprint_matches_x509_sha256(tmp_path):
    certificate_path = tmp_path / "device.pem"
    certificate = make_certificate(certificate_path)
    assert certificate_fingerprint(str(certificate_path)) == certificate.fingerprint(
        hashes.SHA256()
    ).hex()


def test_local_admin_cli_enroll_list_and_revoke(tmp_path, capsys, monkeypatch):
    events = []
    monkeypatch.setattr(audit_log, "record", lambda actor, action, resource, outcome="success", details=None: events.append((action, outcome)))
    certificate_path = tmp_path / "device.pem"
    make_certificate(certificate_path)
    database = str(tmp_path / "policy.db")

    assert main([
        "enroll", "--device-id", "host-01", "--tenant-id", "workspace-01",
        "--certificate", str(certificate_path), "--database", database,
    ]) == 0
    assert '"status": "enrolled"' in capsys.readouterr().out

    assert main(["list", "--database", database]) == 0
    listed = capsys.readouterr().out
    assert "host-01" in listed and "workspace-01" in listed

    engine = ZeroTrustEngine(database)
    assert engine.get_device_identity(certificate_fingerprint(str(certificate_path))) is not None

    assert main(["revoke", "--device-id", "host-01", "--database", database]) == 0
    assert '"status": "revoked"' in capsys.readouterr().out
    assert engine.get_device_identity(certificate_fingerprint(str(certificate_path))) is None
    assert [action for action, _ in events] == [
        "zero_trust_device_enrollment_attempted",
        "zero_trust_device_enrolled",
        "zero_trust_device_inventory_read",
        "zero_trust_device_revocation_attempted",
        "zero_trust_device_revoked",
    ]
