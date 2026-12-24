"""Host-side capability broker for OCI-isolated signed extensions.

Only explicitly granted, implemented capabilities are available. The extension
container has no network or host mounts; requests cross a bounded JSON-lines
protocol on its standard input/output streams.
"""
from __future__ import annotations

from typing import Any

from nexora.storage.tenancy import reset_current_workspace, set_current_workspace

_CAPABILITY_METHODS = {
    "knowledge.recall": "read:knowledge",
    "knowledge.remember": "write:knowledge",
    "research.list_sources": "read:research",
    "research.get_source": "read:research",
    "simulation.state_space": "simulation:run",
    "ai.generate": "ai:inference",
    "hardware.list_devices": "read:hardware",
}
_UNIMPLEMENTED = {"network:outbound", "write:hardware"}


def validate_grants(manifest_capabilities: list[str], grants: list[str] | None,
                    *, owner_id: str | None, workspace_id: str | None) -> list[str]:
    selected = [] if grants is None else grants
    if not isinstance(selected, list) or len(selected) > 8:
        raise ValueError("granted_capabilities must be a list of at most eight permissions")
    if any(not isinstance(item, str) for item in selected) or len(set(selected)) != len(selected):
        raise ValueError("granted_capabilities contains invalid or duplicate values")
    if not set(selected).issubset(set(manifest_capabilities)):
        raise PermissionError("requested capability was not declared in the signed manifest")
    if set(selected) & _UNIMPLEMENTED:
        raise ValueError("network:outbound and write:hardware are not available to extensions; use the approved platform APIs")
    implemented = set(_CAPABILITY_METHODS.values())
    if not set(selected).issubset(implemented):
        raise ValueError("one or more requested extension capabilities have no broker implementation")
    if set(selected) & {"read:knowledge", "write:knowledge"}:
        if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 160:
            raise ValueError("owner_id is required for knowledge capabilities")
    if set(selected) & {"read:knowledge", "write:knowledge", "read:research", "read:hardware"}:
        if (not isinstance(workspace_id, str) or not workspace_id.strip()
                or len(workspace_id) > 64
                or not __import__("re").fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id)):
            raise ValueError("a valid workspace_id is required for workspace capabilities")
    return sorted(selected)


def dispatch_capability(method: str, params: dict[str, Any], *,
                        granted_capabilities: list[str],
                        owner_id: str | None,
                        workspace_id: str | None) -> dict[str, Any]:
    if not isinstance(method, str) or method not in _CAPABILITY_METHODS:
        raise ValueError("unknown extension capability method")
    if not isinstance(params, dict) or len(params) > 32:
        raise ValueError("capability parameters must be an object with at most 32 fields")
    required = _CAPABILITY_METHODS[method]
    if required not in granted_capabilities:
        raise PermissionError("extension capability was not granted for this execution")

    token = set_current_workspace(workspace_id) if workspace_id else None
    try:
        if method == "knowledge.recall":
            from nexora.knowledge.memory import recall
            query = params.get("query")
            limit = params.get("limit", 10)
            if not isinstance(query, str) or not 1 <= len(query.strip()) <= 1000:
                raise ValueError("query must contain 1 to 1000 characters")
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
                raise ValueError("limit must be between 1 and 20")
            return {"items": recall(query, owner_id=str(owner_id), limit=limit)}

        if method == "knowledge.remember":
            from nexora.knowledge.memory import remember
            title = params.get("title", "Extension memory")
            content = params.get("content")
            metadata = params.get("metadata", {})
            if not isinstance(metadata, dict):
                raise ValueError("metadata must be an object")
            record = remember(content, owner_id=str(owner_id), title=title, metadata=metadata)
            return {"memory_id": record.get("id"), "status": "stored"}

        if method == "research.list_sources":
            from nexora.research.evidence import list_sources
            limit = params.get("limit", 20)
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
                raise ValueError("limit must be between 1 and 50")
            return {"items": list_sources(owner_id=str(workspace_id), limit=limit)}

        if method == "research.get_source":
            from nexora.research.evidence import get_source
            source_id = params.get("source_id")
            if not isinstance(source_id, str) or not 1 <= len(source_id) <= 64:
                raise ValueError("source_id must contain 1 to 64 characters")
            item = get_source(source_id, owner_id=str(workspace_id))
            if item is None:
                raise KeyError("research source not found")
            return item

        if method == "simulation.state_space":
            from nexora.simulation.state_space import simulate_state_space
            allowed = {"A", "B", "C", "D", "initial_state", "input_vector",
                       "dt", "steps", "input_sequence"}
            required_keys = allowed - {"input_sequence"}
            if set(params) - allowed or not required_keys.issubset(params):
                raise ValueError("state-space request has missing or unsupported fields")
            return simulate_state_space(**params)

        if method == "ai.generate":
            from nexora.ai.governance import generate_with_policy
            prompt = params.get("prompt")
            if not isinstance(prompt, str) or not 1 <= len(prompt) <= 4000:
                raise ValueError("prompt must contain 1 to 4000 characters")
            result, attempts = generate_with_policy(prompt)
            return {"provider": result.provider, "model": result.model,
                    "text": result.text[:12000], "attempts": attempts}

        if method == "hardware.list_devices":
            from nexora.hardware.drivers import device_status
            return {"items": [
                {key: item[key] for key in ("device_id", "domain", "driver", "configured", "enabled", "connection")}
                for item in device_status() if item["workspace_id"] == workspace_id
            ], "hardware_connected": False, "note": "Inventory only; no device probe or command was sent."}

        raise ValueError("unknown extension capability method")
    finally:
        if token is not None:
            reset_current_workspace(token)
