"""Tenant-scoped node registry. Raw node credentials are never persisted."""
from __future__ import annotations
import hashlib, hmac, json, secrets, threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from nexora.config import settings
from nexora.storage.database import connect, sqlite3

class NodeRegistry:
    def __init__(self, database_path: str | None = None):
        self.path = database_path or settings.database_path
        self._uri = self.path == ":memory:"
        self._anchor = None
        if self._uri:
            self.path = f"file:nexora_nodes_{uuid4().hex}?mode=memory&cache=shared"
            self._anchor = connect(self.path, uri=True, check_same_thread=False)
        self._lock = threading.RLock()
        if not self._uri: Path(self.path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS distributed_nodes (
              node_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, node_name TEXT NOT NULL,
              platform TEXT NOT NULL, architecture TEXT NOT NULL, roles_json TEXT NOT NULL,
              capabilities_json TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
              status TEXT NOT NULL CHECK(status IN ('online','offline','revoked')),
              registered_at TEXT NOT NULL, last_seen_at TEXT, cpu_percent REAL,
              memory_percent REAL, storage_free_bytes INTEGER, network_rx_bytes INTEGER,
              network_tx_bytes INTEGER)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_distributed_nodes_workspace ON distributed_nodes(workspace_id,status,last_seen_at)")
    @contextmanager
    def _db(self):
        db=connect(self.path,uri=self._uri,check_same_thread=False,timeout=10)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        try:
            with db:
                yield db
        finally:
            db.close()
    @staticmethod
    def _now(): return datetime.now(timezone.utc).isoformat()
    @staticmethod
    def _workspace(value):
        if not isinstance(value,str) or not 1<=len(value)<=64 or not all(c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in value): raise ValueError("Invalid workspace identifier")
        return value
    def enroll(self, *, workspace_id, node_name, platform, architecture, roles, capabilities):
        workspace_id=self._workspace(workspace_id)
        if not node_name.strip() or len(node_name)>128: raise ValueError("node_name must contain 1 to 128 characters")
        if not platform.strip() or len(platform)>80 or not architecture.strip() or len(architecture)>80: raise ValueError("platform and architecture must contain 1 to 80 characters")
        allowed={"client","worker","hardware-agent"}; roles=sorted(set(roles))
        if not roles or not set(roles).issubset(allowed): raise ValueError("Unsupported node role")
        caps=sorted(set(x.strip() for x in capabilities if x.strip()))
        if len(caps)>100 or any(len(x)>100 for x in caps): raise ValueError("Capabilities are limited to 100 entries of 100 characters")
        node_id=str(uuid4()); token=secrets.token_urlsafe(48); digest=hashlib.sha256(token.encode()).hexdigest(); now=self._now()
        with self._lock,self._db() as db:
            db.execute("""INSERT INTO distributed_nodes(node_id,workspace_id,node_name,platform,architecture,roles_json,capabilities_json,token_hash,status,registered_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",(node_id,workspace_id,node_name.strip(),platform.strip(),architecture.strip(),json.dumps(roles),json.dumps(caps),digest,"offline",now))
        return {"node_id":node_id,"node_token":token,"workspace_id":workspace_id,"heartbeat_interval_seconds":20,"warning":"Store this token securely; it is shown only once."}
    def authenticate(self,token):
        if not token or len(token)>256:return None
        digest=hashlib.sha256(token.encode()).hexdigest()
        with self._lock,self._db() as db: row=db.execute("SELECT node_id,workspace_id,token_hash,status FROM distributed_nodes WHERE token_hash=?",(digest,)).fetchone()
        if row is None or row["status"]=="revoked" or not hmac.compare_digest(row["token_hash"],digest):return None
        return {"node_id":row["node_id"],"workspace_id":row["workspace_id"]}
    def heartbeat(self,node_id,metrics):
        keys=("cpu_percent","memory_percent","storage_free_bytes","network_rx_bytes","network_tx_bytes"); values=[metrics.get(k) for k in keys]
        with self._lock,self._db() as db:
            result=db.execute("""UPDATE distributed_nodes SET status='online',last_seen_at=?,cpu_percent=?,memory_percent=?,storage_free_bytes=?,network_rx_bytes=?,network_tx_bytes=? WHERE node_id=? AND status!='revoked'""",(self._now(),*values,node_id))
            return result.rowcount==1
    def mark_stale(self, *, stale_after_seconds: int = 60, now: datetime | None = None) -> int:
        """Mark nodes offline when their last authenticated heartbeat is stale."""
        if not isinstance(stale_after_seconds, int) or not 20 <= stale_after_seconds <= 3600:
            raise ValueError("stale_after_seconds must be between 20 and 3600")
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        cutoff = (current - timedelta(seconds=stale_after_seconds)).isoformat()
        with self._lock, self._db() as db:
            result = db.execute(
                "UPDATE distributed_nodes SET status='offline' "
                "WHERE status='online' AND last_seen_at IS NOT NULL AND last_seen_at < ?",
                (cutoff,),
            )
            return result.rowcount

    def list_nodes(self,workspace_id):
        workspace_id=self._workspace(workspace_id)
        self.mark_stale()
        with self._lock,self._db() as db: rows=db.execute("SELECT node_id,workspace_id,node_name,platform,architecture,roles_json,capabilities_json,status,registered_at,last_seen_at,cpu_percent,memory_percent,storage_free_bytes,network_rx_bytes,network_tx_bytes FROM distributed_nodes WHERE workspace_id=? ORDER BY registered_at DESC",(workspace_id,)).fetchall()
        result=[]
        for row in rows:
            item=dict(row); item["roles"]=json.loads(item.pop("roles_json")); item["capabilities"]=json.loads(item.pop("capabilities_json")); result.append(item)
        return result
    def revoke(self,workspace_id,node_id):
        workspace_id=self._workspace(workspace_id)
        with self._lock,self._db() as db:
            result=db.execute("UPDATE distributed_nodes SET status='revoked',token_hash=? WHERE workspace_id=? AND node_id=? AND status!='revoked'",(secrets.token_hex(32),workspace_id,node_id))
            return result.rowcount==1

node_registry=NodeRegistry()
