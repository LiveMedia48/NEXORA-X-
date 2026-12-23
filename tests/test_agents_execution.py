from fastapi.testclient import TestClient
from nexora.main import app
from nexora.agents.tools import ToolRegistry

client = TestClient(app)

def test_tool_registry_rejects_duplicate_names():
    registry = ToolRegistry()
    registry.register("one", lambda _: {"ok": True})
    try:
        registry.register("one", lambda _: {"ok": False})
        assert False, "duplicate registration should fail"
    except ValueError:
        pass

def test_agent_task_runs_only_registered_read_tool():
    response = client.post("/api/v1/agents/tasks", json={
        "agent_name": "test-agent", "tool_name": "read_capabilities",
        "input_data": {}, "approved": False
    })
    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "completed"
    assert data["result"]["items"]

def test_agent_task_requires_explicit_approval_for_energy_tool():
    response = client.post("/api/v1/agents/tasks", json={
        "agent_name": "test-agent", "tool_name": "energy_balance",
        "input_data": {"generation_kw": 10, "demand_kw": 7},
        "approved": False
    })
    assert response.status_code == 403

def test_agent_task_energy_tool_runs_after_approval():
    response = client.post("/api/v1/agents/tasks", json={
        "agent_name": "test-agent", "tool_name": "energy_balance",
        "input_data": {"generation_kw": 10, "demand_kw": 7},
        "approved": True
    })
    assert response.status_code == 202
    assert response.json()["status"] == "completed"
