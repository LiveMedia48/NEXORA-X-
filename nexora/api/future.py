"""Tenant-scoped future-technology and patent-intelligence API.

Records are appended to the existing workspace research-note store. Each update
is an immutable event; the latest record is reconstructed by entity ID.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

from nexora.api.routes import APIInput
from nexora.future_intelligence.horizon import (
    get_technology_concept, list_horizon_windows, list_technology_concepts,
)
from nexora.future_intelligence.engine import (
    assess_patent, create_patent_record, create_technology_record,
    transition_technology,
)
from nexora.storage.sqlite import store

router = APIRouter(prefix="/api/v1/future", tags=["future-technology"])
_EVENT_TAG = "nexora-future-v1"


def _events(kind: str) -> list[dict[str, Any]]:
    rows = store.list_notes("Future intelligence:")
    output = []
    for row in rows:
        tags = row.get("tags", [])
        if _EVENT_TAG not in tags or f"kind:{kind}" not in tags:
            continue
        try:
            item = json.loads(row["body"])
        except (KeyError, TypeError, json.JSONDecodeError):
            continue
        if isinstance(item, dict):
            output.append(item)
    return output


def _latest(kind: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for item in _events(kind):
        entity_id = item.get("id")
        if isinstance(entity_id, str):
            # list_notes is newest-first; preserve the first (latest) event.
            result.setdefault(entity_id, item)
    return result


def _append(kind: str, item: dict[str, Any]) -> None:
    store.create_note(
        title=f"Future intelligence: {kind}:{item['id']}",
        body=json.dumps(item, ensure_ascii=False, separators=(",", ":")),
        tags=[_EVENT_TAG, f"kind:{kind}", f"id:{item['id']}"],
        created_at=item.get("updated_at") or item["created_at"],
    )


class TechnologyInput(APIInput):
    name: str = Field(min_length=1, max_length=160)
    domain: str = Field(min_length=1, max_length=80)
    maturity: str
    description: str = Field(min_length=1, max_length=4000)
    source_url: str = Field(min_length=1, max_length=2000)
    evidence: list[str] = Field(default_factory=list, max_length=30)


class TechnologyTransitionInput(APIInput):
    target: str
    evidence: list[str] = Field(default_factory=list, max_length=30)
    approval_reference: str | None = Field(default=None, max_length=200)


class PatentInput(APIInput):
    title: str = Field(min_length=1, max_length=300)
    jurisdiction: str = Field(min_length=2, max_length=2)
    filing_date: str
    status: str = "unknown"
    owner: str = Field(min_length=1, max_length=200)
    source_url: str = Field(min_length=1, max_length=2000)
    application_number: str | None = Field(default=None, max_length=100)
    publication_number: str | None = Field(default=None, max_length=100)
    grant_number: str | None = Field(default=None, max_length=100)
    priority_date: str | None = None
    license_status: str = "unknown"


@router.get("/horizon")
def future_technology_horizon() -> dict[str, Any]:
    """Return review windows spanning 2026-2076; windows are not predictions."""
    return {
        "start_year": 2026,
        "end_year": 2076,
        "planning_note": (
            "These are adaptive review windows, not promised invention or deployment dates. "
            "Reassess maturity, evidence, safety, standards and feasibility continuously."
        ),
        "windows": list_horizon_windows(),
        "unknown_future_technology_supported": True,
    }


@router.get("/catalog")
def future_technology_catalog(
    domain: str | None = Query(default=None, max_length=80),
    maturity: str | None = Query(default=None, max_length=20),
    review_window: str | None = Query(default=None, max_length=11),
) -> dict[str, Any]:
    """List known and speculative technology areas with integration surfaces."""
    try:
        items = list_technology_concepts(domain, maturity, review_window)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "count": len(items),
        "items": items,
        "note": "Catalog entries are research-planning concepts, not claims of availability.",
    }


@router.get("/catalog/{technology_id}")
def future_technology_catalog_item(technology_id: str) -> dict[str, Any]:
    """Return one technology concept by stable catalogue ID."""
    item = get_technology_concept(technology_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Technology concept not found")
    return item


@router.get("/roadmap")
def future_roadmap() -> dict[str, Any]:
    """Return a horizon-based roadmap with explicit uncertainty labels."""
    phases = [
        {"period": "2026-2031", "focus": ["secure modular platform", "AI provider independence", "research evidence pipeline", "generic hardware adapters"], "confidence": "implementation priorities"},
        {"period": "2031-2036", "focus": ["advanced agent coordination", "robotics and physical AI adapters", "quantum provider integration", "biotech and laboratory connectors"], "confidence": "conditional on technology readiness"},
        {"period": "2036-2041", "focus": ["neural interface adapters", "neuromorphic and photonic systems", "autonomous scientific workflows", "large-scale digital twins"], "confidence": "research-dependent"},
        {"period": "2041-2046", "focus": ["advanced energy systems", "space infrastructure interfaces", "molecular and advanced materials tooling"], "confidence": "speculative; validate against evidence"},
        {"period": "2046-2051", "focus": ["adopt validated future technologies", "replace obsolete providers and protocols", "preserve backward compatibility"], "confidence": "adaptive horizon, not a prediction"},
    ]
    return {"horizon": "2026-2051 and extensible beyond", "principle": "adopt only validated technologies through versioned, permissioned adapters", "phases": phases}


@router.get("/technologies")
def list_future_technologies(
    stage: str | None = Query(default=None, max_length=30),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    items = list(_latest("technology").values())
    if stage:
        items = [item for item in items if item.get("stage") == stage]
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return {"count": len(items[:limit]), "items": items[:limit]}


@router.post("/technologies", status_code=201)
def register_future_technology(payload: TechnologyInput) -> dict[str, Any]:
    try:
        item = create_technology_record(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _append("technology", item)
    return item


@router.post("/technologies/{technology_id}/transition")
def transition_future_technology(
    technology_id: str, payload: TechnologyTransitionInput, request: Request,
) -> dict[str, Any]:
    current = _latest("technology").get(technology_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Technology record not found")
    principal = getattr(request.state, "principal", {})
    actor = str(principal.get("email", "unknown"))
    if payload.target in {"approved", "integrated"} and principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required for approval and integration")
    try:
        updated = transition_technology(
            current, payload.target, actor, payload.evidence,
            payload.approval_reference,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _append("technology", updated)
    return updated


@router.get("/patents")
def list_patents(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    items = list(_latest("patent").values())
    items.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return {"count": len(items[:limit]), "items": items[:limit]}


@router.post("/patents", status_code=201)
def register_patent(payload: PatentInput) -> dict[str, Any]:
    try:
        item = create_patent_record(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _append("patent", item)
    return item


@router.get("/patents/{patent_id}/assessment")
def patent_assessment(patent_id: str) -> dict[str, Any]:
    record = _latest("patent").get(patent_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Patent record not found")
    return assess_patent(record)
