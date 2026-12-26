from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from nexora.security.zero_trust import ZeroTrustEngine
from nexora.security.zero_trust_admin import audit_log, certificate_fingerprint, main, verify_device_certificate


def make_certificate(path, ca_path, device_id="host-01"):
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NEXORA test CA")])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name).issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=True, encipher_only=False, decipher_only=False,
        ), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NEXORA test device")])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False,
            crl_sign=False, encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName([
            x509.UniformResourceIdentifier(f"urn:nexora:device:{device_id}")
        ]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return certificate


def test_certificate_fingerprint_matches_x509_sha256(tmp_path):
    certificate_path = tmp_path / "device.pem"
    ca_path = tmp_path / "device-ca.pem"
    certificate = make_certificate(certificate_path, ca_path)
    expected = certificate.fingerprint(hashes.SHA256()).hex()
    assert certificate_fingerprint(str(certificate_path)) == expected
    assert verify_device_certificate(str(certificate_path), str(ca_path), "host-01") == expected


def test_local_admin_cli_enroll_list_and_revoke(tmp_path, capsys, monkeypatch):
    events = []
    monkeypatch.setattr(audit_log, "record", lambda actor, action, resource, outcome="success", details=None: events.append((action, outcome)))
    certificate_path = tmp_path / "device.pem"
    ca_path = tmp_path / "device-ca.pem"
    make_certificate(certificate_path, ca_path)
    database = str(tmp_path / "policy.db")

    assert main([
        "enroll", "--device-id", "host-01", "--tenant-id", "workspace-01",
        "--certificate", str(certificate_path), "--ca-certificate", str(ca_path),
        "--database", database,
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
