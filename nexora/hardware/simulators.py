"""Deterministic software simulators for robotics and small quantum circuits."""
from __future__ import annotations

import math
from typing import Any


def simulate_robot_command(command: str, parameters: dict[str, Any] | None = None) -> dict[str, Any]:
    params = parameters or {}
    allowed = {"status", "move_demo", "stop"}
    if command not in allowed:
        raise ValueError(f"Unsupported simulated command: {command}")
    if command == "move_demo":
        distance = float(params.get("distance_m", 0.5))
        heading = float(params.get("heading_deg", 0.0))
        speed = float(params.get("speed_m_s", 0.25))
        if not math.isfinite(distance) or not 0 <= distance <= 2:
            raise ValueError("distance_m must be between 0 and 2 metres")
        if not math.isfinite(heading) or not -180 <= heading <= 180:
            raise ValueError("heading_deg must be between -180 and 180")
        if not math.isfinite(speed) or not 0.01 <= speed <= 0.5:
            raise ValueError("speed_m_s must be between 0.01 and 0.5")
        radians = math.radians(heading)
        pose = {"x_m": round(distance * math.cos(radians), 6),
                "y_m": round(distance * math.sin(radians), 6),
                "heading_deg": heading}
        return {"mode": "simulation", "hardware_connected": False,
                "command": command, "parameters": {
                    "distance_m": distance, "heading_deg": heading, "speed_m_s": speed},
                "simulated_pose": pose,
                "estimated_duration_s": round(distance / speed, 3),
                "safety_limits": {"max_distance_m": 2, "max_speed_m_s": 0.5},
                "executed_on_physical_device": False}
    return {"mode": "simulation", "hardware_connected": False,
            "command": command, "parameters": params,
            "state": "idle" if command in {"status", "stop"} else "unknown",
            "executed_on_physical_device": False}


def _normalise_gate(gate: str | dict[str, Any], qubits: int) -> tuple[str, int, int | None]:
    if isinstance(gate, str):
        name = gate.upper()
        target = 0
        control = 0 if name == "CNOT" else None
        if name == "CNOT":
            target = 1
            control = 0
    elif isinstance(gate, dict):
        name = str(gate.get("name", "")).upper()
        target = int(gate.get("target", 0))
        control = int(gate["control"]) if "control" in gate else (0 if name == "CNOT" else None)
    else:
        raise ValueError("Each gate must be a gate name or gate object")
    if name not in {"H", "X", "Y", "Z", "CNOT"}:
        raise ValueError(f"Unsupported gate: {name}")
    if not 0 <= target < qubits:
        raise ValueError(f"Gate target {target} is outside the circuit")
    if name == "CNOT":
        if control is None or not 0 <= control < qubits or control == target:
            raise ValueError("CNOT requires distinct valid control and target qubits")
    elif control is not None:
        raise ValueError(f"{name} gate does not accept a control qubit")
    return name, target, control


def simulate_quantum_circuit(qubits: int, gates: list[str | dict[str, Any]]) -> dict[str, Any]:
    """Apply H/X/Y/Z/CNOT gates to |0...0> using a pure-Python statevector."""
    if not 1 <= qubits <= 12:
        raise ValueError("qubits must be between 1 and 12")
    if len(gates) > 256:
        raise ValueError("A circuit may contain at most 256 gates")
    state = [0j] * (1 << qubits)
    state[0] = 1 + 0j
    applied: list[dict[str, Any]] = []

    for raw_gate in gates:
        name, target, control = _normalise_gate(raw_gate, qubits)
        bit = 1 << target
        if name == "CNOT":
            assert control is not None
            control_bit = 1 << control
            for index in range(len(state)):
                if index & control_bit and not index & bit:
                    partner = index | bit
                    state[index], state[partner] = state[partner], state[index]
        elif name == "X":
            for index in range(len(state)):
                if not index & bit:
                    partner = index | bit
                    state[index], state[partner] = state[partner], state[index]
        elif name == "Y":
            for index in range(len(state)):
                if not index & bit:
                    partner = index | bit
                    zero, one = state[index], state[partner]
                    state[index], state[partner] = -1j * one, 1j * zero
        elif name == "Z":
            for index in range(len(state)):
                if index & bit:
                    state[index] = -state[index]
        elif name == "H":
            scale = 1 / math.sqrt(2)
            for index in range(len(state)):
                if not index & bit:
                    partner = index | bit
                    zero, one = state[index], state[partner]
                    state[index] = (zero + one) * scale
                    state[partner] = (zero - one) * scale
        applied.append({"name": name, "target": target, **({"control": control} if control is not None else {})})

    probabilities = {
        format(index, f"0{qubits}b"): round(abs(amplitude) ** 2, 12)
        for index, amplitude in enumerate(state) if abs(amplitude) > 1e-12
    }
    statevector = [
        {"basis": format(index, f"0{qubits}b"),
         "real": round(amplitude.real, 12), "imag": round(amplitude.imag, 12)}
        for index, amplitude in enumerate(state) if abs(amplitude) > 1e-12
    ]
    norm = sum(abs(amplitude) ** 2 for amplitude in state)
    return {"mode": "statevector-simulation", "qubits": qubits,
            "gate_count": len(applied), "gates": applied,
            "probabilities": probabilities, "statevector": statevector,
            "normalization": round(norm, 12),\n            "qubit_ordering": "qubit 0 is the least-significant bit in basis labels",
            "note": "Ideal noiseless statevector from |0...0>; not a physical quantum device."}
