"""Offline in-place SQLCipher migration for the central and workspace databases.

Stop all NEXORA-X API/worker processes before running this command. Each file is
converted into a verified encrypted temporary database and atomically replaced.
"""
from __future__ import annotations
import argparse
import os
import sqlite3 as plain_sqlite
from pathlib import Path
from uuid import uuid4

from nexora.config import settings


def encrypt_database_file(path: Path, key: str) -> dict[str, object]:
    if len(key)<32: raise ValueError("DATABASE_ENCRYPTION_KEY must contain at least 32 characters")
    if not path.is_file(): raise FileNotFoundError(path)
    try: import sqlcipher3
    except ImportError as exc: raise RuntimeError("Install SQLCipher with pip install -e '.[sqlcipher]'") from exc
    temporary=path.with_name(f".{path.name}.{uuid4().hex}.sqlcipher")
    source=None; target=None
    try:
        source=plain_sqlite.connect(str(path),timeout=5)
        checkpoint=source.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if checkpoint and int(checkpoint[0]) != 0:
            raise RuntimeError("Database WAL is busy; stop all NEXORA-X processes before encryption")
        target=sqlcipher3.connect(str(temporary),timeout=5)
        hex_key=key.encode("utf-8").hex()
        target.execute('PRAGMA key = "x\'' + hex_key + '\'"')
        target.execute("PRAGMA cipher_memory_security = ON")
        # Use sqlite3.iterdump: backup() rejects connections from different C extensions.
        for statement in source.iterdump():
            target.execute(statement)
        user_version=int(source.execute("PRAGMA user_version").fetchone()[0])
        application_id=int(source.execute("PRAGMA application_id").fetchone()[0])
        target.execute(f"PRAGMA user_version = {user_version}")
        target.execute(f"PRAGMA application_id = {application_id}")
        target.commit()
        check=target.execute("PRAGMA integrity_check").fetchone()
        violations=target.execute("PRAGMA foreign_key_check").fetchall()
        if not check or check[0]!="ok" or violations: raise RuntimeError("SQLCipher integrity validation failed")
        target.close(); target=None
        source.close(); source=None
        # Remove only checkpointed sidecars after the source handle is closed.
        for suffix in ("-wal", "-shm"):
            Path(str(path)+suffix).unlink(missing_ok=True)
        verify=sqlcipher3.connect(str(temporary))
        try:
            verify.execute('PRAGMA key = "x\'' + hex_key + '\'"')
            verify.execute("SELECT count(*) FROM sqlite_master").fetchone()
            check=verify.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0]!="ok": raise RuntimeError("Encrypted database could not be reopened")
        finally: verify.close()
        os.replace(temporary,path)
        return {"path":str(path),"encrypted":True,"size_bytes":path.stat().st_size}
    except Exception:
        if target is not None: target.close()
        if source is not None: source.close()
        temporary.unlink(missing_ok=True)
        raise

def encrypt_all_databases(database_path: str, key: str) -> list[dict[str, object]]:
    central=Path(database_path).expanduser().resolve()
    candidates=[]
    if central.is_file(): candidates.append(central)
    workspace_dir=central.parent/(central.stem+"_workspaces")
    if workspace_dir.is_dir(): candidates.extend(sorted(p for p in workspace_dir.glob("*.db") if p.is_file()))
    if not candidates: raise FileNotFoundError("No NEXORA-X database files were found")
    return [encrypt_database_file(path,key) for path in candidates]


def main() -> None:
    parser=argparse.ArgumentParser(description="Encrypt existing NEXORA-X SQLite databases using SQLCipher")
    parser.add_argument("--database-path",default=settings.database_path)
    args=parser.parse_args()
    if settings.vault_addr and settings.database_encryption_key is None:
        from nexora.security.vault import load_vault_secrets
        load_vault_secrets(settings)
    if not settings.database_encryption_key:
        parser.error("Set DATABASE_ENCRYPTION_KEY directly or provide it through Vault")
    results=encrypt_all_databases(args.database_path,settings.database_encryption_key.get_secret_value())
    for item in results: print(f"Encrypted {item['path']} ({item['size_bytes']} bytes)")


if __name__=="__main__": main()
