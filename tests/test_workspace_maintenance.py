from pathlib import Path

import pytest

from nexora.security.identity import IdentityStore
from nexora.storage.sqlite import SQLiteStore
from nexora.storage.workspace_maintenance import (
    backup_all_workspaces,
    restore_all_workspaces,
    workspace_database_path,
)


def test_full_workspace_backup_and_restore(tmp_path):
    central = tmp_path / "nexora.db"
    identity = IdentityStore(str(central))
    created = identity.create_workspace(
        "Tenant", "tenant-owner@example.test", "a-strong-tenant-owner-password"
    )
    workspace_id = created["workspace"]["workspace_id"]

    tenant_db_path = workspace_database_path(central, workspace_id)
    tenant_store = SQLiteStore(str(tenant_db_path))
    tenant_store.create_note("Tenant record", "isolated payload", [], "2026-12-23T00:00:00+00:00")

    backup_dir = tmp_path / "full-backup"
    result = backup_all_workspaces(str(central), str(backup_dir))
    assert result["integrity"] == "ok"
    assert result["workspace_databases"] == 2
    assert (backup_dir / "manifest.json").is_file()

    restored_central = tmp_path / "restored.db"
    restored = restore_all_workspaces(str(backup_dir), str(restored_central))
    assert restored["restored_workspaces"] == ["default", workspace_id]

    restored_identity = IdentityStore(str(restored_central))
    assert workspace_id in restored_identity.list_workspace_ids()
    restored_tenant = SQLiteStore(str(workspace_database_path(restored_central, workspace_id)))
    notes = restored_tenant.list_notes()
    assert notes[0]["title"] == "Tenant record"


def test_workspace_restore_rejects_manifest_path_traversal(tmp_path):
    import json

    backup_dir = tmp_path / "bad-backup"
    backup_dir.mkdir()
    (backup_dir / "default.db").write_bytes(b"not a database")
    (backup_dir / "manifest.json").write_text(json.dumps({
        "format_version": 1,
        "files": [{"workspace_id": "default", "file": "../outside.db"}]
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid workspace backup manifest entry"):
        restore_all_workspaces(str(backup_dir), str(tmp_path / "restored.db"))



def test_encrypted_workspace_backup_round_trip_and_wrong_passphrase_rejection(tmp_path):
    central = tmp_path / "encrypted-source.db"
    identity = IdentityStore(str(central))
    created = identity.create_workspace(
        "Encrypted Tenant", "encrypted-owner@example.test", "a-strong-encrypted-owner-password"
    )
    workspace_id = created["workspace"]["workspace_id"]
    tenant = SQLiteStore(str(workspace_database_path(central, workspace_id)))
    tenant.create_note("Encrypted note", "sensitive workspace data", [],
                       "2026-12-23T00:00:00+00:00")

    requested_dir = tmp_path / "encrypted-backup"
    result = backup_all_workspaces(
        str(central), str(requested_dir), "a-long-encryption-passphrase"
    )
    encrypted_file = Path(result["destination"])
    assert result["encrypted"] is True
    assert result["algorithm"] == "AES-256-GCM"
    assert encrypted_file.suffix == ".nxbak"
    assert encrypted_file.is_file()
    assert not requested_dir.exists()

    restored_path = tmp_path / "encrypted-restored.db"
    with pytest.raises(ValueError, match="authentication failed"):
        restore_all_workspaces(
            str(encrypted_file), str(restored_path), "incorrect-passphrase"
        )
    assert not restored_path.exists()

    restored = restore_all_workspaces(
        str(encrypted_file), str(restored_path), "a-long-encryption-passphrase"
    )
    assert restored["integrity"] == "ok"
    assert workspace_id in restored["restored_workspaces"]
    restored_tenant = SQLiteStore(str(workspace_database_path(restored_path, workspace_id)))
    assert restored_tenant.list_notes()[0]["title"] == "Encrypted note"
