import json
from fastapi.testclient import TestClient

from nexora.main import app
from nexora.hardware import drivers


def test_hardware_inventory_and_capabilities_are_non_connecting(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "edge-1", "domain": "edge-iot", "driver": "serial-json", "endpoint": "COM5"}
    ]))
    with TestClient(app) as client:
        inventory = client.get("/api/v1/hardware/devices")
        assert inventory.status_code == 200
        assert inventory.json()["items"][0]["connection"] == "not_checked"
        caps = client.get("/api/v1/hardware/devices/edge-1/capabilities")
        assert caps.status_code == 200
        assert caps.json()["capabilities"]["protocol"] == "serial newline-delimited JSON"


def test_hardware_health_endpoint_invokes_only_explicit_probe(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "edge-1", "domain": "edge-iot", "driver": "serial-json", "endpoint": "COM5"}
    ]))
    monkeypatch.setattr(drivers, "device_health", lambda device_id: {
        "device_id": device_id, "hardware_connected": False,
        "result": {"reachable": False, "protocol": "serial"}
    })
    with TestClient(app) as client:
        response = client.post("/api/v1/hardware/devices/edge-1/health")
        assert response.status_code == 200
        assert response.json()["hardware_connected"] is False


def test_hardware_operation_is_audited_and_uses_approval(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "meter", "domain": "energy", "driver": "scpi-tcp",
         "endpoint": "192.0.2.4", "port": 5025}
    ]))
    seen = {}
    def execute(device_id, operation, payload, approved=False):
        seen.update(device_id=device_id, operation=operation, payload=payload, approved=approved)
        return {"device_id": device_id, "driver": "scpi-tcp", "executed": True}
    monkeypatch.setattr(drivers, "execute_device", execute)
    with TestClient(app) as client:
        response = client.post("/api/v1/hardware/devices/meter/operations", json={
            "operation": "scpi", "payload": {"command": "*IDN?"}, "approved": True
        })
        assert response.status_code == 200
        assert seen["approved"] is True
        assert seen["operation"] == "scpi"


def test_saml_login_is_disabled_when_not_configured():
    with TestClient(app) as client:
        response = client.get("/api/v1/auth/saml/login")
        assert response.status_code == 503

def test_hardware_transport_error_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "edge-1", "domain": "edge-iot", "driver": "serial-json", "endpoint": "COM5"}
    ]))
    def fail(device_id):
        raise drivers.HardwareError("hardware transport failed")
    monkeypatch.setattr(drivers, "device_health", fail)
    with TestClient(app) as client:
        response = client.post("/api/v1/hardware/devices/edge-1/health")
        assert response.status_code == 503
