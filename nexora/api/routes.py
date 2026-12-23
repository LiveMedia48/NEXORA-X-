"""API routers for research, agents, simulations and integrations."""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from nexora.agents.permissions import PermissionDenied
from nexora.agents.runtime import agent_runtime
from nexora.integrations.registry import integration_registry
from nexora.security.audit import audit_log
from nexora.simulation.scenarios import simulate_energy_balance
from nexora.ai.providers import get_provider
from nexora.api.health import diagnostics
from nexora.cybersecurity.baseline import assess_baseline
from nexora.digital_twin.engine import digital_twin
from nexora.hardware.simulators import simulate_quantum_circuit, simulate_robot_command
from nexora.storage.sqlite import store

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


@router.post("/research/notes", tags=["research"], status_code=201)
def create_research_note(payload: ResearchNoteInput) -> dict[str, object]:
    from datetime import datetime, timezone
    return store.create_note(payload.title, payload.body, payload.tags,
                             datetime.now(timezone.utc).isoformat())


@router.get("/research/notes", tags=["research"])
def list_research_notes(q: str | None = None) -> dict[str, object]:
    items = store.list_notes(q)
    return {"count": len(items), "items": items}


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


@router.get("/agents/tasks", tags=["agents"])
def list_agent_tasks(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, object]:
    items = [task.__dict__ for task in agent_runtime.list(limit)]
    return {"count": len(items), "items": items}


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
def get_audit_events(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    return {"items": audit_log.list_events(limit)}


class AIRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=12000)
    provider: str = Field(default="local", pattern="^(local|ollama|openai)$")


class TwinInput(BaseModel):
    twin_id: str = Field(min_length=1, max_length=120)
    state: dict[str, object] = Field(default_factory=dict)


class SecurityBaselineInput(BaseModel):
    debug: bool
    https: bool
    secret_is_default: bool
    least_privilege: bool
    backups: bool


class RobotSimulationInput(BaseModel):
    command: str = Field(pattern="^(status|move_demo|stop)$")
    parameters: dict[str, object] = Field(default_factory=dict)


class QuantumSimulationInput(BaseModel):
    qubits: int = Field(ge=1, le=12)
    gates: list[str | dict[str, object]] = Field(default_factory=list, max_length=256)


@router.get("/system/diagnostics", tags=["system"])
def system_diagnostics() -> dict[str, object]:
    return diagnostics()


@router.post("/ai/generate", tags=["ai"])
def ai_generate(payload: AIRequest) -> dict[str, object]:
    try:
        result = get_provider(payload.provider).generate(payload.prompt)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"provider": result.provider, "model": result.model,
            "text": result.text, "disclaimer": result.disclaimer}


@router.post("/digital-twins/state", tags=["digital-twins"])
def update_twin(payload: TwinInput) -> dict[str, object]:
    return digital_twin.create_or_update(payload.twin_id, payload.state)


@router.get("/digital-twins/{twin_id}", tags=["digital-twins"])
def get_twin(twin_id: str) -> dict[str, object]:
    result = digital_twin.get(twin_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Digital twin not found")
    return result


@router.post("/security/baseline", tags=["security"])
def security_baseline(payload: SecurityBaselineInput) -> dict[str, object]:
    return assess_baseline(payload.model_dump())


@router.post("/hardware/robot-simulator", tags=["hardware-simulation"])
def robot_simulator(payload: RobotSimulationInput) -> dict[str, object]:
    try:
        return simulate_robot_command(payload.command, payload.parameters)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/quantum/circuit-validation", tags=["quantum-simulation"])
def quantum_validation(payload: QuantumSimulationInput) -> dict[str, object]:
    try:
        return simulate_quantum_circuit(payload.qubits, payload.gates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/storage/research-notes", tags=["storage"])
def persisted_research_notes(q: str | None = None) -> dict[str, object]:
    items = store.list_notes(q)
    return {"count": len(items), "items": items}


@router.post("/storage/research-notes", tags=["storage"], status_code=201)
def create_persisted_research_note(payload: ResearchNoteInput) -> dict[str, object]:
    from datetime import datetime, timezone
    return store.create_note(payload.title, payload.body, payload.tags,
                             datetime.now(timezone.utc).isoformat())


@router.get("/agents/tasks/{task_id}", tags=["agents"])
def get_agent_task(task_id: str) -> dict[str, object]:
    task = agent_runtime.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Agent task not found")
    return task.__dict__
