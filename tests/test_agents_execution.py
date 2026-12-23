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


def test_agent_workflow_runs_multiple_registered_tools():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "workflow-test",
        "steps": [
            {"tool_name": "read_capabilities", "input_data": {}, "approved": False},
            {"tool_name": "circular_orbit", "input_data": {"altitude_km": 400}, "approved": False}
        ]
    })
    assert response.status_code == 200
    workflow = response.json()
    assert workflow["status"] == "completed"
    assert len(workflow["results"]) == 2
    assert workflow["results"][1]["result"]["orbital_period_minutes"] > 90


def test_agent_workflow_stops_at_unapproved_tool():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "workflow-test",
        "steps": [
            {"tool_name": "read_capabilities", "input_data": {}, "approved": False},
            {"tool_name": "energy_balance",
             "input_data": {"generation_kw": 10, "demand_kw": 5}, "approved": False},
            {"tool_name": "circular_orbit", "input_data": {"altitude_km": 400}}
        ]
    })
    assert response.status_code == 200
    workflow = response.json()
    assert workflow["status"] == "blocked"
    assert len(workflow["results"]) == 2


def test_agent_workflow_history_is_persistent():
    response = client.get("/api/v1/agents/workflows?limit=5")
    assert response.status_code == 200
    assert response.json()["count"] >= 1


def test_agent_workflow_can_run_domain_research_tools():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "domain-research-agent",
        "steps": [
            {"tool_name": "dna_sequence_analysis", "input_data": {"sequence": "ACGTACGT"}},
            {"tool_name": "xrd_d_spacing",
             "input_data": {"wavelength_angstrom": 1.5406, "two_theta_deg": 60}},
            {"tool_name": "circular_orbit", "input_data": {"altitude_km": 400}}
        ]
    })
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert data["results"][0]["result"]["length"] == 8
    assert data["results"][2]["result"]["orbital_period_minutes"] > 90


def test_agent_can_run_static_code_audit_without_execution():
    response = client.post("/api/v1/agents/tasks", json={
        "agent_name": "security-review-agent",
        "tool_name": "static_code_audit",
        "input_data": {"source": "value = eval('2 + 2')"},
        "approved": False
    })
    assert response.status_code == 202
    assert response.json()["status"] == "completed"
    assert response.json()["result"]["findings"][0]["rule"] == "DYN001"


def test_agent_runs_photonic_mzi_tool():
    response = client.post("/api/v1/agents/tasks", json={
        "agent_name": "photonics-agent",
        "tool_name": "photonic_mzi",
        "input_data": {"phase_a_rad": 0, "phase_b_rad": 0, "input_power_mw": 1},
        "approved": False
    })
    assert response.status_code == 202
    assert response.json()["result"]["total_output_power_mw"] == 1


def test_durable_agent_queue_enqueue_run_and_cancel():
    queued = client.post("/api/v1/agents/queue", json={
        "agent_name": "queue-test", "tool_name": "read_capabilities", "input_data": {}
    })
    assert queued.status_code == 202
    task_id = queued.json()["task_id"]
    assert queued.json()["status"] == "queued"
    assert client.post(f"/api/v1/agents/tasks/{task_id}/cancel").status_code == 200
    assert client.get(f"/api/v1/agents/tasks/{task_id}").json()["status"] == "cancelled"

    queued2 = client.post("/api/v1/agents/queue", json={
        "agent_name": "queue-test", "tool_name": "read_capabilities", "input_data": {}
    }).json()
    run = client.post("/api/v1/agents/queue/run-next")
    assert run.status_code == 200 and run.json()["processed"] is True
    assert client.get(f"/api/v1/agents/tasks/{queued2['task_id']}").json()["status"] == "completed"


def test_durable_agent_queue_rejects_unapproved_sensitive_tool():
    response = client.post("/api/v1/agents/queue", json={
        "agent_name": "queue-test", "tool_name": "energy_balance",
        "input_data": {"generation_kw": 5, "demand_kw": 2}, "approved": False
    })
    assert response.status_code == 403
