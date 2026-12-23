"""Safe software-only simulators for hardware-dependent research domains."""
from __future__ import annotations
from typing import Any

def simulate_robot_command(command: str, parameters: dict[str, Any] | None = None) -> dict[str, Any]:
    allowed = {"status", "move_demo", "stop"}
    if command not in allowed:
        raise ValueError(f"Unsupported simulated command: {command}")
    return {"mode": "simulation", "hardware_connected": False,
            "command": command, "parameters": parameters or {},
            "executed_on_physical_device": False}

def simulate_quantum_circuit(qubits: int, gates: list[str]) -> dict[str, Any]:
    if not 1 <= qubits <= 12:
        raise ValueError("qubits must be between 1 and 12 for this lightweight simulator")
    allowed = {"H", "X", "Y", "Z", "CNOT"}
    unknown = sorted(set(gates) - allowed)
    if unknown:
        raise ValueError(f"Unsupported gates: {', '.join(unknown)}")
    return {"mode": "educational-gate-sequence", "qubits": qubits,
            "gate_count": len(gates), "gates": gates,
            "statevector_calculated": False,
            "note": "This validates a gate sequence; it does not calculate quantum amplitudes."}
