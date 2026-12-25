"""REST API for explicit memory and governed technology evolution."""
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from nexora.evolution.governance import create_candidate, get_candidate, list_candidates, transition_candidate
from nexora.knowledge.memory import (apply_retention, delete_memory, list_memories, recall, recall_hybrid, remember, update_memory)
from nexora.knowledge.graph import create_entity, create_relation, delete_entity, delete_relation, get_subgraph, list_entities, list_relations, update_entity, update_relation
from nexora.knowledge.vector import add_document, delete_document, index_info, search as search_vectors
from nexora.ai.embeddings import embed_text
from nexora.research.evidence import assess_claim, create_claim, get_source, list_claims, list_sources, register_source
from nexora.research.connectors import search_publications
router = APIRouter(prefix="/api/v1/platform", tags=["platform"])
class MemoryInput(BaseModel):
    title: str = Field(default="Memory", min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    metadata: dict[str, object] = Field(default_factory=dict)
    vector: list[float] | None = Field(default=None, min_length=1, max_length=4096)
    provider: str | None = Field(default=None, pattern="^[a-z][a-z0-9_-]{1,63}$")
    model: str | None = Field(default=None, max_length=160)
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
    try:
        vector = payload.vector
        provider = None
        model = None
        if payload.provider:
            embedded = embed_text(payload.content, provider=payload.provider, model=payload.model)
            vector = embedded["vector"]
            provider = embedded["provider"]
            model = embedded["model"]
        return remember(payload.content, owner_id=str(principal.get("user_id", "")),
                        title=payload.title, metadata=payload.metadata, vector=vector,
                        embedding_provider=provider, embedding_model=model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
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

# Knowledge graph and vector retrieval are explicitly owner-scoped to the authenticated user.
class GraphEntityInput(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    entity_type: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=4000)
    metadata: dict[str, object] = Field(default_factory=dict)

class GraphRelationInput(BaseModel):
    subject_id: str = Field(min_length=1, max_length=120)
    predicate: str = Field(min_length=1, max_length=120)
    object_id: str = Field(min_length=1, max_length=120)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list, max_length=20)

class VectorDocumentInput(BaseModel):
    document_id: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=20000)
    vector: list[float] = Field(min_length=1, max_length=4096)
    index_name: str = Field(default="default", min_length=1, max_length=80)
    metadata: dict[str, object] = Field(default_factory=dict)

class VectorSearchInput(BaseModel):
    vector: list[float] = Field(min_length=1, max_length=4096)
    index_name: str = Field(default="default", min_length=1, max_length=80)
    limit: int = Field(default=10, ge=1, le=50)

@router.post("/knowledge-graph/entities", status_code=201)
def graph_create_entity(payload: GraphEntityInput, request: Request) -> dict:
    try:
        return create_entity(payload.name, payload.entity_type,
            owner_id=str(_principal(request).get("user_id", "")),
            description=payload.description, metadata=payload.metadata)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/knowledge-graph/entities")
def graph_list_entities(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict:
    items = list_entities(owner_id=str(_principal(request).get("user_id", "")), limit=limit)
    return {"count": len(items), "items": items}

@router.post("/knowledge-graph/relations", status_code=201)
def graph_create_relation(payload: GraphRelationInput, request: Request) -> dict:
    try:
        return create_relation(payload.subject_id, payload.predicate, payload.object_id,
            owner_id=str(_principal(request).get("user_id", "")),
            confidence=payload.confidence, evidence=payload.evidence)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/knowledge-graph/entities/{entity_id}/subgraph")
def graph_subgraph(entity_id: str, request: Request,
                   limit: int = Query(default=100, ge=1, le=500)) -> dict:
    item = get_subgraph(entity_id, owner_id=str(_principal(request).get("user_id", "")), limit=limit)
    if item is None:
        raise HTTPException(status_code=404, detail="Graph entity not found")
    return item

@router.post("/vector-memory/documents", status_code=201)
def vector_add_document(payload: VectorDocumentInput, request: Request) -> dict:
    try:
        return add_document(payload.document_id, payload.content, payload.vector,
            owner_id=str(_principal(request).get("user_id", "")),
            index_name=payload.index_name, metadata=payload.metadata)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@router.post("/vector-memory/search")
def vector_search(payload: VectorSearchInput, request: Request) -> dict:
    try:
        items = search_vectors(payload.vector,
            owner_id=str(_principal(request).get("user_id", "")),
            index_name=payload.index_name, limit=payload.limit)
        info = index_info(owner_id=str(_principal(request).get("user_id", "")),
                          index_name=payload.index_name, dimensions=len(payload.vector))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"count": len(items), "items": items,
            "retrieval": info["backend"] + "_cosine_similarity",
            "limitations": (["Caller must supply embeddings; no embedding model is bundled.",
                             "SQLite exact search is intended for small indexes, not ANN-scale workloads."]
                            if info["backend"] == "sqlite" else
                            ["Qdrant is an external service; configure authentication, backups and availability."])}

