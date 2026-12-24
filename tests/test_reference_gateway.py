from fastapi.testclient import TestClient
from pydantic import SecretStr

from nexora.integrations.reference_gateway import app
from nexora.integrations import bridges
from nexora.config import settings

def test_reference_gateway_requires_a_configured_long_token(monkeypatch):
    monkeypatch.delenv("NEXORA_REFERENCE_GATEWAY_TOKEN", raising=False)
    response = TestClient(app).post(
        "/v1/health",
        headers={"X-NEXORA-Provider": "robotics"},
        json={"payload": {}},
    )
    assert response.status_code == 503


def test_reference_gateway_rejects_invalid_bearer_token(monkeypatch):
    monkeypatch.setenv("NEXORA_REFERENCE_GATEWAY_TOKEN", "r" * 40)
    response = TestClient(app).post(
        "/v1/health",
        headers={"X-NEXORA-Provider": "robotics", "Authorization": "Bearer wrong"},
        json={"payload": {}},
    )
    assert response.status_code == 401


def test_reference_gateway_simulates_without_claiming_hardware_execution(monkeypatch):
    token = "reference-gateway-test-token-" + "x" * 24
    monkeypatch.setenv("NEXORA_REFERENCE_GATEWAY_TOKEN", token)
    response = TestClient(app).post(
        "/v1/submit",
        headers={
            "X-NEXORA-Provider": "robotics",
            "Authorization": f"Bearer {token}",
        },
        json={"payload": {"command": "move_demo"}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "simulation"
    assert body["hardware_connected"] is False
    assert body["executed"] is False
    assert body["received_payload"] == {"command": "move_demo"}


def test_reference_gateway_rejects_unknown_provider_and_operation(monkeypatch):
    token = "reference-gateway-test-token-" + "x" * 24
    monkeypatch.setenv("NEXORA_REFERENCE_GATEWAY_TOKEN", token)
    headers = {"Authorization": f"Bearer {token}", "X-NEXORA-Provider": "unknown"}
    client = TestClient(app)
    assert client.post("/v1/health", headers=headers, json={}).status_code == 422
    headers["X-NEXORA-Provider"] = "robotics"
    assert client.post("/v1/admin", headers=headers, json={}).status_code == 422


def test_bridge_includes_provider_header(monkeypatch):
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_URL", "http://127.0.0.1:9000")
    monkeypatch.setenv("NEXORA_BRIDGE_ROBOTICS_TOKEN", "gateway-token")
    captured = {}

    class Response:
        status_code = 200
        def json(self):
            return {"mode": "simulation"}

    class Client:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json, headers):
            captured.update(headers=headers)
            return Response()

    monkeypatch.setattr(bridges.httpx, "Client", Client)
    bridges.call_bridge("robotics", "health")
    assert captured["headers"]["X-NEXORA-Provider"] == "robotics"



def test_reference_gateway_accepts_health_for_every_registered_provider(monkeypatch):
    token = "reference-gateway-test-token-" + "x" * 24
    monkeypatch.setenv("NEXORA_REFERENCE_GATEWAY_TOKEN", token)
    client = TestClient(app)
    for provider in bridges.PROVIDERS:
        response = client.post(
            "/v1/health",
            headers={
                "X-NEXORA-Provider": provider,
                "Authorization": f"Bearer {token}",
            },
            json={"payload": {}},
        )
        assert response.status_code == 200, provider
        assert response.json()["provider"] == provider
        assert response.json()["executed"] is False



def test_reference_gateway_health_is_not_ready_without_token(monkeypatch):
    monkeypatch.delenv("NEXORA_REFERENCE_GATEWAY_TOKEN", raising=False)
    response = TestClient(app).get("/health")
    assert response.status_code == 503



def test_reference_gateway_reads_dotenv_backed_token_when_process_env_is_unset(monkeypatch):
    monkeypatch.delenv("NEXORA_REFERENCE_GATEWAY_TOKEN", raising=False)
    monkeypatch.setattr(settings, "reference_gateway_token", SecretStr("g" * 40))
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["hardware_connected"] is False
