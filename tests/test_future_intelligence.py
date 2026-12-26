from fastapi.testclient import TestClient

from nexora.main import app
from nexora.future_intelligence.engine import (
    assess_patent, create_patent_record, create_technology_record,
    transition_technology,
)

client = TestClient(app)


def _technology():
    return create_technology_record(
        "Photonic accelerator", "advanced-computing", "research",
        "Research-stage optical compute architecture.",
        "https://example.org/paper", ["paper:doi:10.0000/example"],
    )


def test_technology_lifecycle_requires_evidence_and_approval():
    item = _technology()
    item = transition_technology(item, "analyzed", "reviewer")
    import pytest
    with pytest.raises(ValueError):
        transition_technology(item, "validated", "reviewer")
    item = transition_technology(item, "validated", "reviewer", ["review:1"])
    item = transition_technology(item, "simulated", "reviewer", ["simulation:run-1"])
    with pytest.raises(ValueError):
        transition_technology(item, "approved", "reviewer")
    item = transition_technology(item, "approved", "admin", approval_reference="change:42")
    item = transition_technology(item, "integrated", "admin", approval_reference="release:1")
    assert item["stage"] == "integrated"


def test_technology_lifecycle_rejects_skipped_stage():
    import pytest
    with pytest.raises(ValueError):
        transition_technology(_technology(), "integrated", "admin", approval_reference="release:1")


def test_patent_metadata_and_cautious_assessment():
    patent = create_patent_record(
        "Example invention", "IN", "2020-02-29", "granted", "Example Labs",
        "https://example.org/patent", grant_number="IN12345",
    )
    assert patent["estimated_expiry_date"] == "2040-02-29"
    assessment = assess_patent(patent)
    assert assessment["freedom_to_operate"] == "not_assessed"
    assert assessment["status_signal"] == "specialist_review_required"


def test_patent_rejects_http_source_and_invalid_jurisdiction():
    import pytest
    with pytest.raises(ValueError):
        create_patent_record("x", "IND", "2020-01-01", "unknown", "owner", "https://example.org")
    with pytest.raises(ValueError):
        create_patent_record("x", "IN", "2020-01-01", "unknown", "owner", "http://example.org")


def test_future_roadmap_endpoint():
    response = client.get("/api/v1/future/roadmap")
    assert response.status_code == 200
    assert response.json()["horizon"] == "2026-2051 and extensible beyond"


def test_future_technology_and_patent_api_round_trip():
    tech = client.post("/api/v1/future/technologies", json={
        "name": "Quantum sensor", "domain": "quantum", "maturity": "research",
        "description": "Test record", "source_url": "https://example.org/quantum",
        "evidence": ["paper:1"],
    })
    assert tech.status_code == 201
    technology_id = tech.json()["id"]
    transition = client.post(f"/api/v1/future/technologies/{technology_id}/transition", json={
        "target": "analyzed",
    })
    assert transition.status_code == 403
    assert transition.json()["reason"] == "privileged_operation_requires_approval"
    patent = client.post("/api/v1/future/patents", json={
        "title": "Test patent", "jurisdiction": "IN", "filing_date": "2022-01-01",
        "status": "published", "owner": "Example", "source_url": "https://example.org/patent",
    })
    assert patent.status_code == 201
    assessment = client.get(f"/api/v1/future/patents/{patent.json()['id']}/assessment")
    assert assessment.status_code == 200
    assert assessment.json()["freedom_to_operate"] == "not_assessed"
