"""Full backup and restore for the central identity DB and isolated workspace DBs."""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
from nexora.storage.database import sqlite3, connect
import stat
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from nexora.storage.maintenance import backup_database, restore_database, _integrity
from nexora.storage.schema_version import SCHEMA_VERSION


def workspace_database_path(central_path: str | Path, workspace_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id):
        raise ValueError("Invalid workspace ID")
    central = Path(central_path).expanduser().resolve()
    return central.parent / (central.stem + "_workspaces") / f"{workspace_id}.db"


def workspace_ids(central_path: str | Path) -> list[str]:
    with closing(connect(str(Path(central_path).expanduser().resolve()))) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='workspaces'"
        ).fetchone()
        if not exists:
            return ["default"]
        rows = db.execute("SELECT workspace_id FROM workspaces ORDER BY created_at").fetchall()
    return [str(row[0]) for row in rows]


_BACKUP_MAGIC = b"NEXORA-X-ENC-BACKUP-V1"
_BACKUP_KDF_ITERATIONS = 600_000


def _backup_key(passphrase: str, salt: bytes) -> bytes:
    if not isinstance(passphrase, str) or len(passphrase) < 12:
        raise ValueError("Backup encryption passphrase must contain at least 12 characters")
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                     salt=salt, iterations=_BACKUP_KDF_ITERATIONS)
    return kdf.derive(passphrase.encode("utf-8"))


