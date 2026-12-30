from datetime import datetime, timedelta, timezone

import pytest

from nexora.distributed.registry import NodeRegistry


def test_node_enrollment_heartbeat_and_workspace_isolation(tmp_path):
    registry = NodeRegistry(str(tmp_path / "nodes.db"))
    enrolled = registry.enroll(
        workspace_id="tenant_a", node_name="client-1", platform="Windows",
        architecture="AMD64", roles=["client", "worker"],
        capabilities=["cpu", "audio"],
    )
    assert registry.authenticate(enrolled["node_token"])["node_id"] == enrolled["node_id"]
    assert registry.heartbeat(enrolled["node_id"], {"cpu_percent": 12.5, "memory_percent": 44.0})
    node = registry.list_nodes("tenant_a")[0]
    assert node["status"] == "online" and node["cpu_percent"] == 12.5
    assert node["capabilities"] == ["audio", "cpu"]
    assert registry.list_nodes("tenant_b") == []


def test_revocation_invalidates_node_token(tmp_path):
    registry = NodeRegistry(str(tmp_path / "nodes.db"))
    enrolled = registry.enroll(
        workspace_id="tenant_a", node_name="node", platform="Linux",
        architecture="x86_64", roles=["client"], capabilities=[],
    )
    assert registry.revoke("tenant_a", enrolled["node_id"])
    assert registry.authenticate(enrolled["node_token"]) is None
    assert registry.list_nodes("tenant_a")[0]["status"] == "revoked"


def test_invalid_workspace_and_roles_are_rejected(tmp_path):
    registry = NodeRegistry(str(tmp_path / "nodes.db"))
    with pytest.raises(ValueError):
        registry.enroll(
            workspace_id="bad workspace", node_name="x", platform="Linux",
            architecture="x86_64", roles=["root"], capabilities=[],
        )


def test_stale_heartbeat_marks_node_offline(tmp_path):
    registry = NodeRegistry(str(tmp_path / "nodes.db"))
    enrolled = registry.enroll(
        workspace_id="tenant_a", node_name="node", platform="Linux",
        architecture="x86_64", roles=["client"], capabilities=[],
    )
    assert registry.heartbeat(enrolled["node_id"], {"cpu_percent": 10.0})
    now = datetime.now(timezone.utc) + timedelta(minutes=3)
    assert registry.mark_stale(stale_after_seconds=60, now=now) == 1
    assert registry.list_nodes("tenant_a")[0]["status"] == "offline"
    assert registry.authenticate(enrolled["node_token"])["node_id"] == enrolled["node_id"]


def test_stale_expiry_rejects_invalid_threshold_or_naive_time(tmp_path):
    registry = NodeRegistry(str(tmp_path / "nodes.db"))
    with pytest.raises(ValueError):
        registry.mark_stale(stale_after_seconds=1)
    with pytest.raises(ValueError):
        registry.mark_stale(now=datetime(2026, 1, 1))
