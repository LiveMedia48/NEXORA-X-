"""Example third-party vendor driver plugin.

Install this package on the NEXORA-X host/worker and register it with:
[project.entry-points."nexora.hardware.drivers"]
vendor_acme = "nexora_acme_driver:AcmeRobotDriver"

This sample is a template only; replace the endpoint paths, payload schema and
safety interlocks with the manufacturer's official SDK/API contract.
"""
from __future__ import annotations
import httpx

from nexora.hardware.drivers import DeviceConfig, HardwareError


class AcmeRobotDriver:
    API_VERSION = 1
    VENDOR = "Acme Robotics"
    MODEL_FAMILY = "XR-Series"

    def _call(self, device: DeviceConfig, operation: str, payload: dict | None = None):
        # Device endpoint is operator configuration, never supplied by an API caller.
        token_env = device.settings.get("token_env", "NEXORA_DEVICE_API_TOKEN")
        import os
        token = os.getenv(str(token_env), "")
        if not token:
            raise HardwareError("Vendor robot API token is not configured")
        with httpx.Client(timeout=device.timeout_seconds, verify=True,
                          follow_redirects=False, trust_env=False) as client:
            response = client.post(
                device.endpoint.rstrip("/") + "/vendor/v1/" + operation,
                json=payload or {},
                headers={"Authorization": "Bearer " + token,
                         "Accept": "application/json"},
            )
        if not 200 <= response.status_code < 300:
            raise HardwareError(f"Vendor robot API returned HTTP {response.status_code}")
        data = response.json()
        if not isinstance(data, dict):
            raise HardwareError("Vendor robot response must be a JSON object")
        return data

    def health(self, device: DeviceConfig) -> dict:
        return {"reachable": bool(self._call(device, "health").get("ok")),
                "protocol": "Acme vendor API"}

    def capabilities(self, device: DeviceConfig) -> dict:
        return {"protocol": "Acme vendor API",
                "operations": ["health", "telemetry", "move", "stop"]}

    def execute(self, device: DeviceConfig, operation: str,
                payload: dict, approved: bool) -> dict:
        if operation not in {"health", "telemetry", "move", "stop"}:
            raise ValueError("Unsupported Acme robot operation")
        if operation in {"move", "stop"}:
            if device.settings.get("allow_writes") is not True or not approved:
                raise PermissionError("Robot motion requires device write enablement and explicit approval")
        if len(str(payload)) > 4096:
            raise ValueError("Vendor robot payload is too large")
        return self._call(device, operation, payload)
