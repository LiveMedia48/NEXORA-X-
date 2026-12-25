"""Live PostgreSQL queue integration tests (skipped without POSTGRES_QUEUE_URL)."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from nexora.agents.postgres_queue import PostgresQueueStore
from nexora.storage.tenancy import get_current_workspace, reset_current_workspace, set_current_workspace

URL = os.environ.get("POSTGRES_QUEUE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="POSTGRES_QUEUE_URL is not configured")


@pytest.fixture
def queue():
    return PostgresQueueStore(URL)


@pytest.fixture
def workspace():
    token = set_current_workspace("test_" + uuid4().hex[:24])
    try:
        yield
    finally:
        reset_current_workspace(token)


def task():
    return {
        "task_id": str(uuid4()), "agent_name": "test-agent", "tool_name": "capabilities",
        "input_data": {"value": 1}, "created_at": "2026-12-24T00:00:00+00:00",
    }


def test_enqueue_claim_and_fenced_completion(queue, workspace):
    item = task()
    queue.enqueue_task(item, max_attempts=2)
    claimed = queue.claim_next_task("worker-a", lease_seconds=30)
    assert claimed and claimed["task_id"] == item["task_id"]
    assert claimed["attempts"] == 1
    assert not queue.finish_queued_task(item["task_id"], "wrong-worker", "completed", {"ok": True})
    assert queue.finish_queued_task(item["task_id"], "worker-a", "completed", {"ok": True})
    saved = queue.get_task(item["task_id"])
    assert saved and saved["status"] == "completed" and saved["result"] == {"ok": True}


def test_cancel_and_retry_failed_task(queue, workspace):
    cancelled = task()
    queue.enqueue_task(cancelled)
    assert queue.cancel_queued_task(cancelled["task_id"])
    assert not queue.cancel_queued_task(cancelled["task_id"])
    failed = task()
    queue.enqueue_task(failed)
    claim = queue.claim_next_task("worker-b")
    assert claim and claim["task_id"] == failed["task_id"]
    assert queue.finish_queued_task(failed["task_id"], "worker-b", "failed", error="expected")
    assert queue.retry_task(failed["task_id"])
    assert queue.get_task(failed["task_id"])["status"] == "queued"


def test_workspace_isolation(queue):
    first = "tenant_" + uuid4().hex[:20]
    second = "tenant_" + uuid4().hex[:20]
    a = set_current_workspace(first)
    try:
        item = task()
        queue.enqueue_task(item)
        assert queue.get_task(item["task_id"]) is not None
    finally:
        reset_current_workspace(a)
    b = set_current_workspace(second)
    try:
        assert queue.get_task(item["task_id"]) is None
        assert queue.list_tasks() == []
    finally:
        reset_current_workspace(b)


def test_concurrent_claims_do_not_duplicate_tasks(queue, workspace):
    items = [task() for _ in range(12)]
    for item in items:
        queue.enqueue_task(item)
    workspace_id = get_current_workspace()
    def claim(index):
        token = set_current_workspace(workspace_id)
        try:
            return queue.claim_next_task("parallel-" + str(index))
        finally:
            reset_current_workspace(token)
    with ThreadPoolExecutor(max_workers=12) as pool:
        claims = list(pool.map(claim, range(12)))
    ids = [item["task_id"] for item in claims if item]
    assert len(ids) == 12
    assert len(set(ids)) == 12


def test_expired_lease_is_reclaimed_and_old_worker_is_fenced(queue, workspace):
    import psycopg
    item = task()
    queue.enqueue_task(item, max_attempts=3)
    first = queue.claim_next_task("worker-old", lease_seconds=1)
    assert first
    with psycopg.connect(URL) as connection:
        connection.execute(
            "UPDATE nexora_agent_tasks SET lease_expires_at=now()-interval '5 seconds' WHERE task_id=%s",
            (item["task_id"],),
        )
    # Retry backoff prevents an immediate hot-loop after a crashed worker.
    assert queue.claim_next_task("worker-new", lease_seconds=30) is None
    with psycopg.connect(URL) as connection:
        connection.execute("UPDATE nexora_agent_tasks SET available_at=now()-interval '1 second' WHERE task_id=%s", (item["task_id"],))
    second = queue.claim_next_task("worker-new", lease_seconds=30)
    assert second and second["task_id"] == item["task_id"] and second["attempts"] == 2
    assert not queue.finish_queued_task(item["task_id"], "worker-old", "completed", {"stale": True})
    assert queue.finish_queued_task(item["task_id"], "worker-new", "completed", {"fresh": True})


def test_lease_renewal_and_expired_worker_cannot_commit(queue, workspace):
    import psycopg
    item = task()
    queue.enqueue_task(item)
    claim = queue.claim_next_task("worker-heartbeat", lease_seconds=30)
    assert claim
    assert queue.renew_lease(item["task_id"], "worker-heartbeat", lease_seconds=60)
    with psycopg.connect(URL) as connection:
        connection.execute("UPDATE nexora_agent_tasks SET lease_expires_at=now()-interval '1 second' WHERE task_id=%s", (item["task_id"],))
    assert not queue.renew_lease(item["task_id"], "worker-heartbeat", lease_seconds=60)
    assert not queue.finish_queued_task(item["task_id"], "worker-heartbeat", "completed", {"stale": True})


def test_distributed_queue_lists_only_workspaces_with_pending_work(queue):
    workspace_id = "tenant_" + uuid4().hex[:20]
    token = set_current_workspace(workspace_id)
    try:
        item = task()
        queue.enqueue_task(item)
        assert workspace_id in queue.list_workspace_ids()
    finally:
        reset_current_workspace(token)


def test_queue_health_check(queue, workspace):
    assert queue.health_check() == {"status": "ready", "backend": "postgresql"}
