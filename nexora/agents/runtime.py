"""Permission-gated local agent task runtime; never executes arbitrary code."""
from dataclasses import dataclass
import threading
from datetime import datetime, timezone
from uuid import uuid4

from nexora.agents.permissions import PermissionManager, default_permissions
from nexora.agents.tools import tool_registry
from nexora.security.audit import audit_log
from nexora.storage.sqlite import store
from nexora.agents.postgres_queue import create_queue_store
from nexora.config import settings

queue_store = create_queue_store(
    settings.postgres_queue_url.get_secret_value() if settings.postgres_queue_url else None
)

def _task_store():
    return queue_store or store


@dataclass
class AgentTask:
    task_id: str
    agent_name: str
    tool_name: str
    input_data: dict[str, object]
    status: str
    created_at: str
    result: dict[str, object] | None = None
    error: str | None = None
    worker_id: str | None = None
    attempts: int = 0
    max_attempts: int = 3


class AgentRuntime:
    def __init__(self, permissions: PermissionManager = default_permissions) -> None:
        self.permissions = permissions

    def submit(self, agent_name: str, tool_name: str,
               input_data: dict[str, object], approved: bool = False) -> AgentTask:
        self.permissions.check(tool_name, approved=approved)
        task = AgentTask(str(uuid4()), agent_name, tool_name, input_data,
                         "running", datetime.now(timezone.utc).isoformat())
        store.create_task(task.__dict__)
        audit_log.record(agent_name, "agent_task_started", tool_name,
                         details={"task_id": task.task_id})
        try:
            task.result = tool_registry.execute(tool_name, input_data)
            task.status = "completed"
            store.update_task(task.task_id, task.status, task.result)
            audit_log.record(agent_name, "agent_task_completed", tool_name,
                             details={"task_id": task.task_id})
        except Exception as exc:
            task.status = "failed"
            task.error = str(exc) if isinstance(exc, (ValueError, TypeError, KeyError)) else "Tool execution failed."
            store.update_task(task.task_id, task.status, error=task.error)
            audit_log.record(agent_name, "agent_task_failed", tool_name,
                             outcome="error", details={"task_id": task.task_id,
                                                       "error_type": type(exc).__name__})
        return task


    def enqueue(self, agent_name: str, tool_name: str,
                input_data: dict[str, object], approved: bool = False,
                max_attempts: int = 3) -> AgentTask:
        self.permissions.check(tool_name, approved=approved)
        task = AgentTask(str(uuid4()), agent_name, tool_name, input_data,
                         "queued", datetime.now(timezone.utc).isoformat(),
                         max_attempts=max_attempts)
        _task_store().enqueue_task(task.__dict__, max_attempts=max_attempts)
        audit_log.record(agent_name, "agent_task_queued", tool_name,
                         details={"task_id": task.task_id})
        return task

    def enqueue_due_schedules(self, limit: int = 50) -> list[dict[str, object]]:
        queued = store.enqueue_due_schedules(limit=limit)
        if queue_store is not None:
            for item in queued:
                scheduled_task = store.get_task(str(item['task_id']))
                if scheduled_task is not None:
                    queue_store.enqueue_task(scheduled_task, max_attempts=int(scheduled_task.get('max_attempts', 3)))
        for item in queued:
            audit_log.record(
                str(item["agent_name"]), "scheduled_agent_task_queued", str(item["job_id"]),
                details={"task_id": item["task_id"], "scheduled_for": item["scheduled_for"]},
            )
        return queued

    def run_next(self, lease_seconds: int = 300) -> AgentTask | None:
        self.enqueue_due_schedules()
        worker_id = str(uuid4())
        task_store = _task_store()
        record = task_store.claim_next_task(worker_id, lease_seconds=lease_seconds)
        if record is None:
            return None
        task = AgentTask(**record)
        if queue_store is None:
            store.update_task(task.task_id, "running")
        audit_log.record(task.agent_name, "agent_task_started", task.tool_name,
                         details={"task_id": task.task_id, "worker_id": worker_id})

        heartbeat_stop = threading.Event()
        heartbeat_thread = None
        if queue_store is not None and hasattr(queue_store, "renew_lease"):
            def renew_while_running() -> None:
                interval = max(1.0, min(30.0, lease_seconds / 3))
                while not heartbeat_stop.wait(interval):
                    try:
                        if not queue_store.renew_lease(task.task_id, worker_id, lease_seconds):
                            break
                    except Exception:
                        # Never report ownership as renewed when the queue is unavailable.
                        break
            heartbeat_thread = threading.Thread(
                target=renew_while_running, name=f"lease-{task.task_id[:8]}", daemon=True
            )
            heartbeat_thread.start()
        try:
            try:
                task.result = tool_registry.execute(task.tool_name, task.input_data)
                committed = task_store.finish_queued_task(
                    task.task_id, worker_id, "completed", task.result
                )
                if committed:
                    task.status = "completed"
                    if queue_store is None:
                        store.update_task(task.task_id, "completed", task.result)
                    audit_log.record(task.agent_name, "agent_task_completed", task.tool_name,
                                     details={"task_id": task.task_id})
                else:
                    task.status = "lease_lost"
                    task.error = "Worker lease expired or task was reclaimed; result was not committed."
                    audit_log.record(task.agent_name, "agent_task_lease_lost", task.tool_name,
                                     outcome="conflict", details={"task_id": task.task_id})
            except Exception as exc:
                error = str(exc) if isinstance(exc, (ValueError, TypeError, KeyError)) else "Tool execution failed."
                committed = task_store.finish_queued_task(
                    task.task_id, worker_id, "failed", error=error
                )
                if committed:
                    task.status = "failed"
                    task.error = error
                    if queue_store is None:
                        store.update_task(task.task_id, "failed", error=error)
                    audit_log.record(task.agent_name, "agent_task_failed", task.tool_name,
                                     outcome="error", details={"task_id": task.task_id,
                                                               "error_type": type(exc).__name__})
                else:
                    task.status = "lease_lost"
                    task.error = "Worker lease expired or task was reclaimed; failure was not committed."
                    audit_log.record(task.agent_name, "agent_task_lease_lost", task.tool_name,
                                     outcome="conflict", details={"task_id": task.task_id})
            return task
        finally:
            heartbeat_stop.set()
            if heartbeat_thread is not None:
                heartbeat_thread.join(timeout=1.0)

    def cancel(self, task_id: str) -> bool:
        if queue_store is not None:
            queued_record = queue_store.get_task(task_id)
            changed = queue_store.cancel_queued_task(task_id) if queued_record else store.cancel_queued_task(task_id)
        else:
            changed = store.cancel_queued_task(task_id)
        if changed:
            store.update_task(task_id, "cancelled", error="Cancelled by user")
        return changed

    def retry(self, task_id: str) -> bool:
        if queue_store is not None:
            queued_record = queue_store.get_task(task_id)
            changed = queue_store.retry_task(task_id) if queued_record else store.retry_task(task_id)
        else:
            changed = store.retry_task(task_id)
        if changed:
            store.retry_task(task_id)
        return changed

    def get(self, task_id: str) -> AgentTask | None:
        record = _task_store().get_task(task_id)
        if record is None and queue_store is not None:
            record = store.get_task(task_id)
        return AgentTask(**record) if record else None

    def list(self, limit: int = 50) -> list[AgentTask]:
        records = _task_store().list_tasks(limit)
        if queue_store is not None:
            merged = {item["task_id"]: item for item in store.list_tasks(limit)}
            merged.update({item["task_id"]: item for item in records})
            records = sorted(
                merged.values(),
                key=lambda item: (item["created_at"], item["task_id"]),
                reverse=True,
            )[:max(1, min(int(limit), 200))]
        return [AgentTask(**record) for record in records]


agent_runtime = AgentRuntime()
# Requeue tasks left in the running state by an interrupted process.
if queue_store is None:
    store.recover_interrupted_tasks()
# PostgreSQL leases are recovered atomically by claim_next_task; do not connect at import time.
