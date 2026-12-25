"""Workspace-scoped digital twin, simulation and future evidence APIs."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

from nexora.api.routes import APIInput
from nexora.digital_twin import platform as twin_platform
from nexora.future_intelligence import pipeline
from nexora.api.future import _latest

router = APIRouter(tags=["digital-twin-simulation-future"])


class TwinSyncInput(APIInput):
    twin_id: str = Field(min_length=1, max_length=120)
    state: dict[str, Any]
    expected_version: int | None = Field(default=None, ge=0)


class TelemetryInput(APIInput):
    twin_id: str = Field(min_length=1, max_length=120)
    source_id: str = Field(min_length=1, max_length=120)
    metrics: dict[str, float] = Field(min_length=1, max_length=128)
    observed_at: str | None = None


class ScenarioInput(APIInput):
    scenario_id: str = Field(min_length=1, max_length=120)
    kind: str
    inputs: dict[str, Any]


class EvidenceInput(APIInput):
    source_url: str = Field(min_length=1, max_length=2000)
    title: str = Field(min_length=1, max_length=300)
    publisher: str = Field(min_length=1, max_length=160)
    evidence_type: str
    content: str = Field(default="", max_length=20000)
    claimed_sha256: str | None = Field(default=None, max_length=64)
    technology_id: str | None = Field(default=None, max_length=120)


class EvidenceReviewInput(APIInput):
    decision: str
    note: str = Field(min_length=5, max_length=1000)


class DiscoveryInput(APIInput):
    provider: str = Field(min_length=1, max_length=100)
    query: str = Field(min_length=1, max_length=500)
    results: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


@router.get("/api/v1/digital-twins/{twin_id}")
def read_twin(twin_id: str) -> dict[str, Any]:
    item = twin_platform.get_twin(twin_id)
    if item is None:
        raise HTTPException(404, "Digital twin not found")
    return item


@router.put("/api/v1/digital-twins/{twin_id}")
def synchronize_twin(twin_id: str, payload: TwinSyncInput, request: Request) -> dict[str, Any]:
    if payload.twin_id != twin_id:
        raise HTTPException(422, "path twin_id must match payload twin_id")
    principal = getattr(request.state, "principal", {})
    try:
        return twin_platform.sync_twin(twin_id, payload.state, payload.expected_version,
                                       str(principal.get("email", "unknown")))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/v1/digital-twins/{twin_id}/history")
def read_twin_history(twin_id: str, after_version: int = Query(0, ge=0),
                      limit: int = Query(100, ge=1, le=1000)) -> dict[str, Any]:
    return {"items": twin_platform.twin_history(twin_id, after_version, limit)}


@router.get("/api/v1/digital-twins/{twin_id}/replay")
def replay_twin(twin_id: str, version: int | None = Query(default=None, ge=1)) -> dict[str, Any]:
    item = twin_platform.replay_twin(twin_id, version)
    if item is None:
        raise HTTPException(404, "No twin history available")
    return item


@router.post("/api/v1/digital-twins/telemetry", status_code=202)
def telemetry_ingest(payload: TelemetryInput) -> dict[str, Any]:
    try:
        return twin_platform.ingest_telemetry(payload.twin_id, payload.source_id,
                                               payload.metrics, payload.observed_at)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/v1/simulation/scenarios/run", status_code=201)
def execute_scenario(payload: ScenarioInput) -> dict[str, Any]:
    try:
        return twin_platform.run_scenario(payload.scenario_id, payload.kind, payload.inputs)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/v1/simulation/scenarios/{scenario_id}/runs")
def list_scenario_runs(scenario_id: str, limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    return {"items": twin_platform.scenario_runs(scenario_id, limit)}


@router.get("/api/v1/simulation/compare")
def compare_scenario_runs(left_run_id: str, right_run_id: str) -> dict[str, Any]:
    try:
        return twin_platform.compare_scenarios(left_run_id, right_run_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/v1/future/evidence", status_code=201)
def register_evidence(payload: EvidenceInput) -> dict[str, Any]:
    try:
        return pipeline.create_evidence(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/v1/future/evidence")
def evidence_list(technology_id: str | None = None,
                  limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    return {"items": pipeline.list_evidence(technology_id, limit)}


@router.post("/api/v1/future/evidence/{evidence_id}/review")
def evidence_review(evidence_id: str, payload: EvidenceReviewInput, request: Request) -> dict[str, Any]:
    principal = getattr(request.state, "principal", {})
    if principal.get("role") != "admin":
        raise HTTPException(403, "admin role required for source verification")
    try:
        return pipeline.review_evidence(evidence_id, str(principal.get("email", "unknown")),
                                        payload.decision, payload.note)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/v1/future/technologies/{technology_id}/maturity-assessment")
def maturity_assessment(technology_id: str) -> dict[str, Any]:
    record = _latest("technology").get(technology_id)
    if record is None:
        raise HTTPException(404, "Technology record not found")
    return pipeline.assess_maturity(technology_id, record["maturity"])


@router.post("/api/v1/future/discovery", status_code=202)
def submit_discovery(payload: DiscoveryInput) -> dict[str, Any]:
    try:
        return pipeline.record_discovery(payload.provider, payload.query, payload.results)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/v1/future/roadmap/live")
def live_roadmap() -> dict[str, Any]:
    return pipeline.dynamic_roadmap(list(_latest("technology").values()))
