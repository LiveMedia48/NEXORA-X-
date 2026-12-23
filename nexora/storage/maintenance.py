"""SQLite backup and integrity-check command line utilities."""
from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def backup_database(source_path: str, destination_path: str) -> dict[str, str | int]:
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Database file not found: {source}")
    if source == destination:
        raise ValueError("Backup destination must differ from the source database")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidental overwrite, including a concurrent race.
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(str(source))) as source_db:
            with closing(sqlite3.connect(str(destination))) as backup_db:
                source_db.backup(backup_db)
                backup_db.commit()
                result = backup_db.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise sqlite3.DatabaseError("Backup integrity check failed")
        return {"source": str(source), "destination": str(destination),
                "size_bytes": destination.stat().st_size, "integrity": "ok"}
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def check_database(database_path: str) -> dict[str, str]:
    path = Path(database_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database file not found: {path}")
    with closing(sqlite3.connect(str(path))) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
    status = str(integrity[0]) if integrity else "unknown"
    return {"database": str(path), "integrity": status,
            "foreign_key_violations": str(len(foreign_keys))}


def main() -> None:
    parser = argparse.ArgumentParser(description="NEXORA-X SQLite maintenance")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Create and verify a SQLite backup")
    backup.add_argument("--source", required=True)
    backup.add_argument("--destination", required=True)
    check = commands.add_parser("check", help="Check SQLite database integrity")
    check.add_argument("--database", required=True)
    args = parser.parse_args()
    if args.command == "backup":
        print(backup_database(args.source, args.destination))
    else:
        print(check_database(args.database))


if __name__ == "__main__":
    main()
