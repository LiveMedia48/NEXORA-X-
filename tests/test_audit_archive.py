from __future__ import annotations
import sqlite3
import pytest
from nexora.audit_archive.receiver import ArchiveStore

def test_archive_is_idempotent_and_append_only(tmp_path):
    path=str(tmp_path/"archive.db")
    store=ArchiveStore(path)
    payload={"event_id":"evt-1","workspace_id":"tenant_a",
             "record":{"record_type":"security_event","severity":"high"}}
    first=store.append(payload)
    second=store.append(payload)
    assert first["accepted"] and not first["duplicate"]
    assert second["duplicate"] and second["record_hash"]==first["record_hash"]
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError,match="append-only"):
            db.execute("DELETE FROM archived_records")
        with pytest.raises(sqlite3.IntegrityError,match="append-only"):
            db.execute("UPDATE archived_records SET record_json='{}'")

def test_archive_hash_chain_is_tenant_scoped(tmp_path):
    store=ArchiveStore(str(tmp_path/"archive.db"))
    a=store.append({"event_id":"1","workspace_id":"tenant_a","record":{"v":1}})
    b=store.append({"event_id":"2","workspace_id":"tenant_a","record":{"v":2}})
    c=store.append({"event_id":"1","workspace_id":"tenant_b","record":{"v":1}})
    assert a["record_hash"] != b["record_hash"]
    assert c["record_hash"] != a["record_hash"]
    assert store.verify_chain("tenant_a")["integrity"] == "ok"
    assert store.verify_chain("tenant_b")["integrity"] == "ok"

def test_archive_rejects_event_id_reuse_with_changed_payload(tmp_path):
    store=ArchiveStore(str(tmp_path/"archive.db"))
    store.append({"event_id":"evt-1","workspace_id":"tenant_a","record":{"severity":"high"}})
    with pytest.raises(ValueError,match="different payload"):
        store.append({"event_id":"evt-1","workspace_id":"tenant_a","record":{"severity":"critical"}})
