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
    assert len(workflow["results"]) == 3
    assert [item["status"] for item in workflow["results"]] == [
        "completed", "blocked", "skipped"
    ]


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


def test_queue_claim_lease_recovery_and_retry_limit(tmp_path):
    from datetime import datetime, timedelta, timezone
    from uuid import uuid4
    from nexora.storage.sqlite import SQLiteStore
    database = SQLiteStore(str(tmp_path / "queue-leases.db"))
    task = {
        "task_id": str(uuid4()), "agent_name": "lease-test",
        "tool_name": "read_capabilities", "input_data": {},
        "status": "queued", "created_at": datetime.now(timezone.utc).isoformat(),
    }
    database.enqueue_task(task, max_attempts=2)
    claimed = database.claim_next_task("worker-a", lease_seconds=1)
    assert claimed is not None
    assert claimed["worker_id"] == "worker-a"
    assert claimed["attempts"] == 1
    assert not database.finish_queued_task(task["task_id"], "worker-b", "completed", {})
    with database._db() as connection:
        expired = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        connection.execute(
            "UPDATE agent_tasks SET lease_expires_at=? WHERE task_id=?",
            (expired, task["task_id"]),
        )
    reclaimed = database.claim_next_task("worker-b", lease_seconds=30)
    assert reclaimed is not None
    assert reclaimed["worker_id"] == "worker-b"
    assert reclaimed["attempts"] == 2
    assert not database.finish_queued_task(task["task_id"], "worker-a", "completed", {})
    with database._db() as connection:
        expired = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        connection.execute(
            "UPDATE agent_tasks SET lease_expires_at=? WHERE task_id=?",
            (expired, task["task_id"]),
        )
    assert database.claim_next_task("worker-c") is None
    assert database.get_task(task["task_id"])["status"] == "failed"


def test_schema_v1_database_migrates_to_v6(tmp_path):
    import sqlite3
    from nexora.storage.sqlite import SQLiteStore
    from nexora.storage.schema_version import SCHEMA_VERSION
    path = tmp_path / "legacy-v1.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at TEXT NOT NULL)")
        connection.execute("CREATE TABLE agent_tasks(task_id TEXT PRIMARY KEY,agent_name TEXT NOT NULL,tool_name TEXT NOT NULL,input_json TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,result_json TEXT,error TEXT)")
        connection.execute("PRAGMA user_version=1")
    migrated = SQLiteStore(str(path))
    assert migrated.schema_info()["current_version"] == SCHEMA_VERSION == 7
    assert migrated.schema_info()["migrations"][-1]["name"] == "ai_model_registry_and_evaluation_history"


def test_queue_retry_endpoint_requeues_failed_task():
    from nexora.agents.runtime import agent_runtime
    from nexora.agents.tools import tool_registry
    from nexora.agents.permissions import default_permissions, ToolPermission
    tool_name = "test_always_fails"
    tool_registry.register(tool_name, lambda _data: (_ for _ in ()).throw(ValueError("expected failure")))
    default_permissions.register(ToolPermission(tool_name, True, False, "test failure tool"))
    queued = client.post("/api/v1/agents/queue", json={
        "agent_name": "retry-test", "tool_name": tool_name,
        "input_data": {}, "max_attempts": 1
    })
    assert queued.status_code == 202
    task_id = queued.json()["task_id"]
    assert queued.json()["max_attempts"] == 1
    run = client.post("/api/v1/agents/queue/run-next")
    assert run.status_code == 200
    assert client.get(f"/api/v1/agents/tasks/{task_id}").json()["status"] == "failed"
    retry = client.post(f"/api/v1/agents/tasks/{task_id}/retry")
    assert retry.status_code == 200
    assert client.get(f"/api/v1/agents/tasks/{task_id}").json()["status"] == "queued"


def test_standalone_worker_once_processes_one_task(monkeypatch):
    from types import SimpleNamespace
    from nexora.agents import worker
    processed = []
    monkeypatch.setattr(
        worker.agent_runtime, "run_next",
        lambda lease_seconds: SimpleNamespace(task_id="worker-task-1", status="completed"),
    )
    count = worker.run_worker(
        once=True, lease_seconds=30,
        on_task=lambda task_id, status: processed.append((task_id, status)),
    )
    assert count == 1
    assert processed == [("worker-task-1", "completed")]


def test_standalone_worker_once_exits_when_queue_is_empty(monkeypatch):
    from nexora.agents import worker
    monkeypatch.setattr(worker.agent_runtime, "run_next", lambda lease_seconds: None)
    assert worker.run_worker(once=True) == 0


