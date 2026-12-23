"""API routers for research, agents, simulations and integrations."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from nexora.agents.permissions import PermissionDenied
from nexora.agents.runtime import agent_runtime
from nexora.integrations.registry import integration_registry
from nexora.research.notes import research_store
from nexora.security.audit import audit_log
from nexora.simulation.scenarios import simulate_energy_balance

router = APIRouter(prefix="/api/v1")


class ResearchNoteInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=30)


class AgentTaskInput(BaseModel):
    agent_name: str = Field(default="local-agent", min_length=1, max_length=100)
    tool_name: str = Field(min_length=1, max_length=100)
    input_data: dict[str, object] = Field(default_factory=dict)
    approved: bool = False


class EnergySimulationInput(BaseModel):
    generation_kw: float = Field(ge=0)
    demand_kw: float = Field(ge=0)
    storage_kwh: float = Field(default=0, ge=0)
    duration_hours: float = Field(default=1, ge=0, le=8760)


@router.post("/research/notes", tags=["research"])
def create_research_note(payload: ResearchNoteInput) -> dict[str, object]:
    return research_store.create(payload.title, payload.body, payload.tags)


@router.get("/research/notes", tags=["research"])
def list_research_notes(q: str | None = None) -> dict[str, object]:
    notes = research_store.list(q)
    return {"count": len(notes), "items": notes}


@router.post("/agents/tasks", tags=["agents"], status_code=202)
def submit_agent_task(payload: AgentTaskInput) -> dict[str, object]:
    try:
        task = agent_runtime.submit(payload.agent_name, payload.tool_name,
                                    payload.input_data, payload.approved)
    except PermissionDenied as exc:
        audit_log.record(payload.agent_name, "agent_task_denied", payload.tool_name,
                         outcome="denied", details={"reason": str(exc)})
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return task.__dict__


@router.get("/agents/permissions", tags=["agents"])
def get_agent_permissions() -> dict[str, object]:
    from nexora.agents.permissions import default_permissions
    return {"items": default_permissions.list_permissions()}


@router.get("/integrations", tags=["integrations"])
def list_integrations() -> dict[str, object]:
    items = integration_registry.list()
    return {"count": len(items), "items": items}


@router.post("/simulations/energy-balance", tags=["simulation"])
def energy_balance(payload: EnergySimulationInput) -> dict[str, object]:
    result = simulate_energy_balance(payload.generation_kw, payload.demand_kw,
                                     payload.storage_kwh, payload.duration_hours)
    return {"scenario": result.scenario, "inputs": result.inputs,
            "outputs": result.outputs, "disclaimer": result.disclaimer}


@router.get("/security/audit-events", tags=["security"])
def get_audit_events(limit: int = 100) -> dict[str, object]:
    return {"items": audit_log.list_events(limit)}
