"""Safe, opt-in bridges to operator-managed external technology systems.

The bridge never accepts a destination URL from an API caller. Each provider's
base URL and bearer token are read only from server environment variables.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

import httpx

from nexora.config import settings


PROVIDERS: dict[str, dict[str, object]] = {
    "robotics": {"env": "ROBOTICS", "operations": ("health", "capabilities", "submit", "telemetry")},
    "quantum": {"env": "QUANTUM", "operations": ("health", "capabilities", "submit", "jobs")},
    "bci": {"env": "BCI", "operations": ("health", "capabilities", "stream", "telemetry")},
    "xr": {"env": "XR", "operations": ("health", "capabilities", "session", "telemetry")},
    "iot": {"env": "IOT", "operations": ("health", "capabilities", "submit", "telemetry")},
    "lab": {"env": "LAB", "operations": ("health", "capabilities", "submit", "results")},
    "space": {"env": "SPACE", "operations": ("health", "capabilities", "telemetry", "commands")},
    "siem": {"env": "SIEM", "operations": ("health", "capabilities", "events", "incidents")},
    "cybersecurity": {"env": "CYBERSECURITY", "operations": ("health", "capabilities", "scan", "events")},
    "biotech": {"env": "BIOTECH", "operations": ("health", "capabilities", "submit", "results")},
    "materials": {"env": "MATERIALS", "operations": ("health", "capabilities", "submit", "results")},
    "energy": {"env": "ENERGY", "operations": ("health", "capabilities", "telemetry", "commands")},
    "digital-twins": {"env": "DIGITAL_TWINS", "operations": ("health", "capabilities", "state", "telemetry")},
    "advanced-computing": {"env": "ADVANCED_COMPUTING", "operations": ("health", "capabilities", "submit", "results")},
}


class BridgeError(RuntimeError):
    """A safe, user-displayable bridge failure."""


def _configured_value(provider: str, suffix: str) -> str:
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise ValueError("Unsupported bridge provider")
    env_name = f"NEXORA_BRIDGE_{spec['env']}_{suffix.upper()}"
    # Explicit process environment values override the .env-backed settings.
    raw = os.getenv(env_name)
    if raw is not None:
        return raw.strip()
    value = getattr(settings, f"bridge_{str(spec['env']).lower()}_{suffix.lower()}", None)
    if hasattr(value, "get_secret_value"):
        value = value.get_secret_value()
    return str(value or "").strip()


def _base_url(provider: str) -> str | None:
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise ValueError("Unsupported bridge provider")
    raw = _configured_value(provider, "URL")
    if not raw:
        return None
    parsed = urlparse(raw)
    hostname = (parsed.hostname or "").lower()
    local = hostname in {"localhost", "127.0.0.1", "::1"}
    http_allowed = local or hostname in {
        item.strip().lower() for item in settings.bridge_http_allowlist if item.strip()
    }
    if (parsed.scheme not in ({"https", "http"} if http_allowed else {"https"})
            or not hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment):
        raise ValueError("Bridge URL must use HTTPS unless its exact hostname is loopback or explicitly allow-listed for private HTTP")
    if not local and not _configured_value(provider, "TOKEN"):
        raise ValueError("Remote bridge requires a bearer token")
    return raw.rstrip("/")

def bridge_status() -> list[dict[str, object]]:
    result = []
    for provider, spec in PROVIDERS.items():
        configuration_error = None
        try:
            configured = bool(_base_url(provider))
        except ValueError as exc:
            configured = False
            configuration_error = str(exc)
        result.append({
            "provider": provider,
            "configured": configured,
            "authentication_configured": bool(_configured_value(provider, "TOKEN")),
            "configuration_error": configuration_error,
            "supported_operations": list(spec["operations"]),
            "hardware_validation": "required" if configured else "not_configured",
        })
    return result


def call_bridge(provider: str, operation: str, payload: dict[str, object] | None = None,
                *, approved: bool = False) -> dict[str, object]:
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise ValueError("Unsupported bridge provider")
    if operation not in spec["operations"]:
        raise ValueError("Unsupported operation for this provider")
    if operation in {"submit", "commands", "session", "stream", "scan"} and not approved:
        raise PermissionError("This operation requires explicit approval")
    base = _base_url(provider)
    if not base:
        raise BridgeError(f"{provider} bridge is not configured")
    token = _configured_value(provider, "TOKEN")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    headers["X-NEXORA-Provider"] = provider
    # Operation is selected from a fixed allow-list; callers cannot supply paths.
    url = f"{base}/v1/{operation}"
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0),
                          follow_redirects=False, trust_env=False) as client:
            response = client.post(url, json=payload or {}, headers=headers)
        if not 200 <= response.status_code < 300:
            raise BridgeError(f"External {provider} bridge returned HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise BridgeError("External bridge returned a non-JSON response") from exc
        if not isinstance(data, dict):
            raise BridgeError("External bridge response must be a JSON object")
        return {"provider": provider, "operation": operation,
                "bridge_status": "success", "result": data}
    except httpx.TimeoutException as exc:
        raise BridgeError(f"External {provider} bridge timed out") from exc
    except httpx.RequestError as exc:
        raise BridgeError(f"External {provider} bridge is unreachable") from exc
