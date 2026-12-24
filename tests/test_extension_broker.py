"""Tests for explicit host-mediated OCI extension capabilities."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from nexora.extensions.broker import dispatch_capability, validate_grants
from nexora.storage.tenancy import reset_current_workspace, set_current_workspace


def test_grants_must_be_declared_implemented_and_explicit():
    assert validate_grants(["read:knowledge", "write:knowledge"], ["read:knowledge"],
                           owner_id="user-1", workspace_id="workspace-1") == ["read:knowledge"]
    with pytest.raises(PermissionError, match="not declared"):
        validate_grants(["read:knowledge"], ["write:knowledge"],
                        owner_id="user-1", workspace_id=None)
    with pytest.raises(ValueError, match="not available"):
        validate_grants(["network:outbound"], ["network:outbound"],
                        owner_id=None, workspace_id="workspace-1")
    with pytest.raises(ValueError, match="owner_id"):
        validate_grants(["write:hardware"], ["write:hardware"],
                        owner_id=None, workspace_id="workspace-1")
    with pytest.raises(ValueError, match="owner_id"):
        validate_grants(["read:knowledge"], ["read:knowledge"],
                        owner_id=None, workspace_id="workspace-1")
    with pytest.raises(ValueError, match="workspace_id"):
        validate_grants(["read:research"], ["read:research"],
                        owner_id=None, workspace_id=None)


def test_knowledge_capabilities_are_owner_and_workspace_scoped():
    workspace = "ext-ws-" + uuid4().hex[:8]
    owner = "ext-user-" + uuid4().hex[:8]
    saved = dispatch_capability(
        "knowledge.remember",
        {"title": "Broker note", "content": "NEXORA extension broker memory marker"},
        granted_capabilities=["write:knowledge"], owner_id=owner,
        workspace_id=workspace,
    )
    assert saved["status"] == "stored"
    result = dispatch_capability(
        "knowledge.recall", {"query": "extension broker memory", "limit": 5},
        granted_capabilities=["read:knowledge"], owner_id=owner,
        workspace_id=workspace,
    )
    assert result["items"]
    assert result["items"][0]["title"] == "Broker note"
    other = dispatch_capability(
        "knowledge.recall", {"query": "extension broker memory", "limit": 5},
        granted_capabilities=["read:knowledge"], owner_id="another-user",
        workspace_id=workspace,
    )
    assert other["items"] == []


def test_research_read_capability_only_reads_selected_workspace():
    workspace = "research-ws-" + uuid4().hex[:8]
    token = set_current_workspace(workspace)
    try:
        from nexora.research.evidence import register_source
        source = register_source(
            owner_id=workspace, title="Broker source",
            url="https://example.org/paper", publisher="Example Press",
            source_type="article", evidence_text="A small verified excerpt.",
        )
    finally:
        reset_current_workspace(token)
    listed = dispatch_capability(
        "research.list_sources", {"limit": 10},
        granted_capabilities=["read:research"], owner_id=None,
        workspace_id=workspace,
    )
    assert listed["items"][0]["source_id"] == source["source_id"]
    detail = dispatch_capability(
        "research.get_source", {"source_id": source["source_id"]},
        granted_capabilities=["read:research"], owner_id=None,
        workspace_id=workspace,
    )
    assert detail["evidence_text"] == "A small verified excerpt."
    with pytest.raises(KeyError):
        dispatch_capability(
            "research.get_source", {"source_id": source["source_id"]},
            granted_capabilities=["read:research"], owner_id=None,
            workspace_id="other-workspace",
        )


def test_state_space_capability_runs_only_bounded_simulation():
    result = dispatch_capability(
        "simulation.state_space",
        {"A": [[0]], "B": [[1]], "C": [[1]], "D": [[0]],
         "initial_state": [0], "input_vector": [2], "dt": 0.5, "steps": 2},
        granted_capabilities=["simulation:run"], owner_id=None,
        workspace_id=None,
    )
    assert result["final_state"] == [2.0]
    with pytest.raises(ValueError, match="unsupported fields"):
        dispatch_capability(
            "simulation.state_space", {"unexpected": True},
            granted_capabilities=["simulation:run"], owner_id=None,
            workspace_id=None,
        )


def test_ai_inference_capability_uses_provider_policy_without_exposing_secrets(monkeypatch):
    from nexora.ai import governance
    monkeypatch.setattr(governance, "generate_with_policy", lambda prompt: (
        SimpleNamespace(provider="local", model="test", text="safe result"),
        [{"provider": "local", "status": "success"}],
    ))
    result = dispatch_capability(
        "ai.generate", {"prompt": "summarize the system"},
        granted_capabilities=["ai:inference"], owner_id=None,
        workspace_id=None,
    )
    assert result["text"] == "safe result"
    with pytest.raises(PermissionError):
        dispatch_capability(
            "ai.generate", {"prompt": "hello"},
            granted_capabilities=[], owner_id=None, workspace_id=None,
        )


def test_hardware_inventory_is_read_only_and_workspace_filtered(monkeypatch):
    from nexora.hardware import drivers
    monkeypatch.setattr(drivers, "device_status", lambda: [
        {"device_id": "dev-a", "workspace_id": "workspace-a", "domain": "pro-av",
         "driver": "osc", "configured": True, "enabled": True, "connection": "not_checked"},
        {"device_id": "dev-b", "workspace_id": "workspace-b", "domain": "iot",
         "driver": "mqtt", "configured": True, "enabled": True, "connection": "not_checked"},
    ])
    result = dispatch_capability(
        "hardware.list_devices", {},
        granted_capabilities=["read:hardware"], owner_id=None,
        workspace_id="workspace-a",
    )
    assert [item["device_id"] for item in result["items"]] == ["dev-a"]
    assert result["hardware_connected"] is False


def test_unknown_methods_and_ungranted_capabilities_are_denied():
    with pytest.raises(ValueError, match="unknown"):
        dispatch_capability("os.exec", {}, granted_capabilities=[],
                            owner_id=None, workspace_id=None)
    with pytest.raises(PermissionError, match="not granted"):
        dispatch_capability("knowledge.recall", {"query": "x"},
                            granted_capabilities=[], owner_id="user",
                            workspace_id=None)


def test_hardware_write_capability_only_creates_two_person_approval(monkeypatch):
    from nexora.hardware import drivers
    from nexora.storage.sqlite import store

    workspace = "hardware-ws-" + uuid4().hex[:8]
    owner = "hardware-user-" + uuid4().hex[:8]
    token = set_current_workspace(workspace)
    try:
        from nexora.security import identity
        monkeypatch.setattr(identity.identity_store, "list_users", lambda limit, workspace_id: [{
            "user_id": owner, "email": "operator@example.test", "role": "operator",
            "disabled": False, "email_verified": True,
        }])
        monkeypatch.setattr(drivers, "device_status", lambda: [{
            "device_id": "amp-1", "workspace_id": workspace, "domain": "pro-av",
            "driver": "modbus-tcp", "configured": True, "enabled": True,
            "connection": "not_checked",
        }])
        monkeypatch.setattr(drivers, "device_capabilities", lambda device_id: {
            "capabilities": {"operations": ["write_registers"]}
        })
        monkeypatch.setattr(drivers, "operation_requires_approval", lambda *args: True)
        result = dispatch_capability(
            "hardware.request_write_approval",
            {"device_id": "amp-1", "operation": "write_registers",
             "payload": {"address": 10, "values": [1, 2]}},
            granted_capabilities=["write:hardware"], owner_id=owner,
            workspace_id=workspace,
        )
        stored = store.get_hardware_approval(result["approval_id"])
        assert result["status"] == "pending"
        assert stored["requested_by"] == owner
        assert stored["status"] == "pending"
        assert "no hardware command was sent" in result["note"]
        with pytest.raises(ValueError, match="secrets"):
            dispatch_capability(
                "hardware.request_write_approval",
                {"device_id": "amp-1", "operation": "write_registers",
                 "payload": {"api_token": "do-not-store"}},
                granted_capabilities=["write:hardware"], owner_id=owner,
                workspace_id=workspace,
            )
    finally:
        reset_current_workspace(token)
