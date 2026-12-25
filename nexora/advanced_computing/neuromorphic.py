"""Leaky integrate-and-fire neuron simulation."""
from __future__ import annotations
import math


def simulate_lif_neuron(currents: list[float], dt_ms: float = 1.0,
                        tau_ms: float = 20.0, resistance_mohm: float = 1.0,
                        threshold_mv: float = 1.0, reset_mv: float = 0.0) -> dict[str, object]:
    if not 1 <= len(currents) <= 10_000:
        raise ValueError("currents must contain 1 to 10000 samples")
    params = [float(dt_ms), float(tau_ms), float(resistance_mohm),
              float(threshold_mv), float(reset_mv)]
    if any(not math.isfinite(x) for x in params) or dt_ms <= 0 or tau_ms <= 0 or resistance_mohm <= 0 or dt_ms > tau_ms:
        raise ValueError("time constants and resistance must be finite and positive, with dt_ms <= tau_ms")
    values = [float(x) for x in currents]
    if any(not math.isfinite(x) for x in values):
        raise ValueError("current samples must be finite")
    voltage = reset_mv
    trace: list[float] = []
    spikes: list[int] = []
    for index, current in enumerate(values):
        voltage += (-(voltage - reset_mv) + resistance_mohm * current) * (dt_ms / tau_ms)
        if voltage >= threshold_mv:
            spikes.append(index)
            voltage = reset_mv
        trace.append(round(voltage, 8))
    return {"model": "leaky-integrate-and-fire", "sample_count": len(values),
            "spike_indices": spikes, "voltage_trace_mv": trace,
            "scope": "Idealized educational neuron model; not a biological neuron."}
