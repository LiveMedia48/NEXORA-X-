"""Durable workspace-scoped hardware profiles and user dashboard layouts."""
from __future__ import annotations
import json,re
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4
from typing import Any
from nexora.config import settings
from nexora.storage.database import connect, sqlite3
from nexora.storage.tenancy import get_current_workspace
from .knowledge import HardwareKnowledgeBase
from .models import DeviceProfile

class _DB:
    def __init__(self,path=None):
        configured=path or settings.database_path
        self.uri=configured==":memory:"
        self.path=f"file:nexora_dynamic_{uuid4().hex}?mode=memory&cache=shared" if self.uri else configured
        self.anchor=connect(self.path,uri=True,check_same_thread=False) if self.uri else None
        self.lock=RLock()
        if not self.uri: Path(self.path).parent.mkdir(parents=True,exist_ok=True)
    def workspace(self):
        value=get_current_workspace()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",value): raise ValueError("invalid workspace")
        return value
    @contextmanager
    def db(self):
        con=connect(self.path,uri=self.uri,check_same_thread=False,timeout=10)
        con.row_factory=sqlite3.Row
        con.execute("PRAGMA busy_timeout=10000")
        try:
            with con: yield con
        finally: con.close()

class PersistentHardwareKnowledgeBase(_DB):
    def __init__(self,path=None):
        super().__init__(path)
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS hardware_intelligence_profiles(
                workspace_id TEXT NOT NULL,profile_id TEXT NOT NULL,profile_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,PRIMARY KEY(workspace_id,profile_id))""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_hardware_profiles_updated ON hardware_intelligence_profiles(workspace_id,updated_at DESC)")
    def _write(self,row):
        encoded=json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        if len(encoded)>65536: raise ValueError("profile exceeds 64 KiB")
        now=datetime.now(timezone.utc).isoformat()
        with self.lock,self.db() as db:
            db.execute("""INSERT INTO hardware_intelligence_profiles VALUES(?,?,?,?)
                ON CONFLICT(workspace_id,profile_id) DO UPDATE SET profile_json=excluded.profile_json,updated_at=excluded.updated_at""",
                (self.workspace(),row["profile_id"],encoded,now))
        return dict(row)
    def upsert(self,profile:DeviceProfile,*,verified=False):
        if not verified and profile.identification_status=="verified": raise PermissionError("verified status requires explicit verification")
        return self._write(profile.to_dict())
    def get(self,profile_id):
        with self.db() as db:
            row=db.execute("SELECT profile_json FROM hardware_intelligence_profiles WHERE workspace_id=? AND profile_id=?",(self.workspace(),profile_id)).fetchone()
        return json.loads(row["profile_json"]) if row else None
    def list(self,limit=200):
        if not 1<=limit<=1000: raise ValueError("limit must be between 1 and 1000")
        with self.db() as db:
            rows=db.execute("SELECT profile_json FROM hardware_intelligence_profiles WHERE workspace_id=? ORDER BY updated_at DESC LIMIT ?",(self.workspace(),limit)).fetchall()
        return [json.loads(x["profile_json"]) for x in rows]
    def register_catalog_candidate(self,**kwargs):
        row=HardwareKnowledgeBase().register_catalog_candidate(**kwargs)
        return self._write(row)
    def verify(self,profile_id,*,operator,evidence_note):
        if not isinstance(operator,str) or not operator.strip() or not isinstance(evidence_note,str) or not evidence_note.strip():
            raise ValueError("operator and evidence_note required")
        now=datetime.now(timezone.utc).isoformat()
        with self.lock,self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            found=db.execute("SELECT profile_json FROM hardware_intelligence_profiles WHERE workspace_id=? AND profile_id=?",(self.workspace(),profile_id)).fetchone()
            if not found: raise KeyError(profile_id)
            row=json.loads(found["profile_json"])
            if not row.get("manufacturer") or not row.get("model"):
                raise ValueError("unknown profiles cannot be verified; add manufacturer/model evidence first")
            row["identification_status"]="verified"
            try:
                confidence=float(row.get("confidence",0))
            except (TypeError,ValueError,OverflowError):
                confidence=0.0
            if not __import__("math").isfinite(confidence):
                confidence=0.0
            row["confidence"]=max(0.0,min(1.0,max(confidence,0.95)))
            # An administrator attestation is new evidence; it must not rewrite the
            # provenance or verification state of the original observations.
            evidence=row.get("evidence")
            if not isinstance(evidence,list):
                evidence=[]
            evidence.append({
                "source":"administrator_attestation",
                "field":"device_identity",
                "value":evidence_note.strip()[:1000],
                "confidence":1.0,
                "verified":True,
                "operator":operator.strip()[:100],
                "recorded_at":now,
            })
            row["evidence"]=evidence[-128:]
            row.setdefault("verification",[]).append({
                "operator":operator.strip()[:100],
                "evidence_note":evidence_note.strip()[:1000],
                "verified_at":now,
            })
            db.execute("UPDATE hardware_intelligence_profiles SET profile_json=?,updated_at=? WHERE workspace_id=? AND profile_id=?",
                (json.dumps(row,ensure_ascii=False,allow_nan=False),now,self.workspace(),profile_id))
        return row

class AdaptiveUIStore(_DB):
    def __init__(self,path=None):
        super().__init__(path)
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS adaptive_ui_layouts(
                workspace_id TEXT NOT NULL,user_id TEXT NOT NULL,profile_id TEXT NOT NULL,
                component_ids_json TEXT NOT NULL,updated_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id,user_id,profile_id))""")
    def save_layout(self,user_id,profile_id,ids):
        if not user_id or len(user_id)>128 or not profile_id or len(profile_id)>128: raise ValueError("valid user and profile IDs required")
        if not isinstance(ids,list) or not 1<=len(ids)<=128:
            raise ValueError("layout must contain 1 to 128 unique component IDs")
        if any(not isinstance(x,str) or not x.strip() or len(x)>128 for x in ids):
            raise ValueError("invalid component ID")
        if len(set(ids))!=len(ids):
            raise ValueError("layout must contain 1 to 128 unique component IDs")
        now=datetime.now(timezone.utc).isoformat()
        with self.lock,self.db() as db:
            db.execute("""INSERT INTO adaptive_ui_layouts VALUES(?,?,?,?,?)
                ON CONFLICT(workspace_id,user_id,profile_id) DO UPDATE SET component_ids_json=excluded.component_ids_json,updated_at=excluded.updated_at""",
                (self.workspace(),user_id,profile_id,json.dumps(ids),now))
        return {"saved":True,"profile_id":profile_id,"component_ids":list(ids),"updated_at":now}
    def get_layout(self,user_id,profile_id):
        with self.db() as db:
            row=db.execute("SELECT component_ids_json FROM adaptive_ui_layouts WHERE workspace_id=? AND user_id=? AND profile_id=?",(self.workspace(),user_id,profile_id)).fetchone()
        return json.loads(row["component_ids_json"]) if row else None

    def delete_layout(self,user_id,profile_id):
        with self.db() as db:
            cursor=db.execute("DELETE FROM adaptive_ui_layouts WHERE workspace_id=? AND user_id=? AND profile_id=?",
                (self.workspace(),user_id,profile_id))
        return cursor.rowcount==1
