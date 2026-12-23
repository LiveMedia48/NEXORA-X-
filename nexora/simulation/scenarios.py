"""Deterministic toy simulation scenarios for testing and education."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SimulationResult:
    scenario: str
    inputs: dict[str, float]
    outputs: dict[str, float]
    disclaimer: str = "Simplified educational model; not validated for real-world control."


def simulate_energy_balance(generation_kw: float, demand_kw: float,
                            storage_kwh: float = 0.0, duration_hours: float = 1.0) -> SimulationResult:
    values = (generation_kw, demand_kw, storage_kwh, duration_hours)
    if any(v < 0 for v in values):
        raise ValueError("Simulation inputs must be non-negative.")
    surplus_kw = generation_kw - demand_kw
    energy_delta = surplus_kw * duration_hours
    storage_after = max(0.0, storage_kwh + energy_delta)
    unserved_kwh = max(0.0, -energy_delta - storage_kwh)
    return SimulationResult(
        scenario="basic_energy_balance",
        inputs={"generation_kw": generation_kw, "demand_kw": demand_kw,
                "storage_kwh": storage_kwh, "duration_hours": duration_hours},
        outputs={"surplus_kw": surplus_kw, "storage_after_kwh": storage_after,
                 "unserved_energy_kwh": unserved_kwh},
    )
