"""PostgreSQL application-data backend with pooled connections and tenant RLS.

This backend is deliberately separate from PostgresQueueStore: queue persistence
does not imply that application or identity data has moved to PostgreSQL.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool


_MIGRATIONS: tuple[tuple[int, str, str, str], ...] = (
    (1, "tenant_application_storage", """
        CREATE TABLE nexora_workspaces (
            workspace_id VARCHAR(64) PRIMARY KEY,
            name VARCHAR(120) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        INSERT INTO nexora_workspaces(workspace_id,name)
        VALUES ('default','Default workspace') ON CONFLICT DO NOTHING;

        CREATE TABLE nexora_app_records (
            workspace_id VARCHAR(64) NOT NULL REFERENCES nexora_workspaces(workspace_id),
            namespace VARCHAR(100) NOT NULL,
            record_id VARCHAR(255) NOT NULL,
            payload JSONB NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY(workspace_id, namespace, record_id)
        );
        CREATE INDEX idx_nexora_records_updated
            ON nexora_app_records(workspace_id, namespace, updated_at DESC);
        CREATE INDEX idx_nexora_records_payload_gin
            ON nexora_app_records USING GIN(payload jsonb_path_ops);

        CREATE TABLE nexora_identity_users (
            user_id UUID PRIMARY KEY,
            workspace_id VARCHAR(64) NOT NULL REFERENCES nexora_workspaces(workspace_id),
            email VARCHAR(254) NOT NULL,
            password_hash CHAR(64) NOT NULL,
            password_salt CHAR(32) NOT NULL,
            role VARCHAR(16) NOT NULL CHECK(role IN ('admin','operator','viewer')),
            disabled BOOLEAN NOT NULL DEFAULT false,
            email_verified BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(workspace_id, email),
            UNIQUE(workspace_id, user_id)
        );
        CREATE INDEX idx_nexora_users_workspace_created
            ON nexora_identity_users(workspace_id, created_at DESC);

        CREATE TABLE nexora_identity_sessions (
            session_id UUID PRIMARY KEY,
            workspace_id VARCHAR(64) NOT NULL,
            user_id UUID NOT NULL,
            token_hash CHAR(64) NOT NULL UNIQUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at TIMESTAMPTZ NOT NULL,
            last_used_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            FOREIGN KEY(workspace_id,user_id)
                REFERENCES nexora_identity_users(workspace_id,user_id) ON DELETE CASCADE
        );
        CREATE INDEX idx_nexora_sessions_expiry
            ON nexora_identity_sessions(workspace_id,expires_at)
            WHERE revoked_at IS NULL;

        ALTER TABLE nexora_app_records ENABLE ROW LEVEL SECURITY;
        ALTER TABLE nexora_app_records FORCE ROW LEVEL SECURITY;
        CREATE POLICY nexora_records_tenant ON nexora_app_records
          USING (workspace_id = current_setting('nexora.workspace_id', true))
          WITH CHECK (workspace_id = current_setting('nexora.workspace_id', true));

        ALTER TABLE nexora_identity_users ENABLE ROW LEVEL SECURITY;
        ALTER TABLE nexora_identity_users FORCE ROW LEVEL SECURITY;
        CREATE POLICY nexora_users_tenant ON nexora_identity_users
          USING (workspace_id = current_setting('nexora.workspace_id', true))
          WITH CHECK (workspace_id = current_setting('nexora.workspace_id', true));

        ALTER TABLE nexora_identity_sessions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE nexora_identity_sessions FORCE ROW LEVEL SECURITY;
        CREATE POLICY nexora_sessions_tenant ON nexora_identity_sessions
          USING (workspace_id = current_setting('nexora.workspace_id', true))
          WITH CHECK (workspace_id = current_setting('nexora.workspace_id', true));
    """, """
        DROP TABLE IF EXISTS nexora_identity_sessions;
        DROP TABLE IF EXISTS nexora_identity_users;
        DROP TABLE IF EXISTS nexora_app_records;
        DROP TABLE IF EXISTS nexora_workspaces;
    """),
    (2, "sqlite_import_staging", """
        CREATE TABLE nexora_legacy_rows (
            workspace_id VARCHAR(64) NOT NULL REFERENCES nexora_workspaces(workspace_id),
            source_label VARCHAR(200) NOT NULL,
            source_table VARCHAR(128) NOT NULL,
            source_key TEXT NOT NULL,
            payload JSONB NOT NULL,
            checksum CHAR(64) NOT NULL,
            imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY(workspace_id,source_label,source_table,source_key)
        );
        CREATE INDEX idx_nexora_legacy_source
            ON nexora_legacy_rows(workspace_id,source_label,source_table);
        ALTER TABLE nexora_legacy_rows ENABLE ROW LEVEL SECURITY;
        ALTER TABLE nexora_legacy_rows FORCE ROW LEVEL SECURITY;
        CREATE POLICY nexora_legacy_rows_tenant ON nexora_legacy_rows
          USING (workspace_id = current_setting('nexora.workspace_id', true))
          WITH CHECK (workspace_id = current_setting('nexora.workspace_id', true));
    """, """
        DROP TABLE IF EXISTS nexora_legacy_rows;
    """),
)


class PostgresApplicationStore:
    """Tenant-scoped PostgreSQL store for durable application records.

    Use a dedicated non-superuser database role without BYPASSRLS. Every data
    operation must run inside transaction(workspace_id); RLS is a second guard.
    """

    def __init__(self, database_url: str, *, min_size: int = 1,
                 max_size: int = 10, timeout: float = 10.0) -> None:
        if not database_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL")
        if not 1 <= min_size <= max_size <= 64:
            raise ValueError("pool sizes must satisfy 1 <= min_size <= max_size <= 64")
        self.pool = ConnectionPool(
            conninfo=database_url, min_size=min_size, max_size=max_size,
            timeout=timeout, kwargs={"row_factory": dict_row}, open=True,
        )

    def close(self) -> None:
        self.pool.close()

    @contextmanager
    def transaction(self, workspace_id: str) -> Iterator[Any]:
        if not isinstance(workspace_id, str) or not 1 <= len(workspace_id) <= 64:
            raise ValueError("A valid workspace_id is required")
        with self.pool.connection() as connection:
            with connection.transaction():
                connection.execute(
                    "SELECT set_config('nexora.workspace_id', %s, true)",
                    (workspace_id,),
                )
                yield connection

    def migrate(self) -> list[int]:
        """Apply checksummed, transaction-safe migrations under a cluster lock."""
        applied: list[int] = []
        with self.pool.connection() as connection:
            with connection.transaction():
                connection.execute("SELECT pg_advisory_xact_lock(%s)", (0x4E45584F524158,))
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS nexora_schema_migrations (
                        version INTEGER PRIMARY KEY,
                        name TEXT NOT NULL,
                        checksum TEXT NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                """)
                rows = connection.execute(
                    "SELECT version,checksum FROM nexora_schema_migrations"
                ).fetchall()
                known = {int(row["version"]): row["checksum"] for row in rows}
                supported = {migration[0] for migration in _MIGRATIONS}
                unknown = set(known) - supported
                if unknown:
                    raise RuntimeError(f"Database contains unsupported migration versions: {sorted(unknown)}")
                import hashlib
                for version, name, up, _down in _MIGRATIONS:
                    checksum = hashlib.sha256(up.encode("utf-8")).hexdigest()
                    if version in known:
                        if known[version] != checksum:
                            raise RuntimeError(f"Migration {version} checksum mismatch")
                        continue
                    connection.execute(up)
                    connection.execute(
                        "INSERT INTO nexora_schema_migrations(version,name,checksum) VALUES(%s,%s,%s)",
                        (version, name, checksum),
                    )
                    applied.append(version)
        return applied

    def rollback_latest(self, *, confirm_destructive: bool = False) -> int:
        """Rollback the latest migration; schema/data removal requires explicit opt-in."""
        if not confirm_destructive:
            raise PermissionError("Set confirm_destructive=True after a verified backup")
        with self.pool.connection() as connection:
            with connection.transaction():
                connection.execute("SELECT pg_advisory_xact_lock(%s)", (0x4E45584F524158,))
                row = connection.execute(
                    "SELECT version FROM nexora_schema_migrations ORDER BY version DESC LIMIT 1"
                ).fetchone()
                if row is None:
                    raise RuntimeError("No migration is applied")
                version = int(row["version"])
                migration = next((m for m in _MIGRATIONS if m[0] == version), None)
                if migration is None:
                    raise RuntimeError(f"No rollback is defined for migration {version}")
                connection.execute(migration[3])
                connection.execute(
                    "DELETE FROM nexora_schema_migrations WHERE version=%s", (version,)
                )
                return version

    def ensure_workspace(self, workspace_id: str, name: str) -> None:
        """Create workspace metadata idempotently; IDs are validated before SQL."""
        if not isinstance(workspace_id, str) or not 1 <= len(workspace_id) <= 64:
            raise ValueError("workspace_id must contain 1 to 64 characters")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise ValueError("workspace name must contain 1 to 120 characters")
        with self.transaction(workspace_id) as connection:
            connection.execute("""
                INSERT INTO nexora_workspaces(workspace_id,name)
                VALUES (%s,%s) ON CONFLICT(workspace_id) DO NOTHING
            """, (workspace_id, name.strip()))

    def put_record(self, workspace_id: str, namespace: str, record_id: str,
                   payload: dict[str, Any]) -> None:
        if not namespace or len(namespace) > 100 or not record_id or len(record_id) > 255:
            raise ValueError("Invalid namespace or record_id")
        with self.transaction(workspace_id) as connection:
            connection.execute("""
                INSERT INTO nexora_app_records
                    (workspace_id,namespace,record_id,payload)
                VALUES (%s,%s,%s,%s)
                ON CONFLICT(workspace_id,namespace,record_id)
                DO UPDATE SET payload=EXCLUDED.payload,updated_at=now()
            """, (workspace_id, namespace, record_id, Jsonb(payload)))

    def get_record(self, workspace_id: str, namespace: str,
                   record_id: str) -> dict[str, Any] | None:
        with self.transaction(workspace_id) as connection:
            return connection.execute("""
                SELECT record_id,payload,created_at,updated_at
                FROM nexora_app_records
                WHERE workspace_id=%s AND namespace=%s AND record_id=%s
            """, (workspace_id, namespace, record_id)).fetchone()

    def list_records(self, workspace_id: str, namespace: str,
                     limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000 or offset < 0:
            raise ValueError("limit must be 1..1000 and offset must be non-negative")
        with self.transaction(workspace_id) as connection:
            return connection.execute("""
                SELECT record_id,payload,created_at,updated_at
                FROM nexora_app_records WHERE workspace_id=%s AND namespace=%s
                ORDER BY updated_at DESC,record_id LIMIT %s OFFSET %s
            """, (workspace_id, namespace, limit, offset)).fetchall()

    def delete_record(self, workspace_id: str, namespace: str, record_id: str) -> bool:
        with self.transaction(workspace_id) as connection:
            cursor = connection.execute("""
                DELETE FROM nexora_app_records
                WHERE workspace_id=%s AND namespace=%s AND record_id=%s
            """, (workspace_id, namespace, record_id))
            return cursor.rowcount == 1

    def health_check(self) -> dict[str, Any]:
        with self.pool.connection() as connection:
            row = connection.execute(
                "SELECT current_database() AS database, now() AS checked_at"
            ).fetchone()
        return {"status": "ok", "backend": "postgresql", **row}
