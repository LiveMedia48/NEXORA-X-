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
    source=None
    try:
        # Open the legacy plaintext database through SQLCipher's empty-key mode,
        # then export into a separately keyed attached database. Python's stdlib
        # sqlite3 backup API rejects SQLCipher connection objects.
        source=sqlcipher3.connect(str(path),timeout=5)
        source.execute("PRAGMA key = ''")
        source.execute("SELECT count(*) FROM sqlite_master").fetchone()
        source.execute("PRAGMA cipher_memory_security = ON")
        escaped_path=str(temporary).replace("'","''")
        hex_key=key.encode("utf-8").hex()
        source.execute(f"ATTACH DATABASE '{escaped_path}' AS encrypted KEY \"x'{hex_key}'\"")
        source.execute("SELECT sqlcipher_export('encrypted')")
        source.execute("DETACH DATABASE encrypted")
        source.close(); source=None
        verify=sqlcipher3.connect(str(temporary))
        try:
            verify.execute(f"PRAGMA key = \"x'{hex_key}'\"")
            check=verify.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0]!="ok": raise RuntimeError(f"SQLCipher verification failed for {path.name}")
            verify.execute("SELECT count(*) FROM sqlite_master").fetchone()
        finally: verify.close()
        os.replace(temporary,path)
        return {"path":str(path),"encrypted":True,"size_bytes":path.stat().st_size}
    except Exception:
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
    if not settings.database_encryption_key:
        parser.error("Set DATABASE_ENCRYPTION_KEY to a random value of at least 32 characters")
    results=encrypt_all_databases(args.database_path,settings.database_encryption_key.get_secret_value())
    for item in results: print(f"Encrypted {item['path']} ({item['size_bytes']} bytes)")


if __name__=="__main__": main()
