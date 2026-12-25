from __future__ import annotations
import sqlite3
from uuid import uuid4
import pytest
from nexora.security.remote_audit import RemoteAuditLedger

def event(sequence: int, *, event_id: str | None = None) -> dict:
    return {"event_id": event_id or str(uuid4()), "sequence": sequence,
            "occurred_at": "2026-12-25T10:00:00+00:00",
            "category": "authentication", "severity": "high",
            "event_type": "login_failed", "source": "linux-auth",
            "details": {"username": "test-user"}}

def test_append_chain_duplicate_and_out_of_order(tmp_path):
    ledger = RemoteAuditLedger(str(tmp_path / "audit.db"))
    node_id = str(uuid4())
    first, second, late = event(1), event(3), event(2)
    assert ledger.append("tenant_a", node_id, first)["duplicate"] is False
    assert ledger.append("tenant_a", node_id, first)["duplicate"] is True
    assert ledger.append("tenant_a", node_id, second)["out_of_order"] is False
    assert ledger.append("tenant_a", node_id, late)["out_of_order"] is True
    assert ledger.verify_chain("tenant_a")["integrity"] == "ok"

def test_client_cannot_update_or_delete_central_records(tmp_path):
    path = str(tmp_path / "audit.db")
    ledger = RemoteAuditLedger(path)
    ledger.append("tenant_a", str(uuid4()), event(1))
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE remote_security_events SET severity='info'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM remote_security_events")
    assert ledger.verify_chain("tenant_a")["integrity"] == "ok"

def test_tenant_and_certificate_isolation(tmp_path):
    ledger = RemoteAuditLedger(str(tmp_path / "audit.db"))
    node_id, fingerprint = str(uuid4()), "a" * 64
    ledger.bind_certificate("tenant_a", node_id, fingerprint, "2026-12-25T10:00:00+00:00")
    assert ledger.certificate_matches("tenant_a", node_id, fingerprint)
    assert not ledger.certificate_matches("tenant_b", node_id, fingerprint)
    ledger.append("tenant_a", node_id, event(1))
    assert ledger.list_events("tenant_b") == []

def test_invalid_fingerprint_and_sequence_are_rejected(tmp_path):
    ledger = RemoteAuditLedger(str(tmp_path / "audit.db"))
    node_id = str(uuid4())
    with pytest.raises(ValueError):
        ledger.bind_certificate("tenant_a", node_id, "not-a-fingerprint", "now")
    with pytest.raises(ValueError):
        ledger.append("tenant_a", node_id, event(0))

def test_checkpoint_requires_separate_signing_key(tmp_path):
    ledger = RemoteAuditLedger(str(tmp_path / "audit.db"))
    with pytest.raises(RuntimeError, match="not configured"):
        ledger.create_checkpoint("tenant_a")

def test_checkpoint_is_signed_and_queued_for_independent_archive(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from nexora.security.remote_audit import canonical_json
    ledger = RemoteAuditLedger(str(tmp_path / "audit.db"), checkpoint_signing_key=b"k" * 32)
    ledger.append("tenant_a", str(uuid4()), event(1))
    checkpoint = ledger.create_checkpoint("tenant_a")
    body = {"workspace_id": checkpoint["workspace_id"],
            "created_at": checkpoint["created_at"],
            "event_count": checkpoint["event_count"],
            "last_event_hash": checkpoint["last_event_hash"]}
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(checkpoint["public_key"])).verify(
        bytes.fromhex(checkpoint["signature"]), canonical_json(body))
    assert ledger.archive_status().get("pending") == 2
    monkeypatch.delenv("NEXORA_AUDIT_ARCHIVE_URL", raising=False)
    monkeypatch.delenv("NEXORA_AUDIT_ARCHIVE_TOKEN", raising=False)
    assert ledger.flush_archive()["status"] == "not_configured"

def test_event_id_reuse_with_different_payload_is_rejected(tmp_path):
    ledger = RemoteAuditLedger(str(tmp_path / "audit.db"))
    node_id = str(uuid4())
    original = event(1)
    ledger.append("tenant_a", node_id, original)
    changed = dict(original)
    changed["severity"] = "critical"
    with pytest.raises(ValueError, match="different payload"):
        ledger.append("tenant_a", node_id, changed)

def test_concurrent_multi_node_ingestion_preserves_chain(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    path = str(tmp_path / "audit.db")
    ledgers = [RemoteAuditLedger(path), RemoteAuditLedger(path)]
    node_ids = [str(uuid4()), str(uuid4())]
    def submit(index):
        return ledgers[index % 2].append("tenant_a", node_ids[index % 2], event(index + 1))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(submit, range(40)))
    assert len(results) == 40
    assert ledgers[0].verify_chain("tenant_a")["verified_events"] == 40
