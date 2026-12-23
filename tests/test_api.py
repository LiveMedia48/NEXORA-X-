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


def test_dashboard_has_content_security_policy():
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert 'src="/dashboard.js"' in response.text
    assert "onclick=" not in response.text


def test_dashboard_script_is_served_separately():
    response = client.get("/dashboard.js")
    assert response.status_code == 200
    assert "text/javascript" in response.headers["content-type"]
