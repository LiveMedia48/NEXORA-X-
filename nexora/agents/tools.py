"""Explicitly registered, local-only tools available to the agent runtime."""
from __future__ import annotations
from typing import Any, Callable
from nexora.simulation.scenarios import simulate_energy_balance
from nexora.technology_catalog import list_capabilities

ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]

def _read_capabilities(_: dict[str, Any]) -> dict[str, Any]:
    return {"items": list_capabilities()}

def _energy_balance(data: dict[str, Any]) -> dict[str, Any]:
    required = ("generation_kw", "demand_kw")
    if any(key not in data for key in required):
        raise ValueError("generation_kw and demand_kw are required")
    result = simulate_energy_balance(
        float(data["generation_kw"]), float(data["demand_kw"]),
        float(data.get("storage_kwh", 0)), float(data.get("duration_hours", 1)))
    return {"scenario": result.scenario, "inputs": result.inputs, "outputs": result.outputs}

class ToolRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, ToolHandler] = {}
    def register(self, name: str, handler: ToolHandler) -> None:
        if not name or name in self._handlers:
            raise ValueError("Tool name must be unique and non-empty")
        self._handlers[name] = handler
    def execute(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        handler = self._handlers.get(name)
        if handler is None:
            raise ValueError(f"Tool '{name}' is not registered")
        return handler(data)
    def names(self) -> list[str]:
        return sorted(self._handlers)

tool_registry = ToolRegistry()
tool_registry.register("read_capabilities", _read_capabilities)
tool_registry.register("energy_balance", _energy_balance)
