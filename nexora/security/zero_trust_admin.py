"""Local-only enrollment and revocation tools for the NEXORA-X protected core.

Run this command on the Main Server from a trusted administrator session.
It intentionally exposes no network endpoint for device enrollment.
"""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import (
    dsa, ec, ed25519, ed448, padding, rsa,
)
from cryptography.x509.oid import ExtendedKeyUsageOID
from datetime import datetime, timezone

from nexora.config import settings
from nexora.security.audit import audit_log
from nexora.storage.database import sqlite3
from nexora.security.zero_trust import ZeroTrustEngine


def _load_certificate(certificate_path: str) -> x509.Certificate:
    raw = Path(certificate_path).read_bytes()
    try:
        return x509.load_pem_x509_certificate(raw)
    except ValueError:
        return x509.load_der_x509_certificate(raw)


def certificate_fingerprint(certificate_path: str) -> str:
    """Return the SHA-256 fingerprint of the leaf certificate's DER encoding."""
    return _load_certificate(certificate_path).fingerprint(hashes.SHA256()).hex()


def verify_device_certificate(certificate_path: str, ca_certificate_path: str,
                              expected_device_id: str) -> str:
    """Validate a device leaf certificate directly against the configured device CA."""
    certificate = _load_certificate(certificate_path)
    ca_certificate = _load_certificate(ca_certificate_path)
    now = datetime.now(timezone.utc)
    for item, label in ((certificate, "device certificate"), (ca_certificate, "device CA")):
        not_before = getattr(item, "not_valid_before_utc", None)
        not_after = getattr(item, "not_valid_after_utc", None)
        if not_before is None:
            not_before = item.not_valid_before.replace(tzinfo=timezone.utc)
        if not_after is None:
            not_after = item.not_valid_after.replace(tzinfo=timezone.utc)
        if not_before > now or not_after <= now:
            raise ValueError(f"The {label} is not currently valid")
    try:
        constraints = ca_certificate.extensions.get_extension_for_class(
            x509.BasicConstraints
        ).value
        if not constraints.ca:
            raise ValueError("The supplied certificate is not a CA certificate")
        ca_usage = ca_certificate.extensions.get_extension_for_class(x509.KeyUsage).value
        if not ca_usage.key_cert_sign:
            raise ValueError("The supplied CA certificate cannot sign certificates")
        leaf_constraints = certificate.extensions.get_extension_for_class(
            x509.BasicConstraints
        ).value
        if leaf_constraints.ca:
            raise ValueError("A CA certificate cannot be enrolled as a device")
        usage = certificate.extensions.get_extension_for_class(x509.KeyUsage).value
        if not usage.digital_signature:
            raise ValueError("Device certificate must permit digital signatures")
        extended = certificate.extensions.get_extension_for_class(
            x509.ExtendedKeyUsage
        ).value
        if ExtendedKeyUsageOID.CLIENT_AUTH not in extended:
            raise ValueError("Device certificate must include clientAuth EKU")
    except x509.ExtensionNotFound as exc:
        raise ValueError("Device and CA certificates require BasicConstraints, KeyUsage and clientAuth extensions") from exc
    if certificate.issuer != ca_certificate.subject:
        raise ValueError("Device certificate was not issued by the supplied device CA")
    try:
        uris = certificate.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value.get_values_for_type(x509.UniformResourceIdentifier)
    except x509.ExtensionNotFound as exc:
        raise ValueError("Device certificate must include a device URI SAN") from exc
    if f"urn:nexora:device:{expected_device_id}" not in uris:
        raise ValueError("Device certificate URI SAN does not match --device-id")
    public_key = ca_certificate.public_key()
    signature = certificate.signature
    signed_data = certificate.tbs_certificate_bytes
    digest = certificate.signature_hash_algorithm
    if digest is not None and digest.digest_size < 32:
        raise ValueError("Device certificate signature hash must be SHA-256 or stronger")
    try:
        if isinstance(public_key, rsa.RSAPublicKey):
            public_key.verify(signature, signed_data, padding.PKCS1v15(), digest)
        elif isinstance(public_key, ec.EllipticCurvePublicKey):
            public_key.verify(signature, signed_data, ec.ECDSA(digest))
        elif isinstance(public_key, dsa.DSAPublicKey):
            public_key.verify(signature, signed_data, digest)
        elif isinstance(public_key, (ed25519.Ed25519PublicKey, ed448.Ed448PublicKey)):
            public_key.verify(signature, signed_data)
        else:
            raise ValueError("Unsupported device CA public-key algorithm")
    except InvalidSignature as exc:
        raise ValueError("Device certificate signature does not match the supplied CA") from exc
    return certificate.fingerprint(hashes.SHA256()).hex()


