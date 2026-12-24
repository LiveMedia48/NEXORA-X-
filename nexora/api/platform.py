"""REST API for explicit memory and governed technology evolution."""
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from nexora.evolution.governance import create_candidate, get_candidate, list_candidates, transition_candidate
from nexora.knowledge.memory import list_memories, recall, remember
router = APIRouter(prefix="/api/v1/platform", tags=["platform"])
class MemoryInput(BaseModel):
    title: str = Field(default="Memory", min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    metadata: dict[str, object] = Field(default_factory=dict)
class CandidateInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=4000)
    maturity: str = Field(pattern="^(available|emerging|research|speculative)$")
    evidence: list[str] = Field(default_factory=list, max_length=30)
    risk_assessment: str = Field(default="", max_length=4000)
class TransitionInput(BaseModel):
    target: str = Field(min_length=1, max_length=24)
    reason: str = Field(min_length=5, max_length=500)
    evidence: list[str] = Field(default_factory=list, max_length=30)
def _principal(request: Request) -> dict: return getattr(request.state, "principal", {})
@router.post("/memory", status_code=201)
def create_memory(payload: MemoryInput, request: Request) -> dict:
    principal = _principal(request)
    try: return remember(payload.content, owner_id=str(principal.get("user_id", "")), title=payload.title, metadata=payload.metadata)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
@router.get("/memory")
def get_memories(request: Request, limit: int = Query(default=50, ge=1, le=100)) -> dict:
    items = list_memories(owner_id=str(_principal(request).get("user_id", "")), limit=limit)
    return {"count": len(items), "items": items}
@router.get("/memory/recall")
def recall_memories(request: Request, q: str = Query(min_length=1, max_length=1000), limit: int = Query(default=10, ge=1, le=50)) -> dict:
    items = recall(q, owner_id=str(_principal(request).get("user_id", "")), limit=limit)
    return {"count": len(items), "items": items, "retrieval": "lexical_ranked_with_source_provenance"}
@router.post("/evolution/candidates", status_code=201)
def submit_candidate(payload: CandidateInput, request: Request) -> dict:
    principal = _principal(request)
    try: return create_candidate(payload.name, payload.description, payload.maturity, str(principal.get("user_id", "")), payload.evidence, payload.risk_assessment)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
@router.get("/evolution/candidates")
def candidates(limit: int = Query(default=100, ge=1, le=200)) -> dict:
    items = list_candidates(limit)
    return {"count": len(items), "items": items}
@router.get("/evolution/candidates/{candidate_id}")
def candidate(candidate_id: str) -> dict:
    item = get_candidate(candidate_id)
    if item is None: raise HTTPException(status_code=404, detail="candidate not found")
    return item
@router.post("/evolution/candidates/{candidate_id}/transition")
def move_candidate(candidate_id: str, payload: TransitionInput, request: Request) -> dict:
    principal = _principal(request)
    try: return transition_candidate(candidate_id, payload.target, str(principal.get("user_id", "")), payload.reason, payload.evidence, approver_role=str(principal.get("role", "viewer")))
    except KeyError as exc: raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc: raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
