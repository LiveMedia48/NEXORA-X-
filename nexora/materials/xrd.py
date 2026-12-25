"""Bragg-law X-ray diffraction d-spacing calculator."""
from __future__ import annotations
import math


def bragg_d_spacing(wavelength_angstrom: float, two_theta_deg: float,
                    order: int = 1) -> dict[str, float | int | str]:
    wavelength = float(wavelength_angstrom)
    angle = float(two_theta_deg)
    if not math.isfinite(wavelength) or wavelength <= 0:
        raise ValueError("wavelength_angstrom must be finite and positive")
    if not math.isfinite(angle) or not 0 < angle < 180:
        raise ValueError("two_theta_deg must be between 0 and 180 degrees")
    if not 1 <= int(order) <= 10:
        raise ValueError("order must be between 1 and 10")
    theta = math.radians(angle / 2)
    spacing = int(order) * wavelength / (2 * math.sin(theta))
    return {"wavelength_angstrom": wavelength, "two_theta_deg": angle,
            "order": int(order), "d_spacing_angstrom": spacing,
            "model": "Bragg's law; assumes monochromatic wavelength and ideal diffraction geometry."}
