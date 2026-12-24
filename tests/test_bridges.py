import pytest
from nexora.config import Settings

from nexora.integrations import bridges


def test_bridge_status_lists_all_external_domains(monkeypatch):
    monkeypatch.delenv("NEXORA_BRIDGE_ROBOTICS_URL", raising=False)
    items = bridges.bridge_status()
    assert {item["provider"] for item in items} == {
        "robotics", "quantum", "bci", "xr", "iot", "lab", "space", "siem",
        "cybersecurity", "biotech", "materials", "energy", "digital-twins", "advanced-computing"
    }
    assert all(item["configured"] is False for item in items)


def test_bridge_requires_configuration(monkeypatch):
    monkeypatch.delenv("NEXORA_BRIDGE_ROBOTICS_URL", raising=False)
    with pytest.raises(bridges.BridgeError, match="not configured"):
        bridges.call_bridge("robotics", "health")


def test_bridge_blocks_unapproved_device_operations(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://127.0.0.1:9000")
    with pytest.raises(PermissionError):
        bridges.call_bridge("robotics", "submit", {"command": "move"})


def test_bridge_rejects_non_tls_remote_url(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://robot-gateway.example")
    items = bridges.bridge_status()
    robotics = next(item for item in items if item["provider"] == "robotics")
    assert robotics["configured"] is False
    assert "HTTPS" in robotics["configuration_error"]
    with pytest.raises(ValueError, match="HTTPS"):
        bridges._base_url("robotics")


def test_bridge_rejects_unknown_operation(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://localhost:9000")
    with pytest.raises(ValueError, match="Unsupported operation"):
        bridges.call_bridge("robotics", "../../admin")


def test_bridge_calls_fixed_endpoint_without_redirects(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://127.0.0.1:9000")
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_TOKEN", "test-secret")
    captured = {}

    class Response:
        status_code = 200
        def json(self):
            return {"connected": True}

    class Client:
        def __init__(self, **kwargs):
            captured["client_options"] = kwargs
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json, headers):
            captured.update(url=url, payload=json, headers=headers)
            return Response()

    monkeypatch.setattr(bridges.httpx, "Client", Client)
    result = bridges.call_bridge("robotics", "health")
    assert result["bridge_status"] == "success"
    assert captured["url"] == "http://127.0.0.1:9000/v1/health"
    assert captured["headers"]["Authorization"] == "Bearer test-secret"
    assert captured["client_options"]["follow_redirects"] is False


def test_bridge_status_api_is_available():
    from fastapi.testclient import TestClient
    from nexora.main import app

    response = TestClient(app).get("/api/v1/integrations/bridges")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 14
    assert {item["provider"] for item in body["items"]} >= {"robotics", "quantum", "bci", "xr", "iot", "lab", "space", "siem", "cybersecurity", "biotech", "materials", "energy", "digital-twins", "advanced-computing"}


def test_remote_bridge_requires_bearer_token(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_QUANTUM_URL", "https://quantum-gateway.example")
    monkeypatch.delenv("NEXORA_BRIDGE_QUANTUM_TOKEN", raising=False)
    items = bridges.bridge_status()
    quantum = next(item for item in items if item["provider"] == "quantum")
    assert quantum["configured"] is False
    assert "bearer token" in quantum["configuration_error"]
    with pytest.raises(ValueError, match="bearer token"):
        bridges._base_url("quantum")


def test_cybersecurity_scan_requires_explicit_approval(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_CYBERSECURITY_URL", "http://127.0.0.1:9000")
    with pytest.raises(PermissionError):
        bridges.call_bridge("cybersecurity", "scan", {"target": "localhost"})


def test_bridge_status_reports_invalid_configuration_without_failing(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_QUANTUM_URL", "https://quantum-gateway.example")
    monkeypatch.delenv("NEXORA_BRIDGE_QUANTUM_TOKEN", raising=False)
    items = bridges.bridge_status()
    quantum = next(item for item in items if item["provider"] == "quantum")
    assert quantum["configured"] is False
    assert "bearer token" in quantum["configuration_error"]
    assert len(items) == 14



def test_bridge_reads_dotenv_backed_settings_when_process_env_is_unset(monkeypatch):
    monkeypatch.delenv("NEXORA_BRIDGE_ROBOTICS_URL", raising=False)
    monkeypatch.delenv("NEXORA_BRIDGE_ROBOTICS_TOKEN", raising=False)
    monkeypatch.setattr(bridges.settings, "bridge_robotics_url", "http://127.0.0.1:9000")
    monkeypatch.setattr(bridges.settings, "bridge_robotics_token", "settings-token")
    assert bridges._base_url("robotics") == "http://127.0.0.1:9000"
    item = next(x for x in bridges.bridge_status() if x["provider"] == "robotics")
    assert item["configured"] is True
    assert item["authentication_configured"] is True



def test_gateway_settings_accept_documented_env_aliases():
    configured = Settings(
        _env_file=None,
        NEXORA_BRIDGE_ROBOTICS_URL="http://127.0.0.1:9000",
        NEXORA_BRIDGE_ROBOTICS_TOKEN="bridge-secret",
        NEXORA_REFERENCE_GATEWAY_TOKEN="reference-secret",
    )
    assert configured.bridge_robotics_url == "http://127.0.0.1:9000"
    assert configured.bridge_robotics_token.get_secret_value() == "bridge-secret"
    assert configured.reference_gateway_token.get_secret_value() == "reference-secret"



def test_bridge_allows_private_http_only_for_exact_operator_allowlisted_host(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://nexora-reference-gateway:9000")
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_TOKEN", "gateway-token")
    monkeypatch.setattr(bridges.settings, "bridge_http_allowlist", [])
    with pytest.raises(ValueError, match="HTTPS"):
        bridges._base_url("robotics")

    monkeypatch.setattr(
        bridges.settings, "bridge_http_allowlist", ["nexora-reference-gateway"]
    )
    assert bridges._base_url("robotics") == "http://nexora-reference-gateway:9000"


def test_bridge_http_allowlist_is_exact_and_does_not_allow_suffix_matches(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://nexora-reference-gateway.attacker.invalid:9000")
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_TOKEN", "gateway-token")
    monkeypatch.setattr(
        bridges.settings, "bridge_http_allowlist", ["nexora-reference-gateway"]
    )
    with pytest.raises(ValueError, match="HTTPS"):
        bridges._base_url("robotics")
