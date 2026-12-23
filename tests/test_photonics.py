import math

from fastapi.testclient import TestClient

from nexora.main import app
from nexora.advanced_computing.photonics import simulate_mach_zehnder

client = TestClient(app)


def test_mach_zehnder_balanced_outputs_at_zero_phase_difference():
    result = simulate_mach_zehnder(0, 0, 2.0)
    assert result["output_a_power_mw"] == 0
    assert result["output_b_power_mw"] == 2
    assert result["power_conservation_error_mw"] == 0


def test_mach_zehnder_swaps_output_at_pi_phase_difference():
    result = simulate_mach_zehnder(math.pi, 0, 1.0)
    assert abs(result["output_a_power_mw"] - 1.0) < 1e-12
    assert abs(result["output_b_power_mw"]) < 1e-12


def test_mach_zehnder_api():
    response = client.post("/api/v1/advanced-computing/photonic-mzi", json={
        "phase_a_rad": 0, "phase_b_rad": 0, "input_power_mw": 1
    })
    assert response.status_code == 200
    assert response.json()["total_output_power_mw"] == 1
