"""Small local agent task runtime; no autonomous external actions."""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from nexora.agents.permissions import PermissionManager, default_permissions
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


class AgentRuntime:
    def __init__(self, permissions: PermissionManager = default_permissions) -> None:
        self.permissions = permissions
        self._tasks: dict[str, AgentTask] = {}

    def submit(self, agent_name: str, tool_name: str,
               input_data: dict[str, object], approved: bool = False) -> AgentTask:
        self.permissions.check(tool_name, approved=approved)
        task = AgentTask(
            task_id=str(uuid4()), agent_name=agent_name, tool_name=tool_name,
            input_data=input_data, status="accepted",
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._tasks[task.task_id] = task
        audit_log.record(agent_name, "agent_task_submitted", tool_name,
                         details={"task_id": task.task_id})
        return task

    def get(self, task_id: str) -> AgentTask | None:
        return self._tasks.get(task_id)


agent_runtime = AgentRuntime()
