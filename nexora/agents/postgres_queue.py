"""PostgreSQL-backed distributed agent queue using transactional SKIP LOCKED leases.

This is an optional queue backend. Tenant application records remain in the
existing workspace-isolated SQLite stores; this module centralizes task delivery,
leases, retries and results for API/worker replicas.
"""
from __future__ import annotations

import atexit
import json
from datetime import datetime, timedelta, timezone
from threading import RLock
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

try:
    from psycopg_pool import ConnectionPool
except ImportError:
    ConnectionPool = None

from nexora.performance.resource_manager import resource_manager

from nexora.storage.tenancy import get_current_workspace


def _datetime(value: str | datetime) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class PostgresQueueStore:
    """A multi-process/multi-host queue with transactional claim fencing."""

    def __init__(self, database_url: str, connect_timeout: int = 5,
                 pool_size: int | None = None,
                 cluster_max_workers: int | None = None) -> None:
        if not database_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("POSTGRES_QUEUE_URL must be a PostgreSQL connection URL")
        if not 1 <= connect_timeout <= 30:
            raise ValueError("connect_timeout must be between 1 and 30 seconds")
        if pool_size is not None and (isinstance(pool_size, bool) or not 1 <= pool_size <= 64):
            raise ValueError("pool_size must be between 1 and 64")
        if cluster_max_workers is not None and (
            isinstance(cluster_max_workers, bool) or not 1 <= cluster_max_workers <= 4096
        ):
            raise ValueError("cluster_max_workers must be between 1 and 4096")
        self.database_url = database_url
        self.connect_timeout = connect_timeout
        self.pool_size = pool_size or resource_manager.worker_limit(maximum=16)
        self.cluster_max_workers = cluster_max_workers
        self._initialized = False
        self._lock = RLock()
        self._pool = None
        self._pool_opened = False
        if ConnectionPool is not None:
            self._pool = ConnectionPool(
                conninfo=self.database_url, min_size=1, max_size=self.pool_size,
                timeout=float(connect_timeout), kwargs={"row_factory": dict_row}, open=False,
            )
            atexit.register(self.close)

    def _connect(self):
        return psycopg.connect(
            self.database_url, connect_timeout=self.connect_timeout, row_factory=dict_row
        )

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        if self._pool is None:
            connection = self._connect()
            try:
                with connection:
                    yield connection
            finally:
                connection.close()
        else:
            if not self._pool_opened:
                with self._lock:
                    if not self._pool_opened:
                        self._pool.open(wait=False)
                        self._pool_opened = True
            with self._pool.connection() as connection:
                yield connection

    def pool_status(self) -> dict[str, Any]:
        if self._pool is None:
            return {"enabled": False, "reason": "Install the optional psycopg-pool extra.",
                    "configured_max_size": self.pool_size,
                    "cluster_max_workers": self.cluster_max_workers}
        return {"enabled": True, "opened": self._pool_opened,
                "configured_max_size": self.pool_size,
                "cluster_max_workers": self.cluster_max_workers,
                "pool": self._pool.get_stats() if self._pool_opened else {}}

    def close(self) -> None:
        if self._pool is not None and self._pool_opened:
            self._pool.close()
            self._pool_opened = False

    def _ensure_schema(self) -> None:
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            with self._connection() as connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS nexora_agent_tasks (
                        task_id TEXT PRIMARY KEY,
                        workspace_id VARCHAR(64) NOT NULL,
                        agent_name VARCHAR(100) NOT NULL,
                        tool_name VARCHAR(100) NOT NULL,
                        input_json JSONB NOT NULL,
                        status VARCHAR(16) NOT NULL
                            CHECK (status IN ('queued','running','completed','failed','cancelled')),
                        created_at TIMESTAMPTZ NOT NULL,
                        updated_at TIMESTAMPTZ NOT NULL,
                        result_json JSONB,
                        error TEXT,
                        attempts SMALLINT NOT NULL DEFAULT 0 CHECK (attempts >= 0),
                        max_attempts SMALLINT NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
                        worker_id VARCHAR(128),
                        lease_expires_at TIMESTAMPTZ
                    )
                """)
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS idx_nexora_queue_claim
                    ON nexora_agent_tasks(workspace_id,status,created_at,task_id)
                """)
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS idx_nexora_queue_lease
                    ON nexora_agent_tasks(status,lease_expires_at)
                    WHERE status='running'
                """)
            self._initialized = True

    @staticmethod
    def _record(row: dict[str, Any]) -> dict[str, Any]:
        created = row["created_at"]
        raw_input = row["input_json"]
        raw_result = row["result_json"]
        return {
            "task_id": row["task_id"], "agent_name": row["agent_name"],
            "tool_name": row["tool_name"],
            "input_data": raw_input if isinstance(raw_input, dict) else json.loads(raw_input),
            "status": row["status"],
            "created_at": created.isoformat() if isinstance(created, datetime) else str(created),
            "result": raw_result if isinstance(raw_result, dict) or raw_result is None
                else json.loads(raw_result),
            "error": row["error"], "worker_id": row["worker_id"],
            "attempts": int(row["attempts"]), "max_attempts": int(row["max_attempts"]),
        }

    def enqueue_task(self, task: dict[str, Any], max_attempts: int = 3) -> dict[str, Any]:
        if not 1 <= int(max_attempts) <= 10:
            raise ValueError("max_attempts must be between 1 and 10")
        self._ensure_schema()
        now = datetime.now(timezone.utc)
        created = _datetime(task["created_at"])
        with self._connection() as connection:
            connection.execute("""
                INSERT INTO nexora_agent_tasks
                    (task_id,workspace_id,agent_name,tool_name,input_json,status,
                     created_at,updated_at,max_attempts)
                VALUES (%s,%s,%s,%s,%s,'queued',%s,%s,%s)
            """, (
                task["task_id"], get_current_workspace(), task["agent_name"],
                task["tool_name"], Jsonb(task["input_data"]), created, now, max_attempts,
            ))
        queued = dict(task)
        queued.update(status="queued", attempts=0, max_attempts=max_attempts,
                      worker_id=None, result=None, error=None)
        return queued

    def claim_next_task(self, worker_id: str, lease_seconds: int = 60) -> dict[str, Any] | None:
        if not worker_id or len(worker_id) > 128 or not 1 <= lease_seconds <= 3600:
            raise ValueError("worker_id and a lease between 1 and 3600 seconds are required")
        self._ensure_schema()
        workspace = get_current_workspace()
        now = datetime.now(timezone.utc)
        with self._connection() as connection:
            connection.execute("""
                UPDATE nexora_agent_tasks
                SET status=CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                    error=CASE WHEN attempts >= max_attempts
                        THEN 'Worker lease expired after maximum attempts' ELSE NULL END,
                    worker_id=NULL, lease_expires_at=NULL, updated_at=%s
                WHERE workspace_id=%s AND status='running'
                  AND lease_expires_at IS NOT NULL AND lease_expires_at <= %s
            """, (now, workspace, now))
            if self.cluster_max_workers is not None:
                # Serialize cross-workspace claims so concurrent API/worker hosts
                # cannot exceed the configured cluster-wide active-task budget.
                connection.execute("SELECT pg_advisory_xact_lock(1346458439, 1)")
                active = connection.execute("""
                    SELECT count(*) AS active
                    FROM nexora_agent_tasks
                    WHERE status='running' AND lease_expires_at > %s
                """, (now,)).fetchone()
                if int(active["active"]) >= self.cluster_max_workers:
                    return None
            row = connection.execute("""
                WITH candidate AS (
                    SELECT task_id FROM nexora_agent_tasks
                    WHERE workspace_id=%s AND status='queued'
                    ORDER BY created_at,task_id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                UPDATE nexora_agent_tasks AS task
                SET status='running', worker_id=%s, attempts=task.attempts+1,
                    lease_expires_at=%s, updated_at=%s, error=NULL
                FROM candidate
                WHERE task.task_id=candidate.task_id
                RETURNING task.*
            """, (workspace, worker_id, now + timedelta(seconds=lease_seconds), now)).fetchone()
        return self._record(row) if row else None

    def finish_queued_task(self, task_id: str, worker_id: str, status: str,
                           result: dict[str, Any] | None = None,
                           error: str | None = None) -> bool:
        if status not in {"completed", "failed"}:
            raise ValueError("Invalid terminal task status")
        self._ensure_schema()
        with self._connection() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks
                SET status=%s,result_json=%s,error=%s,worker_id=NULL,
                    lease_expires_at=NULL,updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='running' AND worker_id=%s
                RETURNING task_id
            """, (status, Jsonb(result) if result is not None else None, error,
                  datetime.now(timezone.utc), task_id, get_current_workspace(),
                  worker_id)).fetchone()
        return row is not None

    def cancel_queued_task(self, task_id: str) -> bool:
        self._ensure_schema()
        with self._connection() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks SET status='cancelled',
                    error='Cancelled by user',updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='queued'
                RETURNING task_id
            """, (datetime.now(timezone.utc), task_id, get_current_workspace())).fetchone()
        return row is not None

    def retry_task(self, task_id: str) -> bool:
        self._ensure_schema()
        with self._connection() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks SET status='queued',result_json=NULL,error=NULL,
                    attempts=0,worker_id=NULL,lease_expires_at=NULL,updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='failed'
                RETURNING task_id
            """, (datetime.now(timezone.utc), task_id, get_current_workspace())).fetchone()
        return row is not None

    def recover_interrupted_tasks(self) -> int:
        self._ensure_schema()
        now = datetime.now(timezone.utc)
        with self._connection() as connection:
            rows = connection.execute("""
                UPDATE nexora_agent_tasks SET status='queued',worker_id=NULL,
                    lease_expires_at=NULL,updated_at=%s
                WHERE status='running' AND lease_expires_at IS NOT NULL
                  AND lease_expires_at<=%s AND attempts<max_attempts
                RETURNING task_id
            """, (now, now)).fetchall()
        return len(rows)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        self._ensure_schema()
        with self._connection() as connection:
            row = connection.execute("""
                SELECT * FROM nexora_agent_tasks
                WHERE task_id=%s AND workspace_id=%s
            """, (task_id, get_current_workspace())).fetchone()
        return self._record(row) if row else None

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        self._ensure_schema()
        bounded = max(1, min(int(limit), 200))
        with self._connection() as connection:
            rows = connection.execute("""
                SELECT * FROM nexora_agent_tasks WHERE workspace_id=%s
                ORDER BY created_at DESC,task_id DESC LIMIT %s
            """, (get_current_workspace(), bounded)).fetchall()
        return [self._record(row) for row in rows]

    def report_node_resources(
        self, node_id: str, resources: dict[str, Any], worker_limit: int,
        ttl_seconds: int = 45,
    ) -> None:
        """Upsert a short-lived, non-sensitive resource heartbeat for this worker host."""
        if not node_id or len(node_id) > 128:
            raise ValueError("node_id must contain 1 to 128 characters")
        if not isinstance(resources, dict) or len(resources) > 64:
            raise ValueError("resources must be a bounded object")
        if isinstance(worker_limit, bool) or not 1 <= worker_limit <= 32:
            raise ValueError("worker_limit must be between 1 and 32")
        if isinstance(ttl_seconds, bool) or not 15 <= ttl_seconds <= 300:
            raise ValueError("ttl_seconds must be between 15 and 300")
        self._ensure_schema()
        now = datetime.now(timezone.utc)
        with self._connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS nexora_resource_nodes (
                    node_id VARCHAR(128) PRIMARY KEY,
                    resources_json JSONB NOT NULL,
                    worker_limit SMALLINT NOT NULL CHECK(worker_limit BETWEEN 1 AND 32),
                    observed_at TIMESTAMPTZ NOT NULL,
                    expires_at TIMESTAMPTZ NOT NULL
                )
            """)
            connection.execute("""
                INSERT INTO nexora_resource_nodes
                    (node_id,resources_json,worker_limit,observed_at,expires_at)
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (node_id) DO UPDATE SET
                    resources_json=EXCLUDED.resources_json,
                    worker_limit=EXCLUDED.worker_limit,
                    observed_at=EXCLUDED.observed_at,
                    expires_at=EXCLUDED.expires_at
            """, (node_id, Jsonb(resources), worker_limit, now,
                  now + timedelta(seconds=ttl_seconds)))
            connection.execute(
                "DELETE FROM nexora_resource_nodes WHERE expires_at <= %s", (now,)
            )

    def list_cluster_resources(self) -> list[dict[str, Any]]:
        """Return only live node heartbeats; expired or disconnected nodes are omitted."""
        self._ensure_schema()
        now = datetime.now(timezone.utc)
        with self._connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS nexora_resource_nodes (
                    node_id VARCHAR(128) PRIMARY KEY,
                    resources_json JSONB NOT NULL,
                    worker_limit SMALLINT NOT NULL CHECK(worker_limit BETWEEN 1 AND 32),
                    observed_at TIMESTAMPTZ NOT NULL,
                    expires_at TIMESTAMPTZ NOT NULL
                )
            """)
            connection.execute(
                "DELETE FROM nexora_resource_nodes WHERE expires_at <= %s", (now,)
            )
            rows = connection.execute("""
                SELECT node_id,resources_json,worker_limit,observed_at,expires_at
                FROM nexora_resource_nodes
                WHERE expires_at > %s
                ORDER BY observed_at DESC,node_id
            """, (now,)).fetchall()
        return [{
            "node_id": row["node_id"],
            "resources": row["resources_json"] if isinstance(row["resources_json"], dict)
                else json.loads(row["resources_json"]),
            "worker_limit": int(row["worker_limit"]),
            "observed_at": row["observed_at"].isoformat(),
            "expires_at": row["expires_at"].isoformat(),
        } for row in rows]

    def health_check(self) -> dict[str, Any]:
        try:
            self._ensure_schema()
            with self._connection() as connection:
                connection.execute("SELECT 1").fetchone()
            return {"status": "ready", "backend": "postgresql"}
        except Exception:
            return {"status": "unavailable", "backend": "postgresql"}


def create_queue_store(database_url: str | None,
                       cluster_max_workers: int | None = None):
    if not database_url:
        return None
    return PostgresQueueStore(database_url, cluster_max_workers=cluster_max_workers)
