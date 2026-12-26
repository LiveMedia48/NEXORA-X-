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


    def update_capabilities(self,profile_id,capabilities,*,operator,evidence_note,source_url):
        if not isinstance(operator,str) or not operator.strip(): raise ValueError("operator required")
        if not isinstance(evidence_note,str) or not evidence_note.strip(): raise ValueError("evidence note required")
        now=datetime.now(timezone.utc).isoformat()
        with self.lock,self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            found=db.execute("SELECT profile_json FROM hardware_intelligence_profiles WHERE workspace_id=? AND profile_id=?",
                             (self.workspace(),profile_id)).fetchone()
            if not found: raise KeyError(profile_id)
            row=json.loads(found["profile_json"])
            row["capabilities"]=capabilities
            evidence=row.get("evidence")
            if not isinstance(evidence,list): evidence=[]
            evidence.append({"source":"administrator_capability_registration","field":"capabilities",
                "value":evidence_note.strip()[:1000],"confidence":0.8,"verified":False,
                "operator":operator.strip()[:100],"source_url":source_url,"recorded_at":now})
            row["evidence"]=evidence[-128:]
            row["updated_at"]=now
            encoded=json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(",",":"))
            if len(encoded)>65536: raise ValueError("profile exceeds 64 KiB")
            db.execute("UPDATE hardware_intelligence_profiles SET profile_json=?,updated_at=? WHERE workspace_id=? AND profile_id=?",
                       (encoded,now,self.workspace(),profile_id))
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


class HardwareAgentStore(_DB):
    """Workspace-isolated remote host inventory and bounded telemetry storage."""
    def __init__(self,path=None):
        super().__init__(path)
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS hardware_agent_nonces(
                workspace_id TEXT NOT NULL,agent_id TEXT NOT NULL,nonce TEXT NOT NULL,
                created_at INTEGER NOT NULL,PRIMARY KEY(workspace_id,agent_id,nonce))""")
            db.execute("""CREATE TABLE IF NOT EXISTS hardware_agent_hosts(
                workspace_id TEXT NOT NULL,agent_id TEXT NOT NULL,host_id TEXT NOT NULL,
                inventory_json TEXT NOT NULL,updated_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id,agent_id,host_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS hardware_telemetry_samples(
                workspace_id TEXT NOT NULL,profile_id TEXT NOT NULL,agent_id TEXT NOT NULL,
                host_id TEXT NOT NULL,timestamp TEXT NOT NULL,metrics_json TEXT NOT NULL,
                received_at TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_hardware_telemetry_latest ON hardware_telemetry_samples(workspace_id,profile_id,timestamp DESC)")
    def ingest(self,agent_id,host_id,nonce,inventory,telemetry,*,timestamp_epoch):
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}",agent_id): raise ValueError("invalid agent ID")
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}",host_id): raise ValueError("invalid host ID")
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}",nonce): raise ValueError("invalid nonce")
        if not isinstance(inventory,list) or len(inventory)>512: raise ValueError("inventory must contain at most 512 items")
        if not isinstance(telemetry,list) or len(telemetry)>256: raise ValueError("telemetry must contain at most 256 samples")
        inventory_json=json.dumps(inventory,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        if len(inventory_json)>512*1024: raise ValueError("inventory exceeds 512 KiB")
        now=datetime.now(timezone.utc).isoformat()
        workspace=self.workspace()
        with self.lock,self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM hardware_agent_nonces WHERE workspace_id=? AND created_at<?",
                       (workspace,int(timestamp_epoch)-600))
            try:
                db.execute("INSERT INTO hardware_agent_nonces VALUES(?,?,?,?)",
                           (workspace,agent_id,nonce,int(timestamp_epoch)))
            except sqlite3.IntegrityError as exc:
                raise ValueError("replayed agent request") from exc
            db.execute("""INSERT INTO hardware_agent_hosts VALUES(?,?,?,?,?)
                ON CONFLICT(workspace_id,agent_id,host_id) DO UPDATE SET
                inventory_json=excluded.inventory_json,updated_at=excluded.updated_at""",
                (workspace,agent_id,host_id,inventory_json,now))
            for sample in telemetry:
                profile_id=sample["profile_id"]
                stamp=sample["timestamp"]
                metrics=json.dumps(sample["metrics"],allow_nan=False,separators=(",",":"))
                db.execute("""INSERT INTO hardware_telemetry_samples
                    (workspace_id,profile_id,agent_id,host_id,timestamp,metrics_json,received_at)
                    VALUES(?,?,?,?,?,?,?)""",(workspace,profile_id,agent_id,host_id,stamp,metrics,now))
            db.execute("""DELETE FROM hardware_telemetry_samples WHERE rowid IN (
                SELECT rowid FROM hardware_telemetry_samples WHERE workspace_id=?
                ORDER BY timestamp DESC LIMIT -1 OFFSET 10000)""",(workspace,))
        return {"accepted":True,"inventory_items":len(inventory),"telemetry_samples":len(telemetry),"received_at":now}
    def latest_telemetry(self,profile_id,limit=20):
        if not 1<=limit<=100: raise ValueError("limit must be between 1 and 100")
        with self.db() as db:
            rows=db.execute("""SELECT agent_id,host_id,timestamp,metrics_json,received_at
                FROM hardware_telemetry_samples WHERE workspace_id=? AND profile_id=?
                ORDER BY timestamp DESC LIMIT ?""",(self.workspace(),profile_id,limit)).fetchall()
        return [{"agent_id":r["agent_id"],"host_id":r["host_id"],"timestamp":r["timestamp"],
                 "metrics":json.loads(r["metrics_json"]),"received_at":r["received_at"]} for r in rows]

    def latest_metric_values(self,profile_id,limit=100):
        if not 1<=limit<=500: raise ValueError("limit must be between 1 and 500")
        with self.db() as db:
            rows=db.execute("""SELECT timestamp,metrics_json FROM hardware_telemetry_samples
                WHERE workspace_id=? AND profile_id=? ORDER BY timestamp DESC LIMIT ?""",
                (self.workspace(),profile_id,limit)).fetchall()
        values={};observed_at={}
        for row in rows:
            for key,value in json.loads(row["metrics_json"]).items():
                if key not in values:
                    values[key]=value
                    observed_at[key]=row["timestamp"]
        return {"values":values,"observed_at":observed_at}

    def list_hosts(self,limit=100):
        if not 1<=limit<=500: raise ValueError("limit must be between 1 and 500")
        with self.db() as db:
            rows=db.execute("""SELECT agent_id,host_id,inventory_json,updated_at FROM hardware_agent_hosts
                WHERE workspace_id=? ORDER BY updated_at DESC LIMIT ?""",(self.workspace(),limit)).fetchall()
        return [{"agent_id":r["agent_id"],"host_id":r["host_id"],
                 "inventory":json.loads(r["inventory_json"]),"updated_at":r["updated_at"]} for r in rows]
