"""Local-only enrollment and revocation tools for the NEXORA-X protected core.

Run this command on the Main Server from a trusted administrator session.
It intentionally exposes no network endpoint for device enrollment.
"""
from __future__ import annotations

import argparse
import getpass
import json
import sqlite3
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes

from nexora.config import settings
from nexora.security.audit import audit_log
from nexora.security.zero_trust import ZeroTrustEngine


def certificate_fingerprint(certificate_path: str) -> str:
    """Return the SHA-256 fingerprint of the leaf certificate's DER encoding."""
    raw = Path(certificate_path).read_bytes()
    try:
        certificate = x509.load_pem_x509_certificate(raw)
    except ValueError:
        certificate = x509.load_der_x509_certificate(raw)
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
    enroll.add_argument("--certificate", required=True, help="PEM or DER leaf certificate file")
    enroll.add_argument("--database")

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
            fingerprint = certificate_fingerprint(args.certificate)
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
