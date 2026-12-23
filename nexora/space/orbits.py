"""Two-body circular-orbit estimates around Earth."""
from __future__ import annotations
import math

EARTH_MU_M3_S2 = 3.986004418e14
EARTH_MEAN_RADIUS_M = 6_371_000.0


def circular_orbit(altitude_km: float) -> dict[str, float | str]:
    altitude = float(altitude_km)
    if not math.isfinite(altitude) or not 100 <= altitude <= 100_000:
        raise ValueError("altitude_km must be between 100 and 100000")
    radius = EARTH_MEAN_RADIUS_M + altitude * 1000
    velocity = math.sqrt(EARTH_MU_M3_S2 / radius)
    period = 2 * math.pi * math.sqrt(radius**3 / EARTH_MU_M3_S2)
    return {
        "altitude_km": altitude,
        "orbital_radius_km": radius / 1000,
        "circular_velocity_km_s": velocity / 1000,
        "orbital_period_minutes": period / 60,
        "model": "ideal two-body circular orbit; excludes atmosphere, oblateness and perturbations",
    }
