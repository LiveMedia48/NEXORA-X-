"""SQLite-compatible connection factory with optional SQLCipher encryption."""
from __future__ import annotations

import sqlite3 as _sqlite_std
from nexora.config import settings

# CLI backup/restore commands may import this module without the API entry point.
# Resolve the optional database key from Vault before selecting the DB driver.
if settings.vault_addr and settings.database_encryption_key is None:
    from nexora.security.vault import load_vault_secrets
    load_vault_secrets(settings)

if settings.database_encryption_key:
    try:
        import sqlcipher3 as sqlite3
    except ImportError as exc:
        raise RuntimeError("DATABASE_ENCRYPTION_KEY is set but SQLCipher is unavailable; install pip install -e '.[sqlcipher]'") from exc
else:
    sqlite3 = _sqlite_std


def connect(*args, **kwargs):
    connection = sqlite3.connect(*args, **kwargs)
    if settings.database_encryption_key:
        key = settings.database_encryption_key.get_secret_value()
        if len(key) < 32:
            connection.close()
            raise RuntimeError("DATABASE_ENCRYPTION_KEY must contain at least 32 characters")
        # Hex-encoded raw key bytes avoid SQL quoting/injection and preserve arbitrary
        # operator-generated key material. The key is never logged or returned.
        connection.execute(f"PRAGMA key = \"x'{key.encode('utf-8').hex()}'\"")
        connection.execute("PRAGMA cipher_memory_security = ON")
        try:
            connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.DatabaseError:
            connection.close()
            raise RuntimeError("Database encryption key is invalid or database is not SQLCipher-encrypted")
    return connection