def test_worker_does_not_report_success_after_lease_is_lost(monkeypatch):
    from datetime import datetime, timezone
    from nexora.agents.runtime import agent_runtime
    from nexora.storage import sqlite as storage_module
    from nexora.agents.tools import tool_registry
    record = {
        "task_id": "lost-lease-task", "agent_name": "lease-test",
        "tool_name": "read_capabilities", "input_data": {},
        "status": "running", "created_at": datetime.now(timezone.utc).isoformat(),
        "result": None, "error": None, "worker_id": "worker-owner",
        "attempts": 1, "max_attempts": 3,
    }
    monkeypatch.setattr(storage_module.store, "claim_next_task", lambda worker_id, lease_seconds: record)
    monkeypatch.setattr(storage_module.store, "finish_queued_task", lambda *args, **kwargs: False)
    task = agent_runtime.run_next()
    assert task is not None
    assert task.status == "lease_lost"
    assert "not committed" in task.error


def test_agent_workflow_supports_dependency_graph_and_parallel_roots():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "dag-workflow-test",
        "steps": [
            {"step_id": "root-a", "tool_name": "read_capabilities",
             "input_data": {}, "depends_on": []},
            {"step_id": "root-b", "tool_name": "circular_orbit",
             "input_data": {"altitude_km": 400}, "depends_on": []},
            {"step_id": "join", "tool_name": "xrd_d_spacing",
             "input_data": {"wavelength_angstrom": 1.5406, "two_theta_deg": 60},
             "depends_on": ["root-a", "root-b"]}
        ]
    })
    assert response.status_code == 200
    workflow = response.json()
    assert workflow["status"] == "completed"
    assert [item["step_id"] for item in workflow["results"]] == ["root-a", "root-b", "join"]
    assert all(item["status"] == "completed" for item in workflow["results"])


def test_agent_workflow_rejects_dependency_cycles_before_execution():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "cyclic-workflow-test",
        "steps": [
            {"step_id": "a", "tool_name": "read_capabilities",
             "input_data": {}, "depends_on": ["b"]},
            {"step_id": "b", "tool_name": "read_capabilities",
             "input_data": {}, "depends_on": ["a"]}
        ]
    })
    assert response.status_code == 422
    assert "cycle" in response.json()["detail"].lower()


def test_agent_workflow_rejects_unknown_dependencies():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "unknown-dependency-test",
        "steps": [
            {"step_id": "a", "tool_name": "read_capabilities",
             "input_data": {}, "depends_on": ["missing"]}
        ]
    })
    assert response.status_code == 422
    assert "unknown dependencies" in response.json()["detail"].lower()


def test_agent_workflow_skips_descendants_of_blocked_steps():
    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "blocked-dag-test",
        "steps": [
            {"step_id": "approval", "tool_name": "energy_balance",
             "input_data": {"generation_kw": 10, "demand_kw": 5},
             "approved": False, "depends_on": []},
            {"step_id": "dependent", "tool_name": "read_capabilities",
             "input_data": {}, "depends_on": ["approval"]}
        ]
    })
    assert response.status_code == 200
    workflow = response.json()
    assert workflow["status"] == "blocked"
    assert [item["status"] for item in workflow["results"]] == ["blocked", "skipped"]


def test_agent_workflow_executes_independent_steps_concurrently():
    import threading
    from nexora.agents.permissions import ToolPermission, default_permissions
    from nexora.agents.tools import tool_registry

    rendezvous = threading.Barrier(2, timeout=3)
    names = ("parallel_probe_a", "parallel_probe_b")
    for name in names:
        tool_registry.register(name, lambda _data, barrier=rendezvous: (
            barrier.wait(), {"parallel": True}
        )[1])
        default_permissions.register(ToolPermission(name, True, False, "parallel test"))

    response = client.post("/api/v1/agents/workflows", json={
        "agent_name": "parallel-dag-test",
        "steps": [
            {"step_id": names[0], "tool_name": names[0], "depends_on": []},
            {"step_id": names[1], "tool_name": names[1], "depends_on": []}
        ]
    })
    assert response.status_code == 200
    workflow = response.json()
    assert workflow["status"] == "completed"
    assert [item["status"] for item in workflow["results"]] == ["completed", "completed"]


def test_parallel_workers_claim_tasks_concurrently(monkeypatch):
    import threading
    from types import SimpleNamespace
    from nexora.agents import worker

    barrier = threading.Barrier(2, timeout=3)
    processed = []
    lock = threading.Lock()

    def fake_run_next(lease_seconds):
        barrier.wait()
        task = SimpleNamespace(task_id=f"task-{threading.get_ident()}", status="completed")
        return task

    monkeypatch.setattr(worker.agent_runtime, "run_next", fake_run_next)
    count = worker.run_workers(
        concurrency=2, once=True,
        on_task=lambda task_id, status: (
            lock.acquire(), processed.append((task_id, status)), lock.release()
        ),
    )
    assert count == 2
    assert len(processed) == 2
    assert len({item[0] for item in processed}) == 2


def test_parallel_worker_concurrency_is_bounded():
    import pytest
    from nexora.agents.worker import run_workers
    with pytest.raises(ValueError, match="concurrency"):
        run_workers(concurrency=33, once=True)
