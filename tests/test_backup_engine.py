from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from nexora.storage.backup_engine import BackupEngine


def test_full_backup_verifies_and_restores_files(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "notes.txt").write_text("important project data", encoding="utf-8")
    (source / "nested").mkdir()
    (source / "nested" / "config.json").write_text('{"mode":"safe"}', encoding="utf-8")
    engine = BackupEngine(tmp_path / "repository", encryption_key=b"k" * 32)
    result = engine.create_backup(
        {"notes.txt": source / "notes.txt", "nested/config.json": source / "nested/config.json"},
        tenant_id="tenant_a",
    )
    assert result["encrypted"] is True
    assert result["new_objects"] == 2
    assert engine.verify_backup(result["backup_id"])["integrity"] == "ok"
    restored = engine.restore_backup(
        result["backup_id"], tmp_path / "restored", tenant_id="tenant_a"
    )
    assert restored["restored_files"] == 2
    assert (tmp_path / "restored/notes.txt").read_text() == "important project data"


def test_incremental_backup_deduplicates_unchanged_objects(tmp_path):
    one = tmp_path / "one.txt"
    two = tmp_path / "two.txt"
    one.write_text("same")
    two.write_text("same")
    engine = BackupEngine(tmp_path / "repo", encryption_key=b"a" * 32)
    first = engine.create_backup({"one.txt": one}, tenant_id="tenant-a")
    second = engine.create_backup(
        {"two.txt": two}, tenant_id="tenant-a",
        mode="incremental", parent_id=first["backup_id"],
    )
    assert second["new_objects"] == 0
    assert engine.verify_backup(second["backup_id"])["verified_files"] == 2
    assert engine.list_backups(tenant_id="tenant-a")[-1]["mode"] in {"full", "incremental"}


def test_incremental_cannot_reference_another_tenant(tmp_path):
    file = tmp_path / "data"
    file.write_text("x")
    engine = BackupEngine(tmp_path / "repo")
    first = engine.create_backup({"data": file}, tenant_id="tenant_a")
    with pytest.raises(PermissionError):
        engine.create_backup({"data": file}, tenant_id="tenant_b",
                             mode="incremental", parent_id=first["backup_id"])


def test_wrong_key_and_tampered_object_are_rejected(tmp_path):
    file = tmp_path / "data"
    file.write_text("secret")
    root = tmp_path / "repo"
    backup = BackupEngine(root, encryption_key=b"x" * 32).create_backup(
        {"data": file}, tenant_id="tenant_a"
    )
    with pytest.raises(ValueError, match="authentication failed"):
        BackupEngine(root, encryption_key=b"y" * 32).verify_backup(backup["backup_id"])
    engine = BackupEngine(root, encryption_key=b"x" * 32, immutable=False)
    manifest = engine._read_manifest(backup["backup_id"])
    digest = manifest["files"]["data"]["sha256"]
    object_path = engine.objects / digest[:2] / digest[2:]
    object_path.chmod(0o600)
    object_path.write_bytes(b"tampered")
    with pytest.raises(ValueError):
        engine.verify_backup(backup["backup_id"])


def test_manifest_tampering_and_tenant_restore_denied(tmp_path):
    file = tmp_path / "data"
    file.write_text("payload")
    engine = BackupEngine(tmp_path / "repo")
    backup = engine.create_backup({"data": file}, tenant_id="tenant_a")
    with pytest.raises(PermissionError):
        engine.restore_backup(backup["backup_id"], tmp_path / "out", tenant_id="tenant_b")
    manifest_path = Path(backup["manifest"])
    data = json.loads(manifest_path.read_text())
    data["tenant_id"] = "tenant_b"
    manifest_path.chmod(0o600)
    manifest_path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="authentication"):
        engine.verify_backup(backup["backup_id"])


def test_restore_requires_explicit_overwrite_and_rejects_traversal(tmp_path):
    file = tmp_path / "data"
    file.write_text("payload")
    engine = BackupEngine(tmp_path / "repo", immutable=False)
    backup = engine.create_backup({"data": file}, tenant_id="tenant_a")
    destination = tmp_path / "existing"
    destination.mkdir()
    (destination / "old").write_text("old")
    with pytest.raises(FileExistsError):
        engine.restore_backup(backup["backup_id"], destination, tenant_id="tenant_a")
    restored = engine.restore_backup(
        backup["backup_id"], destination, tenant_id="tenant_a", confirm_overwrite=True
    )
    assert restored["integrity"] == "ok"
    assert not (destination / "old").exists()
    with pytest.raises(ValueError):
        engine.create_backup({"../escape": file}, tenant_id="tenant_a")


def test_immutable_repository_blocks_retention_and_unencrypted_is_explicit(tmp_path):
    file = tmp_path / "data"
    file.write_text("payload")
    engine = BackupEngine(tmp_path / "repo")
    backup = engine.create_backup({"data": file}, tenant_id="tenant_a")
    assert backup["encrypted"] is False
    with pytest.raises(PermissionError, match="Immutable"):
        engine.apply_retention(tenant_id="tenant_a", keep_last=1)


def test_key_length_and_backup_mode_are_validated(tmp_path):
    with pytest.raises(ValueError, match="32 bytes"):
        BackupEngine(tmp_path / "repo", encryption_key=b"short")
    file = tmp_path / "data"
    file.write_text("x")
    engine = BackupEngine(tmp_path / "repo")
    with pytest.raises(ValueError, match="mode"):
        engine.create_backup({"data": file}, tenant_id="tenant_a", mode="diff")


def test_incremental_manifest_can_remove_deleted_file(tmp_path):
    first_file = tmp_path / "kept"
    removed_file = tmp_path / "removed"
    first_file.write_text("keep")
    removed_file.write_text("delete")
    engine = BackupEngine(tmp_path / "repo", encryption_key=b"z" * 32)
    first = engine.create_backup(
        {"kept.txt": first_file, "removed.txt": removed_file}, tenant_id="tenant_a"
    )
    second = engine.create_backup(
        {"kept.txt": first_file}, tenant_id="tenant_a",
        mode="incremental", parent_id=first["backup_id"],
        deleted_files=["removed.txt"],
    )
    assert engine.verify_backup(second["backup_id"])["verified_files"] == 1


def test_symlink_source_is_rejected(tmp_path):
    target = tmp_path / "real"
    target.write_text("payload")
    link = tmp_path / "link"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable on this platform")
    engine = BackupEngine(tmp_path / "repo")
    with pytest.raises(ValueError, match="symbolic link"):
        engine.create_backup({"data": link}, tenant_id="tenant_a")


def test_single_file_version_restore_is_verified_and_tenant_scoped(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("version one")
    engine = BackupEngine(tmp_path / "repo", encryption_key=b"v" * 32)
    first = engine.create_backup({"project/source.txt": source}, tenant_id="tenant_a")
    source.write_text("version two")
    second = engine.create_backup(
        {"project/source.txt": source}, tenant_id="tenant_a",
        mode="incremental", parent_id=first["backup_id"],
    )
    restored = tmp_path / "restored.txt"
    result = engine.restore_file(
        first["backup_id"], "project/source.txt", restored, tenant_id="tenant_a"
    )
    assert result["integrity"] == "ok"
    assert restored.read_text() == "version one"
    with pytest.raises(PermissionError):
        engine.restore_file(
            second["backup_id"], "project/source.txt", restored, tenant_id="tenant_b",
            confirm_overwrite=True,
        )
