"""Dependency-aware bounded orchestration of approved local agent tools.

A workflow is a small DAG. For backwards compatibility, omitted dependencies
make each step depend on the preceding step (the historical sequential mode).
Explicit depends_on=[] permits independent steps to run concurrently.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from nexora.agents.permissions import PermissionDenied
from nexora.agents.runtime import agent_runtime
from nexora.security.audit import audit_log
from nexora.storage.sqlite import store
from nexora.performance.resource_manager import resource_manager


class AgentOrchestrator:
    MAX_STEPS = 10
    MAX_PARALLEL = 4

    @staticmethod
    def _normalize(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not isinstance(steps, list) or not 1 <= len(steps) <= AgentOrchestrator.MAX_STEPS:
            raise ValueError("A workflow must contain 1 to 10 steps")
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, raw in enumerate(steps):
            if not isinstance(raw, dict):
                raise ValueError("Every workflow step must be an object")
            step_id = str(raw.get("step_id") or f"step-{index + 1}").strip()
            tool_name = str(raw.get("tool_name") or "").strip()
            input_data = raw.get("input_data", {})
            if not step_id or len(step_id) > 80 or step_id in seen:
                raise ValueError("Workflow step IDs must be unique and 1 to 80 characters")
            if not tool_name or len(tool_name) > 100:
                raise ValueError("Every workflow step requires a valid tool_name")
            if not isinstance(input_data, dict):
                raise ValueError(f"input_data for {step_id} must be an object")
            dependencies = raw.get("depends_on")
            if dependencies is None:
                dependencies = [normalized[-1]["step_id"]] if normalized else []
            if (not isinstance(dependencies, list)
                    or any(not isinstance(item, str) or not item.strip() for item in dependencies)
                    or len(set(dependencies)) != len(dependencies)):
                raise ValueError(f"depends_on for {step_id} must be a list of unique step IDs")
            seen.add(step_id)
            normalized.append({
                "step_id": step_id,
                "tool_name": tool_name,
                "input_data": input_data,
                "approved": bool(raw.get("approved", False)),
                "depends_on": dependencies,
            })
        ids = {step["step_id"] for step in normalized}
        for step in normalized:
            if step["step_id"] in step["depends_on"]:
                raise ValueError(f"Step {step['step_id']} cannot depend on itself")
            unknown = set(step["depends_on"]) - ids
            if unknown:
                raise ValueError(f"Step {step['step_id']} has unknown dependencies: {', '.join(sorted(unknown))}")

        # Kahn's algorithm rejects cycles before any tool is executed.
        remaining = {step["step_id"]: set(step["depends_on"]) for step in normalized}
        resolved: set[str] = set()
        while remaining:
            ready = [key for key, deps in remaining.items() if deps <= resolved]
            if not ready:
                raise ValueError("Workflow dependencies contain a cycle")
            resolved.update(ready)
            for key in ready:
                remaining.pop(key)
        return normalized

    @staticmethod
    def _execute_step(agent_name: str, step: dict[str, Any]) -> dict[str, Any]:
        try:
            task = agent_runtime.submit(
                agent_name, step["tool_name"], step["input_data"], step["approved"]
            )
        except PermissionDenied as exc:
            return {
                "step": step["step_id"], "step_id": step["step_id"],
                "tool_name": step["tool_name"], "status": "blocked",
                "error": str(exc),
            }
        return {
            "step": step["step_id"], "step_id": step["step_id"],
            "tool_name": step["tool_name"], "status": task.status,
            "task_id": task.task_id, "result": task.result, "error": task.error,
        }

    def run(self, agent_name: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        if not isinstance(agent_name, str) or not agent_name.strip() or len(agent_name) > 100:
            raise ValueError("agent_name must contain 1 to 100 characters")
        normalized = self._normalize(steps)
        workflow = {
            "workflow_id": str(uuid4()), "agent_name": agent_name,
            "status": "running", "created_at": datetime.now(timezone.utc).isoformat(),
            "steps": normalized, "results": [], "error": None,
        }
        store.create_workflow(workflow)

        by_id = {step["step_id"]: step for step in normalized}
        pending = set(by_id)
        results: dict[str, dict[str, Any]] = {}
        while pending:
            # A node is ready once all its parents have reached a terminal state.
            ready = [
                step_id for step_id in by_id
                if step_id in pending
                and all(parent in results for parent in by_id[step_id]["depends_on"])
            ]
            if not ready:
                workflow["status"] = "failed"
                workflow["error"] = "Workflow scheduler could not resolve pending dependencies"
                break

            runnable: list[str] = []
            for step_id in ready:
                step = by_id[step_id]
                failed_parents = [
                    parent for parent in step["depends_on"]
                    if results[parent]["status"] != "completed"
                ]
                if failed_parents:
                    results[step_id] = {
                        "step": step_id, "step_id": step_id,
                        "tool_name": step["tool_name"], "status": "skipped",
                        "error": "Dependency did not complete: " + ", ".join(failed_parents),
                    }
                    pending.remove(step_id)
                else:
                    runnable.append(step_id)

            if runnable:
                with ThreadPoolExecutor(
                    max_workers=min(resource_manager.worker_limit(self.MAX_PARALLEL), len(runnable))
                ) as pool:
                    futures = {
                        pool.submit(copy_context().run, self._execute_step,
                                    agent_name, by_id[step_id]): step_id
                        for step_id in runnable
                    }
                    for future in as_completed(futures):
                        step_id = futures[future]
                        try:
                            results[step_id] = future.result()
                        except Exception as exc:  # defensive scheduler boundary
                            results[step_id] = {
                                "step": step_id, "step_id": step_id,
                                "tool_name": by_id[step_id]["tool_name"],
                                "status": "failed", "error": "Workflow step execution failed",
                            }
                pending.difference_update(runnable)

        ordered_results = [results[step["step_id"]] for step in normalized if step["step_id"] in results]
        statuses = {item["status"] for item in ordered_results}
        if workflow["status"] == "running":
            if "failed" in statuses:
                workflow["status"] = "failed"
                workflow["error"] = "One or more workflow steps failed"
            elif "blocked" in statuses:
                workflow["status"] = "blocked"
                workflow["error"] = "One or more workflow steps require approval"
            elif "skipped" in statuses:
                workflow["status"] = "failed"
                workflow["error"] = "One or more workflow steps were skipped because dependencies failed"
            else:
                workflow["status"] = "completed"
        workflow["results"] = ordered_results
        store.update_workflow(workflow["workflow_id"], workflow["status"],
                              ordered_results, workflow["error"])
        audit_log.record(
            agent_name, "agent_workflow_" + workflow["status"], workflow["workflow_id"],
            outcome="success" if workflow["status"] == "completed" else workflow["status"],
            details={"step_count": len(normalized), "parallel_dag": True},
        )
        return store.get_workflow(workflow["workflow_id"]) or workflow


agent_orchestrator = AgentOrchestrator()
