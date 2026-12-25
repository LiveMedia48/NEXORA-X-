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


def _eeg_bandpower(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.bci.signal import estimate_eeg_bandpower
    return estimate_eeg_bandpower(data["samples"], float(data["sampling_rate_hz"]))


def _spatial_transform(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.spatial.transforms import compose_transform
    return compose_transform(data["translation"], data["rotation_deg"])


def _iot_telemetry(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.edge_iot.telemetry import validate_telemetry
    return validate_telemetry(data["device_id"], data["timestamp"], data["metrics"])


def _lif_neuron(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.advanced_computing.neuromorphic import simulate_lif_neuron
    return simulate_lif_neuron(data["currents"], float(data.get("dt_ms", 1)),
                               float(data.get("tau_ms", 20)),
                               float(data.get("resistance_mohm", 1)),
                               float(data.get("threshold_mv", 1)),
                               float(data.get("reset_mv", 0)))


def _static_code_audit(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.cybersecurity.code_audit import audit_source
    return audit_source(str(data.get("source", "")))


def _photonic_mzi(data: dict[str, Any]) -> dict[str, Any]:
    from nexora.advanced_computing.photonics import simulate_mach_zehnder
    return simulate_mach_zehnder(float(data["phase_a_rad"]),
                                 float(data["phase_b_rad"]),
                                 float(data.get("input_power_mw", 1)))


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

tool_registry.register("eeg_bandpower", _eeg_bandpower)
tool_registry.register("spatial_transform", _spatial_transform)
tool_registry.register("iot_telemetry_validation", _iot_telemetry)
tool_registry.register("lif_neuron_simulation", _lif_neuron)

tool_registry.register("static_code_audit", _static_code_audit)

tool_registry.register("photonic_mzi", _photonic_mzi)


def _research_publication_search(data: dict[str, Any]) -> dict[str, Any]:
    """Search public publication metadata; returned abstracts are untrusted source data."""
    from nexora.research.connectors import search_publications
    if not isinstance(data, dict) or set(data) - {"provider", "query", "limit"}:
        raise ValueError("research search accepts only provider, query and limit")
    provider = data.get("provider")
    query = data.get("query")
    limit = data.get("limit", 5)
    if provider not in {"crossref", "arxiv"}:
        raise ValueError("provider must be crossref or arxiv")
    if not isinstance(query, str) or not 3 <= len(query.strip()) <= 300:
        raise ValueError("query must contain 3 to 300 characters")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5:
        raise ValueError("limit must be between 1 and 5")
    return search_publications(provider, query, limit)


tool_registry.register("research_publication_search", _research_publication_search)
