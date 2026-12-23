"""3D rigid-transform utilities using XYZ Euler angles in degrees."""
from __future__ import annotations
import math
from typing import Any


def _finite_vector(values: list[float], length: int, label: str) -> list[float]:
    if len(values) != length:
        raise ValueError(f"{label} must contain exactly {length} values")
    result = [float(v) for v in values]
    if any(not math.isfinite(v) for v in result):
        raise ValueError(f"{label} values must be finite")
    return result


def compose_transform(translation: list[float], rotation_deg: list[float]) -> dict[str, Any]:
    x, y, z = _finite_vector(translation, 3, "translation")
    rx, ry, rz = [math.radians(v) for v in _finite_vector(rotation_deg, 3, "rotation_deg")]
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    # R = Rz * Ry * Rx
    matrix = [
        [cz*cy, cz*sy*sx-sz*cx, cz*sy*cx+sz*sx, x],
        [sz*cy, sz*sy*sx+cz*cx, sz*sy*cx-cz*sx, y],
        [-sy, cy*sx, cy*cx, z],
        [0.0, 0.0, 0.0, 1.0],
    ]
    return {"convention": "right-handed; Rz*Ry*Rx; translation in metres",
            "matrix_4x4": [[round(v, 12) for v in row] for row in matrix]}
