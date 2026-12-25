"""Content-addressed, encrypted and verifiable NEXORA-X backup engine.

The repository stores immutable-by-default backup manifests and deduplicated objects.
Encryption keys are supplied by an external KMS/secret manager and are never persisted.
This local backend is not a substitute for provider-enforced WORM/Object Lock.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Mapping
from uuid import uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_FORMAT = "nexora-x-backup-v1"
_MAGIC = b"NEXORA-X-OBJ1"
_ID = re.compile(r"^[0-9a-f]{32}$")
_TENANT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _safe_name(value: str) -> str:
    path = PurePosixPath(value.replace("\\", "/"))
    if (not value or path.is_absolute() or not path.parts
            or any(part in {"", ".", ".."} for part in path.parts)
            or ":" in path.parts[0]):
        raise ValueError("Backup path must be a safe relative path")
    return path.as_posix()


def _key_bytes(key: bytes | bytearray | None) -> bytes | None:
    if key is None:
        return None
    result = bytes(key)
    if len(result) != 32:
        raise ValueError("Backup encryption key must be exactly 32 bytes")
    return result


class BackupEngine:
    """Create, verify, restore and retain tenant-scoped backup snapshots.

    Incremental manifests describe a complete point-in-time file set but only new
    content-addressed objects are written. Existing objects are never overwritten.
    """

    def __init__(self, root: str | Path, *, encryption_key: bytes | None = None,
                 immutable: bool = True) -> None:
        self.root = Path(root).expanduser().resolve()
        self.objects = self.root / "objects"
        self.manifests = self.root / "backups"
        self.key = _key_bytes(encryption_key)
        self.encryption_key = (HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                                    info=b"NEXORA-X backup object encryption v1").derive(self.key)
                              if self.key else None)
        self.manifest_key = (HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                                  info=b"NEXORA-X backup manifest authentication v1").derive(self.key)
                             if self.key else None)
        self.immutable = immutable
        self.objects.mkdir(parents=True, exist_ok=True)
        self.manifests.mkdir(parents=True, exist_ok=True)

    def _manifest_path(self, backup_id: str) -> Path:
        if not _ID.fullmatch(backup_id):
            raise ValueError("Invalid backup ID")
        return self.manifests / f"{backup_id}.json"

    def _read_manifest(self, backup_id: str) -> dict:
        path = self._manifest_path(backup_id)
        if path.is_symlink() or not path.is_file():
            raise ValueError("Backup manifest must be a regular file")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
            raise ValueError("Backup manifest structure is invalid")
        checksum = data.pop("manifest_auth", None)
        expected = self._manifest_auth(data)
        if not isinstance(checksum, str) or not hmac.compare_digest(checksum, expected):
            raise ValueError("Backup manifest authentication failed (checksum mismatch)")
        data["manifest_auth"] = checksum
        if data.get("format") != _FORMAT or data.get("backup_id") != backup_id:
            raise ValueError("Unsupported or mismatched backup manifest")
        if not _TENANT.fullmatch(str(data.get("tenant_id", ""))):
            raise ValueError("Invalid tenant in backup manifest")
        return data

    def _manifest_auth(self, data: dict) -> str:
        payload = _canonical(data)
        if self.key:
            return hmac.new(self.manifest_key, payload, hashlib.sha256).hexdigest()
        return hashlib.sha256(payload).hexdigest()

    def _encode_object(self, digest: str, content: bytes) -> bytes:
        if self.key is None:
            return content
        nonce = os.urandom(12)
        aad = (_MAGIC + digest.encode("ascii"))
        return _MAGIC + nonce + AESGCM(self.encryption_key).encrypt(nonce, content, aad)

    def _decode_object(self, digest: str, payload: bytes) -> bytes:
        if self.key is None:
            if payload.startswith(_MAGIC):
                raise ValueError("Encrypted backup requires the external recovery key")
            return payload
        if not payload.startswith(_MAGIC) or len(payload) < len(_MAGIC) + 28:
            raise ValueError("Backup object encryption header is invalid")
        nonce = payload[len(_MAGIC):len(_MAGIC) + 12]
        try:
            return AESGCM(self.encryption_key).decrypt(
                nonce, payload[len(_MAGIC) + 12:],
                _MAGIC + digest.encode("ascii"))
        except Exception as exc:
            raise ValueError("Backup object authentication failed; verify recovery key") from exc

    def create_backup(self, files: Mapping[str, str | Path], *, tenant_id: str,
                      mode: str = "full", parent_id: str | None = None,
                      metadata: Mapping[str, object] | None = None,
                      deleted_files: tuple[str, ...] | list[str] = ()) -> dict:
        if not _TENANT.fullmatch(tenant_id):
            raise ValueError("Invalid tenant_id")
        if mode not in {"full", "incremental"}:
            raise ValueError("mode must be full or incremental")
        parent = None
        if mode == "incremental":
            if not parent_id:
                raise ValueError("Incremental backup requires parent_id")
            parent = self._read_manifest(parent_id)
            if parent["tenant_id"] != tenant_id:
                raise PermissionError("Incremental parent belongs to another tenant")
        elif parent_id is not None:
            raise ValueError("Full backups cannot specify parent_id")

        entries = dict(parent["files"]) if parent else {}
        for deleted_name in deleted_files:
            entries.pop(_safe_name(str(deleted_name)), None)
        written_objects = 0
        for logical_name, source_value in files.items():
            name = _safe_name(str(logical_name))
            original_source = Path(source_value).expanduser()
            if original_source.is_symlink():
                raise ValueError(f"Backup source must not be a symbolic link: {name}")
            source = original_source.resolve(strict=True)
            if not source.is_file():
                raise ValueError(f"Backup source must be a regular file: {name}")
            content = source.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            object_path = self.objects / digest[:2] / digest[2:]
            if not object_path.exists():
                object_path.parent.mkdir(parents=True, exist_ok=True)
                payload = self._encode_object(digest, content)
                try:
                    with object_path.open("xb") as handle:
                        handle.write(payload)
                        handle.flush()
                        os.fsync(handle.fileno())
                    written_objects += 1
                    if self.immutable:
                        object_path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
                except FileExistsError:
                    existing = self._decode_object(digest, object_path.read_bytes())
                    if not hmac.compare_digest(hashlib.sha256(existing).hexdigest(), digest):
                        raise ValueError(f"Existing content-addressed object is corrupt: {digest}")
            else:
                existing = self._decode_object(digest, object_path.read_bytes())
                if not hmac.compare_digest(hashlib.sha256(existing).hexdigest(), digest):
                    raise ValueError(f"Existing content-addressed object is corrupt: {digest}")
            entries[name] = {"sha256": digest, "size": len(content),
                             "object": f"objects/{digest[:2]}/{digest[2:]}"}

        backup_id = uuid4().hex
        manifest = {
            "format": _FORMAT, "backup_id": backup_id,
            "tenant_id": tenant_id, "mode": mode,
            "parent_id": parent_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "encrypted": self.key is not None,
            "files": dict(sorted(entries.items())),
            "metadata": dict(metadata or {}),
        }
        manifest["manifest_auth"] = self._manifest_auth(manifest)
        path = self._manifest_path(backup_id)
        with path.open("x", encoding="utf-8") as handle:
            json.dump(manifest, handle, sort_keys=True, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        if self.immutable:
            path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        return {"backup_id": backup_id, "tenant_id": tenant_id, "mode": mode,
                "file_count": len(entries), "new_objects": written_objects,
                "encrypted": self.key is not None, "manifest": str(path)}

    def verify_backup(self, backup_id: str, *, tenant_id: str | None = None) -> dict:
        manifest = self._read_manifest(backup_id)
        if tenant_id is not None and not hmac.compare_digest(
                manifest["tenant_id"], tenant_id):
            raise PermissionError("Backup belongs to another tenant")
        verified = 0
        total_bytes = 0
        for name, entry in manifest["files"].items():
            _safe_name(name)
            digest = entry.get("sha256", "")
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Invalid object digest in manifest")
            expected_path = f"objects/{digest[:2]}/{digest[2:]}"
            if entry.get("object") != expected_path:
                raise ValueError("Manifest object path does not match digest")
            payload_path = self.objects / digest[:2] / digest[2:]
            if not payload_path.is_file() or payload_path.is_symlink():
                raise FileNotFoundError(f"Backup object missing: {digest}")
            content = self._decode_object(digest, payload_path.read_bytes())
            if len(content) != entry.get("size") or not hmac.compare_digest(
                    hashlib.sha256(content).hexdigest(), digest):
                raise ValueError(f"Backup object integrity check failed: {name}")
            verified += 1
            total_bytes += len(content)
        return {"backup_id": backup_id, "tenant_id": manifest["tenant_id"],
                "verified_files": verified, "verified_bytes": total_bytes,
                "integrity": "ok", "encrypted": manifest["encrypted"]}

    def restore_backup(self, backup_id: str, destination: str | Path, *,
                       tenant_id: str, confirm_overwrite: bool = False) -> dict:
        manifest = self._read_manifest(backup_id)
        if not hmac.compare_digest(manifest["tenant_id"], tenant_id):
            raise PermissionError("Backup belongs to another tenant")
        self.verify_backup(backup_id, tenant_id=tenant_id)
        target = Path(destination).expanduser().resolve()
        if target == self.root or self.root in target.parents:
            raise ValueError("Restore destination must be outside the backup repository")
        if target.exists() and not confirm_overwrite:
            raise FileExistsError("Restore destination exists; explicit overwrite confirmation required")
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.restore-", dir=target.parent))
        parked = None
        try:
            for name, entry in manifest["files"].items():
                relative = _safe_name(name)
                output = staging.joinpath(*PurePosixPath(relative).parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                digest = entry["sha256"]
                payload = (self.objects / digest[:2] / digest[2:]).read_bytes()
                content = self._decode_object(digest, payload)
                if hashlib.sha256(content).hexdigest() != digest:
                    raise ValueError("Restore object checksum mismatch")
                with output.open("xb") as handle:
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
            if target.exists():
                parked = target.with_name(f".{target.name}.pre-restore-{uuid4().hex}")
                os.replace(target, parked)
            try:
                os.replace(staging, target)
            except Exception:
                if parked is not None and parked.exists():
                    os.replace(parked, target)
                    parked = None
                raise
            if parked is not None:
                shutil.rmtree(parked) if parked.is_dir() else parked.unlink()
            return {"backup_id": backup_id, "tenant_id": tenant_id,
                    "destination": str(target), "restored_files": len(manifest["files"]),
                    "integrity": "ok"}
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)

    def restore_file(self, backup_id: str, logical_path: str, destination: str | Path, *,
                     tenant_id: str, confirm_overwrite: bool = False) -> dict:
        """Restore one file version after verifying the complete recovery point."""
        manifest = self._read_manifest(backup_id)
        if not hmac.compare_digest(manifest["tenant_id"], tenant_id):
            raise PermissionError("Backup belongs to another tenant")
        name = _safe_name(logical_path)
        entry = manifest["files"].get(name)
        if entry is None:
            raise FileNotFoundError(f"File is not present in this recovery point: {name}")
        self.verify_backup(backup_id, tenant_id=tenant_id)
        target = Path(destination).expanduser().resolve()
        if target == self.root or self.root in target.parents:
            raise ValueError("Restore destination must be outside the backup repository")
        if target.exists() and not confirm_overwrite:
            raise FileExistsError("Restore destination exists; explicit overwrite confirmation required")
        if target.exists() and not target.is_file():
            raise ValueError("Single-file restore destination must be a file")
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = entry["sha256"]
        payload = (self.objects / digest[:2] / digest[2:]).read_bytes()
        content = self._decode_object(digest, payload)
        if len(content) != entry["size"] or hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("Single-file restore integrity check failed")
        temporary = target.with_name(f".{target.name}.restore-{uuid4().hex}")
        try:
            with temporary.open("xb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return {"backup_id": backup_id, "tenant_id": tenant_id,
                "file": name, "destination": str(target),
                "integrity": "ok", "restored_bytes": len(content)}

    def list_backups(self, *, tenant_id: str | None = None) -> list[dict]:
        items = []
        for path in sorted(self.manifests.glob("*.json")):
            try:
                manifest = self._read_manifest(path.stem)
                if tenant_id is None or hmac.compare_digest(manifest["tenant_id"], tenant_id):
                    items.append({key: manifest[key] for key in
                                  ("backup_id", "tenant_id", "mode", "parent_id",
                                   "created_at", "encrypted")})
            except (ValueError, OSError, json.JSONDecodeError):
                continue
        return items

    def apply_retention(self, *, tenant_id: str, keep_last: int) -> dict:
        if self.immutable:
            raise PermissionError("Immutable repository prevents retention deletion; use provider lifecycle policy")
        if not _TENANT.fullmatch(tenant_id) or keep_last < 1:
            raise ValueError("Valid tenant_id and keep_last >= 1 are required")
        manifests = sorted(self.list_backups(tenant_id=tenant_id),
                           key=lambda item: item["created_at"], reverse=True)
        removed = manifests[keep_last:]
        for item in removed:
            self._manifest_path(item["backup_id"]).unlink()
        referenced = set()
        for item in self.list_backups():
            manifest = self._read_manifest(item["backup_id"])
            referenced.update(entry["sha256"] for entry in manifest["files"].values())
        deleted_objects = 0
        for path in self.objects.glob("*/*"):
            digest = path.parent.name + path.name
            if digest not in referenced:
                path.chmod(stat.S_IWUSR | stat.S_IRUSR)
                path.unlink()
                deleted_objects += 1
        return {"removed_backups": len(removed), "deleted_objects": deleted_objects}
