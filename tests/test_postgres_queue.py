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
    # Release every lease so later cluster-quota tests start from a clean state.
    for index, claimed in enumerate(claims):
        if claimed is not None:
            assert queue.finish_queued_task(
                claimed["task_id"], "parallel-" + str(index), "completed"
            )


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
    second = queue.claim_next_task("worker-new", lease_seconds=30)
    assert second and second["task_id"] == item["task_id"] and second["attempts"] == 2
    assert not queue.finish_queued_task(item["task_id"], "worker-old", "completed", {"stale": True})
    assert queue.finish_queued_task(item["task_id"], "worker-new", "completed", {"fresh": True})


def test_queue_health_check(queue, workspace):
    assert queue.health_check() == {"status": "ready", "backend": "postgresql"}


def test_cluster_worker_quota_is_global_across_workspaces():
    queue = PostgresQueueStore(URL, cluster_max_workers=1)
    first_workspace = "quota_a_" + uuid4().hex[:16]
    second_workspace = "quota_b_" + uuid4().hex[:16]
    first_token = set_current_workspace(first_workspace)
    try:
        first = task()
        queue.enqueue_task(first)
        claimed = queue.claim_next_task("quota-worker-a", lease_seconds=30)
        assert claimed and claimed["task_id"] == first["task_id"]
    finally:
        reset_current_workspace(first_token)

    second_token = set_current_workspace(second_workspace)
    try:
        second = task()
        queue.enqueue_task(second)
        assert queue.claim_next_task("quota-worker-b", lease_seconds=30) is None
    finally:
        reset_current_workspace(second_token)

    first_token = set_current_workspace(first_workspace)
    try:
        assert queue.finish_queued_task(first["task_id"], "quota-worker-a", "completed")
    finally:
        reset_current_workspace(first_token)

    second_token = set_current_workspace(second_workspace)
    try:
        claimed_second = queue.claim_next_task("quota-worker-b", lease_seconds=30)
        assert claimed_second and claimed_second["task_id"] == second["task_id"]
    finally:
        reset_current_workspace(second_token)


@pytest.mark.parametrize("invalid", [0, -1, True, 4097])
def test_cluster_worker_quota_rejects_invalid_limits(invalid):
    with pytest.raises(ValueError, match="cluster_max_workers"):
        PostgresQueueStore(URL, cluster_max_workers=invalid)


def test_cluster_resource_heartbeat_upserts_and_expires(queue):
    node_id = "integration-node-" + uuid4().hex[:16]
    queue.report_node_resources(node_id, {
        "cpu_count": 4, "profile": "balanced",
        "memory_total_bytes": 8 * 1024**3,
    }, worker_limit=2, ttl_seconds=15)
    nodes = queue.list_cluster_resources()
    item = next(row for row in nodes if row["node_id"] == node_id)
    assert item["worker_limit"] == 2
    assert item["resources"]["profile"] == "balanced"
    assert item["resources"]["memory_total_bytes"] == 8 * 1024**3

    queue.report_node_resources(node_id, {"cpu_count": 8, "profile": "high_performance"},
                                worker_limit=4, ttl_seconds=15)
    updated = next(row for row in queue.list_cluster_resources() if row["node_id"] == node_id)
    assert updated["worker_limit"] == 4
    assert updated["resources"]["cpu_count"] == 8


@pytest.mark.parametrize(("node_id", "worker_limit", "ttl"), [
    ("", 1, 45), ("x" * 129, 1, 45), ("valid", 0, 45),
    ("valid", 33, 45), ("valid", 1, 14), ("valid", 1, 301),
])
def test_cluster_resource_heartbeat_rejects_invalid_values(queue, node_id, worker_limit, ttl):
    with pytest.raises(ValueError):
        queue.report_node_resources(node_id, {}, worker_limit, ttl)
