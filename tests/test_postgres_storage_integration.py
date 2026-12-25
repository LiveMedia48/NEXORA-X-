"""Live PostgreSQL application-storage tests; use a dedicated non-superuser role."""
from __future__ import annotations

import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from nexora.storage.postgres import PostgresApplicationStore

URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DATABASE_URL is not configured")


def test_migrations_tenant_rls_and_transactional_record_lifecycle():
    store = PostgresApplicationStore(URL, min_size=1, max_size=3)
    workspace_a = "it_a_" + uuid4().hex[:20]
    workspace_b = "it_b_" + uuid4().hex[:20]
    namespace = "integration"
    record_id = uuid4().hex
    try:
        assert set(store.migrate()).issubset({1, 2})
        store.ensure_workspace(workspace_a, "Integration A")
        store.ensure_workspace(workspace_b, "Integration B")
        store.put_record(workspace_a, namespace, record_id, {"tenant": "a", "version": 1})
        assert store.get_record(workspace_a, namespace, record_id)["payload"] == {
            "tenant": "a", "version": 1
        }
        assert store.get_record(workspace_b, namespace, record_id) is None
        assert store.list_records(workspace_a, namespace, limit=10)[0]["record_id"] == record_id
        assert store.delete_record(workspace_a, namespace, record_id)
        assert store.get_record(workspace_a, namespace, record_id) is None

        # Explicitly attempt a cross-tenant write under tenant B's transaction.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with store.transaction(workspace_b) as connection:
                connection.execute("""
                    INSERT INTO nexora_app_records
                        (workspace_id,namespace,record_id,payload)
                    VALUES (%s,%s,%s,%s)
                """, (workspace_a, namespace, record_id, Jsonb({"bad": True})))
        with pytest.raises(PermissionError):
            store.rollback_latest()
        assert store.rollback_latest(confirm_destructive=True) == 2
        assert store.rollback_latest(confirm_destructive=True) == 1
    finally:
        store.close()


def test_postgres_store_rejects_missing_workspace_context_before_query():
    store = PostgresApplicationStore(URL, min_size=1, max_size=1)
    try:
        with pytest.raises(ValueError, match="workspace_id"):
            with store.transaction(""):
                pass
    finally:
        store.close()
