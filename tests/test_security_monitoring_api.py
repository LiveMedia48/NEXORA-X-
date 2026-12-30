from __future__ import annotations
import hashlib
import hmac
from uuid import uuid4
import pytest
from fastapi import HTTPException
from starlette.requests import Request

import nexora.api.security_monitoring as api
from nexora.security.remote_audit import RemoteAuditLedger, canonical_json

def request_for(token: str = "", *, client_ip: str = "127.0.0.1") -> Request:
    headers = [(b"authorization", ("Bearer " + token).encode())] if token else []
    return Request({"type":"http","method":"POST","path":"/",
        "headers":headers,"client":(client_ip,4567),"server":("test",80),
        "scheme":"http","query_string":b"","state":{}})

def make_event(sequence: int = 1) -> api.SecurityEvent:
    return api.SecurityEvent(event_id=str(uuid4()),sequence=sequence,
        occurred_at="2026-12-25T10:00:00+00:00",category="authentication",
        severity="high",event_type="login_failed",source="unit-test",
        details={"username":"test-user"})

def test_signed_ingestion_accepts_valid_event_and_deduplicates(tmp_path,monkeypatch):
    token="node-token-"+"x"*48
    node_id=str(uuid4())
    ledger=RemoteAuditLedger(str(tmp_path/"audit.db"))
    monkeypatch.setattr(api,"ledger",ledger)
    monkeypatch.setattr(api.node_registry,"authenticate",
        lambda supplied: {"workspace_id":"tenant_a","node_id":node_id} if supplied==token else None)
    monkeypatch.setattr(api,"_require_client_certificate",lambda *args:None)
    event=make_event()
    signature=hmac.new(token.encode(),canonical_json(event.model_dump(mode="json")),hashlib.sha256).hexdigest()
    payload=api.SignedEvent(event=event,signature=signature)
    first=api.ingest_security_event(payload,request_for(token))
    second=api.ingest_security_event(payload,request_for(token))
    assert first["accepted"] and not first["duplicate"]
    assert second["duplicate"] is True
    assert ledger.verify_chain("tenant_a")["verified_events"]==1

def test_forged_event_signature_is_rejected(tmp_path,monkeypatch):
    token="node-token-"+"y"*48
    node_id=str(uuid4())
    monkeypatch.setattr(api,"ledger",RemoteAuditLedger(str(tmp_path/"audit.db")))
    monkeypatch.setattr(api.node_registry,"authenticate",
        lambda supplied: {"workspace_id":"tenant_a","node_id":node_id})
    monkeypatch.setattr(api,"_require_client_certificate",lambda *args:None)
    with pytest.raises(HTTPException) as exc:
        api.ingest_security_event(api.SignedEvent(event=make_event(),signature="0"*64),request_for(token))
    assert exc.value.status_code==401

def test_mtls_fingerprint_requires_trusted_gateway_and_registered_certificate(tmp_path,monkeypatch):
    token_node=str(uuid4())
    ledger=RemoteAuditLedger(str(tmp_path/"audit.db"))
    monkeypatch.setattr(api,"ledger",ledger)
    monkeypatch.setattr(api.settings,"trusted_proxy_ips",["127.0.0.1"])
    monkeypatch.setenv("NEXORA_REQUIRE_CLIENT_MTLS","true")
    fingerprint="ab"*32
    ledger.bind_certificate("tenant_a",token_node,fingerprint,"2026-12-25T10:00:00+00:00")
    valid=request_for()
    valid.scope["headers"].append((b"x-nexora-client-cert-sha256",fingerprint.encode()))
    api._require_client_certificate(valid,"tenant_a",token_node)
    invalid=request_for(client_ip="192.0.2.9")
    invalid.scope["headers"].append((b"x-nexora-client-cert-sha256",fingerprint.encode()))
    with pytest.raises(HTTPException) as exc:
        api._require_client_certificate(invalid,"tenant_a",token_node)
    assert exc.value.status_code==401

def test_user_event_reads_remain_workspace_scoped(tmp_path,monkeypatch):
    ledger=RemoteAuditLedger(str(tmp_path/"audit.db"))
    monkeypatch.setattr(api,"ledger",ledger)
    ledger.append("tenant_a",str(uuid4()),{
        "event_id":str(uuid4()),"sequence":1,"occurred_at":"2026-12-25T10:00:00+00:00",
        "category":"authentication","severity":"high","event_type":"login_failed",
        "source":"test","details":{}})
    request=request_for()
    request.state.principal={"workspace_id":"tenant_b","role":"viewer"}
    assert api.list_security_events(request)["count"]==0
