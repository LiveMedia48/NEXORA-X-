"""SQLite persistence for research notes, digital twins, agent tasks and audit events."""
from __future__ import annotations

import json
from nexora.storage.database import sqlite3, connect
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from nexora.config import settings
from nexora.storage.schema_version import SCHEMA_VERSION


class SQLiteStore:
    SCHEMA_VERSION = SCHEMA_VERSION

    def __init__(self, database_path: str = "data/nexora.db") -> None:
        self._uri = database_path == ":memory:"
        self.path = (f"file:nexora_{uuid4().hex}?mode=memory&cache=shared"
                     if self._uri else database_path)
        self._lock = RLock()
        self._anchor = (connect(self.path, uri=True, check_same_thread=False)
                        if self._uri else None)
        if not self._uri:
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = connect(self.path, uri=self._uri,
                                     check_same_thread=False, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    @contextmanager
    def _db(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._lock, self._db() as db:
            current_version = int(db.execute("PRAGMA user_version").fetchone()[0])
            if current_version > self.SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema {current_version} is newer than supported schema "
                    f"{self.SCHEMA_VERSION}"
                )
            db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL
            )""")
            if not self._uri:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA synchronous=NORMAL")
            db.execute("""CREATE TABLE IF NOT EXISTS research_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                body TEXT NOT NULL, tags_json TEXT NOT NULL, created_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS twin_snapshots (
                twin_id TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS twin_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, twin_id TEXT NOT NULL,
                state_json TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_twin_history_id ON twin_history(twin_id, id DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS agent_tasks (
                task_id TEXT PRIMARY KEY, agent_name TEXT NOT NULL, tool_name TEXT NOT NULL,
                input_json TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                result_json TEXT, error TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_agent_tasks_created ON agent_tasks(created_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, actor TEXT NOT NULL,
                action TEXT NOT NULL, resource TEXT NOT NULL, outcome TEXT NOT NULL,
                details_json TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_audit_events_timestamp ON audit_events(timestamp)")
            db.execute("""CREATE TABLE IF NOT EXISTS agent_workflows (
                workflow_id TEXT PRIMARY KEY, agent_name TEXT NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL,
                steps_json TEXT NOT NULL, result_json TEXT, error TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_agent_workflows_created ON agent_workflows(created_at)")

            if current_version < 1:
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (1, "initial_schema", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=1")
                current_version = 1

            if current_version < 2:
                existing = {row["name"] for row in db.execute("PRAGMA table_info(agent_tasks)")}
                additions = {
                    "attempts": "INTEGER NOT NULL DEFAULT 0",
                    "max_attempts": "INTEGER NOT NULL DEFAULT 3",
                    "worker_id": "TEXT",
                    "lease_expires_at": "TEXT",
                    "updated_at": "TEXT NOT NULL DEFAULT ''",
                }
                for column, definition in additions.items():
                    if column not in existing:
                        db.execute(f"ALTER TABLE agent_tasks ADD COLUMN {column} {definition}")
                db.execute("UPDATE agent_tasks SET updated_at=created_at WHERE updated_at=''")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (2, "durable_agent_queue_leases", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=2")
                current_version = 2

            if current_version < 3:
                db.execute("""CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    password_salt TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin','operator','viewer')),
                    disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0,1)),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )""")
                db.execute("""CREATE TABLE IF NOT EXISTS api_sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    last_used_at TEXT,
                    revoked_at TEXT
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_api_sessions_user ON api_sessions(user_id)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_api_sessions_expiry ON api_sessions(expires_at)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (3, "multi_user_identity_and_sessions", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=3")
                current_version = 3

            if current_version < 4:
                db.execute("""CREATE TABLE IF NOT EXISTS scheduled_jobs (
                    job_id TEXT PRIMARY KEY,
                    agent_name TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    input_json TEXT NOT NULL,
                    approved INTEGER NOT NULL DEFAULT 0 CHECK(approved IN (0,1)),
                    interval_seconds INTEGER NOT NULL CHECK(interval_seconds BETWEEN 30 AND 2592000),
                    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK(max_attempts BETWEEN 1 AND 10),
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                    next_run_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )""")
                db.execute("""CREATE TABLE IF NOT EXISTS scheduled_job_runs (
                    run_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES scheduled_jobs(job_id) ON DELETE CASCADE,
                    task_id TEXT NOT NULL UNIQUE REFERENCES agent_tasks(task_id) ON DELETE CASCADE,
                    scheduled_for TEXT NOT NULL,
                    enqueued_at TEXT NOT NULL,
                    UNIQUE(job_id, scheduled_for)
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_scheduled_jobs_due ON scheduled_jobs(enabled,next_run_at)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_scheduled_runs_job ON scheduled_job_runs(job_id,enqueued_at DESC)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (4, "persistent_interval_scheduling", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=4")
                current_version = 4

            if current_version < 5:
                db.execute("""CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )""")
                db.execute(
                    "INSERT OR IGNORE INTO workspaces(workspace_id,name,created_at) VALUES('default','Default workspace',?)",
                    (datetime.now(timezone.utc).isoformat(),),
                )
                user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
                if "workspace_id" not in user_columns:
                    db.execute("ALTER TABLE users ADD COLUMN workspace_id TEXT")
                db.execute("UPDATE users SET workspace_id='default' WHERE workspace_id IS NULL OR workspace_id=''")
                db.execute("CREATE INDEX IF NOT EXISTS idx_users_workspace ON users(workspace_id,created_at)")
                db.execute("""CREATE TABLE IF NOT EXISTS user_mfa (
                    user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
                    encrypted_secret TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
                    recovery_hashes_json TEXT NOT NULL DEFAULT '[]',
                    pending_expires_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )""")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (5, "workspace_isolation_and_totp_mfa", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=5")
                current_version = 5

            if current_version < 6:
                db.execute("""CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    reset_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_password_reset_user ON password_reset_tokens(user_id,created_at)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (6, "secure_single_use_password_recovery", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=6")
                current_version = 6

            if current_version < 7:
                db.execute("""CREATE TABLE IF NOT EXISTS ai_models (
                    model_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(provider,model_name,version)
                )""")
                db.execute("""CREATE TABLE IF NOT EXISTS ai_evaluation_runs (
                    run_id TEXT PRIMARY KEY,
                    model_id TEXT NOT NULL REFERENCES ai_models(model_id) ON DELETE RESTRICT,
                    suite_name TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    total INTEGER NOT NULL,
                    passed INTEGER NOT NULL,
                    failed INTEGER NOT NULL,
                    pass_rate REAL NOT NULL,
                    latency_mean_ms REAL NOT NULL,
                    latency_p95_ms REAL NOT NULL,
                    results_json TEXT NOT NULL,
                    created_by TEXT NOT NULL
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_ai_models_provider ON ai_models(provider,enabled)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_ai_eval_model_time ON ai_evaluation_runs(model_id,started_at)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (7, "ai_model_registry_and_evaluation_history", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=7")
                current_version = 7

            if current_version < 8:
                user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
                if "email_verified" not in user_columns:
                    db.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1")
                db.execute("""CREATE TABLE IF NOT EXISTS email_verification_tokens (
                    verification_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_email_verification_user ON email_verification_tokens(user_id,created_at)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (8, "optional_email_verification", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=8")
                current_version = 8

            if current_version < 9:
                db.execute("""CREATE TABLE IF NOT EXISTS oidc_identities (
                    issuer TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(issuer,subject),
                    UNIQUE(issuer,user_id)
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_oidc_identity_user ON oidc_identities(user_id)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (9, "oidc_sso_identity_linking", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=9")
                current_version = 9

            if current_version < 10:
                db.execute("""CREATE TABLE IF NOT EXISTS scim_identities (
                    scim_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    display_name TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(workspace_id,scim_id),
                    UNIQUE(workspace_id,external_id),
                    UNIQUE(workspace_id,user_id)
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_scim_identity_user ON scim_identities(user_id)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (10, "scim_user_provisioning", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=10")
                current_version = 10

            if current_version < 11:
                db.execute("""CREATE TABLE IF NOT EXISTS scim_groups (
                    group_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(workspace_id,group_id),
                    UNIQUE(workspace_id,external_id)
                )""")
                db.execute("""CREATE TABLE IF NOT EXISTS scim_group_members (
                    workspace_id TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    scim_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(workspace_id,group_id,scim_id),
                    FOREIGN KEY(workspace_id,group_id)
                        REFERENCES scim_groups(workspace_id,group_id) ON DELETE CASCADE,
                    FOREIGN KEY(workspace_id,scim_id)
                        REFERENCES scim_identities(workspace_id,scim_id) ON DELETE CASCADE
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_scim_group_members_user ON scim_group_members(workspace_id,scim_id)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (11, "scim_groups_and_memberships", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=11")
                current_version = 11

            if current_version < 12:
                model_columns = {row["name"] for row in db.execute("PRAGMA table_info(ai_models)")}
                additions = {
                    "lifecycle_stage": "TEXT NOT NULL DEFAULT 'development' CHECK(lifecycle_stage IN ('development','candidate','production','retired'))",
                    "stage_updated_at": "TEXT NOT NULL DEFAULT ''",
                    "stage_updated_by": "TEXT NOT NULL DEFAULT ''",
                }
                for column, definition in additions.items():
                    if column not in model_columns:
                        db.execute(f"ALTER TABLE ai_models ADD COLUMN {column} {definition}")
                db.execute("UPDATE ai_models SET stage_updated_at=updated_at, stage_updated_by=created_by WHERE stage_updated_at=''")
                db.execute("""CREATE TABLE IF NOT EXISTS ai_model_stage_history (
                    history_id TEXT PRIMARY KEY,
                    model_id TEXT NOT NULL REFERENCES ai_models(model_id) ON DELETE RESTRICT,
                    from_stage TEXT NOT NULL,
                    to_stage TEXT NOT NULL,
                    changed_at TEXT NOT NULL,
                    changed_by TEXT NOT NULL,
                    reason TEXT NOT NULL
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_ai_model_stage_history ON ai_model_stage_history(model_id,changed_at DESC)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (12, "ai_model_lifecycle_governance", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=12")
                current_version = 12

            if current_version < 13:
                db.execute("""CREATE TABLE IF NOT EXISTS ai_runtime_events (
                    event_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('success','failed','skipped')),
                    latency_ms REAL NOT NULL CHECK(latency_ms >= 0),
                    error_type TEXT NOT NULL DEFAULT '',
                    occurred_at TEXT NOT NULL
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_ai_runtime_provider_time ON ai_runtime_events(provider,occurred_at)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_ai_runtime_occurred_at ON ai_runtime_events(occurred_at)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (13, "ai_runtime_observability", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=13")
                current_version = 13

            if current_version < 14:
                db.execute("""CREATE TABLE IF NOT EXISTS hardware_approvals (
                    approval_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('pending','approved','rejected','executing','executed','failed','expired')),
                    requested_by TEXT NOT NULL,
                    requested_by_email TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    reviewed_by TEXT,
                    reviewed_at TEXT,
                    review_reason TEXT NOT NULL DEFAULT '',
                    executed_at TEXT,
                    result_json TEXT,
                    error_code TEXT NOT NULL DEFAULT ''
                )""")
                db.execute("CREATE INDEX IF NOT EXISTS idx_hardware_approvals_status ON hardware_approvals(status,requested_at DESC)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_hardware_approvals_device ON hardware_approvals(device_id,requested_at DESC)")
                db.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                    (14, "two_person_hardware_approvals", datetime.now(timezone.utc).isoformat()),
                )
                db.execute("PRAGMA user_version=14")

    def schema_info(self) -> dict[str, Any]:
        with self._lock, self._db() as db:
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            rows = db.execute(
                "SELECT version,name,applied_at FROM schema_migrations ORDER BY version"
            ).fetchall()
        return {
            "current_version": version,
            "supported_version": self.SCHEMA_VERSION,
            "migrations": [
                {"version": row["version"], "name": row["name"], "applied_at": row["applied_at"]}
                for row in rows
            ],
        }

    def health_check(self) -> dict[str, Any]:
        with self._lock, self._db() as db:
            integrity = str(db.execute("PRAGMA quick_check").fetchone()[0])
            foreign_key_violations = len(db.execute("PRAGMA foreign_key_check").fetchall())
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
        healthy = integrity == "ok" and foreign_key_violations == 0
        return {
            "status": "ready" if healthy else "unhealthy",
            "integrity": integrity,
            "foreign_key_violations": foreign_key_violations,
            "schema_version": version,
        }

    def create_note(self, title: str, body: str, tags: list[str], created_at: str) -> dict[str, Any]:
        with self._lock, self._db() as db:
            cursor = db.execute(
                "INSERT INTO research_notes(title,body,tags_json,created_at) VALUES(?,?,?,?)",
                (title, body, json.dumps(tags), created_at))
            return {"id": cursor.lastrowid, "title": title, "body": body,
                    "tags": tags, "created_at": created_at}

    def list_notes(self, query: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM research_notes"
        params: tuple[Any, ...] = ()
        if query:
            sql += " WHERE title LIKE ? OR body LIKE ?"
            params = (f"%{query}%", f"%{query}%")
        sql += " ORDER BY id DESC"
        with self._lock, self._db() as db:
            rows = db.execute(sql, params).fetchall()
        return [{"id": r["id"], "title": r["title"], "body": r["body"],
                 "tags": json.loads(r["tags_json"]), "created_at": r["created_at"]} for r in rows]

    def list_notes_by_tags(self, required_tags: list[str], *, limit: int = 10000,
                           before_id: int | None = None) -> list[dict[str, Any]]:
        """Return notes matching every tag, using SQL filtering and keyset pagination."""
        if not isinstance(required_tags, list) or not required_tags or any(
            not isinstance(tag, str) or not tag for tag in required_tags
        ):
            raise ValueError("required_tags must be a non-empty list of strings")
        bounded = max(1, min(int(limit), 50000))
        clauses = ["EXISTS (SELECT 1 FROM json_each(research_notes.tags_json) t WHERE t.value=?)"
                   for _ in required_tags]
        params: list[Any] = list(required_tags)
        if before_id is not None:
            clauses.append("id < ?")
            params.append(int(before_id))
        params.append(bounded)
        sql = "SELECT * FROM research_notes WHERE " + " AND ".join(clauses) + " ORDER BY id DESC LIMIT ?"
        with self._lock, self._db() as db:
            rows = db.execute(sql, tuple(params)).fetchall()
        return [{"id": r["id"], "title": r["title"], "body": r["body"],
                 "tags": json.loads(r["tags_json"]), "created_at": r["created_at"]} for r in rows]

    def update_note(self, note_id: int, *, required_tags: list[str], title: str,
                    body: str, created_at: str) -> dict[str, Any] | None:
        """Update a note only when all ownership/type tags still match."""
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM research_notes WHERE id=?", (int(note_id),)).fetchone()
            if row is None or not set(required_tags).issubset(set(json.loads(row["tags_json"]))):
                return None
            db.execute("UPDATE research_notes SET title=?,body=?,created_at=? WHERE id=?",
                       (title, body, created_at, int(note_id)))
            updated = db.execute("SELECT * FROM research_notes WHERE id=?", (int(note_id),)).fetchone()
        return {"id": updated["id"], "title": updated["title"], "body": updated["body"],
                "tags": json.loads(updated["tags_json"]), "created_at": updated["created_at"]}

    def delete_note(self, note_id: int, *, required_tags: list[str]) -> bool:
        """Delete a note only when all ownership/type tags match in the same transaction."""
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT tags_json FROM research_notes WHERE id=?", (int(note_id),)).fetchone()
            if row is None or not set(required_tags).issubset(set(json.loads(row["tags_json"]))):
                return False
            cursor = db.execute("DELETE FROM research_notes WHERE id=?", (int(note_id),))
            return cursor.rowcount == 1

    def save_twin(self, twin_id: str, state: dict[str, Any], updated_at: str) -> None:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO twin_snapshots(twin_id,state_json,updated_at)
                VALUES(?,?,?) ON CONFLICT(twin_id) DO UPDATE SET
                state_json=excluded.state_json, updated_at=excluded.updated_at""",
                (twin_id, json.dumps(state), updated_at))
            db.execute("INSERT INTO twin_history(twin_id,state_json,updated_at) VALUES(?,?,?)",
                       (twin_id, json.dumps(state), updated_at))

    def list_twin_history(self, twin_id: str, limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock, self._db() as db:
            rows = db.execute(
                "SELECT state_json,updated_at FROM twin_history WHERE twin_id=? "
                "ORDER BY id DESC LIMIT ?", (twin_id, bounded)
            ).fetchall()
        return [{"twin_id": twin_id, "state": json.loads(row["state_json"]),
                 "updated_at": row["updated_at"]} for row in rows]

    def get_twin(self, twin_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM twin_snapshots WHERE twin_id=?", (twin_id,)).fetchone()
        if row is None:
            return None
        return {"twin_id": row["twin_id"], "state": json.loads(row["state_json"]),
                "updated_at": row["updated_at"]}

    @staticmethod
    def _task_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "task_id": row["task_id"], "agent_name": row["agent_name"],
            "tool_name": row["tool_name"], "input_data": json.loads(row["input_json"]),
            "status": row["status"], "created_at": row["created_at"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": row["error"], "worker_id": row["worker_id"],
            "attempts": row["attempts"], "max_attempts": row["max_attempts"],
        }

    def create_task(self, task: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO agent_tasks
                (task_id,agent_name,tool_name,input_json,status,created_at,result_json,error)
                VALUES(?,?,?,?,?,?,?,?)""", (
                task["task_id"], task["agent_name"], task["tool_name"],
                json.dumps(task["input_data"]), task["status"], task["created_at"],
                json.dumps(task["result"]) if task.get("result") is not None else None,
                task.get("error")))
        return task

    def update_task(self, task_id: str, status: str,
                    result: dict[str, Any] | None = None, error: str | None = None) -> None:
        with self._lock, self._db() as db:
            db.execute("""UPDATE agent_tasks SET status=?,result_json=?,error=?
                WHERE task_id=?""", (status, json.dumps(result) if result is not None else None,
                error, task_id))

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM agent_tasks WHERE task_id=?", (task_id,)).fetchone()
        return self._task_dict(row) if row else None

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock, self._db() as db:
            rows = db.execute(
                "SELECT * FROM agent_tasks ORDER BY created_at DESC LIMIT ?", (bounded,)
            ).fetchall()
        return [self._task_dict(row) for row in rows]

    def create_audit_event(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO audit_events
                (event_id,timestamp,actor,action,resource,outcome,details_json)
                VALUES(?,?,?,?,?,?,?)""", (
                event["event_id"], event["timestamp"], event["actor"], event["action"],
                event["resource"], event["outcome"], json.dumps(event["details"])))
        return event

    def list_audit_events(self, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._lock, self._db() as db:
            rows = db.execute(
                "SELECT * FROM audit_events ORDER BY timestamp DESC LIMIT ?", (bounded,)
            ).fetchall()
        return [{
            "event_id": row["event_id"], "timestamp": row["timestamp"],
            "actor": row["actor"], "action": row["action"],
            "resource": row["resource"], "outcome": row["outcome"],
            "details": json.loads(row["details_json"]),
        } for row in rows]


    def create_workflow(self, workflow: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO agent_workflows
                (workflow_id,agent_name,status,created_at,steps_json,result_json,error)
                VALUES(?,?,?,?,?,?,?)""", (
                workflow["workflow_id"], workflow["agent_name"], workflow["status"],
                workflow["created_at"], json.dumps(workflow["steps"]),
                json.dumps(workflow["results"]) if workflow.get("results") is not None else None,
                workflow.get("error")))
        return workflow

    def update_workflow(self, workflow_id: str, status: str,
                        results: list[dict[str, Any]], error: str | None = None) -> None:
        with self._lock, self._db() as db:
            db.execute("""UPDATE agent_workflows SET status=?,result_json=?,error=?
                WHERE workflow_id=?""",
                (status, json.dumps(results), error, workflow_id))

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM agent_workflows WHERE workflow_id=?",
                             (workflow_id,)).fetchone()
        if row is None:
            return None
        return {"workflow_id": row["workflow_id"], "agent_name": row["agent_name"],
                "status": row["status"], "created_at": row["created_at"],
                "steps": json.loads(row["steps_json"]),
                "results": json.loads(row["result_json"]) if row["result_json"] else [],
                "error": row["error"]}

    def list_workflows(self, limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock, self._db() as db:
            rows = db.execute("SELECT workflow_id FROM agent_workflows "
                              "ORDER BY created_at DESC LIMIT ?", (bounded,)).fetchall()
        return [self.get_workflow(row["workflow_id"]) for row in rows]



    def enqueue_task(self, task: dict[str, Any], max_attempts: int = 3) -> dict[str, Any]:
        if not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be between 1 and 10")
        queued = dict(task)
        queued["status"] = "queued"
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO agent_tasks
                (task_id,agent_name,tool_name,input_json,status,created_at,result_json,error,
                 attempts,max_attempts,updated_at)
                VALUES(?,?,?,?,?,?,NULL,NULL,0,?,?)""",
                (queued["task_id"], queued["agent_name"], queued["tool_name"],
                 json.dumps(queued["input_data"]), "queued", queued["created_at"],
                 max_attempts, queued["created_at"]))
        return queued

    def claim_next_task(self, worker_id: str, lease_seconds: int = 60) -> dict[str, Any] | None:
        if not worker_id or not 1 <= lease_seconds <= 3600:
            raise ValueError("worker_id and a lease between 1 and 3600 seconds are required")
        now = datetime.now(timezone.utc)
        now_text = now.isoformat()
        lease_until = (now.timestamp() + lease_seconds)
        lease_text = datetime.fromtimestamp(lease_until, timezone.utc).isoformat()
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            expired = db.execute(
                "SELECT task_id,attempts,max_attempts FROM agent_tasks "
                "WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at<=?",
                (now_text,),
            ).fetchall()
            for item in expired:
                terminal = item["attempts"] >= item["max_attempts"]
                db.execute(
                    "UPDATE agent_tasks SET status=?,worker_id=NULL,lease_expires_at=NULL,"
                    "error=?,updated_at=? WHERE task_id=? AND status='running'",
                    ("failed" if terminal else "queued",
                     "Worker lease expired after maximum attempts" if terminal else None,
                     now_text, item["task_id"]),
                )
            row = db.execute(
                "SELECT task_id FROM agent_tasks WHERE status='queued' "
                "ORDER BY created_at ASC,task_id ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            changed = db.execute(
                "UPDATE agent_tasks SET status='running',worker_id=?,lease_expires_at=?,"
                "attempts=attempts+1,updated_at=?,error=NULL "
                "WHERE task_id=? AND status='queued'",
                (worker_id, lease_text, now_text, row["task_id"]),
            )
            if changed.rowcount != 1:
                return None
            claimed = db.execute("SELECT * FROM agent_tasks WHERE task_id=?",
                                 (row["task_id"],)).fetchone()
        return self._task_dict(claimed) if claimed else None

    def finish_queued_task(self, task_id: str, worker_id: str, status: str,
                           result: dict[str, Any] | None = None,
                           error: str | None = None) -> bool:
        if status not in {"completed", "failed"}:
            raise ValueError("Invalid terminal task status")
        with self._lock, self._db() as db:
            changed = db.execute(
                "UPDATE agent_tasks SET status=?,result_json=?,error=?,worker_id=NULL,"
                "lease_expires_at=NULL,updated_at=? "
                "WHERE task_id=? AND status='running' AND worker_id=?",
                (status, json.dumps(result) if result is not None else None,
                 error, datetime.now(timezone.utc).isoformat(), task_id, worker_id),
            )
            return changed.rowcount == 1

    def cancel_queued_task(self, task_id: str) -> bool:
        with self._lock, self._db() as db:
            changed = db.execute(
                "UPDATE agent_tasks SET status='cancelled',error='Cancelled by user',"
                "updated_at=? WHERE task_id=? AND status='queued'",
                (datetime.now(timezone.utc).isoformat(), task_id),
            )
            return changed.rowcount == 1

    def retry_task(self, task_id: str) -> bool:
        with self._lock, self._db() as db:
            changed = db.execute(
                "UPDATE agent_tasks SET status='queued',result_json=NULL,error=NULL,"
                "attempts=0,worker_id=NULL,lease_expires_at=NULL,updated_at=? "
                "WHERE task_id=? AND status='failed'",
                (datetime.now(timezone.utc).isoformat(), task_id),
            )
            return changed.rowcount == 1

    def recover_interrupted_tasks(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._db() as db:
            changed = db.execute(
                "UPDATE agent_tasks SET status='queued',worker_id=NULL,lease_expires_at=NULL,"
                "updated_at=? WHERE status='running' AND lease_expires_at IS NOT NULL "
                "AND lease_expires_at<=? AND attempts<max_attempts",
                (now, now),
            )
            return changed.rowcount


    def create_schedule(self, schedule: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute(
                """INSERT INTO scheduled_jobs
                   (job_id,agent_name,tool_name,input_json,approved,interval_seconds,
                    max_attempts,enabled,next_run_at,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (schedule["job_id"], schedule["agent_name"], schedule["tool_name"],
                 json.dumps(schedule["input_data"]), int(schedule["approved"]),
                 schedule["interval_seconds"], schedule["max_attempts"],
                 int(schedule["enabled"]), schedule["next_run_at"],
                 schedule["created_at"], schedule["updated_at"]),
            )
        return schedule

    @staticmethod
    def _schedule_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "job_id": row["job_id"], "agent_name": row["agent_name"],
            "tool_name": row["tool_name"], "input_data": json.loads(row["input_json"]),
            "approved": bool(row["approved"]), "interval_seconds": row["interval_seconds"],
            "max_attempts": row["max_attempts"], "enabled": bool(row["enabled"]),
            "next_run_at": row["next_run_at"], "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_schedule(self, job_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM scheduled_jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._schedule_dict(row) if row else None

    def list_schedules(self, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._lock, self._db() as db:
            rows = db.execute(
                "SELECT * FROM scheduled_jobs ORDER BY created_at DESC LIMIT ?", (bounded,)
            ).fetchall()
        return [self._schedule_dict(row) for row in rows]

    def set_schedule_enabled(self, job_id: str, enabled: bool) -> bool:
        now = datetime.now(timezone.utc)
        with self._lock, self._db() as db:
            row = db.execute(
                "SELECT interval_seconds FROM scheduled_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            if row is None:
                return False
            next_run = (now + timedelta(seconds=row["interval_seconds"])).isoformat()
            if enabled:
                db.execute(
                    "UPDATE scheduled_jobs SET enabled=1,next_run_at=?,updated_at=? WHERE job_id=?",
                    (next_run, now.isoformat(), job_id),
                )
            else:
                db.execute(
                    "UPDATE scheduled_jobs SET enabled=0,updated_at=? WHERE job_id=?",
                    (now.isoformat(), job_id),
                )
        return True

    def delete_schedule(self, job_id: str) -> bool:
        with self._lock, self._db() as db:
            changed = db.execute("DELETE FROM scheduled_jobs WHERE job_id=?", (job_id,))
            return changed.rowcount == 1

    def enqueue_due_schedules(self, now: datetime | None = None,
                              limit: int = 50) -> list[dict[str, Any]]:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        current = current.astimezone(timezone.utc)
        current_text = current.isoformat()
        bounded = max(1, min(int(limit), 200))
        queued: list[dict[str, Any]] = []
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                """SELECT * FROM scheduled_jobs
                   WHERE enabled=1 AND next_run_at<=?
                   ORDER BY next_run_at,job_id LIMIT ?""",
                (current_text, bounded),
            ).fetchall()
            for row in rows:
                scheduled_for = row["next_run_at"]
                task_id = str(uuid4())
                created_at = current_text
                db.execute(
                    """INSERT INTO agent_tasks
                       (task_id,agent_name,tool_name,input_json,status,created_at,result_json,error,
                        attempts,max_attempts,updated_at,worker_id,lease_expires_at)
                       VALUES(?,?,?,?, 'queued', ?,NULL,NULL,0,?,?,NULL,NULL)""",
                    (task_id, row["agent_name"], row["tool_name"], row["input_json"],
                     created_at, row["max_attempts"], created_at),
                )
                db.execute(
                    """INSERT INTO scheduled_job_runs
                       (run_id,job_id,task_id,scheduled_for,enqueued_at)
                       VALUES(?,?,?,?,?)""",
                    (str(uuid4()), row["job_id"], task_id, scheduled_for, current_text),
                )
                next_run = datetime.fromisoformat(scheduled_for)
                if next_run.tzinfo is None:
                    next_run = next_run.replace(tzinfo=timezone.utc)
                interval = row["interval_seconds"]
                next_run += timedelta(seconds=interval)
                if next_run <= current:
                    missed = int((current - next_run).total_seconds() // interval) + 1
                    next_run += timedelta(seconds=missed * interval)
                db.execute(
                    "UPDATE scheduled_jobs SET next_run_at=?,updated_at=? WHERE job_id=?",
                    (next_run.isoformat(), current_text, row["job_id"]),
                )
                queued.append({
                    "task_id": task_id, "job_id": row["job_id"],
                    "agent_name": row["agent_name"], "tool_name": row["tool_name"],
                    "scheduled_for": scheduled_for,
                })
        return queued

    def list_schedule_runs(self, job_id: str, limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock, self._db() as db:
            rows = db.execute(
                """SELECT r.job_id,r.task_id,r.scheduled_for,r.enqueued_at,
                          t.status,t.attempts,t.error
                   FROM scheduled_job_runs r
                   JOIN agent_tasks t ON t.task_id=r.task_id
                   WHERE r.job_id=? ORDER BY r.enqueued_at DESC LIMIT ?""",
                (job_id, bounded),
            ).fetchall()
        return [{
            "job_id": row["job_id"], "task_id": row["task_id"],
            "scheduled_for": row["scheduled_for"], "enqueued_at": row["enqueued_at"],
            "status": row["status"], "attempts": row["attempts"], "error": row["error"],
        } for row in rows]

    @staticmethod
    def _ai_model_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "model_id": row["model_id"], "provider": row["provider"],
            "model_name": row["model_name"], "version": row["version"],
            "enabled": bool(row["enabled"]), "metadata": json.loads(row["metadata_json"]),
            "lifecycle_stage": row["lifecycle_stage"],
            "stage_updated_at": row["stage_updated_at"],
            "stage_updated_by": row["stage_updated_by"],
            "created_by": row["created_by"], "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_ai_model(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO ai_models
                (model_id,provider,model_name,version,enabled,metadata_json,created_by,created_at,
                 updated_at,lifecycle_stage,stage_updated_at,stage_updated_by)
                VALUES(?,?,?,?,?,?,?,?,?,'development',?,?)""",
                (record["model_id"], record["provider"], record["model_name"],
                 record["version"], int(record.get("enabled", True)),
                 json.dumps(record.get("metadata", {}), allow_nan=False), record["created_by"],
                 record["created_at"], record["updated_at"], record["created_at"], record["created_by"]))
            row = db.execute("SELECT * FROM ai_models WHERE model_id=?",
                             (record["model_id"],)).fetchone()
        return self._ai_model_dict(row)

    def get_ai_model(self, model_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM ai_models WHERE model_id=?", (model_id,)).fetchone()
        return self._ai_model_dict(row) if row else None

    def list_ai_models(self, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._lock, self._db() as db:
            rows = db.execute(
                "SELECT * FROM ai_models ORDER BY created_at DESC LIMIT ?", (bounded,)
            ).fetchall()
        return [self._ai_model_dict(row) for row in rows]

    def set_ai_model_enabled(self, model_id: str, enabled: bool) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_models WHERE model_id=?", (model_id,)).fetchone()
            if row is None:
                return False
            result = db.execute(
                "UPDATE ai_models SET enabled=?,updated_at=? WHERE model_id=?",
                (int(enabled), now, model_id),
            )
            if not enabled and row["lifecycle_stage"] == "production":
                db.execute("""UPDATE ai_models SET lifecycle_stage='candidate',
                    stage_updated_at=?,stage_updated_by='system',updated_at=?
                    WHERE model_id=?""", (now, now, model_id))
                db.execute("""INSERT INTO ai_model_stage_history
                    (history_id,model_id,from_stage,to_stage,changed_at,changed_by,reason)
                    VALUES(?,?,?,?,?,?,?)""",
                    (str(uuid4()), model_id, "production", "candidate", now,
                     "system", "Automatically demoted because the model was disabled"))
            return result.rowcount == 1

    def transition_ai_model_stage(self, model_id: str, target_stage: str,
                                  changed_by: str, reason: str,
                                  minimum_pass_rate: float = 0.9) -> dict[str, Any] | None:
        allowed = {"development", "candidate", "production", "retired"}
        if target_stage not in allowed:
            raise ValueError("Unsupported AI model lifecycle stage")
        if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
            raise ValueError("Lifecycle transition reason must contain 5 to 500 characters")
        if not 0.5 <= float(minimum_pass_rate) <= 1.0:
            raise ValueError("minimum_pass_rate must be between 0.5 and 1.0")
        now = datetime.now(timezone.utc).isoformat()
        transitions = {
            "development": {"candidate", "retired"},
            "candidate": {"development", "production", "retired"},
            "production": {"candidate", "retired"},
            "retired": set(),
        }
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            model = db.execute("SELECT * FROM ai_models WHERE model_id=?", (model_id,)).fetchone()
            if model is None:
                return None
            current = model["lifecycle_stage"]
            if target_stage == current:
                return self._ai_model_dict(model)
            if target_stage not in transitions[current]:
                raise ValueError(f"Lifecycle transition {current} -> {target_stage} is not allowed")
            if target_stage in {"candidate", "production"}:
                if not model["enabled"]:
                    raise ValueError("Disabled models cannot be promoted")
                evaluation = db.execute("""SELECT total,failed,pass_rate FROM ai_evaluation_runs
                    WHERE model_id=? ORDER BY finished_at DESC LIMIT 1""",
                    (model_id,)).fetchone()
                if (evaluation is None or evaluation["total"] < 1
                        or evaluation["failed"] != 0
                        or float(evaluation["pass_rate"]) < float(minimum_pass_rate)):
                    raise ValueError(
                        f"Promotion requires a latest evaluation with zero failures and pass rate >= {minimum_pass_rate:.2f}"
                    )
            if target_stage == "production":
                previous = db.execute("""SELECT model_id FROM ai_models
                    WHERE provider=? AND lifecycle_stage='production' AND model_id<>?""",
                    (model["provider"], model_id)).fetchall()
                for old_model in previous:
                    db.execute("""UPDATE ai_models SET lifecycle_stage='candidate',
                        stage_updated_at=?,stage_updated_by=?,updated_at=? WHERE model_id=?""",
                        (now, changed_by, now, old_model["model_id"]))
                    db.execute("""INSERT INTO ai_model_stage_history
                        (history_id,model_id,from_stage,to_stage,changed_at,changed_by,reason)
                        VALUES(?,?,?,?,?,?,?)""",
                        (str(uuid4()), old_model["model_id"], "production", "candidate",
                         now, changed_by, f"Superseded by production model {model_id}"))
            db.execute("""UPDATE ai_models SET lifecycle_stage=?,stage_updated_at=?,
                stage_updated_by=?,updated_at=? WHERE model_id=?""",
                (target_stage, now, changed_by, now, model_id))
            db.execute("""INSERT INTO ai_model_stage_history
                (history_id,model_id,from_stage,to_stage,changed_at,changed_by,reason)
                VALUES(?,?,?,?,?,?,?)""",
                (str(uuid4()), model_id, current, target_stage, now, changed_by, reason.strip()))
            updated = db.execute("SELECT * FROM ai_models WHERE model_id=?",
                                 (model_id,)).fetchone()
        return self._ai_model_dict(updated)

    def list_ai_model_stage_history(self, model_id: str,
                                    limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock, self._db() as db:
            rows = db.execute("""SELECT * FROM ai_model_stage_history
                WHERE model_id=? ORDER BY changed_at DESC LIMIT ?""",
                (model_id, bounded)).fetchall()
        return [{
            "history_id": row["history_id"], "model_id": row["model_id"],
            "from_stage": row["from_stage"], "to_stage": row["to_stage"],
            "changed_at": row["changed_at"], "changed_by": row["changed_by"],
            "reason": row["reason"],
        } for row in rows]

    def record_ai_runtime_event(self, record: dict[str, Any]) -> None:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO ai_runtime_events
                (event_id,provider,model_name,status,latency_ms,error_type,occurred_at)
                VALUES(?,?,?,?,?,?,?)""",
                (record["event_id"], record["provider"], record["model_name"],
                 record["status"], float(record["latency_ms"]),
                 record.get("error_type", ""), record["occurred_at"]))

    def list_ai_runtime_events(self, since: str, limit: int = 10000) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 50000))
        with self._lock, self._db() as db:
            retention_cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
            db.execute("DELETE FROM ai_runtime_events WHERE occurred_at<?",
                       (retention_cutoff,))
            rows = db.execute("""SELECT provider,model_name,status,latency_ms,error_type,occurred_at
                FROM ai_runtime_events WHERE occurred_at>=?
                ORDER BY occurred_at DESC LIMIT ?""", (since, bounded)).fetchall()
        return [dict(row) for row in rows]

    def create_ai_evaluation_run(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO ai_evaluation_runs
                (run_id,model_id,suite_name,started_at,finished_at,total,passed,failed,
                 pass_rate,latency_mean_ms,latency_p95_ms,results_json,created_by)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (record["run_id"], record["model_id"], record["suite_name"],
                 record["started_at"], record["finished_at"], record["total"],
                 record["passed"], record["failed"], record["pass_rate"],
                 record["latency_mean_ms"], record["latency_p95_ms"],
                 json.dumps(record["results"], allow_nan=False), record["created_by"]))
        return record

    def list_ai_evaluation_runs(self, model_id: str | None = None,
                                limit: int = 50) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._lock, self._db() as db:
            if model_id:
                rows = db.execute(
                    """SELECT * FROM ai_evaluation_runs WHERE model_id=?
                       ORDER BY started_at DESC LIMIT ?""", (model_id, bounded)
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM ai_evaluation_runs ORDER BY started_at DESC LIMIT ?",
                    (bounded,),
                ).fetchall()
        return [{
            "run_id": row["run_id"], "model_id": row["model_id"],
            "suite_name": row["suite_name"], "started_at": row["started_at"],
            "finished_at": row["finished_at"], "total": row["total"],
            "passed": row["passed"], "failed": row["failed"],
            "pass_rate": row["pass_rate"], "latency_mean_ms": row["latency_mean_ms"],
            "latency_p95_ms": row["latency_p95_ms"], "results": json.loads(row["results_json"]),
            "created_by": row["created_by"],
        } for row in rows]


    @staticmethod
    def _hardware_approval_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "approval_id": row["approval_id"], "device_id": row["device_id"],
            "operation": row["operation"], "payload": json.loads(row["payload_json"]),
            "status": row["status"], "requested_by": row["requested_by"],
            "requested_by_email": row["requested_by_email"],
            "requested_at": row["requested_at"], "expires_at": row["expires_at"],
            "reviewed_by": row["reviewed_by"], "reviewed_at": row["reviewed_at"],
            "review_reason": row["review_reason"], "executed_at": row["executed_at"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error_code": row["error_code"],
        }

    def create_hardware_approval(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO hardware_approvals
                (approval_id,device_id,operation,payload_json,status,requested_by,
                 requested_by_email,requested_at,expires_at)
                VALUES(?,?,?,?,?,?,?,?,?)""", (
                record["approval_id"], record["device_id"], record["operation"],
                json.dumps(record["payload"], allow_nan=False), "pending",
                record["requested_by"], record["requested_by_email"],
                record["requested_at"], record["expires_at"]))
            row = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                             (record["approval_id"],)).fetchone()
        return self._hardware_approval_dict(row)

    def get_hardware_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                             (approval_id,)).fetchone()
        return self._hardware_approval_dict(row) if row else None

    def list_hardware_approvals(self, status: str | None = None,
                                limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._lock, self._db() as db:
            if status:
                rows = db.execute("""SELECT * FROM hardware_approvals
                    WHERE status=? ORDER BY requested_at DESC LIMIT ?""",
                    (status, bounded)).fetchall()
            else:
                rows = db.execute("""SELECT * FROM hardware_approvals
                    ORDER BY requested_at DESC LIMIT ?""", (bounded,)).fetchall()
        return [self._hardware_approval_dict(row) for row in rows]

    def review_hardware_approval(self, approval_id: str, reviewer_id: str,
                                 approve: bool, reason: str) -> dict[str, Any] | None:
        if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 500:
            raise ValueError("Hardware approval review reason must contain 5 to 500 non-whitespace characters")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise ValueError("Hardware approval reviewer identity is required")
        now = datetime.now(timezone.utc)
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                             (approval_id,)).fetchone()
            if row is None:
                return None
            if row["status"] != "pending":
                raise ValueError("Only pending hardware approvals can be reviewed")
            if row["requested_by"] == reviewer_id:
                raise PermissionError("The requester cannot approve or reject their own hardware operation")
            if datetime.fromisoformat(row["expires_at"]) <= now:
                db.execute("UPDATE hardware_approvals SET status='expired' WHERE approval_id=?",
                           (approval_id,))
                expired = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                                     (approval_id,)).fetchone()
                return self._hardware_approval_dict(expired)
            status = "approved" if approve else "rejected"
            db.execute("""UPDATE hardware_approvals SET status=?,reviewed_by=?,
                reviewed_at=?,review_reason=? WHERE approval_id=? AND status='pending'""",
                (status, reviewer_id, now.isoformat(), reason.strip(), approval_id))
            updated = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                                 (approval_id,)).fetchone()
        return self._hardware_approval_dict(updated)

    def claim_hardware_approval(self, approval_id: str,
                                executor_id: str) -> dict[str, Any] | None:
        now = datetime.now(timezone.utc)
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                             (approval_id,)).fetchone()
            if row is None:
                return None
            if row["status"] != "approved":
                raise ValueError("Hardware approval must be approved and unused before execution")
            if row["reviewed_by"] != executor_id:
                raise PermissionError("Only the approving administrator may execute this hardware operation")
            if datetime.fromisoformat(row["expires_at"]) <= now:
                db.execute("UPDATE hardware_approvals SET status='expired' WHERE approval_id=?",
                           (approval_id,))
                expired = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                                     (approval_id,)).fetchone()
                return self._hardware_approval_dict(expired)
            db.execute("""UPDATE hardware_approvals SET status='executing'
                WHERE approval_id=? AND status='approved'""", (approval_id,))
            claimed = db.execute("SELECT * FROM hardware_approvals WHERE approval_id=?",
                                 (approval_id,)).fetchone()
        return self._hardware_approval_dict(claimed)

    def finish_hardware_approval(self, approval_id: str, success: bool,
                                 result: dict[str, Any] | None = None,
                                 error_code: str = "") -> bool:
        now = datetime.now(timezone.utc).isoformat()
        status = "executed" if success else "failed"
        with self._lock, self._db() as db:
            cursor = db.execute("""UPDATE hardware_approvals SET status=?,executed_at=?,
                result_json=?,error_code=? WHERE approval_id=? AND status='executing'""",
                (status, now, json.dumps(result, allow_nan=False) if result is not None else None,
                 error_code[:80], approval_id))
        return cursor.rowcount == 1


class TenantAwareStore:
    """Route storage calls to a separate SQLite database for each workspace."""

    def __init__(self, database_path: str) -> None:
        self.database_path = database_path
        self._default = SQLiteStore(database_path)
        self._stores: dict[str, SQLiteStore] = {"default": self._default}
        self._tenant_lock = RLock()

    def _target(self) -> SQLiteStore:
        from nexora.storage.tenancy import get_current_workspace
        workspace_id = get_current_workspace()
        if workspace_id == "default":
            return self._default
        with self._tenant_lock:
            existing = self._stores.get(workspace_id)
            if existing is not None:
                return existing
            if self.database_path == ":memory:":
                tenant_path = ":memory:"
            else:
                base = Path(self.database_path)
                tenant_dir = base.parent / (base.stem + "_workspaces")
                tenant_path = str(tenant_dir / f"{workspace_id}.db")
            created = SQLiteStore(tenant_path)
            self._stores[workspace_id] = created
            return created

    def __getattr__(self, name: str):
        return getattr(self._target(), name)


store = TenantAwareStore(settings.database_path)