class ResearchSourceInput(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(min_length=1, max_length=2048)
    publisher: str = Field(min_length=1, max_length=200)
    source_type: str = Field(min_length=1, max_length=80)
    evidence_text: str = Field(min_length=1, max_length=30000)
    published_at: str | None = Field(default=None, max_length=64)

class ResearchEvidenceRef(BaseModel):
    source_id: str = Field(min_length=1, max_length=64)
    stance: str = Field(default="supports", pattern="^(supports|contradicts|context)$")

class ResearchClaimInput(BaseModel):
    statement: str = Field(min_length=1, max_length=4000)
    evidence: list[ResearchEvidenceRef] = Field(min_length=1, max_length=30)

class ResearchClaimAssessmentInput(BaseModel):
    status: str = Field(pattern="^(supported|contradicted|inconclusive)$")
    rationale: str = Field(min_length=10, max_length=4000)

@router.post("/research/sources", status_code=201)
def research_register_source(payload: ResearchSourceInput, request: Request) -> dict:
    try:
        return register_source(**payload.model_dump(),
            owner_id=str(_principal(request).get("workspace_id", "")))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/research/sources")
def research_sources(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict:
    items = list_sources(owner_id=str(_principal(request).get("workspace_id", "")), limit=limit)
    return {"count": len(items), "items": items}

@router.post("/research/claims", status_code=201)
def research_create_claim(payload: ResearchClaimInput, request: Request) -> dict:
    try:
        return create_claim(statement=payload.statement,
            evidence=[item.model_dump() for item in payload.evidence],
            owner_id=str(_principal(request).get("workspace_id", "")),
            created_by=str(_principal(request).get("user_id", "")))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/research/claims")
def research_claims(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict:
    items = list_claims(owner_id=str(_principal(request).get("workspace_id", "")), limit=limit)
    return {"count": len(items), "items": items}

@router.post("/research/claims/{claim_id}/assess")
def research_assess_claim(claim_id: str, payload: ResearchClaimAssessmentInput,
                          request: Request) -> dict:
    principal = _principal(request)
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Workspace administrator role required")
    try:
        return assess_claim(claim_id=claim_id, status=payload.status,
            rationale=payload.rationale,
            owner_id=str(principal.get("workspace_id", "")),
            reviewer_id=str(principal.get("user_id", "")))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/research/sources/{source_id}")
def research_source_detail(source_id: str, request: Request) -> dict:
    item = get_source(source_id, owner_id=str(_principal(request).get("workspace_id", "")))
    if item is None:
        raise HTTPException(status_code=404, detail="Research source not found")
    return item

class VectorIngestTextInput(BaseModel):
    document_id: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=20000)
    provider: str = Field(pattern="^[a-z][a-z0-9_-]{1,63}$")
    model: str | None = Field(default=None, max_length=160)
    index_name: str = Field(default="default", min_length=1, max_length=80)
    metadata: dict[str, object] = Field(default_factory=dict)

class VectorSearchTextInput(BaseModel):
    query: str = Field(min_length=1, max_length=20000)
    provider: str = Field(pattern="^[a-z][a-z0-9_-]{1,63}$")
    model: str | None = Field(default=None, max_length=160)
    index_name: str = Field(default="default", min_length=1, max_length=80)
    limit: int = Field(default=10, ge=1, le=50)

@router.post("/vector-memory/ingest-text", status_code=201)
def vector_ingest_text(payload: VectorIngestTextInput, request: Request) -> dict:
    try:
        embedded = embed_text(payload.content, provider=payload.provider, model=payload.model)
        document = add_document(payload.document_id, payload.content, embedded["vector"],
            owner_id=str(_principal(request).get("user_id", "")),
            index_name=payload.index_name, metadata=payload.metadata,
            embedding_provider=embedded["provider"], embedding_model=embedded["model"])
        return {**document, "embedding_provider": embedded["provider"],
                "embedding_model": embedded["model"], "dimensions": len(embedded["vector"])}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@router.post("/vector-memory/search-text")
def vector_search_text(payload: VectorSearchTextInput, request: Request) -> dict:
    try:
        embedded = embed_text(payload.query, provider=payload.provider, model=payload.model)
        info = index_info(owner_id=str(_principal(request).get("user_id", "")),
                          index_name=payload.index_name, dimensions=len(embedded["vector"]),
                          embedding_provider=embedded["provider"], embedding_model=embedded["model"])
        expected = (embedded["provider"], embedded["model"])
        registered = {(item["provider"], item["model"]) for item in info["embedding_models"]}
        if info["document_count"] and (info["has_unlabelled_vectors"] or registered != {expected}):
            raise ValueError("query embedding provider/model must match every document in this named index")
        items = search_vectors(embedded["vector"],
            owner_id=str(_principal(request).get("user_id", "")),
            index_name=payload.index_name, limit=payload.limit,
            embedding_provider=embedded["provider"], embedding_model=embedded["model"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"count": len(items), "items": items,
            "embedding_provider": embedded["provider"], "embedding_model": embedded["model"],
            "retrieval": "provider_embedding_plus_" + info["backend"] + "_cosine"}

class ResearchDiscoveryInput(BaseModel):
    provider: str = Field(pattern="^(crossref|arxiv)$")
    query: str = Field(min_length=3, max_length=300)
    limit: int = Field(default=10, ge=1, le=10)

class ResearchDiscoveryImportInput(BaseModel):
    provider: str = Field(pattern="^(crossref|arxiv)$")
    query: str = Field(min_length=3, max_length=300)
    external_id: str = Field(min_length=1, max_length=200)

@router.get("/research/discovery")
def research_discovery(provider: str = Query(pattern="^(crossref|arxiv)$"),
                       q: str = Query(min_length=3, max_length=300),
                       limit: int = Query(default=10, ge=1, le=10)) -> dict:
    try:
        return search_publications(provider, q, limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@router.post("/research/discovery/import", status_code=201)
def import_research_discovery(payload: ResearchDiscoveryImportInput, request: Request) -> dict:
    try:
        found = search_publications(payload.provider, payload.query, 10)
        item = next((row for row in found["items"] if row["external_id"] == payload.external_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="Publication not found in the selected provider query")
        return register_source(
            owner_id=str(_principal(request).get("workspace_id", "")),
            title=item["title"], url=item["url"], publisher=item["publisher"],
            source_type=item["source_type"], evidence_text=item["evidence_text"],
            published_at=item["published_at"], provenance=item["provenance"],
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# Additive memory lifecycle and hybrid retrieval endpoints.
class MemoryUpdateInput(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    metadata: dict[str, object] | None = None

class MemoryRetentionInput(BaseModel):
    retention_days: int = Field(ge=1, le=36500)

class MemoryHybridSearchInput(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    vector: list[float] | None = Field(default=None, min_length=1, max_length=4096)
    provider: str | None = Field(default=None, pattern="^[a-z][a-z0-9_-]{1,63}$")
    model: str | None = Field(default=None, max_length=160)
    embedding_provider: str | None = Field(default=None, max_length=80)
    embedding_model: str | None = Field(default=None, max_length=160)
    limit: int = Field(default=10, ge=1, le=50)

@router.put("/memory/{memory_id}")
def edit_memory(memory_id: int, payload: MemoryUpdateInput, request: Request) -> dict:
    try:
        item = update_memory(memory_id, payload.content,
            owner_id=str(_principal(request).get("user_id", "")),
            title=payload.title, metadata=payload.metadata)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return item

@router.delete("/memory/{memory_id}", status_code=204)
def remove_memory(memory_id: int, request: Request) -> None:
    removed = delete_memory(memory_id, owner_id=str(_principal(request).get("user_id", "")))
    if not removed:
        raise HTTPException(status_code=404, detail="Memory not found")

@router.post("/memory/retention")
def memory_retention(payload: MemoryRetentionInput, request: Request) -> dict:
    try:
        removed = apply_retention(
            owner_id=str(_principal(request).get("user_id", "")),
            retention_days=payload.retention_days)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"deleted": removed, "retention_days": payload.retention_days}

@router.post("/memory/hybrid-recall")
def memory_hybrid_recall(payload: MemoryHybridSearchInput, request: Request) -> dict:
    try:
        query_vector = payload.vector
        provider = payload.embedding_provider
        model = payload.embedding_model
        if payload.provider:
            embedded = embed_text(payload.query, provider=payload.provider, model=payload.model)
            query_vector = embedded["vector"]
            provider = embedded["provider"]
            model = embedded["model"]
        items = recall_hybrid(payload.query,
            owner_id=str(_principal(request).get("user_id", "")),
            limit=payload.limit, query_vector=query_vector,
            embedding_provider=provider, embedding_model=model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Vector retrieval is temporarily unavailable") from exc
    return {"count": len(items), "items": items, "retrieval": "reciprocal_rank_fusion"}


class GraphEntityUpdateInput(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    entity_type: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=4000)
    metadata: dict[str, object] | None = None

@router.patch("/knowledge-graph/entities/{entity_id}")
def graph_update_entity(entity_id: str, payload: GraphEntityUpdateInput,
                        request: Request) -> dict:
    try:
        item = update_entity(entity_id, owner_id=str(_principal(request).get("user_id", "")),
            name=payload.name, entity_type=payload.entity_type,
            description=payload.description, metadata=payload.metadata)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="Graph entity not found")
    return item

@router.delete("/knowledge-graph/entities/{entity_id}", status_code=204)
def graph_remove_entity(entity_id: str, request: Request) -> None:
    if not delete_entity(entity_id, owner_id=str(_principal(request).get("user_id", ""))):
        raise HTTPException(status_code=404, detail="Graph entity not found")

@router.delete("/vector-memory/documents/{document_id}", status_code=204)
def vector_remove_document(document_id: str, request: Request,
                           index_name: str = Query(default="default", min_length=1, max_length=80),
                           embedding_provider: str | None = Query(default=None, max_length=80),
                           embedding_model: str | None = Query(default=None, max_length=160)) -> None:
    try:
        removed = delete_document(document_id, owner_id=str(_principal(request).get("user_id", "")),
            index_name=index_name, embedding_provider=embedding_provider,
            embedding_model=embedding_model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Vector backend is temporarily unavailable") from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Vector document not found")


class GraphRelationUpdateInput(BaseModel):
    predicate: str | None = Field(default=None, min_length=1, max_length=120)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence: list[str] | None = Field(default=None, max_length=20)

@router.patch("/knowledge-graph/relations/{relation_id}")
def graph_update_relation(relation_id: str, payload: GraphRelationUpdateInput,
                          request: Request) -> dict:
    try:
        item = update_relation(relation_id,
            owner_id=str(_principal(request).get("user_id", "")),
            predicate=payload.predicate, confidence=payload.confidence,
            evidence=payload.evidence)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="Graph relation not found")
    return item

@router.delete("/knowledge-graph/relations/{relation_id}", status_code=204)
def graph_remove_relation(relation_id: str, request: Request) -> None:
    if not delete_relation(relation_id, owner_id=str(_principal(request).get("user_id", ""))):
        raise HTTPException(status_code=404, detail="Graph relation not found")
