"""Explicitly registered, bounded local tools available to agents."""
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


def _dna_analysis(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.biotech.sequences import analyze_dna_sequence
    return analyze_dna_sequence(str(data.get("sequence", "")))


def _circular_orbit(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.space.orbits import circular_orbit
    return circular_orbit(float(data["altitude_km"]))


def _xrd_spacing(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.materials.xrd import bragg_d_spacing
    return bragg_d_spacing(float(data["wavelength_angstrom"]),
                           float(data["two_theta_deg"]), int(data.get("order", 1)))


def _quantum_statevector(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.hardware.simulators import simulate_quantum_circuit
    return simulate_quantum_circuit(int(data["qubits"]), data.get("gates", []))


def _robot_demo(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.hardware.simulators import simulate_robot_command
    return simulate_robot_command(str(data.get("command", "status")),
                                  data.get("parameters", {}))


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
tool_registry.register("dna_sequence_analysis", _dna_analysis)
tool_registry.register("circular_orbit", _circular_orbit)
tool_registry.register("xrd_d_spacing", _xrd_spacing)
tool_registry.register("quantum_statevector", _quantum_statevector)
tool_registry.register("robot_simulation", _robot_demo)
