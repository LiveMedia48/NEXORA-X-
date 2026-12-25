from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from nexora.main import app
from nexora.storage.sqlite import store
from nexora.agents.runtime import agent_runtime


client = TestClient(app)


def test_scheduled_job_is_persisted_and_enqueued_only_once():
    response = client.post("/api/v1/agents/schedules", json={
        "agent_name": "scheduled-test",
        "tool_name": "read_capabilities",
        "input_data": {},
        "interval_seconds": 60,
        "max_attempts": 2
    })
    assert response.status_code == 201
    schedule = response.json()
    job_id = schedule["job_id"]
    assert schedule["enabled"] is True
    assert schedule["max_attempts"] == 2

    with store._db() as db:
        due = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        db.execute("UPDATE scheduled_jobs SET next_run_at=? WHERE job_id=?", (due, job_id))

    queued = agent_runtime.enqueue_due_schedules()
    matching = [item for item in queued if item["job_id"] == job_id]
    assert len(matching) == 1
    task_id = matching[0]["task_id"]
    assert store.get_task(task_id)["status"] == "queued"

    # A second poll cannot enqueue the same occurrence again.
    again = agent_runtime.enqueue_due_schedules()
    assert all(item["job_id"] != job_id for item in again)
    history = store.list_schedule_runs(job_id)
    assert len(history) == 1
    assert history[0]["task_id"] == task_id
    assert history[0]["status"] == "queued"


def test_scheduled_job_pause_resume_and_delete():
    response = client.post("/api/v1/agents/schedules", json={
        "agent_name": "schedule-lifecycle",
        "tool_name": "read_capabilities",
        "input_data": {},
        "interval_seconds": 300
    })
    assert response.status_code == 201
    job_id = response.json()["job_id"]

    paused = client.patch(f"/api/v1/agents/schedules/{job_id}", json={"enabled": False})
    assert paused.status_code == 200
    assert paused.json()["enabled"] is False

    with store._db() as db:
        due = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        db.execute("UPDATE scheduled_jobs SET next_run_at=? WHERE job_id=?", (due, job_id))
    assert all(item["job_id"] != job_id for item in agent_runtime.enqueue_due_schedules())

    resumed = client.patch(f"/api/v1/agents/schedules/{job_id}", json={"enabled": True})
    assert resumed.status_code == 200
    assert resumed.json()["enabled"] is True
    assert datetime.fromisoformat(resumed.json()["next_run_at"]) > datetime.now(timezone.utc)

    deleted = client.delete(f"/api/v1/agents/schedules/{job_id}")
    assert deleted.status_code == 200
    assert store.get_schedule(job_id) is None


def test_scheduled_sensitive_tools_require_approval():
    payload = {
        "agent_name": "approved-schedule",
        "tool_name": "energy_balance",
        "input_data": {"generation_kw": 10, "demand_kw": 5},
        "interval_seconds": 300,
        "approved": False
    }
    denied = client.post("/api/v1/agents/schedules", json=payload)
    assert denied.status_code == 403

    payload["approved"] = True
    accepted = client.post("/api/v1/agents/schedules", json=payload)
    assert accepted.status_code == 201
    assert accepted.json()["approved"] is True
    assert client.delete(f"/api/v1/agents/schedules/{accepted.json()['job_id']}").status_code == 200


def test_schedule_interval_is_bounded():
    response = client.post("/api/v1/agents/schedules", json={
        "agent_name": "invalid-interval",
        "tool_name": "read_capabilities",
        "input_data": {},
        "interval_seconds": 1
    })
    assert response.status_code == 422
