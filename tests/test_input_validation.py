import json

import pytest
from fastapi.testclient import TestClient

from nexora.main import app

client = TestClient(app)


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        (
            "/api/v1/simulations/energy-balance",
            {"generation_kw": float("nan"), "demand_kw": 1},
        ),
        (
            "/api/v1/spatial/transforms/compose",
            {"translation": [0, float("inf"), 0], "rotation_deg": [0, 0, 0]},
        ),
        (
            "/api/v1/advanced-computing/photonic-mzi",
            {"phase_a_rad": float("-inf"), "phase_b_rad": 0},
        ),
        (
            "/api/v1/agents/tasks",
            {"tool_name": "read_capabilities", "input_data": {"nested": [float("nan")]}},
        ),
        (
            "/api/v1/digital-twins/state",
            {"twin_id": "test", "state": {"nested": {"value": float("inf")}}},
        ),
        (
            "/api/v1/bci/eeg/bandpower",
            {"samples": [0.0] * 31 + [float("nan")], "sampling_rate_hz": 256},
        ),
    ],
)
def test_api_rejects_non_finite_numeric_values(path, payload):
    response = client.post(
        path,
        content=json.dumps(payload, allow_nan=True),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    # Validation responses must remain JSON-serializable even when the rejected input
    # contained NaN or Infinity (the raw invalid value must not be echoed back).
    assert response.json()["detail"]
