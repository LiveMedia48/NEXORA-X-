"""Strict extension manifest validation and Ed25519 signature verification only."""
from __future__ import annotations
import base64, json, re
from typing import Any
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
_ID = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?$")
_CAPS = {"read:knowledge", "write:knowledge", "read:hardware", "write:hardware", "read:research", "network:outbound", "ai:inference", "simulation:run"}

def canonical_manifest(manifest: dict[str, Any]) -> bytes:
    if not isinstance(manifest, dict): raise ValueError("manifest must be an object")
    unsigned = {k: v for k, v in manifest.items() if k not in {"signature", "signing_key_id"}}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")

def validate_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, dict) or len(manifest) > 20: raise ValueError("manifest must be an object with at most 20 fields")
    required = {"id", "version", "api_version", "entrypoint", "artifact_sha256", "capabilities"}
    missing = required - set(manifest)
    if missing: raise ValueError("missing manifest fields: " + ", ".join(sorted(missing)))
    if not isinstance(manifest["id"], str) or not _ID.fullmatch(manifest["id"]): raise ValueError("invalid extension id")
    if not isinstance(manifest["version"], str) or not _VERSION.fullmatch(manifest["version"]): raise ValueError("version must be semantic major.minor.patch")
    if not isinstance(entry, str) or not entry or len(entry) > 160 or ".." in entry or entry.startswith(("/", "\\")):
    entry = manifest["entrypoint"]
    if not isinstance(entry, str) or not entry or len(entry) > 160 or ".." in entry or entry.startswith(("/", "\\")):
        raise ValueError("entrypoint must be a safe relative identifier")
    digest = manifest["artifact_sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest): raise ValueError("artifact_sha256 must be a lowercase SHA-256 digest")
    caps = manifest["capabilities"]
    if not isinstance(caps, list) or len(caps) > 20 or any(not isinstance(c, str) or c not in _CAPS for c in caps) or len(set(caps)) != len(caps):
        raise ValueError("capabilities contain unsupported or duplicate permissions")
    allowed = required | {"name", "description", "signature", "signing_key_id"}
    if set(manifest) - allowed: raise ValueError("unknown manifest fields are not permitted")
    return {"valid": True, "extension_id": manifest["id"], "version": manifest["version"],
            "capabilities": caps, "artifact_sha256": digest, "signature_present": bool(manifest.get("signature")),
            "execution": "disabled_by_design", "sandboxed": False}

def verify_ed25519_signature(manifest: dict[str, Any], public_key_b64: str) -> bool:
    validate_manifest(manifest)
    signature = manifest.get("signature")
    if not isinstance(signature, str) or len(signature) > 256: return False
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
        key.verify(base64.b64decode(signature, validate=True), canonical_manifest(manifest))
        return True
    except (ValueError, TypeError, InvalidSignature): return False
