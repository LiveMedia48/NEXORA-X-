from fastapi.testclient import TestClient

from nexora.main import app
from nexora.biotech.sequences import analyze_dna_sequence
from nexora.edge_iot.telemetry import validate_telemetry
from nexora.spatial.transforms import compose_transform
from nexora.space.orbits import circular_orbit
from nexora.advanced_computing.neuromorphic import simulate_lif_neuron
from nexora.materials.xrd import bragg_d_spacing

client = TestClient(app)


def test_dna_sequence_analysis():
    result = analyze_dna_sequence("ACGTN")
    assert result["length"] == 5
    assert result["gc_content_percent"] == 50.0
    assert result["reverse_complement"] == "NACGT"


def test_dna_rejects_invalid_alphabet():
    import pytest
    with pytest.raises(ValueError):
        analyze_dna_sequence("ACGTXYZ")


def test_iot_telemetry_validation():
    result = validate_telemetry("sensor-1", "2026-12-23T10:00:00Z", {"temperature_c": 22.5})
    assert result["validated"] is True
    assert result["metric_count"] == 1


def test_spatial_transform_identity_rotation():
    result = compose_transform([1, 2, 3], [0, 0, 0])
    assert result["matrix_4x4"][0] == [1.0, 0.0, 0.0, 1.0]
    assert result["matrix_4x4"][3] == [0.0, 0.0, 0.0, 1.0]


def test_circular_orbit_calculation():
    result = circular_orbit(400)
    assert 90 < result["orbital_period_minutes"] < 95
    assert result["circular_velocity_km_s"] > 7


def test_lif_neuron_emits_spikes():
    result = simulate_lif_neuron([30, 30, 30], threshold_mv=1.0)
    assert result["spike_indices"] == [0, 1, 2]


def test_bragg_d_spacing():
    result = bragg_d_spacing(1.5406, 60)
    assert 1.5 < result["d_spacing_angstrom"] < 1.6


def test_domain_research_api_endpoints():
    assert client.post("/api/v1/biotech/dna/analyze", json={"sequence": "ACGT"}).status_code == 200
    assert client.post("/api/v1/edge-iot/telemetry/validate", json={
        "device_id": "sensor", "timestamp": "2026-12-23T10:00:00Z",
        "metrics": {"temp": 24.0}
    }).status_code == 200
    assert client.post("/api/v1/spatial/transforms/compose", json={
        "translation": [0, 0, 0], "rotation_deg": [0, 0, 0]
    }).status_code == 200
    assert client.post("/api/v1/space/orbits/circular", json={"altitude_km": 400}).status_code == 200
    assert client.post("/api/v1/advanced-computing/lif-neuron", json={
        "currents": [20, 20]
    }).status_code == 200
    assert client.post("/api/v1/materials/xrd/d-spacing", json={
        "wavelength_angstrom": 1.5406, "two_theta_deg": 60
    }).status_code == 200


def test_iot_telemetry_rejects_naive_timestamp():
    import pytest
    with pytest.raises(ValueError):
        validate_telemetry("sensor-1", "2026-12-23T10:00:00", {"temperature": 20})
