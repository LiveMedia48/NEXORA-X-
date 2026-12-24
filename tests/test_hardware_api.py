import json
from fastapi.testclient import TestClient

from nexora.main import app
from nexora.hardware import drivers
from nexora.api.routes import _authorize_hardware_workspace, _authorize_hardware_write_approval
from fastapi import HTTPException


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

def test_hardware_workspace_access_isolation(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id":"tenant-meter","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.5","port":5025,"workspace_id":"workspace-a"}
    ]))
    _authorize_hardware_workspace("tenant-meter", {"role":"operator","workspace_id":"workspace-a"})
    _authorize_hardware_workspace("tenant-meter", {"role":"admin","workspace_id":"workspace-a"})
    for principal in (
        {"role": "operator", "workspace_id": "workspace-b"},
        {"role": "admin", "workspace_id": "workspace-b"},
    ):
        try:
            _authorize_hardware_workspace("tenant-meter", principal)
            assert False, "cross-workspace device access must be denied"
        except HTTPException as exc:
            assert exc.status_code == 404



def test_only_admin_can_approve_physical_hardware_writes():
    assert _authorize_hardware_write_approval({"role": "admin", "user_id": "admin-1"}, True) is True
    assert _authorize_hardware_write_approval({"role": "operator", "user_id": "operator-1"}, False) is False
    try:
        _authorize_hardware_write_approval({"role": "operator", "user_id": "operator-1"}, True)
        assert False, "operators must not approve their own physical write operations"
    except HTTPException as exc:
        assert exc.status_code == 403