def _encrypt_backup_directory(source: Path, destination: Path,
                               passphrase: str) -> Path:
    if destination.exists():
        raise FileExistsError(f"Encrypted backup already exists: {destination}")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as zipped:
        for file_path in sorted(source.rglob("*")):
            if file_path.is_file():
                zipped.write(file_path, file_path.relative_to(source).as_posix())
    salt, nonce = os.urandom(16), os.urandom(12)
    aad = _BACKUP_MAGIC + salt
    ciphertext = AESGCM(_backup_key(passphrase, salt)).encrypt(
        nonce, archive.getvalue(), aad
    )
    payload = aad + nonce + ciphertext
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(payload)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def _decrypt_backup_file(source: Path, destination_dir: Path,
                         passphrase: str) -> None:
    payload = source.read_bytes()
    header_size = len(_BACKUP_MAGIC) + 16 + 12
    if len(payload) <= header_size or not payload.startswith(_BACKUP_MAGIC):
        raise ValueError("Encrypted backup format is invalid")
    offset = len(_BACKUP_MAGIC)
    salt, nonce = payload[offset:offset + 16], payload[offset + 16:header_size]
    aad = _BACKUP_MAGIC + salt
    try:
        plaintext = AESGCM(_backup_key(passphrase, salt)).decrypt(
            nonce, payload[header_size:], aad
        )
    except Exception as exc:
        raise ValueError("Backup authentication failed; check the passphrase and file integrity") from exc
    destination_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(io.BytesIO(plaintext), "r") as zipped:
            for item in zipped.infolist():
                normalized = item.filename.replace("\\", "/")
                relative = PurePosixPath(normalized)
                if (relative.is_absolute() or ".." in relative.parts
                        or not relative.parts or ":" in relative.parts[0]):
                    raise ValueError("Encrypted backup contains an unsafe archive path")
                mode = (item.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    raise ValueError("Encrypted backup must not contain symbolic links")
                target = (destination_dir / Path(*relative.parts)).resolve()
                if not target.is_relative_to(destination_dir.resolve()):
                    raise ValueError("Encrypted backup path escapes the extraction directory")
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zipped.open(item, "r") as source_handle, target.open("xb") as target_handle:
                        shutil.copyfileobj(source_handle, target_handle)
    except zipfile.BadZipFile as exc:
        raise ValueError("Encrypted backup archive is invalid") from exc


def backup_all_workspaces(source_path: str, destination_dir: str,
                          encryption_passphrase: str | None = None) -> dict[str, object]:
    source = Path(source_path).expanduser().resolve()
    target = Path(destination_dir).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Database file not found: {source}")
    target.mkdir(parents=True, exist_ok=False)
    files: list[dict[str, str]] = []
    try:
        backup_database(str(source), str(target / "default.db"))
        files.append({"workspace_id": "default", "file": "default.db"})
        ids = workspace_ids(source)
        for workspace_id in ids:
            if workspace_id == "default":
                continue
            tenant_source = workspace_database_path(source, workspace_id)
            if tenant_source.is_file():
                file_name = f"{workspace_id}.db"
                backup_database(str(tenant_source), str(target / file_name))
                files.append({"workspace_id": workspace_id, "file": file_name})
        manifest = {
            "format_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "workspaces": ids,
            "files": files,
        }
        (target / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        if encryption_passphrase:
            encrypted_path = _encrypt_backup_directory(
                target, target.with_suffix(".nxbak"), encryption_passphrase
            )
            shutil.rmtree(target)
            return {"destination": str(encrypted_path), "workspace_databases": len(files),
                    "integrity": "ok", "encrypted": True, "algorithm": "AES-256-GCM",
                    "kdf": "PBKDF2-HMAC-SHA256", "manifest": "encrypted"}
        return {"destination": str(target), "workspace_databases": len(files),
                "integrity": "ok", "encrypted": False,
                "manifest": str(target / "manifest.json")}
    except Exception:
        for item in target.iterdir():
            item.unlink(missing_ok=True)
        target.rmdir()
        raise


def restore_all_workspaces(backup_dir: str, destination_path: str,
                            encryption_passphrase: str | None = None) -> dict[str, object]:
    source = Path(backup_dir).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if source.is_file():
        if not encryption_passphrase:
            raise ValueError("BACKUP_ENCRYPTION_PASSPHRASE is required to restore an encrypted backup")
        with tempfile.TemporaryDirectory(prefix="nexora-backup-restore-") as temporary:
            extracted = Path(temporary)
            _decrypt_backup_file(source, extracted, encryption_passphrase)
            return restore_all_workspaces(str(extracted), str(destination))
    manifest_path = source / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Workspace backup manifest.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format_version") != 1 or not isinstance(manifest.get("files"), list):
        raise ValueError("Unsupported workspace backup manifest")
    planned: list[tuple[str, Path, Path]] = []
    seen: set[str] = set()
    for item in manifest["files"]:
        workspace_id, file_name = item.get("workspace_id"), item.get("file")
        expected_name = "default.db" if workspace_id == "default" else f"{workspace_id}.db"
        if (not isinstance(workspace_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id)
                or workspace_id in seen
                or file_name != expected_name):
            raise ValueError("Invalid workspace backup manifest entry")
        seen.add(workspace_id)
        backup_file = (source / file_name).resolve()
        if backup_file.parent != source or not backup_file.is_file():
            raise FileNotFoundError(f"Workspace backup database missing: {file_name}")
        integrity, violations, version = _integrity(backup_file)
        if integrity != "ok" or violations or version > SCHEMA_VERSION:
            raise sqlite3.DatabaseError(f"Workspace backup failed validation: {file_name}")
        target_file = destination if workspace_id == "default" else workspace_database_path(
            destination, workspace_id
        )
        planned.append((workspace_id, backup_file, target_file))
    if "default" not in seen:
        raise ValueError("Workspace backup must include the default identity database")
    # Validate every source database before changing any destination.
    restored: list[str] = []
    for workspace_id, backup_file, target_file in planned:
        restore_database(str(backup_file), str(target_file), SCHEMA_VERSION)
        restored.append(workspace_id)
    return {"destination": str(destination), "restored_workspaces": restored,
            "integrity": "ok"}


def main() -> None:
    parser = argparse.ArgumentParser(description="NEXORA-X full workspace maintenance")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup")
    backup.add_argument("--source", required=True)
    backup.add_argument("--destination-dir", required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("--backup-dir", required=True)
    restore.add_argument("--destination", required=True)
    args = parser.parse_args()
    passphrase = os.environ.get("BACKUP_ENCRYPTION_PASSPHRASE")
    if args.command == "backup":
        print(backup_all_workspaces(args.source, args.destination_dir, passphrase))
    else:
        print(restore_all_workspaces(args.backup_dir, args.destination, passphrase))


if __name__ == "__main__":
    main()
