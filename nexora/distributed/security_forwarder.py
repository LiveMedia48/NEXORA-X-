"""Durable client-side security event queue and authenticated sender."""
from __future__ import annotations
import hashlib, hmac, json, sqlite3, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
import httpx

def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")

class SecurityEventForwarder:
    """Spools events locally and retries delivery over TLS with a client cert."""
    def __init__(self, server_url: str, node_token: str, client_cert: tuple[str, str],
                 *, verify: str | bool = True, spool_path: str = "data/security-spool.db",
                 timeout: float = 8.0) -> None:
        if not server_url.startswith("https://"):
            raise ValueError("Security event forwarding requires HTTPS")
        if len(node_token) < 32 or not client_cert or not 1 <= timeout <= 30:
            raise ValueError("A node token, client certificate and valid timeout are required")
        self.url = server_url.rstrip("/") + "/api/v1/security/nodes/events"
        self.token = node_token
        self.client = httpx.Client(timeout=timeout, verify=verify, cert=client_cert,
                                   follow_redirects=False,
                                   headers={"Authorization": "Bearer " + node_token})
        self.path = spool_path
        Path(spool_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS security_spool(
                sequence INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL,
                body TEXT NOT NULL, signature TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0)""")

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def enqueue(self, *, category: str, severity: str, event_type: str,
                source: str, details: dict[str, Any] | None = None,
                occurred_at: datetime | None = None) -> dict[str, Any]:
        if severity not in {"info", "low", "medium", "high", "critical"}:
            raise ValueError("Invalid event severity")
        if not category or len(category) > 64 or not event_type or len(event_type) > 128:
            raise ValueError("Invalid event category or type")
        with self._db() as db:
            row = db.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM security_spool").fetchone()
            sequence = int(row[0])
            event = {"event_id": str(uuid4()), "sequence": sequence,
                     "occurred_at": (occurred_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
                     "category": category, "severity": severity, "event_type": event_type,
                     "source": source[:128], "details": details or {}}
            body = _canonical(event).decode("utf-8")
            signature = hmac.new(self.token.encode(), body.encode(), hashlib.sha256).hexdigest()
            db.execute("INSERT INTO security_spool(sequence,event_id,body,signature) VALUES(?,?,?,?)",
                       (sequence,event["event_id"],body,signature))
        return {"event_id": event["event_id"], "sequence": sequence}

    def flush(self, limit: int = 100) -> dict[str, int]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with self._db() as db:
            rows = db.execute("""SELECT sequence,event_id,body,signature,attempts
                FROM security_spool WHERE next_attempt<=? ORDER BY sequence LIMIT ?""",
                (time.time(),limit)).fetchall()
        sent = failed = 0
        for sequence,event_id,body,signature,attempts in rows:
            try:
                response = self.client.post(self.url,
                    json={"event":json.loads(body),"signature":signature})
                response.raise_for_status()
                with self._db() as db:
                    db.execute("DELETE FROM security_spool WHERE sequence=?", (sequence,))
                sent += 1
            except httpx.HTTPError:
                delay = min(300, 2 ** min(attempts, 8))
                with self._db() as db:
                    db.execute("""UPDATE security_spool SET attempts=attempts+1,next_attempt=?
                        WHERE sequence=?""", (time.time()+delay,sequence))
                failed += 1
        return {"sent":sent,"failed":failed,"queued":self.pending_count()}

    def pending_count(self) -> int:
        with self._db() as db:
            return int(db.execute("SELECT COUNT(*) FROM security_spool").fetchone()[0])

    def close(self) -> None:
        self.client.close()
