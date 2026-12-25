"""Tenant-scoped append-only remote security event ledger."""
from __future__ import annotations
import hashlib, hmac, json, re, sqlite3, threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

_ZERO_HASH = "0" * 64
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
_MAX_EVENT_BYTES = 32768

def canonical_json(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")

class RemoteAuditLedger:
    """Append-only tenant-scoped hash chain; not immutable against host root."""
    def __init__(self, database_path: str = "data/nexora-security-audit.db",
                 checkpoint_signing_key: bytes | None = None) -> None:
        if database_path == ":memory:":
            raise ValueError("Remote audit storage must be persistent")
        if checkpoint_signing_key is not None and len(checkpoint_signing_key) != 32:
            raise ValueError("Ed25519 checkpoint key must be exactly 32 bytes")
        self.database_path = database_path
        self._signing_key = checkpoint_signing_key
        self._lock = threading.RLock()
        Path(database_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS security_device_certificates (
                    node_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL, registered_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS remote_security_events (
                    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workspace_id TEXT NOT NULL, node_id TEXT NOT NULL,
                    event_id TEXT NOT NULL, sequence INTEGER NOT NULL,
                    occurred_at TEXT NOT NULL, received_at TEXT NOT NULL,
                    severity TEXT NOT NULL, category TEXT NOT NULL,
                    event_type TEXT NOT NULL, source TEXT NOT NULL,
                    payload_json TEXT NOT NULL, previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL, out_of_order INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(workspace_id,node_id,event_id),
                    UNIQUE(workspace_id,node_id,sequence));
                CREATE INDEX IF NOT EXISTS idx_remote_security_events_scope
                    ON remote_security_events(workspace_id,received_at DESC);
                CREATE TABLE IF NOT EXISTS remote_security_checkpoints (
                    checkpoint_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workspace_id TEXT NOT NULL, created_at TEXT NOT NULL,
                    event_count INTEGER NOT NULL, last_event_hash TEXT NOT NULL,
                    signature TEXT NOT NULL, public_key TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS remote_security_archive_outbox (
                    event_id TEXT NOT NULL, workspace_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, updated_at TEXT NOT NULL,
                    PRIMARY KEY(workspace_id,event_id));
                CREATE TRIGGER IF NOT EXISTS remote_security_events_no_update
                BEFORE UPDATE ON remote_security_events
                BEGIN SELECT RAISE(ABORT, 'security audit events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS remote_security_events_no_delete
                BEFORE DELETE ON remote_security_events
                BEGIN SELECT RAISE(ABORT, 'security audit events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS remote_security_checkpoints_no_update
                BEFORE UPDATE ON remote_security_checkpoints
                BEGIN SELECT RAISE(ABORT, 'security checkpoints are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS remote_security_checkpoints_no_delete
                BEFORE DELETE ON remote_security_checkpoints
                BEGIN SELECT RAISE(ABORT, 'security checkpoints are append-only'); END;
            """)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.database_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _validate_scope(workspace_id: str, node_id: str) -> None:
        if not isinstance(workspace_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id):
            raise ValueError("Invalid workspace identifier")
        try:
            UUID(node_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid node identifier") from exc

    def bind_certificate(self, workspace_id: str, node_id: str,
                         fingerprint: str, registered_at: str) -> None:
        self._validate_scope(workspace_id, node_id)
        value = fingerprint.lower().replace(":", "")
        if not _FINGERPRINT.fullmatch(value):
            raise ValueError("A SHA-256 client certificate fingerprint is required")
        with self._lock, self._db() as db:
            db.execute("""INSERT INTO security_device_certificates
                (node_id,workspace_id,fingerprint,registered_at) VALUES(?,?,?,?)
                ON CONFLICT(node_id) DO UPDATE SET workspace_id=excluded.workspace_id,
                fingerprint=excluded.fingerprint,registered_at=excluded.registered_at""",
                (node_id, workspace_id, value, registered_at))

    def certificate_matches(self, workspace_id: str, node_id: str, fingerprint: str) -> bool:
        value = fingerprint.lower().replace(":", "") if isinstance(fingerprint, str) else ""
        if not _FINGERPRINT.fullmatch(value):
            return False
        with self._db() as db:
            row = db.execute("""SELECT 1 FROM security_device_certificates
                WHERE workspace_id=? AND node_id=? AND fingerprint=?""",
                (workspace_id, node_id, value)).fetchone()
        return row is not None

    def append(self, workspace_id: str, node_id: str, event: dict[str, Any]) -> dict[str, Any]:
        self._validate_scope(workspace_id, node_id)
        event_id = str(UUID(str(event.get("event_id"))))
        sequence = event.get("sequence")
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
            raise ValueError("Event sequence must be a positive integer")
        payload = canonical_json(event)
        if len(payload) > _MAX_EVENT_BYTES:
            raise ValueError("Event payload exceeds 32 KiB")
        text = payload.decode("utf-8")
        with self._lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("""SELECT event_hash,payload_json FROM remote_security_events
                WHERE workspace_id=? AND node_id=? AND event_id=?""",
                (workspace_id, node_id, event_id)).fetchone()
            if existing:
                if not hmac.compare_digest(existing["payload_json"], text):
                    raise ValueError("Event ID was already used with a different payload")
                return {"event_id": event_id, "event_hash": existing["event_hash"],
                        "duplicate": True, "out_of_order": False}
            max_row = db.execute("""SELECT MAX(sequence) AS value FROM remote_security_events
                WHERE workspace_id=? AND node_id=?""", (workspace_id, node_id)).fetchone()
            out_of_order = sequence <= (max_row["value"] or 0)
            last = db.execute("""SELECT event_hash FROM remote_security_events
                WHERE workspace_id=? ORDER BY row_id DESC LIMIT 1""", (workspace_id,)).fetchone()
            previous_hash = last["event_hash"] if last else _ZERO_HASH
            received_at = datetime.now(timezone.utc).isoformat()
            chain_payload = canonical_json({"workspace_id":workspace_id,"node_id":node_id,
                "event_id":event_id,"sequence":sequence,"received_at":received_at,
                "event":event})
            event_hash = hashlib.sha256(previous_hash.encode("ascii") + chain_payload).hexdigest()
            db.execute("""INSERT INTO remote_security_events
                (workspace_id,node_id,event_id,sequence,occurred_at,received_at,severity,
                 category,event_type,source,payload_json,previous_hash,event_hash,out_of_order)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (workspace_id,node_id,event_id,sequence,str(event["occurred_at"]),received_at,
                 str(event["severity"]),str(event["category"]),str(event["event_type"]),
                 str(event["source"]),text,previous_hash,event_hash,int(out_of_order)))
            db.execute("""INSERT OR IGNORE INTO remote_security_archive_outbox
                (event_id,workspace_id,payload_json,status,attempts,updated_at)
                VALUES(?,?,?,'pending',0,?)""", (event_id,workspace_id,text,received_at))
        return {"event_id": event_id, "event_hash": event_hash,
                "duplicate": False, "out_of_order": out_of_order}

    def list_events(self, workspace_id: str, *, node_id: str | None = None,
                    severity: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        query = "SELECT * FROM remote_security_events WHERE workspace_id=?"
        params: list[Any] = [workspace_id]
        if node_id:
            query += " AND node_id=?"; params.append(node_id)
        if severity:
            query += " AND severity=?"; params.append(severity)
        query += " ORDER BY row_id DESC LIMIT ?"; params.append(limit)
        with self._db() as db:
            rows = db.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            result.append(item)
        return result

    def verify_chain(self, workspace_id: str) -> dict[str, Any]:
        previous = _ZERO_HASH
        count = 0
        with self._db() as db:
            rows = db.execute("""SELECT workspace_id,node_id,event_id,sequence,received_at,payload_json,previous_hash,event_hash
                FROM remote_security_events WHERE workspace_id=? ORDER BY row_id""",
                (workspace_id,)).fetchall()
        for row in rows:
            chain_payload = canonical_json({"workspace_id":row["workspace_id"],
                "node_id":row["node_id"],"event_id":row["event_id"],
                "sequence":row["sequence"],"received_at":row["received_at"],
                "event":json.loads(row["payload_json"])})
            expected = hashlib.sha256(previous.encode("ascii") + chain_payload).hexdigest()
            if not hmac.compare_digest(row["previous_hash"], previous) or not hmac.compare_digest(row["event_hash"], expected):
                return {"integrity": "failed", "verified_events": count}
            previous = expected
            count += 1
        return {"integrity": "ok", "verified_events": count, "last_event_hash": previous}

    def create_checkpoint(self, workspace_id: str) -> dict[str, Any]:
        if self._signing_key is None:
            raise RuntimeError("NEXORA_AUDIT_CHECKPOINT_KEY is not configured")
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives import serialization
        integrity = self.verify_chain(workspace_id)
        if integrity["integrity"] != "ok":
            raise ValueError("Cannot checkpoint a failed audit chain")
        body = {"workspace_id": workspace_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_count": integrity["verified_events"],
                "last_event_hash": integrity["last_event_hash"]}
        key = Ed25519PrivateKey.from_private_bytes(self._signing_key)
        signature = key.sign(canonical_json(body)).hex()
        public_key = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        with self._db() as db:
            cursor = db.execute("""INSERT INTO remote_security_checkpoints
                (workspace_id,created_at,event_count,last_event_hash,signature,public_key)
                VALUES(?,?,?,?,?,?)""", (workspace_id,body["created_at"],body["event_count"],
                body["last_event_hash"],signature,public_key))
            checkpoint_id = cursor.lastrowid
            archive_record = {"record_type": "signed_checkpoint", **body,
                              "signature": signature, "public_key": public_key,
                              "algorithm": "Ed25519"}
            db.execute("""INSERT OR IGNORE INTO remote_security_archive_outbox
                (event_id,workspace_id,payload_json,status,attempts,updated_at)
                VALUES(?,?,?,'pending',0,?)""",
                ("checkpoint-" + str(checkpoint_id), workspace_id,
                 canonical_json(archive_record).decode("utf-8"), body["created_at"]))
        return {"checkpoint_id": checkpoint_id, **body, "signature": signature,
                "public_key": public_key, "algorithm": "Ed25519"}


    def flush_archive(self, limit: int = 50) -> dict[str, Any]:
        """Forward pending records to an independently operated HTTPS archive."""
        import os
        import httpx
        from datetime import datetime, timezone
        url = os.getenv("NEXORA_AUDIT_ARCHIVE_URL", "").strip()
        token = os.getenv("NEXORA_AUDIT_ARCHIVE_TOKEN", "")
        if not url or not token:
            return {"status": "not_configured", "sent": 0, "pending": sum(self.archive_status().values())}
        if not url.startswith("https://") or len(token) < 32:
            raise RuntimeError("Archive requires an HTTPS URL and a separate token of at least 32 characters")
        with self._db() as db:
            rows = db.execute("""SELECT event_id,workspace_id,payload_json
                FROM remote_security_archive_outbox WHERE status='pending'
                ORDER BY updated_at LIMIT ?""", (max(1, min(limit, 500)),)).fetchall()
        sent = 0
        failures = 0
        with httpx.Client(timeout=8.0, follow_redirects=False) as client:
            for row in rows:
                body = canonical_json({"event_id": row["event_id"],
                    "workspace_id": row["workspace_id"],
                    "record": json.loads(row["payload_json"])})
                signature = hmac.new(token.encode("utf-8"), body, hashlib.sha256).hexdigest()
                try:
                    response = client.post(url, content=body, headers={
                        "Authorization": "Bearer " + token,
                        "Content-Type": "application/json",
                        "Idempotency-Key": row["event_id"],
                        "X-NEXORA-Archive-Signature": signature})
                    response.raise_for_status()
                    with self._db() as db:
                        db.execute("""UPDATE remote_security_archive_outbox
                            SET status='archived',attempts=attempts+1,last_error=NULL,updated_at=?
                            WHERE workspace_id=? AND event_id=? AND status='pending'""",
                            (datetime.now(timezone.utc).isoformat(), row["workspace_id"], row["event_id"]))
                    sent += 1
                except (httpx.HTTPError, OSError) as exc:
                    with self._db() as db:
                        db.execute("""UPDATE remote_security_archive_outbox
                            SET attempts=attempts+1,last_error=?,updated_at=?
                            WHERE workspace_id=? AND event_id=? AND status='pending'""",
                            (type(exc).__name__, datetime.now(timezone.utc).isoformat(), row["workspace_id"], row["event_id"]))
                    failures += 1
        return {"status": "ok" if failures == 0 else "partial",
                "sent": sent, "failed": failures, "pending": self.archive_status().get("pending", 0)}

    def archive_status(self) -> dict[str, int]:
        with self._db() as db:
            rows = db.execute("SELECT status,COUNT(*) AS count FROM remote_security_archive_outbox GROUP BY status").fetchall()
        return {row["status"]: row["count"] for row in rows}
