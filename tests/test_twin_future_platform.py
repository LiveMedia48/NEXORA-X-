from fastapi.testclient import TestClient

from nexora.main import app
from nexora.digital_twin.platform import (
    compare_scenarios, get_twin, ingest_telemetry, replay_twin,
    run_scenario, sync_twin, twin_history,
)
from nexora.future_intelligence.pipeline import (
    assess_maturity, create_evidence, dynamic_roadmap, record_discovery, review_evidence,
)

client = TestClient(app)


def test_twin_optimistic_sync_history_and_replay():
    twin_id = "test-twin-platform"
    first = sync_twin(twin_id, {"temperature": 24}, expected_version=0)
    assert first["version"] == 1
    second = sync_twin(twin_id, {"temperature": 25}, expected_version=1)
    assert second["version"] == 2
    assert replay_twin(twin_id, 1)["state"]["temperature"] == 24
    assert len(twin_history(twin_id)) == 2
    import pytest
    with pytest.raises(RuntimeError):
        sync_twin(twin_id, {"temperature": 30}, expected_version=1)


def test_telemetry_is_ingest_only():
    event = ingest_telemetry("telemetry-test", "sensor-1", {"temperature": 23.5})
    assert event["ingest_only"] is True
    assert event["hardware_write"] is False


def test_scenario_run_and_comparison_are_simulation_only():
    a = run_scenario("energy-test", "energy_balance",
                     {"generation_kw": 12, "demand_kw": 10, "storage_kwh": 1, "duration_hours": 1})
    b = run_scenario("energy-test", "energy_balance",
                     {"generation_kw": 14, "demand_kw": 10, "storage_kwh": 1, "duration_hours": 1})
    comparison = compare_scenarios(a["run_id"], b["run_id"])
    assert comparison["numeric_output_deltas_right_minus_left"]["surplus_kw"] == 2
    assert b["hardware_write"] is False


def test_evidence_provenance_and_human_verification():
    evidence = create_evidence("https://example.org/paper", "Paper", "Example", "paper",
                               "sample text")
    assert evidence["source_verified"] is False
    reviewed = review_evidence(evidence["id"], "reviewer", "verified", "Checked publisher record")
    assert reviewed["source_verified"] is True


def test_evidence_hash_mismatch_is_not_verified():
    item = create_evidence("https://example.org/data", "Dataset", "Publisher", "dataset",
                           "abc", "0" * 64)
    assert item["fingerprint_match"] is False
    assert item["source_verified"] is False


def test_maturity_and_dynamic_roadmap_are_evidence_aware():
    result = assess_maturity("missing-evidence-tech", "research")
    assert result["gate"] == "insufficient_verified_evidence"
    roadmap = dynamic_roadmap([{"domain": "quantum", "stage": "validated"}])
    assert roadmap["priority_order"] == ["quantum"]


def test_discovery_records_are_unverified_by_default():
    item = record_discovery("curated-feed", "solid state battery", [{"title": "Study"}])
    assert item["status"] == "discovered_unverified"


def test_digital_twin_api_and_simulation_api():
    twin_id = "api-twin-smoke"
    response = client.put(f"/api/v1/digital-twins/{twin_id}", json={
        "twin_id": twin_id, "state": {"rpm": 1200}, "expected_version": 0,
    })
    assert response.status_code == 200
    assert response.json()["version"] == 1
    telemetry = client.post("/api/v1/digital-twins/telemetry", json={
        "twin_id": twin_id, "source_id": "meter-1", "metrics": {"rpm": 1201},
    })
    assert telemetry.status_code == 202
    run = client.post("/api/v1/simulation/scenarios/run", json={
        "scenario_id": "api-energy", "kind": "energy_balance",
        "inputs": {"generation_kw": 10, "demand_kw": 8},
    })
    assert run.status_code == 201
    assert run.json()["hardware_write"] is False
