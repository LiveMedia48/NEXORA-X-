from fastapi.testclient import TestClient

from nexora.main import app
from nexora.future_intelligence.horizon import (
    HORIZON_WINDOWS,
    TECHNOLOGY_CATALOG,
    get_technology_concept,
    list_horizon_windows,
    list_technology_concepts,
)

client = TestClient(app)


def test_horizon_windows_cover_2026_through_2076_without_gaps():
    windows = list_horizon_windows()
    assert windows[0]["start_year"] == 2026
    assert windows[-1]["end_year"] == 2076
    assert all(
        current["end_year"] + 1 == following["start_year"]
        for current, following in zip(windows, windows[1:])
    )


def test_catalog_has_unique_ids_and_unknown_future_extension_point():
    ids = [item.id for item in TECHNOLOGY_CATALOG]
    assert len(ids) == len(set(ids))
    unknown = get_technology_concept("unknown-future-paradigms")
    assert unknown is not None
    assert unknown["maturity"] == "unknown"
    assert "plugin-manifest" in unknown["integration_surfaces"]


def test_catalog_filters_by_domain_and_maturity():
    quantum = list_technology_concepts(domain="computing")
    assert quantum
    assert all(item["domain"] == "computing" for item in quantum)
    research = list_technology_concepts(maturity="research")
    assert research
    assert all(item["maturity"] == "research" for item in research)


def test_catalog_rejects_unknown_maturity():
    import pytest

    with pytest.raises(ValueError):
        list_technology_concepts(maturity="production-ready-maybe")


def test_horizon_and_catalog_api_endpoints():
    horizon = client.get("/api/v1/future/horizon")
    assert horizon.status_code == 200
    assert horizon.json()["end_year"] == 2076
    assert horizon.json()["unknown_future_technology_supported"] is True

    catalog = client.get("/api/v1/future/catalog?domain=neurotechnology")
    assert catalog.status_code == 200
    assert catalog.json()["count"] >= 1
    assert all(item["domain"] == "neurotechnology" for item in catalog.json()["items"])

    detail = client.get("/api/v1/future/catalog/quantum-computing")
    assert detail.status_code == 200
    assert detail.json()["id"] == "quantum-computing"

    missing = client.get("/api/v1/future/catalog/not-a-real-technology")
    assert missing.status_code == 404