def _database_path(value: str | None) -> str:
    return (
        value
        or settings.zero_trust_database_path
        or str(Path(settings.database_path).with_name("nexora-zero-trust.db"))
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nexora-zero-trust",
        description="Manage device enrollment on the Main Server (local administrator only).",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    enroll = commands.add_parser("enroll", help="Enroll a device certificate")
    enroll.add_argument("--device-id", required=True)
    enroll.add_argument("--tenant-id", required=True)
    enroll.add_argument("--certificate", required=True, help="PEM or DER device leaf certificate")
    enroll.add_argument("--ca-certificate", required=True,
                        help="PEM or DER trusted device CA certificate")
    enroll.add_argument("--database")

    rotate = commands.add_parser("rotate", help="Rotate a device certificate and revoke its active sessions")
    rotate.add_argument("--device-id", required=True)
    rotate.add_argument("--certificate", required=True, help="PEM or DER replacement leaf certificate")
    rotate.add_argument("--ca-certificate", required=True, help="PEM or DER trusted device CA certificate")
    rotate.add_argument("--database")

    revoke = commands.add_parser("revoke", help="Revoke a device and its active sessions")
    revoke.add_argument("--device-id", required=True)
    revoke.add_argument("--database")

    listing = commands.add_parser("list", help="List enrolled and revoked devices")
    listing.add_argument("--tenant-id")
    listing.add_argument("--database")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    engine = ZeroTrustEngine(_database_path(args.database))

    try:
        if args.command == "enroll":
            if not 1 <= len(args.device_id) <= 128 or not 1 <= len(args.tenant_id) <= 128:
                parser.error("device-id and tenant-id must contain 1 to 128 characters")
            fingerprint = verify_device_certificate(args.certificate, args.ca_certificate, args.device_id)
            actor = getpass.getuser()
            audit_log.record(actor, "zero_trust_device_enrollment_attempted",
                             args.device_id, outcome="attempted",
                             details={"tenant_id": args.tenant_id,
                                      "certificate_sha256": fingerprint})
            engine.register_device(args.device_id, args.tenant_id, fingerprint)
            audit_log.record(actor, "zero_trust_device_enrolled", args.device_id,
                             outcome="success",
                             details={"tenant_id": args.tenant_id,
                                      "certificate_sha256": fingerprint})
            print(json.dumps({
                "status": "enrolled",
                "device_id": args.device_id,
                "tenant_id": args.tenant_id,
                "certificate_sha256": fingerprint,
            }, sort_keys=True))
            return 0

        if args.command == "rotate":
            if not 1 <= len(args.device_id) <= 128:
                parser.error("device-id must contain 1 to 128 characters")
            fingerprint = verify_device_certificate(
                args.certificate, args.ca_certificate, args.device_id
            )
            actor = getpass.getuser()
            audit_log.record(actor, "zero_trust_device_certificate_rotation_attempted",
                             args.device_id, outcome="attempted",
                             details={"certificate_sha256": fingerprint})
            if not engine.rotate_device_certificate(args.device_id, fingerprint):
                print(json.dumps({"status": "not_found_or_disabled",
                                  "device_id": args.device_id}))
                return 1
            audit_log.record(actor, "zero_trust_device_certificate_rotated",
                             args.device_id, outcome="success",
                             details={"certificate_sha256": fingerprint})
            print(json.dumps({"status": "rotated", "device_id": args.device_id,
                              "certificate_sha256": fingerprint}, sort_keys=True))
            return 0

        if args.command == "revoke":
            actor = getpass.getuser()
            audit_log.record(actor, "zero_trust_device_revocation_attempted",
                             args.device_id, outcome="attempted")
            if not engine.revoke_device(args.device_id):
                audit_log.record(actor, "zero_trust_device_revocation_not_found",
                                 args.device_id, outcome="not_found")
                print(json.dumps({"status": "not_found", "device_id": args.device_id}))
                return 1
            audit_log.record(actor, "zero_trust_device_revoked", args.device_id,
                             outcome="success")
            print(json.dumps({"status": "revoked", "device_id": args.device_id}))
            return 0

        devices = engine.list_devices(args.tenant_id)
        audit_log.record(getpass.getuser(), "zero_trust_device_inventory_read",
                         args.tenant_id or "*", outcome="success",
                         details={"count": len(devices)})
        print(json.dumps(devices, sort_keys=True, default=str))
        return 0
    except (OSError, ValueError, PermissionError, sqlite3.IntegrityError) as exc:
        print(f"nexora-zero-trust: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
