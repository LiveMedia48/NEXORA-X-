from fastapi.testclient import TestClient

from nexora.main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["name"] == "NEXORA-X"


def test_capability_catalog():
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] >= 10
    assert any(item["id"] == "robotics" for item in payload["items"])


def test_readiness_endpoint_checks_database():
    response = client.get("/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["integrity"] == "ok"
    assert payload["foreign_key_violations"] == 0
