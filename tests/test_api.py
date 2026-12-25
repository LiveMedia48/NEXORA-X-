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



import re


def test_api_version_header_and_live_system_status():
    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    assert response.headers["x-nexora-api-version"] == "v1"
    payload = response.json()
    assert payload["api_version"] == "v1"
    assert {"ai", "agents", "hardware", "research", "integrations"} <= set(payload["modules"])
    assert {"tasks", "workflows"} <= set(payload["jobs"])
    assert payload["modules"]["hardware"]["connection_checks_performed"] is False
    for task in payload["jobs"]["tasks"]["items"]:
        assert "input_data" not in task
        assert "result" not in task


def test_development_mode_does_not_grant_remote_admin_access(monkeypatch):
    import nexora.main as main

    monkeypatch.setattr(main.settings, "app_env", "development")
    monkeypatch.setattr(main.settings, "api_access_token", None)
    monkeypatch.setattr(main, "_client_ip", lambda request: "203.0.113.17")
    monkeypatch.setattr(main, "_rate_limited", lambda client_ip: False)
    response = TestClient(app).get("/api/v1/capabilities")
    assert response.status_code == 401
    assert response.json()["detail"] == "Bearer token required for non-local development access"


def test_dashboard_actions_are_bound_and_live_status_is_accessible():
    page = client.get("/dashboard")
    script = client.get("/dashboard.js")
    assert page.status_code == script.status_code == 200
    actions = set(re.findall(r'data-action="([^"]+)"', page.text))
    functions = set(re.findall(r'(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(', script.text))
    assert actions <= functions
    assert "/system/status" in script.text
    assert "setInterval" in script.text
    assert 'aria-live="polite"' in page.text
