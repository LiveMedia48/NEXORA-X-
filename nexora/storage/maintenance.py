"""SQLite backup, restore and integrity-check command line utilities."""
from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from nexora.storage.schema_version import SCHEMA_VERSION


def _integrity(path: Path) -> tuple[str, int, int]:
    with closing(sqlite3.connect(str(path))) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    return (str(result[0]) if result else "unknown", len(foreign_keys), version)


def backup_database(source_path: str, destination_path: str) -> dict[str, str | int]:
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Database file not found: {source}")
    if source == destination:
        raise ValueError("Backup destination must differ from the source database")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(str(source))) as source_db:
            with closing(sqlite3.connect(str(destination))) as backup_db:
                source_db.backup(backup_db)
                backup_db.commit()
        integrity, violations, _ = _integrity(destination)
        if integrity != "ok" or violations:
            raise sqlite3.DatabaseError("Backup integrity or foreign-key check failed")
        return {"source": str(source), "destination": str(destination),
                "size_bytes": destination.stat().st_size, "integrity": integrity}
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def restore_database(backup_path: str, destination_path: str,
                     expected_schema_version: int | None = None) -> dict[str, str | int]:
    """Atomically restore a verified backup after obtaining an exclusive DB lock.

    Stop NEXORA-X before restoring. An active writer causes a safe abort. Existing
    WAL/SHM sidecars are quarantined so stale pages cannot replay into the restored DB.
    """
    source = Path(backup_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Backup file not found: {source}")
    if source == destination:
        raise ValueError("Backup and destination must be different files")
    if expected_schema_version is None:
        expected_schema_version = SCHEMA_VERSION
    integrity, violations, version = _integrity(source)
    if integrity != "ok" or violations:
        raise sqlite3.DatabaseError("Backup failed integrity or foreign-key validation")
    if version > expected_schema_version:
        raise ValueError(
            f"Backup schema version {version} is newer than supported version "
            f"{expected_schema_version}"
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    lock_connection = None
    if destination.exists():
        try:
            lock_connection = sqlite3.connect(
                str(destination), timeout=0.25, isolation_level=None
            )
            lock_connection.execute("PRAGMA busy_timeout=250")
            lock_connection.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            if lock_connection is not None:
                lock_connection.close()
            raise RuntimeError(
                "Cannot safely restore: database is locked by an active process. "
                "Stop NEXORA-X and retry."
            ) from exc

    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.restore")
    sidecars = [Path(f"{destination}-wal"), Path(f"{destination}-shm")]
    quarantined: list[tuple[Path, Path]] = []
    try:
        with closing(sqlite3.connect(str(source))) as source_db:
            with closing(sqlite3.connect(str(temporary))) as target_db:
                source_db.backup(target_db)
                target_db.commit()
        copied_integrity, copied_violations, copied_version = _integrity(temporary)
        if copied_integrity != "ok" or copied_violations or copied_version != version:
            raise sqlite3.DatabaseError("Restored temporary database failed verification")

        if lock_connection is not None:
            lock_connection.execute("ROLLBACK")
            lock_connection.close()
            lock_connection = None

        for sidecar in sidecars:
            if sidecar.exists():
                parked = sidecar.with_name(f".{sidecar.name}.{uuid4().hex}.stale")
                os.replace(sidecar, parked)
                quarantined.append((sidecar, parked))
        try:
            os.replace(temporary, destination)
        except Exception:
            for original, parked in reversed(quarantined):
                if parked.exists():
                    os.replace(parked, original)
            quarantined.clear()
            raise
        parked_files = [parked for _, parked in quarantined]
        quarantined.clear()
        for parked in parked_files:
            parked.unlink(missing_ok=True)
    finally:
        if lock_connection is not None:
            try:
                lock_connection.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            lock_connection.close()
        temporary.unlink(missing_ok=True)
        for original, parked in quarantined:
            if parked.exists() and not original.exists():
                os.replace(parked, original)
            else:
                parked.unlink(missing_ok=True)
    return {"backup": str(source), "destination": str(destination),
            "schema_version": version, "integrity": "ok"}


def check_database(database_path: str) -> dict[str, str]:
    path = Path(database_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database file not found: {path}")
    integrity, violations, version = _integrity(path)
    return {"database": str(path), "integrity": integrity,
            "foreign_key_violations": str(violations), "schema_version": str(version)}


def main() -> None:
    parser = argparse.ArgumentParser(description="NEXORA-X SQLite maintenance")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Create and verify a SQLite backup")
    backup.add_argument("--source", required=True)
    backup.add_argument("--destination", required=True)
    restore = commands.add_parser("restore", help="Restore a verified backup while the app is stopped")
    restore.add_argument("--backup", required=True)
    restore.add_argument("--destination", required=True)
    check = commands.add_parser("check", help="Check SQLite database integrity")
    check.add_argument("--database", required=True)
    args = parser.parse_args()
    if args.command == "backup":
        print(backup_database(args.source, args.destination))
    elif args.command == "restore":
        print(restore_database(args.backup, args.destination))
    else:
        print(check_database(args.database))


if __name__ == "__main__":
    main()
