from __future__ import annotations
from datetime import datetime, timezone
from nexora.distributed.security_forwarder import SecurityEventForwarder
from nexora.security.agents.os_adapters import current_os_adapter, AdapterUnavailable

def test_forwarder_spools_with_monotonic_sequence(tmp_path):
    sender = SecurityEventForwarder("https://localhost:8443", "t" * 48,
        (str(tmp_path/"client.crt"),str(tmp_path/"client.key")),
        spool_path=str(tmp_path/"spool.db"),spool_encryption_key=b"k"*32)
    one = sender.enqueue(category="authentication",severity="high",
        event_type="login_failed",source="test",
        occurred_at=datetime(2026,12,25,tzinfo=timezone.utc))
    two = sender.enqueue(category="system",severity="low",
        event_type="service_state",source="test")
    assert one["sequence"] == 1 and two["sequence"] == 2
    assert sender.pending_count() == 2
    import sqlite3
    with sqlite3.connect(tmp_path/"spool.db") as db:
        stored = db.execute("SELECT body FROM security_spool ORDER BY sequence LIMIT 1").fetchone()[0]
    assert "login_failed" not in stored
    sender.close()

def test_forwarder_requires_tls_and_token(tmp_path):
    try:
        SecurityEventForwarder("http://example.com","x"*48,
            ("cert","key"),spool_path=str(tmp_path/"spool.db"))
    except ValueError:
        pass
    else:
        raise AssertionError("Plain HTTP must be rejected")

def test_current_platform_adapter_is_registered():
    try:
        adapter = current_os_adapter()
    except AdapterUnavailable:
        return
    assert hasattr(adapter,"collect")

def test_offline_spool_retries_without_losing_events(tmp_path):
    import httpx
    sender = SecurityEventForwarder("https://localhost:8443", "t" * 48,
        ("cert","key"),spool_path=str(tmp_path/"retry.db"),spool_encryption_key=b"r"*32)
    sender.enqueue(category="authentication",severity="high",event_type="login_failed",source="test")
    class Offline:
        def post(self,*args,**kwargs):
            raise httpx.ConnectError("offline")
        def close(self): pass
    class Response:
        def raise_for_status(self): return None
    class Online:
        def post(self,*args,**kwargs): return Response()
        def close(self): pass
    sender._client = Offline()
    assert sender.flush()["queued"] == 1
    with sender._db() as db:
        db.execute("UPDATE security_spool SET next_attempt=0")
    sender._client = Online()
    assert sender.flush()["queued"] == 0
    sender.close()

def test_sequence_counter_survives_acknowledged_queue_rows(tmp_path):
    path=str(tmp_path/"sequence.db")
    sender=SecurityEventForwarder("https://localhost:8443","t"*48,("cert","key"),
        spool_path=path,spool_encryption_key=b"s"*32)
    assert sender.enqueue(category="system",severity="low",event_type="boot",source="test")["sequence"]==1
    with sender._db() as db:
        db.execute("DELETE FROM security_spool")
    sender.close()
    resumed=SecurityEventForwarder("https://localhost:8443","t"*48,("cert","key"),
        spool_path=path,spool_encryption_key=b"s"*32)
    assert resumed.enqueue(category="system",severity="low",event_type="resume",source="test")["sequence"]==2
    resumed.close()
