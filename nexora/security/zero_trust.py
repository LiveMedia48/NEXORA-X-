"""Persistent zero-trust policy primitives for NEXORA-X service boundaries.

This module is deliberately transport- and identity-provider-independent. Callers
must pass identities established by a trusted authentication layer; never build a
principal from arbitrary client-supplied headers.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from nexora.storage.database import sqlite3, connect


_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_ROLES = {"admin", "operator", "viewer"}
_ROLE_ACTIONS = {
    "viewer": {"read"},
    "operator": {"read", "write", "execute"},
    "admin": {"read", "write", "execute", "manage"},
}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


class ZeroTrustEngine:
    """SQLite-backed device, session, replay and tenant-aware policy engine.

    Device enrollment/revocation and session registration are privileged
    control-plane operations. Expose them only through a separately protected
    administrator workflow; never expose these methods directly to clients.
    """

    def __init__(self, database_path: str = "data/nexora-zero-trust.db") -> None:
        self.database_path = database_path
        self._lock = threading.RLock()
        if database_path == ":memory:":
            raise ValueError("Use a persistent database path for revocation-safe zero-trust state")
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()
        self._restrict_permissions()

    def _restrict_permissions(self) -> None:
        """Restrict policy database and WAL sidecars to the service account."""
        if os.name == "nt":
            return  # Enforce equivalent NTFS ACLs in the Windows deployment.
        parent = Path(self.database_path).parent
        os.chmod(parent, 0o700)
        for path in (Path(self.database_path),
                     Path(self.database_path + "-wal"),
                     Path(self.database_path + "-shm")):
            if path.exists():
                os.chmod(path, 0o600)

    def _connect(self) -> sqlite3.Connection:
        db = connect(self.database_path, timeout=10, check_same_thread=False)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        return db

    @contextmanager
    def _db(self):
        db = self._connect()
        try:
            with db:
                yield db
        finally:
            db.close()

    def _initialize(self) -> None:
        with self._lock, self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS zero_trust_devices (
                    device_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    cert_sha256 TEXT NOT NULL UNIQUE,
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                    created_at REAL NOT NULL,
                    revoked_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_zt_devices_tenant
                    ON zero_trust_devices(tenant_id, enabled);
                CREATE TABLE IF NOT EXISTS zero_trust_sessions (
                    session_id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL,
                    FOREIGN KEY(device_id) REFERENCES zero_trust_devices(device_id)
                );
                CREATE INDEX IF NOT EXISTS idx_zt_sessions_subject
                    ON zero_trust_sessions(subject_id, tenant_id);
                CREATE TABLE IF NOT EXISTS zero_trust_nonces (
                    nonce_hash TEXT PRIMARY KEY,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_zt_nonces_expiry
                    ON zero_trust_nonces(expires_at);
            """)
            device_columns = {row["name"] for row in db.execute("PRAGMA table_info(zero_trust_devices)")}
            if "certificate_rotated_at" not in device_columns:
                db.execute("ALTER TABLE zero_trust_devices ADD COLUMN certificate_rotated_at REAL")

    @staticmethod
    def normalize_fingerprint(value: str) -> str:
        fingerprint = value.lower().replace(":", "").strip() if isinstance(value, str) else ""
        if not _FINGERPRINT.fullmatch(fingerprint):
            raise ValueError("A SHA-256 certificate fingerprint is required")
        return fingerprint

    def register_device(self, device_id: str, tenant_id: str, cert_sha256: str) -> None:
        """Enroll a device; caller must enforce privileged approval."""
        if not device_id or not tenant_id:
            raise ValueError("device_id and tenant_id are required")
        fingerprint = self.normalize_fingerprint(cert_sha256)
        with self._lock, self._db() as db:
            db.execute(
                """INSERT INTO zero_trust_devices
                   (device_id,tenant_id,cert_sha256,enabled,created_at,revoked_at)
                   VALUES(?,?,?,1,?,NULL)""",
                (device_id, tenant_id, fingerprint, time.time()),
            )

    def rotate_device_certificate(self, device_id: str, cert_sha256: str) -> bool:
        """Replace a device certificate and revoke every session bound to its old key."""
        fingerprint = self.normalize_fingerprint(cert_sha256)
        now = time.time()
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT enabled FROM zero_trust_devices WHERE device_id=?",
                (device_id,),
            ).fetchone()
            if row is None or not row["enabled"]:
                return False
            db.execute(
                "UPDATE zero_trust_devices SET cert_sha256=?,certificate_rotated_at=? WHERE device_id=?",
                (fingerprint, now, device_id),
            )
            db.execute(
                """UPDATE zero_trust_sessions SET revoked_at=?
                   WHERE device_id=? AND revoked_at IS NULL""",
                (now, device_id),
            )
            return True

    def revoke_device(self, device_id: str) -> bool:
        """Revoke a device and all its active sessions."""
        now = time.time()
        with self._lock, self._db() as db:
            row = db.execute(
                "SELECT device_id FROM zero_trust_devices WHERE device_id=?", (device_id,)
            ).fetchone()
            if row is None:
                return False
            db.execute(
                "UPDATE zero_trust_devices SET enabled=0,revoked_at=? WHERE device_id=?",
                (now, device_id),
            )
            db.execute(
                "UPDATE zero_trust_sessions SET revoked_at=? WHERE device_id=? AND revoked_at IS NULL",
                (now, device_id),
            )
            return True

    def verify_device(self, device_id: str, cert_sha256: str, tenant_id: str) -> bool:
        try:
            fingerprint = self.normalize_fingerprint(cert_sha256)
        except ValueError:
            return False
        with self._lock, self._db() as db:
            row = db.execute(
                """SELECT 1 FROM zero_trust_devices
                   WHERE device_id=? AND tenant_id=? AND cert_sha256=? AND enabled=1""",
                (device_id, tenant_id, fingerprint),
            ).fetchone()
        return row is not None

    def get_device_identity(self, cert_sha256: str) -> dict[str, str] | None:
        """Resolve an enrolled certificate to its active device and tenant."""
        try:
            fingerprint = self.normalize_fingerprint(cert_sha256)
        except ValueError:
            return None
        with self._lock, self._db() as db:
            row = db.execute(
                """SELECT device_id,tenant_id FROM zero_trust_devices
                   WHERE cert_sha256=? AND enabled=1""",
                (fingerprint,),
            ).fetchone()
        return dict(row) if row is not None else None

    def bind_session(self, session_id: str, subject_id: str, tenant_id: str,
                     device_id: str, expires_at: float) -> bool:
        """Bind an existing identity-provider session to one enrolled device.

        INSERT OR IGNORE makes first-use binding atomic across workers. A session
        already bound to another device, or previously revoked, is never rebound.
        """
        if not all((session_id, subject_id, tenant_id, device_id)):
            return False
        if not isinstance(expires_at, (int, float)) or expires_at <= time.time():
            return False
        with self._lock, self._db() as db:
            device = db.execute(
                """SELECT 1 FROM zero_trust_devices
                   WHERE device_id=? AND tenant_id=? AND enabled=1""",
                (device_id, tenant_id),
            ).fetchone()
            if device is None:
                return False
            db.execute(
                """INSERT OR IGNORE INTO zero_trust_sessions
                   (session_id,subject_id,tenant_id,device_id,expires_at,revoked_at)
                   VALUES(?,?,?,?,?,NULL)""",
                (session_id, subject_id, tenant_id, device_id, float(expires_at)),
            )
            row = db.execute(
                """SELECT 1 FROM zero_trust_sessions
                   WHERE session_id=? AND subject_id=? AND tenant_id=? AND device_id=?
                     AND expires_at>? AND revoked_at IS NULL""",
                (session_id, subject_id, tenant_id, device_id, time.time()),
            ).fetchone()
        return row is not None

    def register_session(self, session_id: str, subject_id: str, tenant_id: str,
                         device_id: str, expires_at: float) -> None:
        if not all((session_id, subject_id, tenant_id, device_id)):
            raise ValueError("session, subject, tenant and device identifiers are required")
        if expires_at <= time.time():
            raise ValueError("session expiry must be in the future")
        with self._lock, self._db() as db:
            device = db.execute(
                "SELECT 1 FROM zero_trust_devices WHERE device_id=? AND tenant_id=? AND enabled=1",
                (device_id, tenant_id),
            ).fetchone()
            if device is None:
                raise PermissionError("An active device enrolled in this tenant is required")
            db.execute(
                """INSERT INTO zero_trust_sessions
                   (session_id,subject_id,tenant_id,device_id,expires_at,revoked_at)
                   VALUES(?,?,?,?,?,NULL)""",
                (session_id, subject_id, tenant_id, device_id, float(expires_at)),
            )

    def revoke_session(self, session_id: str) -> bool:
        with self._lock, self._db() as db:
            cur = db.execute(
                """UPDATE zero_trust_sessions SET revoked_at=?
                   WHERE session_id=? AND revoked_at IS NULL""",
                (time.time(), session_id),
            )
            return cur.rowcount == 1

    def session_is_active(self, session_id: str, subject_id: str,
                          tenant_id: str, device_id: str) -> bool:
        with self._lock, self._db() as db:
            row = db.execute(
                """SELECT 1 FROM zero_trust_sessions s
                   JOIN zero_trust_devices d ON d.device_id=s.device_id
                   WHERE s.session_id=? AND s.subject_id=? AND s.tenant_id=?
                     AND s.device_id=? AND s.revoked_at IS NULL
                     AND s.expires_at>? AND d.enabled=1""",
                (session_id, subject_id, tenant_id, device_id, time.time()),
            ).fetchone()
        return row is not None

    def list_devices(self, tenant_id: str | None = None) -> list[dict[str, object]]:
        """List enrolled and revoked devices for the local administrator CLI."""
        with self._lock, self._db() as db:
            if tenant_id:
                rows = db.execute(
                    """SELECT device_id,tenant_id,cert_sha256,enabled,created_at,revoked_at,certificate_rotated_at
                       FROM zero_trust_devices WHERE tenant_id=? ORDER BY created_at""",
                    (tenant_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT device_id,tenant_id,cert_sha256,enabled,created_at,revoked_at,certificate_rotated_at
                       FROM zero_trust_devices ORDER BY created_at"""
                ).fetchall()
        return [
            {**dict(row), "enabled": bool(row["enabled"])}
            for row in rows
        ]

    def consume_nonce(self, nonce: str, *, ttl_seconds: int = 120) -> bool:
        """Atomically accept a one-time nonce; return False for replay."""
        if not isinstance(nonce, str) or not 16 <= len(nonce) <= 256:
            return False
        if not 1 <= ttl_seconds <= 600:
            raise ValueError("nonce TTL must be between 1 and 600 seconds")
        digest = hashlib.sha256(nonce.encode("utf-8")).hexdigest()
        now = time.time()
        with self._lock, self._db() as db:
            db.execute("DELETE FROM zero_trust_nonces WHERE expires_at<=?", (now,))
            try:
                db.execute(
                    "INSERT INTO zero_trust_nonces(nonce_hash,expires_at) VALUES(?,?)",
                    (digest, now + ttl_seconds),
                )
            except sqlite3.IntegrityError:
                return False
        return True

    def authorize(self, *, subject_id: str, tenant_id: str, role: str,
                  session_id: str, device_id: str, cert_sha256: str,
                  resource_tenant_id: str, action: str, risk_score: float = 0.0,
                  approval_granted: bool = False) -> Decision:
        """Evaluate identity, device, session, tenant, role and risk on each request."""
        if not all((subject_id, tenant_id, session_id, device_id, resource_tenant_id)):
            return Decision(False, "missing_identity_context")
        if tenant_id != resource_tenant_id:
            return Decision(False, "tenant_boundary_violation")
        if role not in _ALLOWED_ROLES or action not in _ROLE_ACTIONS[role]:
            return Decision(False, "least_privilege_denied")
        if not isinstance(risk_score, (int, float)) or not 0 <= risk_score <= 100:
            return Decision(False, "invalid_risk_score")
        if risk_score >= 80:
            return Decision(False, "high_risk_session_blocked")
        if not self.verify_device(device_id, cert_sha256, tenant_id):
            return Decision(False, "device_not_trusted")
        if not self.session_is_active(session_id, subject_id, tenant_id, device_id):
            return Decision(False, "session_inactive_or_revoked")
        if action == "manage" and not approval_granted:
            return Decision(False, "privileged_operation_requires_approval")
        return Decision(True, "allowed")
