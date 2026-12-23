from fastapi.testclient import TestClient

from nexora.main import app
from nexora.simulation.scenarios import simulate_energy_balance

client = TestClient(app)


def test_research_notes_create_and_search():
    created = client.post("/api/v1/research/notes", json={
        "title": "Test note", "body": "Quantum computing research", "tags": ["quantum"]
    })
    assert created.status_code == 200
    assert created.json()["title"] == "Test note"
    found = client.get("/api/v1/research/notes?q=Quantum")
    assert found.status_code == 200
    assert found.json()["count"] >= 1


def test_agent_tool_requires_permission_and_approval():
    denied = client.post("/api/v1/agents/tasks", json={"tool_name": "unknown_tool"})
    assert denied.status_code == 403
    allowed = client.post("/api/v1/agents/tasks", json={
        "tool_name": "read_capabilities", "approved": False
    })
    assert allowed.status_code == 202


def test_energy_simulation():
    result = simulate_energy_balance(10, 7, 2, 1)
    assert result.outputs["surplus_kw"] == 3
    assert result.outputs["storage_after_kwh"] == 5


def test_integrations_endpoint():
    response = client.get("/api/v1/integrations")
    assert response.status_code == 200
    assert any(x["provider_id"] == "openai" for x in response.json()["items"])
