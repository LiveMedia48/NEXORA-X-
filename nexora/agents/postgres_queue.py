"""PostgreSQL-backed distributed agent queue using transactional SKIP LOCKED leases.

This is an optional queue backend. Tenant application records remain in the
existing workspace-isolated SQLite stores; this module centralizes task delivery,
leases, retries and results for API/worker replicas.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from nexora.storage.tenancy import get_current_workspace


def _datetime(value: str | datetime) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


class PostgresQueueStore:
    """A multi-process/multi-host queue with transactional claim fencing."""

    def __init__(self, database_url: str, connect_timeout: int = 5) -> None:
        if not database_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("POSTGRES_QUEUE_URL must be a PostgreSQL connection URL")
        if not 1 <= connect_timeout <= 30:
            raise ValueError("connect_timeout must be between 1 and 30 seconds")
        self.database_url = database_url
        self.connect_timeout = connect_timeout
        self._initialized = False
        self._lock = RLock()

    def _connect(self):
        return psycopg.connect(
            self.database_url, connect_timeout=self.connect_timeout, row_factory=dict_row
        )

    def _ensure_schema(self) -> None:
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            with self._connect() as connection:
                connection.execute("SELECT pg_advisory_xact_lock(%s)", (0x4E585155455545,))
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
                        lease_expires_at TIMESTAMPTZ,
                        available_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                """)
                connection.execute("ALTER TABLE nexora_agent_tasks ADD COLUMN IF NOT EXISTS available_at TIMESTAMPTZ NOT NULL DEFAULT now()")
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS idx_nexora_queue_claim
                    ON nexora_agent_tasks(workspace_id,status,available_at,created_at,task_id)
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
        with self._connect() as connection:
            connection.execute("""
                INSERT INTO nexora_agent_tasks
                    (task_id,workspace_id,agent_name,tool_name,input_json,status,
                     created_at,updated_at,max_attempts,available_at)
                VALUES (%s,%s,%s,%s,%s,'queued',%s,%s,%s,%s)
            """, (
                task["task_id"], get_current_workspace(), task["agent_name"],
                task["tool_name"], Jsonb(task["input_data"]), created, now, max_attempts, now,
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
        with self._connect() as connection:
            connection.execute("""
                UPDATE nexora_agent_tasks
                SET status=CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                    error=CASE WHEN attempts >= max_attempts
                        THEN 'Worker lease expired after maximum attempts' ELSE NULL END,
                    available_at=CASE WHEN attempts >= max_attempts THEN available_at
                        ELSE %s + make_interval(secs => LEAST(300, power(2, LEAST(attempts,8))::int)) END,
                    worker_id=NULL, lease_expires_at=NULL, updated_at=%s
                WHERE workspace_id=%s AND status='running'
                  AND lease_expires_at IS NOT NULL AND lease_expires_at <= %s
            """, (now, now, workspace, now))
            row = connection.execute("""
                WITH candidate AS (
                    SELECT task_id FROM nexora_agent_tasks
                    WHERE workspace_id=%s AND status='queued' AND available_at <= %s
                    ORDER BY available_at,created_at,task_id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                UPDATE nexora_agent_tasks AS task
                SET status='running', worker_id=%s, attempts=task.attempts+1,
                    lease_expires_at=%s, updated_at=%s, error=NULL
                FROM candidate
                WHERE task.task_id=candidate.task_id
                RETURNING task.*
            """, (workspace, now, worker_id, now + timedelta(seconds=lease_seconds), now)).fetchone()
        return self._record(row) if row else None

    def finish_queued_task(self, task_id: str, worker_id: str, status: str,
                           result: dict[str, Any] | None = None,
                           error: str | None = None) -> bool:
        if status not in {"completed", "failed"}:
            raise ValueError("Invalid terminal task status")
        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks
                SET status=%s,result_json=%s,error=%s,worker_id=NULL,
                    lease_expires_at=NULL,updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='running' AND worker_id=%s
                  AND lease_expires_at > %s
                RETURNING task_id
            """, (status, Jsonb(result) if result is not None else None, error,
                  datetime.now(timezone.utc), task_id, get_current_workspace(),
                  worker_id, datetime.now(timezone.utc))).fetchone()
        return row is not None

    def cancel_queued_task(self, task_id: str) -> bool:
        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks SET status='cancelled',
                    error='Cancelled by user',updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='queued'
                RETURNING task_id
            """, (datetime.now(timezone.utc), datetime.now(timezone.utc), task_id, get_current_workspace())).fetchone()
        return row is not None

    def retry_task(self, task_id: str) -> bool:
        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks SET status='queued',result_json=NULL,error=NULL,
                    attempts=0,worker_id=NULL,lease_expires_at=NULL,available_at=%s,updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='failed'
                RETURNING task_id
            """, (datetime.now(timezone.utc), datetime.now(timezone.utc), task_id, get_current_workspace())).fetchone()
        return row is not None

    def renew_lease(self, task_id: str, worker_id: str, lease_seconds: int = 60) -> bool:
        """Extend a live lease; a worker that lost ownership cannot renew it."""
        if not worker_id or len(worker_id) > 128 or not 1 <= lease_seconds <= 3600:
            raise ValueError("worker_id and a lease between 1 and 3600 seconds are required")
        self._ensure_schema()
        now = datetime.now(timezone.utc)
        with self._connect() as connection:
            row = connection.execute("""
                UPDATE nexora_agent_tasks
                SET lease_expires_at=%s,updated_at=%s
                WHERE task_id=%s AND workspace_id=%s AND status='running'
                  AND worker_id=%s AND lease_expires_at>%s
                RETURNING task_id
            """, (now + timedelta(seconds=lease_seconds), now, task_id,
                  get_current_workspace(), worker_id, now)).fetchone()
        return row is not None

    def recover_interrupted_tasks(self) -> int:
        self._ensure_schema()
        now = datetime.now(timezone.utc)
        with self._connect() as connection:
            rows = connection.execute("""
                UPDATE nexora_agent_tasks
                SET status=CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                    error=CASE WHEN attempts >= max_attempts
                        THEN 'Worker lease expired after maximum attempts' ELSE NULL END,
                    worker_id=NULL, lease_expires_at=NULL,
                    available_at=CASE WHEN attempts >= max_attempts THEN available_at
                        ELSE %s + make_interval(secs => LEAST(300, power(2, LEAST(attempts,8))::int)) END,
                    updated_at=%s
                WHERE workspace_id=%s AND status='running' AND lease_expires_at IS NOT NULL
                  AND lease_expires_at<=%s
                RETURNING task_id
            """, (now, now, get_current_workspace(), now)).fetchall()
        return len(rows)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        self._ensure_schema()
        with self._connect() as connection:
            row = connection.execute("""
                SELECT * FROM nexora_agent_tasks
                WHERE task_id=%s AND workspace_id=%s
            """, (task_id, get_current_workspace())).fetchone()
        return self._record(row) if row else None

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        self._ensure_schema()
        bounded = max(1, min(int(limit), 200))
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT * FROM nexora_agent_tasks WHERE workspace_id=%s
                ORDER BY created_at DESC,task_id DESC LIMIT %s
            """, (get_current_workspace(), bounded)).fetchall()
        return [self._record(row) for row in rows]

    def list_workspace_ids(self) -> list[str]:
        """Return tenant IDs with queued/running work for distributed worker replicas."""
        self._ensure_schema()
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT DISTINCT workspace_id FROM nexora_agent_tasks
                WHERE status IN ('queued','running')
                ORDER BY workspace_id
            """).fetchall()
        return [str(row["workspace_id"]) for row in rows]

    def health_check(self) -> dict[str, Any]:
        try:
            self._ensure_schema()
            with self._connect() as connection:
                connection.execute("SELECT 1").fetchone()
            return {"status": "ready", "backend": "postgresql"}
        except Exception:
            return {"status": "unavailable", "backend": "postgresql"}


def create_queue_store(database_url: str | None):
    if not database_url:
        return None
    return PostgresQueueStore(database_url)
