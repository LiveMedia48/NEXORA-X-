"""Sequential, bounded orchestration of explicitly approved local agent tools."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from nexora.agents.permissions import PermissionDenied
from nexora.agents.runtime import agent_runtime
from nexora.security.audit import audit_log
from nexora.storage.sqlite import store


class AgentOrchestrator:
    def run(self, agent_name: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        if not agent_name.strip() or len(agent_name) > 100:
            raise ValueError("agent_name must contain 1 to 100 characters")
        if not 1 <= len(steps) <= 10:
            raise ValueError("A workflow must contain 1 to 10 steps")
        workflow = {
            "workflow_id": str(uuid4()),
            "agent_name": agent_name,
            "status": "running",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "steps": steps,
            "results": [],
            "error": None,
        }
        store.create_workflow(workflow)
        for index, step in enumerate(steps):
            tool_name = str(step.get("tool_name", ""))
            input_data = step.get("input_data", {})
            approved = bool(step.get("approved", False))
            try:
                task = agent_runtime.submit(agent_name, tool_name, input_data, approved)
            except PermissionDenied as exc:
                workflow["status"] = "blocked"
                workflow["error"] = str(exc)
                workflow["results"].append({
                    "step": index, "tool_name": tool_name,
                    "status": "blocked", "error": str(exc),
                })
                break
            workflow["results"].append({
                "step": index, "tool_name": tool_name,
                "status": task.status, "task_id": task.task_id,
                "result": task.result, "error": task.error,
            })
            if task.status != "completed":
                workflow["status"] = "failed"
                workflow["error"] = task.error or "Workflow step failed"
                break
        else:
            workflow["status"] = "completed"
        store.update_workflow(workflow["workflow_id"], workflow["status"],
                              workflow["results"], workflow["error"])
        audit_log.record(agent_name, "agent_workflow_" + workflow["status"],
                         workflow["workflow_id"],
                         outcome="success" if workflow["status"] == "completed" else workflow["status"],
                         details={"step_count": len(steps)})
        return store.get_workflow(workflow["workflow_id"]) or workflow


agent_orchestrator = AgentOrchestrator()
