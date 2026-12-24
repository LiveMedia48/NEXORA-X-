"""Strict extension manifest validation and Ed25519 signature verification only."""
from __future__ import annotations

import base64
import json
import re
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

_EXTENSION_ID = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_VERSION = re.compile(r"^[0-9]+[.][0-9]+[.][0-9]+(?:[-+][A-Za-z0-9.-]+)?$")
_ALLOWED_CAPABILITIES = {
    "read:knowledge", "write:knowledge", "read:hardware", "write:hardware",
    "read:research", "network:outbound", "ai:inference", "simulation:run",
}


def canonical_manifest(manifest: dict[str, Any]) -> bytes:
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be an object")
    unsigned = {key: value for key, value in manifest.items()
                if key not in {"signature", "signing_key_id"}}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def validate_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, dict) or len(manifest) > 20:
        raise ValueError("manifest must be an object with at most 20 fields")
    required = {"id", "version", "api_version", "entrypoint",
                "artifact_sha256", "capabilities"}
    missing = required - set(manifest)
    if missing:
        raise ValueError("missing manifest fields: " + ", ".join(sorted(missing)))
    if not isinstance(manifest["id"], str) or not _EXTENSION_ID.fullmatch(manifest["id"]):
        raise ValueError("invalid extension id")
    if not isinstance(manifest["version"], str) or not _VERSION.fullmatch(manifest["version"]):
        raise ValueError("version must be semantic major.minor.patch")
    if manifest["api_version"] != "1":
        raise ValueError("unsupported extension API version")
    entry = manifest["entrypoint"]
    if (not isinstance(entry, str) or not entry or len(entry) > 160
            or ".." in entry or entry.startswith(("/", chr(92)))):
        raise ValueError("entrypoint must be a safe relative identifier")
    digest = manifest["artifact_sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("artifact_sha256 must be a lowercase SHA-256 digest")
    capabilities = manifest["capabilities"]
    if (not isinstance(capabilities, list) or len(capabilities) > 20
            or any(not isinstance(item, str) or item not in _ALLOWED_CAPABILITIES
                   for item in capabilities)
            or len(set(capabilities)) != len(capabilities)):
        raise ValueError("capabilities contain unsupported or duplicate permissions")
    allowed = required | {"name", "description", "signature", "signing_key_id"}
    if set(manifest) - allowed:
        raise ValueError("unknown manifest fields are not permitted")
    return {
        "valid": True,
        "extension_id": manifest["id"],
        "version": manifest["version"],
        "capabilities": capabilities,
        "artifact_sha256": digest,
        "signature_present": bool(manifest.get("signature")),
        "execution": "requires_signed_manifest_and_configured_oci_runtime",
        "sandboxed": False,
    }


def verify_ed25519_signature(manifest: dict[str, Any], public_key_b64: str) -> bool:
    validate_manifest(manifest)
    signature = manifest.get("signature")
    if not isinstance(signature, str) or len(signature) > 256:
        return False
    try:
        key_bytes = base64.b64decode(public_key_b64, validate=True)
        signature_bytes = base64.b64decode(signature, validate=True)
        key = Ed25519PublicKey.from_public_bytes(key_bytes)
        key.verify(signature_bytes, canonical_manifest(manifest))
        return True
    except (ValueError, TypeError, InvalidSignature):
        return False
