"""Bounded continuous-time linear state-space simulation using explicit Euler integration.

This engine is deterministic and has no hardware side effects. It is a
numerical modelling primitive, not a certified control or safety simulator.
"""
from __future__ import annotations

import math
from typing import Any


def _matrix(value: Any, rows: int, cols: int, name: str) -> list[list[float]]:
    if not isinstance(value, list) or len(value) != rows:
        raise ValueError(f"{name} must have {rows} rows")
    result: list[list[float]] = []
    for row in value:
        if not isinstance(row, list) or len(row) != cols:
            raise ValueError(f"each {name} row must have {cols} columns")
        clean = []
        for item in row:
            if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
                raise ValueError(f"{name} values must be finite numbers")
            clean.append(float(item))
        result.append(clean)
    return result


def _vector(value: Any, size: int, name: str) -> list[float]:
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f"{name} must contain {size} values")
    result = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            raise ValueError(f"{name} values must be finite numbers")
        result.append(float(item))
    return result


def simulate_state_space(*, A: list[list[float]], B: list[list[float]],
                         C: list[list[float]], D: list[list[float]],
                         initial_state: list[float], input_vector: list[float],
                         dt: float, steps: int,
                         input_sequence: list[list[float]] | None = None) -> dict[str, Any]:
    """Simulate x_dot=A*x+B*u and y=C*x+D*u with explicit Euler integration."""
    n = len(initial_state) if isinstance(initial_state, list) else 0
    m = len(input_vector) if isinstance(input_vector, list) else 0
    p = len(C) if isinstance(C, list) else 0
    if not 1 <= n <= 32 or not 1 <= m <= 32 or not 1 <= p <= 32:
        raise ValueError("state, input and output dimensions must each be between 1 and 32")
    if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= 5000:
        raise ValueError("steps must be an integer between 1 and 5000")
    if isinstance(dt, bool) or not isinstance(dt, (int, float)) or not math.isfinite(dt) or not 0.0001 <= dt <= 10.0:
        raise ValueError("dt must be between 0.0001 and 10 seconds")
    state = _vector(initial_state, n, "initial_state")
    constant_input = _vector(input_vector, m, "input_vector")
    matrix_a = _matrix(A, n, n, "A")
    matrix_b = _matrix(B, n, m, "B")
    matrix_c = _matrix(C, p, n, "C")
    matrix_d = _matrix(D, p, m, "D")
    sequence = input_sequence
    if sequence is not None:
        if not isinstance(sequence, list) or len(sequence) not in {1, steps}:
            raise ValueError("input_sequence must contain one vector or exactly one vector per step")
        sequence = [_vector(item, m, f"input_sequence[{index}]")
                    for index, item in enumerate(sequence)]

    stride = max(1, math.ceil(steps / 2000))
    trace: list[dict[str, Any]] = []
    max_abs_state = max(abs(item) for item in state)
    for step in range(steps):
        current_input = sequence[step] if sequence and len(sequence) > 1 else (
            sequence[0] if sequence else constant_input
        )
        output = [
            sum(matrix_c[row][col] * state[col] for col in range(n))
            + sum(matrix_d[row][col] * current_input[col] for col in range(m))
            for row in range(p)
        ]
        if step % stride == 0 or step == steps - 1:
            trace.append({
                "step": step, "time_seconds": round(step * float(dt), 8),
                "state": list(state), "input": list(current_input), "output": output,
            })
        derivative = [
            sum(matrix_a[row][col] * state[col] for col in range(n))
            + sum(matrix_b[row][col] * current_input[col] for col in range(m))
            for row in range(n)
        ]
        state = [state[index] + derivative[index] * float(dt) for index in range(n)]
        if any(not math.isfinite(item) for item in state):
            raise ValueError(f"simulation became numerically unstable at step {step + 1}")
        max_abs_state = max(max_abs_state, *(abs(item) for item in state))

    return {
        "model": "continuous_linear_state_space",
        "method": "explicit_euler",
        "dimensions": {"states": n, "inputs": m, "outputs": p},
        "dt_seconds": float(dt), "steps": steps,
        "duration_seconds": steps * float(dt),
        "final_state": state,
        "max_absolute_state": max_abs_state,
        "trace_stride": stride, "trace": trace,
        "disclaimer": (
            "Numerical simulation only. Explicit Euler accuracy and stability depend on "
            "the model and time step. This result is not validated for real-world or "
            "safety-critical control and never sends commands to hardware."
        ),
    }
