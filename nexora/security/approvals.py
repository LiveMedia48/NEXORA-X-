"""Two-person, MFA-backed, single-use approvals for privileged API mutations."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from nexora.storage.database import sqlite3, connect

_APPROVAL_PATH = re.compile(r"^/api/v1/[A-Za-z0-9_./{}:-]{1,240}$")
_ALLOWED_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_SENSITIVE_FIELD = re.compile(
    r"(password|secret|token|api[_-]?key|private[_-]?key|authorization|"
    r"credential|cookie|recovery|otp|mfa|client[_-]?secret|access[_-]?key|refresh[_-]?token)",
    re.IGNORECASE,
)


def _redacted_preview(value: object, depth: int = 0) -> object:
    if depth > 6:
        return "[DEPTH-LIMIT]"
    if isinstance(value, dict):
        return {
            str(key): ("[REDACTED]" if _SENSITIVE_FIELD.search(str(key))
                       else _redacted_preview(item, depth + 1))
            for key, item in list(value.items())[:100]
        }
    if isinstance(value, list):
        result = [_redacted_preview(item, depth + 1) for item in value[:50]]
        if len(value) > 50:
            result.append(f"[{len(value) - 50} additional items omitted]")
        return result
    if isinstance(value, str):
        return value[:256] + ("…" if len(value) > 256 else "")
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return "[UNSUPPORTED-VALUE]"


def payload_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > 65536:
        raise ValueError("Approval payload must not exceed 64 KiB")
    return hashlib.sha256(encoded).hexdigest()


class ApprovalStore:
    """Persistent approvals bound to one exact request and a distinct MFA approver."""

    def __init__(self, database_path: str) -> None:
        if database_path == ":memory:":
            raise ValueError("Approvals require persistent storage")
        self.database_path = database_path
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS security_approvals (
                    approval_id TEXT PRIMARY KEY,
                    requester_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    method TEXT NOT NULL,
                    path TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    payload_preview_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','consumed','expired')),
                    requested_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    approver_id TEXT,
                    executor_id TEXT,
                    decided_at REAL,
                    reason TEXT,
                    consumed_at REAL
                )
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(security_approvals)")}
            if "executor_id" not in columns:
                db.execute("ALTER TABLE security_approvals ADD COLUMN executor_id TEXT")
            if "payload_preview_json" not in columns:
                db.execute("ALTER TABLE security_approvals ADD COLUMN payload_preview_json TEXT NOT NULL DEFAULT '{}'")
            db.execute("CREATE INDEX IF NOT EXISTS idx_security_approvals_tenant_status "
                       "ON security_approvals(tenant_id,status,requested_at)")
        self._restrict_permissions()

    def _restrict_permissions(self) -> None:
        if os.name == "nt":
            return  # Enforce equivalent NTFS ACLs in the Windows deployment.
        os.chmod(Path(self.database_path).parent, 0o700)
        for path in (Path(self.database_path),
                     Path(self.database_path + "-wal"),
                     Path(self.database_path + "-shm")):
            if path.exists():
                os.chmod(path, 0o600)

    @contextmanager
    def _db(self):
        db = connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _public(row: sqlite3.Row) -> dict[str, Any]:
        result = {key: row[key] for key in (
            "approval_id", "requester_id", "tenant_id", "method", "path", "payload_sha256",
            "status", "requested_at", "expires_at", "approver_id",
            "decided_at", "reason", "consumed_at", "executor_id"
        )}
        result["payload_preview"] = json.loads(row["payload_preview_json"] or "{}")
        return result

    def create(self, *, requester_id: str, tenant_id: str, method: str,
               path: str, payload: object, executor_id: str | None = None,
               ttl_seconds: int = 600) -> dict[str, Any]:
        method = method.upper()
        if not requester_id or not tenant_id:
            raise ValueError("Requester and tenant are required")
        if method not in _ALLOWED_METHODS or not _APPROVAL_PATH.fullmatch(path):
            raise ValueError("Only explicit versioned API mutation routes can be approved")
        if path.startswith("/api/v1/security/approvals"):
            raise ValueError("Approval management endpoints cannot approve themselves")
        if executor_id is not None and (not executor_id or len(executor_id) > 128):
            raise ValueError("Executor identity must contain 1 to 128 characters")
        if not 60 <= ttl_seconds <= 900:
            raise ValueError("Approval expiry must be between 60 and 900 seconds")
        digest = payload_digest(payload)
        preview = _redacted_preview(payload)
        preview_json = json.dumps(preview, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if len(preview_json.encode("utf-8")) > 8192:
            preview_json = json.dumps({
                "_truncated": True, "payload_sha256": digest,
            }, sort_keys=True)
        now = time.time()
        approval_id = str(uuid.uuid4())
        with self._db() as db:
            db.execute(
                """INSERT INTO security_approvals
                   (approval_id,requester_id,tenant_id,method,path,payload_sha256,
                    status,requested_at,expires_at,executor_id,payload_preview_json)
                   VALUES(?,?,?,?,?,?,'pending',?,?,?,?)""",
                (approval_id, requester_id, tenant_id, method, path, digest,
                 now, now + ttl_seconds, executor_id, preview_json),
            )
            row = db.execute("SELECT * FROM security_approvals WHERE approval_id=?",
                             (approval_id,)).fetchone()
        return self._public(row)

    def decide(self, approval_id: str, *, approver_id: str, tenant_id: str,
               decision: str, reason: str, approver_role: str,
               mfa_verified: bool, mfa_verified_at: str | None) -> dict[str, Any] | None:
        if decision not in {"approve", "reject"}:
            raise ValueError("Decision must be approve or reject")
        if len(reason.strip()) < 5 or len(reason) > 500:
            raise ValueError("A 5-500 character decision reason is required")
        if approver_role != "admin" or not mfa_verified or not mfa_verified_at:
            raise PermissionError("A recent MFA-verified administrator session is required")
        try:
            verified_at = datetime.fromisoformat(mfa_verified_at.replace("Z", "+00:00"))
            if verified_at.tzinfo is None:
                verified_at = verified_at.replace(tzinfo=timezone.utc)
            age_seconds = (datetime.now(timezone.utc) - verified_at).total_seconds()
        except (TypeError, ValueError, OverflowError):
            raise PermissionError("A recent MFA-verified administrator session is required")
        if age_seconds < -30 or age_seconds > 300:
            raise PermissionError("MFA step-up must have completed within the last five minutes")
        now = time.time()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM security_approvals WHERE approval_id=? AND tenant_id=?",
                (approval_id, tenant_id),
            ).fetchone()
            if row is None:
                return None
            if row["requester_id"] == approver_id:
                raise PermissionError("The requester cannot approve their own operation")
            if row["status"] != "pending":
                raise ValueError("Approval is no longer pending")
            if row["expires_at"] <= now:
                db.execute("UPDATE security_approvals SET status='expired' WHERE approval_id=?",
                           (approval_id,))
                expired = db.execute(
                    "SELECT * FROM security_approvals WHERE approval_id=?", (approval_id,)
                ).fetchone()
                return self._public(expired)
            status = "approved" if decision == "approve" else "rejected"
            db.execute(
                """UPDATE security_approvals SET status=?,approver_id=?,decided_at=?,reason=?
                   WHERE approval_id=? AND status='pending'""",
                (status, approver_id, now, reason.strip(), approval_id),
            )
            updated = db.execute("SELECT * FROM security_approvals WHERE approval_id=?",
                                 (approval_id,)).fetchone()
        return self._public(updated)

    def consume(self, approval_id: str, *, executor_id: str, tenant_id: str,
                method: str, path: str, payload: object) -> bool:
        try:
            digest = payload_digest(payload)
        except (TypeError, ValueError):
            return False
        now = time.time()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT * FROM security_approvals WHERE approval_id=?
                   AND tenant_id=?""", (approval_id, tenant_id)
            ).fetchone()
            if row is None or row["status"] != "approved":
                return False
            expected_executor = row["executor_id"] or row["approver_id"]
            if (expected_executor != executor_id
                    or row["method"] != method.upper()
                    or row["path"] != path
                    or row["payload_sha256"] != digest):
                return False
            if row["expires_at"] <= now:
                db.execute("UPDATE security_approvals SET status='expired' WHERE approval_id=?",
                           (approval_id,))
                return False
            changed = db.execute(
                """UPDATE security_approvals SET status='consumed',consumed_at=?
                   WHERE approval_id=? AND status='approved'""",
                (now, approval_id),
            )
            return changed.rowcount == 1

    def list(self, *, tenant_id: str, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with self._db() as db:
            rows = db.execute(
                """SELECT * FROM security_approvals WHERE tenant_id=?
                   ORDER BY requested_at DESC LIMIT ?""", (tenant_id, bounded)
            ).fetchall()
        return [self._public(row) for row in rows]
