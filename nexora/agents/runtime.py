"""Permission-gated local agent task runtime; never executes arbitrary code."""
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4
from nexora.agents.permissions import PermissionManager, default_permissions
from nexora.agents.tools import tool_registry
from nexora.security.audit import audit_log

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

class AgentRuntime:
    def __init__(self, permissions: PermissionManager = default_permissions) -> None:
        self.permissions = permissions
        self._tasks: dict[str, AgentTask] = {}

    def submit(self, agent_name: str, tool_name: str,
               input_data: dict[str, object], approved: bool = False) -> AgentTask:
        self.permissions.check(tool_name, approved=approved)
        task = AgentTask(str(uuid4()), agent_name, tool_name, input_data,
                         "running", datetime.now(timezone.utc).isoformat())
        self._tasks[task.task_id] = task
        audit_log.record(agent_name, "agent_task_started", tool_name,
                         details={"task_id": task.task_id})
        try:
            task.result = tool_registry.execute(tool_name, input_data)
            task.status = "completed"
            audit_log.record(agent_name, "agent_task_completed", tool_name,
                             details={"task_id": task.task_id})
        except (ValueError, TypeError, KeyError) as exc:
            task.status = "failed"
            task.error = str(exc)
            audit_log.record(agent_name, "agent_task_failed", tool_name,
                             outcome="error", details={"task_id": task.task_id})
        return task

    def get(self, task_id: str) -> AgentTask | None:
        return self._tasks.get(task_id)

agent_runtime = AgentRuntime()
