import json
from fastapi.testclient import TestClient

from nexora.main import app
from nexora.hardware import drivers
from nexora.api.routes import (
    _authorize_hardware_workspace, _authorize_hardware_write_approval,
    HardwareApprovalRequestInput, HardwareApprovalDecisionInput,
    request_hardware_approval, decide_hardware_approval,
    execute_approved_hardware_operation, execute_hardware_operation,
)
from starlette.requests import Request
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


def test_hardware_operation_rejects_inline_approval(monkeypatch):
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
            "operation": "scpi", "payload": {"command": "OUTP ON"}, "approved": True
        })
        assert response.status_code == 409
        assert seen == {}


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



def test_single_request_hardware_approval_is_disabled():
    assert _authorize_hardware_write_approval({"role": "operator", "user_id": "operator-1"}, False) is False
    for principal in (
        {"role": "operator", "user_id": "operator-1"},
        {"role": "admin", "user_id": "admin-1"},
    ):
        try:
            _authorize_hardware_write_approval(principal, True)
            assert False, "inline approvals must be rejected"
        except HTTPException as exc:
            assert exc.status_code == 409



def _request_with_principal(principal):
    request = Request({"type": "http", "method": "POST", "path": "/",
                      "headers": [], "query_string": b""})
    request.state.principal = principal
    return request


def test_hardware_write_requires_distinct_requester_and_approver_and_executes_once(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "meter-approval", "domain": "energy", "driver": "scpi-tcp",
         "endpoint": "192.0.2.40", "port": 5025,
         "settings": {"allow_writes": True, "scpi_max_voltage": 24}}
    ]))
    seen = {}
    def execute(device_id, operation, payload, approved=False):
        seen.update(device_id=device_id, operation=operation, payload=payload, approved=approved)
        return {"device_id": device_id, "driver": "scpi-tcp", "executed": True,
                "hardware_connected": True, "delivery_confirmed": True}
    monkeypatch.setattr(drivers, "execute_device", execute)
    requester = {"user_id": "operator-approval-1", "email": "operator@example.invalid",
                 "role": "operator", "workspace_id": "default"}
    reviewer = {"user_id": "admin-approval-2", "email": "admin@example.invalid",
                "role": "admin", "workspace_id": "default"}
    created = request_hardware_approval(
        "meter-approval",
        HardwareApprovalRequestInput(operation="scpi", payload={"command": "VOLT 12"}),
        _request_with_principal(requester),
    )
    assert created["status"] == "pending"
    approved = decide_hardware_approval(
        created["approval_id"],
        HardwareApprovalDecisionInput(decision="approve", reason="Reviewed device safety limits"),
        _request_with_principal(reviewer),
    )
    assert approved["status"] == "approved"
    result = execute_approved_hardware_operation(created["approval_id"], _request_with_principal(reviewer))
    assert result["status"] == "executed"
    assert seen["approved"] is True
    assert seen["payload"] == {"command": "VOLT 12"}
    try:
        execute_approved_hardware_operation(created["approval_id"], _request_with_principal(reviewer))
        assert False, "an approval must not execute more than once"
    except HTTPException as exc:
        assert exc.status_code == 409


def test_hardware_approval_rejects_self_approval_and_secret_payloads(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "meter-self", "domain": "energy", "driver": "scpi-tcp",
         "endpoint": "192.0.2.41", "port": 5025}
    ]))
    admin = {"user_id": "same-admin", "email": "admin@example.invalid",
             "role": "admin", "workspace_id": "default"}
    created = request_hardware_approval(
        "meter-self",
        HardwareApprovalRequestInput(operation="scpi", payload={"command": "OUTP ON"}),
        _request_with_principal(admin),
    )
    try:
        decide_hardware_approval(
            created["approval_id"],
            HardwareApprovalDecisionInput(decision="approve", reason="Trying self approval"),
            _request_with_principal(admin),
        )
        assert False, "requester must not approve their own operation"
    except HTTPException as exc:
        assert exc.status_code == 403
    try:
        request_hardware_approval(
            "meter-self",
            HardwareApprovalRequestInput(operation="scpi", payload={"api_token": "do-not-store"}),
            _request_with_principal(admin),
        )
        assert False, "credentials must not be stored in approval payloads"
    except HTTPException as exc:
        assert exc.status_code == 422



def test_hardware_approval_request_rejects_read_only_operation(monkeypatch):
    monkeypatch.setenv("NEXORA_HARDWARE_DEVICES", json.dumps([
        {"id": "meter-read", "domain": "energy", "driver": "scpi-tcp",
         "endpoint": "192.0.2.60", "port": 5025}
    ]))
    requester = {"user_id": "operator-read-1", "email": "operator@example.invalid",
                 "role": "operator", "workspace_id": "default"}
    try:
        request_hardware_approval(
            "meter-read",
            HardwareApprovalRequestInput(operation="scpi", payload={"command": "*IDN?"}),
            _request_with_principal(requester),
        )
        assert False, "read-only operations must not enter the physical write approval queue"
    except HTTPException as exc:
        assert exc.status_code == 422
