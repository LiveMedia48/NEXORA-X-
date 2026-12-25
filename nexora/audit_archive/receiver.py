"""Minimal write-only receiver for a separately deployed NEXORA-X audit archive."""
from __future__ import annotations
import hashlib, hmac, os, re, sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from nexora.security.remote_audit import canonical_json

class ArchiveRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    event_id: str = Field(min_length=1, max_length=160)
    workspace_id: str = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    record: dict[str, Any]
    @model_validator(mode="after")
    def bounded_record(self):
        if len(canonical_json(self.record)) > 65536:
            raise ValueError("Archive record exceeds 64 KiB")
        return self

class ArchiveStore:
    def __init__(self, path: str):
        if path == ":memory:":
            raise ValueError("Archive storage must be persistent")
        self.path = path
        Path(path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS archived_records(
                    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workspace_id TEXT NOT NULL,event_id TEXT NOT NULL,
                    received_at TEXT NOT NULL,record_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,record_hash TEXT NOT NULL,
                    UNIQUE(workspace_id,event_id));
                CREATE INDEX IF NOT EXISTS idx_archive_workspace
                    ON archived_records(workspace_id,row_id);
                CREATE TRIGGER IF NOT EXISTS archive_no_update BEFORE UPDATE ON archived_records
                    BEGIN SELECT RAISE(ABORT,'archive records are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS archive_no_delete BEFORE DELETE ON archived_records
                    BEGIN SELECT RAISE(ABORT,'archive records are append-only'); END;
            """)

    @contextmanager
    def _db(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def append(self, payload: dict[str, Any]) -> dict[str, Any]:
        body=canonical_json(payload)
        received=datetime.now(timezone.utc).isoformat()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT record_hash,record_json FROM archived_records WHERE workspace_id=? AND event_id=?",
                (payload["workspace_id"],payload["event_id"])).fetchone()
            if old:
                if not hmac.compare_digest(old["record_json"],body.decode("utf-8")):
                    raise ValueError("Archive event ID reused with different payload")
                return {"accepted":True,"duplicate":True,"record_hash":old["record_hash"]}
            last=db.execute("SELECT record_hash FROM archived_records WHERE workspace_id=? ORDER BY row_id DESC LIMIT 1",
                (payload["workspace_id"],)).fetchone()
            previous=last["record_hash"] if last else "0"*64
            chain_body=canonical_json({"workspace_id":payload["workspace_id"],
                "event_id":payload["event_id"],"received_at":received,
                "record":payload["record"]})
            digest=hashlib.sha256(previous.encode("ascii")+chain_body).hexdigest()
            db.execute("""INSERT INTO archived_records
                (workspace_id,event_id,received_at,record_json,previous_hash,record_hash)
                VALUES(?,?,?,?,?,?)""",(payload["workspace_id"],payload["event_id"],
                received,body.decode("utf-8"),previous,digest))
        return {"accepted":True,"duplicate":False,"record_hash":digest}

    def verify_chain(self, workspace_id: str) -> dict[str, Any]:
        previous="0"*64
        count=0
        with self._db() as db:
            rows=db.execute("SELECT workspace_id,event_id,received_at,record_json,previous_hash,record_hash FROM archived_records WHERE workspace_id=? ORDER BY row_id",(workspace_id,)).fetchall()
        for row in rows:
            chain_body=canonical_json({"workspace_id":row["workspace_id"],
                "event_id":row["event_id"],"received_at":row["received_at"],
                "record":__import__("json").loads(row["record_json"])["record"]})
            expected=hashlib.sha256(previous.encode("ascii")+chain_body).hexdigest()
            if not hmac.compare_digest(previous,row["previous_hash"]) or not hmac.compare_digest(expected,row["record_hash"]):
                return {"integrity":"failed","verified_records":count}
            previous=expected
            count+=1
        return {"integrity":"ok","verified_records":count,"last_record_hash":previous}

def create_archive_app(database_path: str | None = None) -> FastAPI:
    app=FastAPI(title="NEXORA-X Independent Audit Archive",docs_url=None,
                redoc_url=None,openapi_url=None)
    store=ArchiveStore(database_path or os.getenv("NEXORA_AUDIT_ARCHIVE_DB",
                                                  "data/nexora-audit-archive.db"))
    @app.get("/healthz")
    def health():
        return {"status":"ready"}
    @app.post("/v1/archive/records",status_code=202)
    async def receive_record(payload: ArchiveRecord, request: Request,
        authorization: str = Header(default=""),
        signature: str = Header(default="",alias="X-NEXORA-Archive-Signature"),
        idempotency_key: str = Header(default="",alias="Idempotency-Key")):
        token=os.getenv("NEXORA_AUDIT_ARCHIVE_TOKEN","")
        if len(token)<32:
            raise HTTPException(503,"Archive receiver credential is not configured")
        supplied=authorization[7:] if authorization.startswith("Bearer ") else ""
        if not hmac.compare_digest(supplied,token):
            raise HTTPException(401,"Invalid archive credential")
        data=payload.model_dump(mode="json")
        if idempotency_key != payload.event_id:
            raise HTTPException(400,"Idempotency-Key must match event_id")
        expected=hmac.new(token.encode("utf-8"),canonical_json(data),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature,expected):
            raise HTTPException(401,"Invalid archive record signature")
        try:
            return store.append(data)
        except (sqlite3.IntegrityError, ValueError) as exc:
            raise HTTPException(409,"Archive record conflict") from exc
    return app

app=create_archive_app()

def main() -> None:
    import uvicorn
    host=os.getenv("NEXORA_AUDIT_ARCHIVE_HOST","127.0.0.1")
    port=int(os.getenv("NEXORA_AUDIT_ARCHIVE_PORT","8091"))
    uvicorn.run("nexora.audit_archive.receiver:app",host=host,port=port,reload=False)

if __name__=="__main__":
    main()
