"""Full backup and restore for the central identity DB and isolated workspace DBs."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from nexora.storage.maintenance import backup_database, restore_database, _integrity
from nexora.storage.schema_version import SCHEMA_VERSION


def workspace_database_path(central_path: str | Path, workspace_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id):
        raise ValueError("Invalid workspace ID")
    central = Path(central_path).expanduser().resolve()
    return central.parent / (central.stem + "_workspaces") / f"{workspace_id}.db"


def workspace_ids(central_path: str | Path) -> list[str]:
    with closing(sqlite3.connect(str(Path(central_path).expanduser().resolve()))) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='workspaces'"
        ).fetchone()
        if not exists:
            return ["default"]
        rows = db.execute("SELECT workspace_id FROM workspaces ORDER BY created_at").fetchall()
    return [str(row[0]) for row in rows]


def backup_all_workspaces(source_path: str, destination_dir: str) -> dict[str, object]:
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
        return {"destination": str(target), "workspace_databases": len(files),
                "integrity": "ok", "manifest": str(target / "manifest.json")}
    except Exception:
        for item in target.iterdir():
            item.unlink(missing_ok=True)
        target.rmdir()
        raise


def restore_all_workspaces(backup_dir: str, destination_path: str) -> dict[str, object]:
    source = Path(backup_dir).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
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
    if args.command == "backup":
        print(backup_all_workspaces(args.source, args.destination_dir))
    else:
        print(restore_all_workspaces(args.backup_dir, args.destination))


if __name__ == "__main__":
    main()
