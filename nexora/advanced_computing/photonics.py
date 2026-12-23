"""Ideal two-port Mach-Zehnder interferometer simulation."""
from __future__ import annotations
import math


def simulate_mach_zehnder(phase_a_rad: float, phase_b_rad: float,
                          input_power_mw: float = 1.0) -> dict[str, float | str]:
    phase_a = float(phase_a_rad)
    phase_b = float(phase_b_rad)
    power = float(input_power_mw)
    if any(not math.isfinite(value) for value in (phase_a, phase_b, power)):
        raise ValueError("Phases and input power must be finite")
    if not 0 <= power <= 1000:
        raise ValueError("input_power_mw must be between 0 and 1000")
    difference = phase_a - phase_b
    output_a = power * (1 - math.cos(difference)) / 2
    output_b = power * (1 + math.cos(difference)) / 2
    return {
        "model": "ideal-balanced-mach-zehnder",
        "phase_difference_rad": difference,
        "output_a_power_mw": output_a,
        "output_b_power_mw": output_b,
        "total_output_power_mw": output_a + output_b,
        "input_power_mw": power,
        "power_conservation_error_mw": abs(power - output_a - output_b),
        "scope": "Ideal lossless 50:50 couplers; excludes optical loss, dispersion and detector noise.",
    }
