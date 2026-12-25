"""Durable client-side security event queue and authenticated sender."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, sqlite3, time
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4
import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")

class SecurityEventForwarder:
    """Spools events locally and retries delivery over TLS with a client cert."""
    def __init__(self, server_url: str, node_token: str, client_cert: tuple[str, str],
                 *, verify: str | bool = True, spool_path: str = "data/security-spool.db",
                 spool_encryption_key: bytes | None = None, timeout: float = 8.0) -> None:
        if not server_url.startswith("https://"):
            raise ValueError("Security event forwarding requires HTTPS")
        if len(node_token) < 32 or not client_cert or not 1 <= timeout <= 30:
            raise ValueError("A node token, client certificate and valid timeout are required")
        if spool_encryption_key is None:
            raw_key = os.getenv("NEXORA_SECURITY_SPOOL_KEY", "")
            try:
                spool_encryption_key = bytes.fromhex(raw_key) if raw_key else None
            except ValueError as exc:
                raise ValueError("NEXORA_SECURITY_SPOOL_KEY must be 64 hex characters") from exc
        if spool_encryption_key is None or len(spool_encryption_key) != 32:
            raise ValueError("A 32-byte local spool encryption key is required")
        self._spool_cipher = AESGCM(spool_encryption_key)
        self.url = server_url.rstrip("/") + "/api/v1/security/nodes/events"
        self.token = node_token
        self._timeout, self._verify, self._cert = timeout, verify, client_cert
        self._client = None
        self.path = spool_path
        Path(spool_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS security_spool(
                sequence INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL,
                body TEXT NOT NULL, signature TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0)""")
            db.execute("CREATE TABLE IF NOT EXISTS security_spool_meta(key TEXT PRIMARY KEY,value INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO security_spool_meta(key,value) VALUES(?,?)", ("next_sequence",1))

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, *, category: str, severity: str, event_type: str,
                source: str, details: dict[str, Any] | None = None,
                occurred_at: datetime | str | None = None) -> dict[str, Any]:
        if severity not in {"info", "low", "medium", "high", "critical"}:
            raise ValueError("Invalid event severity")
        if not category or len(category) > 64 or not event_type or len(event_type) > 128 or not isinstance(source, str):
            raise ValueError("Invalid event category, type or source")
        details = details or {}
        if not isinstance(details, dict) or len(_canonical(details)) > 16384:
            raise ValueError("Event details must be an object no larger than 16 KiB")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM security_spool_meta WHERE key='next_sequence'").fetchone()
            sequence = int(row[0])
            db.execute("UPDATE security_spool_meta SET value=? WHERE key='next_sequence'", (sequence+1,))
            timestamp = occurred_at or datetime.now(timezone.utc)
            if isinstance(timestamp, str):
                timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                raise ValueError("occurred_at must include a timezone")
            event = {"event_id": str(uuid4()), "sequence": sequence,
                     "occurred_at": timestamp.astimezone(timezone.utc).isoformat(),
                     "category": category, "severity": severity, "event_type": event_type,
                     "source": source[:128], "details": details}
            body = _canonical(event).decode("utf-8")
            signature = hmac.new(self.token.encode(), body.encode(), hashlib.sha256).hexdigest()
            nonce = os.urandom(12)
            encrypted = base64.urlsafe_b64encode(nonce + self._spool_cipher.encrypt(nonce, body.encode(), event["event_id"].encode())).decode("ascii")
            db.execute("INSERT INTO security_spool(sequence,event_id,body,signature) VALUES(?,?,?,?)",
                       (sequence,event["event_id"],encrypted,signature))
        return {"event_id": event["event_id"], "sequence": sequence}

    def flush(self, limit: int = 100) -> dict[str, int]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with self._db() as db:
            rows = db.execute("""SELECT sequence,event_id,body,signature,attempts
                FROM security_spool WHERE next_attempt<=? ORDER BY sequence LIMIT ?""",
                (time.time(),limit)).fetchall()
        sent = failed = 0
        if rows and self._client is None:
            self._client = httpx.Client(timeout=self._timeout, verify=self._verify,
                cert=self._cert, follow_redirects=False,
                headers={"Authorization": "Bearer " + self.token})
        for sequence,event_id,body,signature,attempts in rows:
            try:
                packed = base64.urlsafe_b64decode(body.encode("ascii"))
                clear = self._spool_cipher.decrypt(packed[:12], packed[12:], event_id.encode())
                response = self._client.post(self.url,
                    json={"event":json.loads(clear),"signature":signature})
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
        if self._client is not None:
            self._client.close()


class SecurityMonitorAgent:
    """Poll the native OS log adapter, persist events, and retry the spool."""
    def __init__(self, forwarder: SecurityEventForwarder, adapter, *, interval: float = 15.0):
        if not 5 <= interval <= 300:
            raise ValueError("interval must be between 5 and 300 seconds")
        self.forwarder, self.adapter, self.interval = forwarder, adapter, interval

    def collect_once(self) -> dict[str, int]:
        collected = 0
        try:
            records = self.adapter.collect(limit=200)
            for record in records:
                self.forwarder.enqueue(**record)
                collected += 1
        except Exception:
            # Preserve the existing spool and keep the service alive. The
            # supervisor should monitor the process and OS adapter errors.
            pass
        result = self.forwarder.flush(limit=200)
        return {"collected": collected, **result}

    def run(self, stop_event) -> None:
        while not stop_event.is_set():
            self.collect_once()
            stop_event.wait(self.interval)
