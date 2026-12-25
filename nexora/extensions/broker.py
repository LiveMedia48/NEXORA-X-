"""Host-side capability broker for OCI-isolated signed extensions.

Only explicitly granted, implemented capabilities are available. The extension
container has no network or host mounts; requests cross a bounded JSON-lines
protocol on its standard input/output streams.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from nexora.storage.tenancy import reset_current_workspace, set_current_workspace

_CAPABILITY_METHODS = {
    "knowledge.recall": "read:knowledge",
    "knowledge.remember": "write:knowledge",
    "research.list_sources": "read:research",
    "research.get_source": "read:research",
    "simulation.state_space": "simulation:run",
    "ai.generate": "ai:inference",
    "hardware.list_devices": "read:hardware",
    "hardware.request_write_approval": "write:hardware",
}
_UNIMPLEMENTED = {"network:outbound"}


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
        raise ValueError("network:outbound is not available to extensions; use an operator-managed gateway")
    implemented = set(_CAPABILITY_METHODS.values())
    if not set(selected).issubset(implemented):
        raise ValueError("one or more requested extension capabilities have no broker implementation")
    if set(selected) & {"read:knowledge", "write:knowledge", "write:hardware"}:
        if not isinstance(owner_id, str) or not owner_id.strip() or len(owner_id) > 160:
            raise ValueError("owner_id is required for user-scoped knowledge and hardware approval capabilities")
    if set(selected) & {"read:knowledge", "write:knowledge", "read:research", "read:hardware", "write:hardware", "ai:inference"}:
        if (not isinstance(workspace_id, str) or not workspace_id.strip()
                or len(workspace_id) > 64
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id)):
            raise ValueError("a valid workspace_id is required for workspace capabilities")
    return sorted(selected)


def _contains_secret_key(value: Any) -> bool:
    """Reject credential-bearing field names without flagging descriptive metadata."""
    sensitive_words = {
        "password", "passphrase", "secret", "credential", "authorization",
        "private", "apikey", "accesskey", "clientsecret",
    }
    token_pairs = {
        ("api", "key"), ("access", "key"), ("private", "key"),
        ("client", "secret"), ("client", "key"), ("api", "token"), ("access", "token"),
        ("refresh", "token"), ("auth", "token"), ("session", "token"),
        ("bearer", "token"), ("id", "token"),
    }
    if isinstance(value, dict):
        for key, nested in value.items():
            raw_key = str(key).casefold()
            # Split camelCase before tokenizing separators; matching whole words
            # avoids treating harmless names such as device_token_count as secrets.
            spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(key))
            words = tuple(re.findall(r"[a-z0-9]+", spaced.casefold()))
            compact = "".join(words)
            if (any(word in sensitive_words for word in words)
                    or compact in {"apikey", "accesskey", "privatekey", "clientsecret"}
                    or any(pair[0] in words and pair[1] in words for pair in token_pairs)
                    or raw_key in {"token", "key"}):
                return True
            if _contains_secret_key(nested):
                return True
    elif isinstance(value, list):
        return any(_contains_secret_key(item) for item in value)
    return False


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

        if method == "hardware.request_write_approval":
            from nexora.hardware.drivers import device_capabilities, device_status, operation_requires_approval
            from nexora.security.audit import audit_log
            from nexora.security.identity import identity_store
            from nexora.storage.sqlite import store
            requester = next((item for item in identity_store.list_users(
                limit=500, workspace_id=str(workspace_id))
                if item["user_id"] == owner_id), None)
            if (requester is None or requester.get("disabled")
                    or not requester.get("email_verified")
                    or requester.get("role") not in {"admin", "operator"}):
                raise PermissionError("hardware approval requests require an active verified workspace operator or administrator")
            device_id = params.get("device_id")
            operation = params.get("operation")
            payload = params.get("payload", {})
            if not isinstance(device_id, str) or not 1 <= len(device_id) <= 120:
                raise ValueError("device_id must contain 1 to 120 characters")
            if not isinstance(operation, str) or not 1 <= len(operation) <= 48:
                raise ValueError("operation must contain 1 to 48 characters")
            if not isinstance(payload, dict) or len(str(payload).encode("utf-8")) > 16384:
                raise ValueError("hardware approval payload must be an object no larger than 16 KiB")
            if _contains_secret_key(payload):
                raise ValueError("hardware approval payload must not contain credentials or secrets")
            device = next((item for item in device_status()
                           if item["device_id"] == device_id
                           and item["workspace_id"] == workspace_id
                           and item["enabled"]), None)
            if device is None:
                raise KeyError("hardware device not found or disabled in this workspace")
            capabilities = device_capabilities(device_id).get("capabilities", {})
            if operation not in capabilities.get("operations", []):
                raise ValueError("operation is not supported by the configured device driver")
            if not operation_requires_approval(device_id, operation, payload):
                raise ValueError("operation does not require a hardware write approval")
            now = datetime.now(timezone.utc)
            record = {
                "approval_id": str(uuid4()), "device_id": device_id,
                "operation": operation, "payload": payload,
                "requested_by": str(owner_id),
                "requested_by_email": requester["email"],
                "requested_at": now.isoformat(),
                "expires_at": (now + timedelta(minutes=15)).isoformat(),
            }
            created = store.create_hardware_approval(record)
            audit_log.record(requester["email"], "extension_hardware_approval_requested",
                             device_id, details={"approval_id": record["approval_id"],
                                                 "operation": operation})
            return {"approval_id": created["approval_id"], "status": created["status"],
                    "device_id": device_id, "operation": operation,
                    "expires_at": created["expires_at"],
                    "note": "Approval requested only. A different workspace administrator must review it; no hardware command was sent."}

        raise ValueError("unknown extension capability method")
    finally:
        if token is not None:
            reset_current_workspace(token)
