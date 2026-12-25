"""API routers for research, agents, simulations and integrations."""

import math
import hmac
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from nexora.agents.permissions import PermissionDenied
from nexora.agents.runtime import agent_runtime
from nexora.agents.orchestrator import agent_orchestrator
from nexora.integrations.registry import integration_registry
from nexora.integrations.bridges import BridgeError, bridge_status, call_bridge
from nexora.security.audit import audit_log
from nexora.simulation.scenarios import simulate_energy_balance
from nexora.ai.providers import get_provider
from nexora.api.health import diagnostics
from nexora.cybersecurity.baseline import assess_baseline
from nexora.digital_twin.engine import digital_twin
from nexora.hardware.simulators import simulate_quantum_circuit, simulate_robot_command
from nexora.storage.sqlite import store
from nexora.config import settings
from nexora.security.identity import identity_store
from nexora.security.mfa import MFAService

mfa_service = MFAService(identity_store)

router = APIRouter(prefix="/api/v1")


class APIInput(BaseModel):
    """Reject non-finite numbers, including values nested in flexible JSON fields."""
    model_config = ConfigDict(allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def reject_non_finite_numbers(cls, value):
        def inspect(item):
            if isinstance(item, float) and not math.isfinite(item):
                raise ValueError("Numeric values must be finite")
            if isinstance(item, dict):
                for nested in item.values():
                    inspect(nested)
            elif isinstance(item, (list, tuple)):
                for nested in item:
                    inspect(nested)
        inspect(value)
        return value


class ResearchNoteInput(APIInput):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=30)


class AgentTaskInput(APIInput):
    agent_name: str = Field(default="local-agent", min_length=1, max_length=100)
    tool_name: str = Field(min_length=1, max_length=100)
    input_data: dict[str, object] = Field(default_factory=dict)
    approved: bool = False


class EnergySimulationInput(APIInput):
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


class BridgeRequest(APIInput):
    operation: str = Field(min_length=1, max_length=32)
    payload: dict[str, object] = Field(default_factory=dict)
    approved: bool = False


@router.get("/integrations/bridges", tags=["integrations"])
def list_external_bridges() -> dict[str, object]:
    items = bridge_status()
    return {"count": len(items), "items": items}


@router.post("/integrations/bridges/{provider}", tags=["integrations"])
def invoke_external_bridge(provider: str, payload: BridgeRequest) -> dict[str, object]:
    try:
        return call_bridge(provider, payload.operation, payload.payload,
                           approved=payload.approved)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except BridgeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _authorize_hardware_workspace(device_id: str, principal: dict[str, object]) -> None:
    # Roles are workspace-scoped. Administrators have elevated privileges only
    # inside their own workspace; they must not bypass tenant boundaries.
    from nexora.hardware.drivers import configured_devices
    workspace_id = str(principal.get("workspace_id", "default"))
    try:
        device = next((item for item in configured_devices() if item.device_id == device_id), None)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Hardware configuration is invalid") from exc
    if device is None or device.workspace_id != workspace_id:
        # Hide devices owned by another workspace.
        raise HTTPException(status_code=404, detail="Hardware device not found")


def _authorize_hardware_write_approval(principal: dict[str, object], requested: bool) -> bool:
    """Reject single-request approval; physical writes use the two-person workflow."""
    if requested:
        raise HTTPException(status_code=409, detail="Inline hardware approval is disabled; submit a two-person approval request")
    return False


def _hardware_payload_has_secret_key(value: object) -> bool:
    sensitive = ("password", "passphrase", "secret", "token", "credential",
                 "authorization", "api_key", "private_key", "access_key", "client_secret")
    if isinstance(value, dict):
        for key, nested in value.items():
            if any(part in str(key).casefold() for part in sensitive):
                return True
            if _hardware_payload_has_secret_key(nested):
                return True
    elif isinstance(value, list):
        return any(_hardware_payload_has_secret_key(item) for item in value)
    return False


class HardwareOperationInput(APIInput):
    operation: str = Field(min_length=1, max_length=48)
    payload: dict[str, object] = Field(default_factory=dict)
    approved: bool = False


class HardwareApprovalRequestInput(APIInput):
    operation: str = Field(min_length=1, max_length=48)
    payload: dict[str, object] = Field(default_factory=dict)


class HardwareApprovalDecisionInput(APIInput):
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str = Field(min_length=5, max_length=500)


@router.get("/hardware/devices", tags=["hardware"])
def list_hardware_devices(request: Request) -> dict[str, object]:
    from nexora.hardware.drivers import device_status
    principal = getattr(request.state, "principal", {})
    try:
        items = device_status()
        workspace_id = str(principal.get("workspace_id", "default"))
        items = [item for item in items if item["workspace_id"] == workspace_id]
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Hardware configuration is invalid") from exc
    return {"count": len(items), "items": items,
            "note": "Listing does not probe or connect to physical equipment."}


@router.get("/hardware/devices/{device_id}/capabilities", tags=["hardware"])
def get_hardware_capabilities(device_id: str, request: Request) -> dict[str, object]:
    from nexora.hardware.drivers import HardwareError, device_capabilities
    _authorize_hardware_workspace(device_id, getattr(request.state, "principal", {}))
    try:
        return device_capabilities(device_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Hardware device not found or disabled") from exc
    except HardwareError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/hardware/devices/{device_id}/health", tags=["hardware"])
def check_hardware_device(device_id: str, request: Request) -> dict[str, object]:
    from nexora.hardware.drivers import HardwareError, device_health
    _authorize_hardware_workspace(device_id, getattr(request.state, "principal", {}))
    try:
        return device_health(device_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Hardware device not found or disabled") from exc
    except HardwareError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/hardware/devices/{device_id}/operations", tags=["hardware"])
def execute_hardware_operation(device_id: str, payload: HardwareOperationInput,
                               request: Request) -> dict[str, object]:
    from nexora.hardware.drivers import HardwareError, execute_device
    principal = getattr(request.state, "principal", {})
    if principal.get("role") not in {"admin", "operator"}:
        raise HTTPException(status_code=403, detail="operator role required")
    _authorize_hardware_workspace(device_id, principal)
    try:
        approved = _authorize_hardware_write_approval(principal, payload.approved)
        result = execute_device(device_id, payload.operation, payload.payload,
                                approved=approved)
        audit_log.record(principal.get("email", "operator"), "hardware_operation",
                         device_id, outcome="success",
                         details={"operation": payload.operation, "driver": result["driver"],
                                  "approved": approved,
                                  "approver": principal.get("user_id") if approved else None})
        return result
    except PermissionError as exc:
        audit_log.record(principal.get("email", "operator"), "hardware_operation_denied",
                         device_id, outcome="denied",
                         details={"operation": payload.operation,
                                  "approval_requested": payload.approved,
                                  "principal_role": principal.get("role")})
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Hardware device not found or disabled") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HardwareError as exc:
        audit_log.record(principal.get("email", "operator"), "hardware_operation_failed",
                         device_id, outcome="error", details={"operation": payload.operation})
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/hardware/devices/{device_id}/approvals", tags=["hardware"], status_code=201)
def request_hardware_approval(device_id: str, payload: HardwareApprovalRequestInput,
                              request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    if principal.get("role") not in {"admin", "operator"}:
        raise HTTPException(status_code=403, detail="operator role required")
    _authorize_hardware_workspace(device_id, principal)
    if len(str(payload.payload).encode("utf-8")) > 16384:
        raise HTTPException(status_code=422, detail="Hardware payload exceeds 16 KiB")
    if _hardware_payload_has_secret_key(payload.payload):
        raise HTTPException(status_code=422, detail="Do not place credentials or secrets in hardware approval payloads")
    from nexora.hardware.drivers import device_capabilities, operation_requires_approval
    try:
        capabilities = device_capabilities(device_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Hardware device not found or disabled") from exc
    operations = capabilities.get("capabilities", {}).get("operations", [])
    if payload.operation not in operations:
        raise HTTPException(status_code=422, detail="Operation is not supported by the configured device driver")
    try:
        requires_approval = operation_requires_approval(device_id, payload.operation, payload.payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail="Hardware operation could not be classified safely") from exc
    if not requires_approval:
        raise HTTPException(status_code=422, detail="This is a read-only operation; use the direct hardware operations endpoint")
    now = datetime.now(timezone.utc)
    record = {
        "approval_id": str(uuid4()), "device_id": device_id,
        "operation": payload.operation, "payload": payload.payload,
        "requested_by": str(principal.get("user_id", "")),
        "requested_by_email": str(principal.get("email", "")),
        "requested_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=15)).isoformat(),
    }
    if not record["requested_by"]:
        raise HTTPException(status_code=401, detail="Authenticated user identity is required")
    created = store.create_hardware_approval(record)
    audit_log.record(record["requested_by_email"], "hardware_approval_requested",
                     device_id, details={"approval_id": record["approval_id"],
                                         "operation": payload.operation})
    return created


@router.get("/hardware/approvals", tags=["hardware"])
def list_hardware_approvals(
    status: str | None = Query(default=None, pattern="^(pending|approved|rejected|executing|executed|failed|expired)$"),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, object]:
    items = store.list_hardware_approvals(status=status, limit=limit)
    return {"count": len(items), "items": items}


@router.post("/hardware/approvals/{approval_id}/decision", tags=["hardware"])
def decide_hardware_approval(approval_id: str, payload: HardwareApprovalDecisionInput,
                             request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required to review hardware approvals")
    current = store.get_hardware_approval(approval_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Hardware approval not found")
    _authorize_hardware_workspace(current["device_id"], principal)
    try:
        updated = store.review_hardware_approval(
            approval_id, str(principal.get("user_id", "")),
            payload.decision == "approve", payload.reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Hardware approval not found")
    audit_log.record(str(principal.get("email", "admin")),
                     "hardware_approval_" + payload.decision, current["device_id"],
                     details={"approval_id": approval_id, "reason": payload.reason})
    if updated["status"] == "expired":
        raise HTTPException(status_code=410, detail="Hardware approval has expired")
    return updated


@router.post("/hardware/approvals/{approval_id}/execute", tags=["hardware"])
def execute_approved_hardware_operation(approval_id: str, request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required to execute approved hardware operations")
    current = store.get_hardware_approval(approval_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Hardware approval not found")
    _authorize_hardware_workspace(current["device_id"], principal)
    try:
        claimed = store.claim_hardware_approval(approval_id, str(principal.get("user_id", "")))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if claimed is None:
        raise HTTPException(status_code=404, detail="Hardware approval not found")
    if claimed["status"] == "expired":
        raise HTTPException(status_code=410, detail="Hardware approval has expired")
    from nexora.hardware.drivers import HardwareError, execute_device
    try:
        result = execute_device(claimed["device_id"], claimed["operation"],
                                claimed["payload"], approved=True)
    except (HardwareError, ValueError, PermissionError, KeyError) as exc:
        store.finish_hardware_approval(approval_id, False, error_code=type(exc).__name__)
        audit_log.record(str(principal.get("email", "admin")),
                         "hardware_approved_operation_failed", claimed["device_id"],
                         outcome="error", details={"approval_id": approval_id,
                                                   "operation": claimed["operation"]})
        if isinstance(exc, PermissionError):
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail="Hardware device not found or disabled") from exc
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    store.finish_hardware_approval(approval_id, True, result=result)
    audit_log.record(str(principal.get("email", "admin")),
                     "hardware_approved_operation_executed", claimed["device_id"],
                     details={"approval_id": approval_id, "operation": claimed["operation"],
                              "delivery_confirmed": result.get("delivery_confirmed", True)})
    return {"approval_id": approval_id, "status": "executed", "result": result}


@router.post("/simulations/energy-balance", tags=["simulation"])
def energy_balance(payload: EnergySimulationInput) -> dict[str, object]:
    result = simulate_energy_balance(payload.generation_kw, payload.demand_kw,
                                     payload.storage_kwh, payload.duration_hours)
    return {"scenario": result.scenario, "inputs": result.inputs,
            "outputs": result.outputs, "disclaimer": result.disclaimer}


@router.get("/security/audit-events", tags=["security"])
def get_audit_events(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    return {"items": audit_log.list_events(limit)}


class AIRequest(APIInput):
    prompt: str = Field(min_length=1, max_length=12000)
    provider: str = Field(default="local", pattern="^(local|ollama|openai|anthropic|gemini|openai-compatible)$")


class TwinInput(APIInput):
    twin_id: str = Field(min_length=1, max_length=120)
    state: dict[str, object] = Field(default_factory=dict)


class SecurityBaselineInput(APIInput):
    debug: bool
    https: bool
    secret_is_default: bool
    least_privilege: bool
    backups: bool


class RobotSimulationInput(APIInput):
    command: str = Field(pattern="^(status|move_demo|stop)$")
    parameters: dict[str, object] = Field(default_factory=dict)


class QuantumSimulationInput(APIInput):
    qubits: int = Field(ge=1, le=12)
    gates: list[str | dict[str, object]] = Field(default_factory=list, max_length=256)


@router.get("/system/diagnostics", tags=["system"])
def system_diagnostics() -> dict[str, object]:
    return diagnostics()


@router.post("/ai/generate", tags=["ai"])
def ai_generate(payload: AIRequest) -> dict[str, object]:
    try:
        result = get_provider(payload.provider).generate(payload.prompt)
    except (ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"provider": result.provider, "model": result.model,
            "text": result.text, "disclaimer": result.disclaimer}


@router.post("/digital-twins/state", tags=["digital-twins"])
def update_twin(payload: TwinInput) -> dict[str, object]:
    try:
        return digital_twin.create_or_update(payload.twin_id, payload.state)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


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


class DNASequenceInput(APIInput):
    sequence: str = Field(min_length=1, max_length=100000)


class TelemetryInput(APIInput):
    device_id: str = Field(min_length=1, max_length=120)
    timestamp: str = Field(min_length=1, max_length=64)
    metrics: dict[str, float] = Field(min_length=1, max_length=64)


class SpatialTransformInput(APIInput):
    translation: list[float] = Field(min_length=3, max_length=3)
    rotation_deg: list[float] = Field(min_length=3, max_length=3)


class OrbitInput(APIInput):
    altitude_km: float = Field(ge=100, le=100000)


class LIFInput(APIInput):
    currents: list[float] = Field(min_length=1, max_length=10000)
    dt_ms: float = Field(default=1.0, gt=0, le=100)
    tau_ms: float = Field(default=20.0, gt=0, le=10000)
    resistance_mohm: float = Field(default=1.0, gt=0, le=100000)
    threshold_mv: float = 1.0
    reset_mv: float = 0.0


class XRDInput(APIInput):
    wavelength_angstrom: float = Field(gt=0, le=100)
    two_theta_deg: float = Field(gt=0, lt=180)
    order: int = Field(default=1, ge=1, le=10)


@router.post("/biotech/dna/analyze", tags=["biotechnology"])
def analyze_dna(payload: DNASequenceInput) -> dict[str, object]:
    from nexora.biotech.sequences import analyze_dna_sequence
    try:
        return analyze_dna_sequence(payload.sequence)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/edge-iot/telemetry/validate", tags=["edge-iot"])
def validate_iot_telemetry(payload: TelemetryInput) -> dict[str, object]:
    from nexora.edge_iot.telemetry import validate_telemetry
    try:
        return validate_telemetry(payload.device_id, payload.timestamp, payload.metrics)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/spatial/transforms/compose", tags=["spatial-computing"])
def compose_spatial_transform(payload: SpatialTransformInput) -> dict[str, object]:
    from nexora.spatial.transforms import compose_transform
    try:
        return compose_transform(payload.translation, payload.rotation_deg)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/space/orbits/circular", tags=["space-research"])
def calculate_circular_orbit(payload: OrbitInput) -> dict[str, object]:
    from nexora.space.orbits import circular_orbit
    try:
        return circular_orbit(payload.altitude_km)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/advanced-computing/lif-neuron", tags=["advanced-computing"])
def simulate_neuron(payload: LIFInput) -> dict[str, object]:
    from nexora.advanced_computing.neuromorphic import simulate_lif_neuron
    try:
        return simulate_lif_neuron(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/materials/xrd/d-spacing", tags=["advanced-materials"])
def calculate_d_spacing(payload: XRDInput) -> dict[str, object]:
    from nexora.materials.xrd import bragg_d_spacing
    try:
        return bragg_d_spacing(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class AgentWorkflowStep(APIInput):
    step_id: str | None = Field(default=None, min_length=1, max_length=80)
    tool_name: str = Field(min_length=1, max_length=100)
    input_data: dict[str, object] = Field(default_factory=dict)
    approved: bool = False
    # None preserves legacy sequential behavior; [] marks an independent root step.
    depends_on: list[str] | None = Field(default=None, max_length=10)


class AgentWorkflowInput(APIInput):
    agent_name: str = Field(default="workflow-agent", min_length=1, max_length=100)
    steps: list[AgentWorkflowStep] = Field(min_length=1, max_length=10)


@router.post("/agents/workflows", tags=["agents"])
def run_agent_workflow(payload: AgentWorkflowInput) -> dict[str, object]:
    try:
        return agent_orchestrator.run(
            payload.agent_name,
            [step.model_dump() for step in payload.steps],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/agents/workflows", tags=["agents"])
def list_agent_workflows(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, object]:
    items = store.list_workflows(limit)
    return {"count": len(items), "items": items}


@router.get("/agents/workflows/{workflow_id}", tags=["agents"])
def get_agent_workflow(workflow_id: str) -> dict[str, object]:
    workflow = store.get_workflow(workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Agent workflow not found")
    return workflow


class EEGSignalInput(APIInput):
    samples: list[float] = Field(min_length=32, max_length=1024)
    sampling_rate_hz: float = Field(ge=90, le=1000)


@router.post("/bci/eeg/bandpower", tags=["brain-computer-interface"])
def estimate_eeg_bandpower_api(payload: EEGSignalInput) -> dict[str, object]:
    from nexora.bci.signal import estimate_eeg_bandpower
    try:
        return estimate_eeg_bandpower(payload.samples, payload.sampling_rate_hz)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/digital-twins/{twin_id}/history", tags=["digital-twins"])
def get_twin_history(twin_id: str,
                     limit: int = Query(default=50, ge=1, le=200)) -> dict[str, object]:
    items = store.list_twin_history(twin_id, limit)
    return {"twin_id": twin_id, "count": len(items), "items": items}


class SourceAuditInput(APIInput):
    source: str = Field(min_length=1, max_length=1_000_000)


@router.post("/security/code-audit", tags=["security"])
def static_code_audit(payload: SourceAuditInput) -> dict[str, object]:
    from nexora.cybersecurity.code_audit import audit_source
    try:
        return audit_source(payload.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class PhotonicMZIInput(APIInput):
    phase_a_rad: float
    phase_b_rad: float
    input_power_mw: float = Field(default=1.0, ge=0, le=1000)


@router.post("/advanced-computing/photonic-mzi", tags=["advanced-computing"])
def simulate_photonic_mzi(payload: PhotonicMZIInput) -> dict[str, object]:
    from nexora.advanced_computing.photonics import simulate_mach_zehnder
    try:
        return simulate_mach_zehnder(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc



class AuthBootstrapInput(APIInput):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256)


class AuthLoginInput(APIInput):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    otp_code: str | None = Field(default=None, min_length=6, max_length=32, pattern="^[A-Za-z0-9-]+$")


class PasswordResetRequestInput(APIInput):
    email: str = Field(min_length=3, max_length=254)


class EmailVerificationConfirmInput(APIInput):
    token: str = Field(min_length=20, max_length=256)


class PasswordResetConfirmInput(APIInput):
    token: str = Field(min_length=20, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class MFAConfirmInput(APIInput):
    code: str = Field(min_length=6, max_length=6, pattern="^\\d{6}$")


class MFADisableInput(APIInput):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=32, pattern="^[A-Za-z0-9-]+$")


class UserCreateInput(APIInput):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(default="viewer", pattern="^(admin|operator|viewer)$")


class UserRoleInput(APIInput):
    role: str = Field(pattern="^(admin|operator|viewer)$")


class UserStatusInput(APIInput):
    disabled: bool


class WorkspaceCreateInput(APIInput):
    name: str = Field(min_length=1, max_length=120)
    owner_email: str = Field(min_length=3, max_length=254)
    owner_password: str = Field(min_length=12, max_length=256)


@router.post("/auth/bootstrap", tags=["identity"], status_code=201)
def bootstrap_admin(payload: AuthBootstrapInput, request: Request) -> dict[str, object]:
    """Create the first administrator exactly once and issue its bearer session."""
    if settings.app_env.lower() == "production":
        authorization = request.headers.get("authorization", "")
        supplied = authorization[7:] if authorization.startswith("Bearer ") else ""
        expected = settings.api_access_token or ""
        if not supplied or not hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            raise HTTPException(status_code=401, detail="Master bearer token required for production bootstrap")
    try:
        return identity_store.bootstrap(payload.email, payload.password)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/auth/login", tags=["identity"])
def login_user(payload: AuthLoginInput) -> dict[str, object]:
    try:
        result = identity_store.login(payload.email, payload.password, payload.otp_code)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=401, detail="Invalid email, password or MFA code")
    if result.get("email_verification_required"):
        return JSONResponse(status_code=202, content={"email_verification_required": True, "message": "Verify your account email before signing in."})
    if result.get("mfa_required"):
        return JSONResponse(status_code=202, content={"mfa_required": True, "message": "Enter the authenticator code or a one-time recovery code."})
    return result


@router.get("/auth/me", tags=["identity"])
def current_user(request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return {key: principal[key] for key in ("user_id", "email", "role", "auth_type", "workspace_id", "email_verified")
            if key in principal}


@router.post("/auth/logout", tags=["identity"])
def logout_user(request: Request) -> dict[str, object]:
    authorization = request.headers.get("authorization", "")
    token = authorization[7:] if authorization.startswith("Bearer ") else ""
    if not identity_store.revoke(token):
        raise HTTPException(status_code=400, detail="No active user session to revoke")
    return {"status": "logged_out"}


def _send_verification_for_user(user: dict[str, object]) -> None:
    if user.get("email_verified", True):
        return
    from nexora.security.email import send_email_verification_email, smtp_configured
    if not smtp_configured():
        raise RuntimeError("SMTP must be configured when REQUIRE_EMAIL_VERIFICATION is enabled")
    verification = identity_store.create_email_verification_token(str(user["email"]))
    if verification:
        try:
            send_email_verification_email(verification["email"], verification["token"])
        except Exception:
            identity_store.revoke_email_verification_token(verification["token"])
            raise


@router.post("/auth/users", tags=["identity"], status_code=201)
def create_user(payload: UserCreateInput, request: Request) -> dict[str, object]:
    from nexora.config import settings
    if settings.require_email_verification:
        from nexora.security.email import smtp_configured
        if not smtp_configured():
            raise HTTPException(status_code=503, detail="SMTP must be configured before creating unverified accounts")
    try:
        workspace_id = getattr(request.state, "principal", {}).get("workspace_id", "default")
        user = identity_store.create_user(payload.email, payload.password, payload.role, workspace_id)
        _send_verification_for_user(user)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Verification email could not be sent; account remains unverified") from exc
    actor = getattr(request.state, "principal", {}).get("email", "admin")
    audit_log.record(actor, "identity_user_created", user["user_id"],
                     details={"role": user["role"]})
    return user


@router.get("/auth/users", tags=["identity"])
def list_users(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    workspace_id = getattr(request.state, "principal", {}).get("workspace_id", "default")
    items = identity_store.list_users(limit, workspace_id)
    return {"count": len(items), "items": items}


@router.patch("/auth/users/{user_id}/role", tags=["identity"])
def change_user_role(user_id: str, payload: UserRoleInput,
                     request: Request) -> dict[str, object]:
    try:
        workspace_id = getattr(request.state, "principal", {}).get("workspace_id", "default")
        user = identity_store.update_role(user_id, payload.role, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    actor = getattr(request.state, "principal", {}).get("email", "admin")
    audit_log.record(actor, "identity_user_role_changed", user_id,
                     details={"role": payload.role})
    return user


@router.patch("/auth/users/{user_id}/status", tags=["identity"])
def change_user_status(user_id: str, payload: UserStatusInput,
                       request: Request) -> dict[str, object]:
    try:
        workspace_id = getattr(request.state, "principal", {}).get("workspace_id", "default")
        changed = identity_store.set_disabled(user_id, payload.disabled, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not changed:
        raise HTTPException(status_code=404, detail="User not found")
    actor = getattr(request.state, "principal", {}).get("email", "admin")
    audit_log.record(actor, "identity_user_status_changed", user_id,
                     details={"disabled": payload.disabled})
    return {"user_id": user_id, "disabled": payload.disabled}


class AgentScheduleInput(APIInput):
    agent_name: str = Field(default="scheduled-agent", min_length=1, max_length=100)
    tool_name: str = Field(min_length=1, max_length=100)
    input_data: dict[str, object] = Field(default_factory=dict)
    approved: bool = False
    interval_seconds: int = Field(ge=30, le=2_592_000)
    max_attempts: int = Field(default=3, ge=1, le=10)
    enabled: bool = True


class AgentScheduleStatusInput(APIInput):
    enabled: bool


@router.post("/agents/schedules", tags=["agents"], status_code=201)
def create_agent_schedule(payload: AgentScheduleInput, request: Request) -> dict[str, object]:
    try:
        agent_runtime.permissions.check(payload.tool_name, approved=payload.approved)
    except PermissionDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    now = datetime.now(timezone.utc)
    schedule = {
        "job_id": str(uuid4()), "agent_name": payload.agent_name,
        "tool_name": payload.tool_name, "input_data": payload.input_data,
        "approved": payload.approved, "interval_seconds": payload.interval_seconds,
        "max_attempts": payload.max_attempts, "enabled": payload.enabled,
        "next_run_at": (now + timedelta(seconds=payload.interval_seconds)).isoformat(),
        "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }
    store.create_schedule(schedule)
    actor = getattr(request.state, "principal", {}).get("email", payload.agent_name)
    audit_log.record(actor, "agent_schedule_created", schedule["job_id"],
                     details={"tool_name": payload.tool_name,
                              "interval_seconds": payload.interval_seconds})
    return schedule


@router.get("/agents/schedules", tags=["agents"])
def list_agent_schedules(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    items = store.list_schedules(limit)
    return {"count": len(items), "items": items}


@router.get("/agents/schedules/{job_id}", tags=["agents"])
def get_agent_schedule(job_id: str) -> dict[str, object]:
    schedule = store.get_schedule(job_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    return schedule


@router.patch("/agents/schedules/{job_id}", tags=["agents"])
def set_agent_schedule_status(job_id: str, payload: AgentScheduleStatusInput,
                              request: Request) -> dict[str, object]:
    if not store.set_schedule_enabled(job_id, payload.enabled):
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    actor = getattr(request.state, "principal", {}).get("email", "agent-scheduler")
    audit_log.record(actor, "agent_schedule_status_changed", job_id,
                     details={"enabled": payload.enabled})
    return store.get_schedule(job_id) or {"job_id": job_id, "enabled": payload.enabled}


@router.delete("/agents/schedules/{job_id}", tags=["agents"])
def delete_agent_schedule(job_id: str, request: Request) -> dict[str, object]:
    if not store.delete_schedule(job_id):
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    actor = getattr(request.state, "principal", {}).get("email", "agent-scheduler")
    audit_log.record(actor, "agent_schedule_deleted", job_id)
    return {"job_id": job_id, "deleted": True}


@router.get("/agents/schedules/{job_id}/runs", tags=["agents"])
def list_agent_schedule_runs(job_id: str,
                             limit: int = Query(default=50, ge=1, le=200)) -> dict[str, object]:
    if store.get_schedule(job_id) is None:
        raise HTTPException(status_code=404, detail="Scheduled job not found")
    items = store.list_schedule_runs(job_id, limit)
    return {"job_id": job_id, "count": len(items), "items": items}


@router.get("/metrics", tags=["system"], include_in_schema=True)
def prometheus_metrics() -> Response:
    """Expose process-local Prometheus metrics; protected by the API auth middleware."""
    from nexora.observability import request_metrics
    return Response(
        content=request_metrics.render(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )



@router.get("/system/database-schema", tags=["system"])
def database_schema_info() -> dict[str, object]:
    """Return the SQLite schema version and applied migration history."""
    return store.schema_info()


class AgentQueueInput(APIInput):
    agent_name: str = Field(default="local-agent", min_length=1, max_length=100)
    tool_name: str = Field(min_length=1, max_length=100)
    input_data: dict[str, object] = Field(default_factory=dict)
    approved: bool = False
    max_attempts: int = Field(default=3, ge=1, le=10)


@router.post("/agents/queue", tags=["agents"], status_code=202)
def enqueue_agent_task(payload: AgentQueueInput) -> dict[str, object]:
    try:
        task = agent_runtime.enqueue(payload.agent_name, payload.tool_name,
                                     payload.input_data, payload.approved, payload.max_attempts)
    except PermissionDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return task.__dict__


@router.post("/agents/queue/run-next", tags=["agents"])
def run_next_queued_task() -> dict[str, object]:
    task = agent_runtime.run_next()
    return {"processed": task is not None, "task": task.__dict__ if task else None}


@router.post("/agents/tasks/{task_id}/cancel", tags=["agents"])
def cancel_queued_agent_task(task_id: str) -> dict[str, object]:
    if not agent_runtime.cancel(task_id):
        raise HTTPException(status_code=409, detail="Task is not queued or does not exist")
    return {"task_id": task_id, "status": "cancelled"}


@router.post("/agents/tasks/{task_id}/retry", tags=["agents"])
def retry_failed_agent_task(task_id: str) -> dict[str, object]:
    if not agent_runtime.retry(task_id):
        raise HTTPException(status_code=409, detail="Only failed tasks can be retried")
    return {"task_id": task_id, "status": "queued"}


# AI governance endpoints. Evaluation prompts are never persisted by this API.
class AIEvaluationCaseInput(APIInput):
    case_id: str = Field(min_length=1, max_length=80)
    prompt: str = Field(min_length=1, max_length=4000)
    expected_contains: str | None = Field(default=None, max_length=2000)
    expected_exact: str | None = Field(default=None, max_length=4000)


class AIEvaluationInput(APIInput):
    provider: str = Field(pattern="^(local|ollama|openai|anthropic|gemini|openai-compatible)$")
    cases: list[AIEvaluationCaseInput] = Field(min_length=1, max_length=20)


@router.get("/ai/providers", tags=["ai"])
def list_ai_providers() -> dict[str, object]:
    from nexora.ai.governance import provider_registry
    items = provider_registry()
    return {"count": len(items), "items": items}


@router.post("/ai/generate/auto", tags=["ai"])
def ai_generate_auto(payload: AIRequest) -> dict[str, object]:
    from nexora.ai.governance import generate_with_policy
    try:
        result, attempts = generate_with_policy(payload.prompt)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"provider": result.provider, "model": result.model,
            "text": result.text, "attempts": attempts,
            "disclaimer": result.disclaimer}


@router.post("/ai/evaluate", tags=["ai"])
def evaluate_ai_provider(payload: AIEvaluationInput) -> dict[str, object]:
    from nexora.ai.governance import EvaluationCase, evaluate_provider
    cases = [EvaluationCase(**item.model_dump()) for item in payload.cases]
    try:
        return evaluate_provider(payload.provider, cases)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/auth/mfa", tags=["identity"])
def get_mfa_status(request: Request) -> dict[str, bool]:
    principal = getattr(request.state, "principal", {})
    user_id = principal.get("user_id")
    if not user_id or user_id in {"system", "developer"}:
        raise HTTPException(status_code=403, detail="MFA requires an individual user account")
    return mfa_service.status(user_id)


@router.post("/auth/mfa/setup", tags=["identity"])
def begin_mfa_setup(request: Request) -> dict[str, str]:
    principal = getattr(request.state, "principal", {})
    user_id = principal.get("user_id")
    if not user_id or user_id in {"system", "developer"}:
        raise HTTPException(status_code=403, detail="MFA requires an individual user account")
    try:
        return mfa_service.begin_setup(user_id, principal.get("email", "user"))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/auth/mfa/confirm", tags=["identity"])
def confirm_mfa_setup(payload: MFAConfirmInput, request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    user_id = principal.get("user_id")
    if not user_id or user_id in {"system", "developer"}:
        raise HTTPException(status_code=403, detail="MFA requires an individual user account")
    try:
        result = mfa_service.confirm_setup(user_id, payload.code)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit_log.record(principal.get("email", user_id), "identity_mfa_enabled", user_id)
    return result


@router.post("/auth/mfa/disable", tags=["identity"])
def disable_mfa(payload: MFADisableInput, request: Request) -> dict[str, bool]:
    principal = getattr(request.state, "principal", {})
    user_id = principal.get("user_id")
    if not user_id or user_id in {"system", "developer"}:
        raise HTTPException(status_code=403, detail="MFA requires an individual user account")
    if not mfa_service.disable(user_id, payload.password, payload.code):
        raise HTTPException(status_code=401, detail="Password or MFA code is invalid")
    audit_log.record(principal.get("email", user_id), "identity_mfa_disabled", user_id)
    return {"enabled": False}


@router.get("/auth/saml/login", tags=["identity"])
async def saml_login(request: Request):
    from fastapi.responses import RedirectResponse
    from nexora.security.saml import build_saml_auth, saml_configured
    if not saml_configured():
        raise HTTPException(status_code=503, detail="SAML is not configured")
    try:
        auth = build_saml_auth(request)
        target = auth.login()
        request.session["saml_request_id"] = auth.get_last_request_id()
        return RedirectResponse(target, status_code=303)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="SAML authentication could not start") from exc


@router.get("/auth/saml/metadata", tags=["identity"])
def saml_metadata(request: Request) -> Response:
    from nexora.security.saml import build_saml_auth, saml_configured
    if not saml_configured():
        raise HTTPException(status_code=503, detail="SAML is not configured")
    try:
        auth = build_saml_auth(request)
        metadata = auth.get_settings().get_sp_metadata()
        errors = auth.get_settings().validate_metadata(metadata)
        if errors:
            raise ValueError("Generated SAML metadata failed validation")
        return Response(content=metadata, media_type="application/samlmetadata+xml")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="SAML metadata is unavailable") from exc


@router.post("/auth/saml/acs", tags=["identity"])
async def saml_acs(request: Request):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    from nexora.config import settings
    from nexora.security.saml import build_saml_auth, saml_configured, verified_attribute
    if not saml_configured():
        raise HTTPException(status_code=503, detail="SAML is not configured")
    try:
        form = await request.form()
        post_data = {key: str(value) for key, value in form.items()
                     if isinstance(value, (str, int, float))}
        if "SAMLResponse" not in post_data:
            raise PermissionError("SAML response is missing")
        request_id = request.session.pop("saml_request_id", None)
        if not request_id:
            raise PermissionError("SAML login request state is missing or expired")
        auth = build_saml_auth(request, post_data=post_data)
        auth.process_response(request_id=request_id)
        errors = auth.get_errors()
        if errors or not auth.is_authenticated():
            raise PermissionError("SAML assertion validation failed")
        attributes = auth.get_attributes()
        email_values = attributes.get(settings.saml_email_attribute, [])
        if not isinstance(email_values, list):
            email_values = [email_values]
        email = next((str(value).strip() for value in email_values
                      if isinstance(value, str) and value.strip()), "")
        verified = settings.saml_trust_idp_email_verification or verified_attribute(
            attributes, settings.saml_email_verified_attribute)
        if not email or not verified:
            raise PermissionError("SAML assertion must provide an explicitly trusted verified email")
        subject = auth.get_nameid()
        issuer = settings.saml_idp_entity_id
        if not subject or len(subject) > 255:
            raise PermissionError("SAML NameID is missing or invalid")
        mfa = verified_attribute(attributes, settings.saml_mfa_attribute)
        result = identity_store.login_oidc(
            issuer, str(subject), email, True,
            settings.saml_default_workspace_id, mfa)
        request.session.clear()
        return RedirectResponse(
            url=f"/dashboard#saml_access_token={quote(result['access_token'])}",
            status_code=303)
    except PermissionError as exc:
        request.session.clear()
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        request.session.clear()
        raise HTTPException(status_code=401, detail="SAML assertion could not be accepted") from exc


@router.get("/workspaces/current", tags=["workspaces"])
def current_workspace(request: Request) -> dict[str, object]:
    workspace_id = getattr(request.state, "principal", {}).get("workspace_id", "default")
    workspace = identity_store.get_workspace(workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


@router.post("/workspaces", tags=["workspaces"], status_code=201)
def create_workspace(payload: WorkspaceCreateInput, request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    from nexora.config import settings
    if settings.require_email_verification:
        from nexora.security.email import smtp_configured
        if not smtp_configured():
            raise HTTPException(status_code=503, detail="SMTP must be configured before creating unverified workspace owners")
    try:
        created = identity_store.create_workspace(
            payload.name, payload.owner_email, payload.owner_password
        )
        _send_verification_for_user(created["owner"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Workspace owner verification email could not be sent") from exc
    audit_log.record(principal.get("email", "admin"), "workspace_created",
                     created["workspace"]["workspace_id"],
                     details={"owner_user_id": created["owner"]["user_id"]})
    return created


class AIToolAgentInput(APIInput):
    provider: str = Field(pattern="^(openai|anthropic|gemini|ollama|openai-compatible)$")
    prompt: str = Field(min_length=1, max_length=12000)
    max_tool_calls: int = Field(default=5, ge=1, le=5)
    allowed_tools: list[str] | None = Field(default=None, max_length=12)


@router.get("/ai/tools", tags=["ai"])
def list_ai_tools() -> dict[str, object]:
    from nexora.ai.tool_agent import list_safe_tools
    items = list_safe_tools()
    return {"count": len(items), "items": items,
            "policy": "Only registered tools that do not require operator approval are exposed."}


@router.post("/ai/agent-run", tags=["ai-agents"])
def run_ai_tool_agent(payload: AIToolAgentInput, request: Request) -> dict[str, object]:
    from nexora.ai.tool_agent import run_tool_agent
    principal = getattr(request.state, "principal", {})
    try:
        result = run_tool_agent(
            payload.provider, payload.prompt, payload.max_tool_calls,
            payload.allowed_tools, principal.get("email", "ai-agent"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return result


@router.post("/auth/password-reset/request", tags=["identity"])
def request_password_reset(payload: PasswordResetRequestInput) -> dict[str, str]:
    from nexora.security.email import send_password_reset_email, smtp_configured
    if not smtp_configured():
        raise HTTPException(status_code=503, detail="Password recovery email delivery is not configured")
    try:
        reset = identity_store.create_password_reset_token(payload.email)
    except ValueError:
        # Invalid addresses receive the same generic response as unknown accounts.
        reset = None
    if reset:
        try:
            send_password_reset_email(reset["email"], reset["token"])
        except Exception as exc:
            identity_store.revoke_password_reset_token(reset["token"])
            raise HTTPException(status_code=503, detail="Password recovery email could not be sent") from exc
    return {"message": "If the account exists, a password reset email has been sent."}


@router.post("/auth/password-reset/confirm", tags=["identity"])
def confirm_password_reset(payload: PasswordResetConfirmInput) -> dict[str, str]:
    try:
        changed = identity_store.reset_password(payload.token, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not changed:
        raise HTTPException(status_code=400, detail="Password reset token is invalid or expired")
    return {"message": "Password updated. Sign in again; all existing sessions were revoked."}


class AIModelRegisterInput(APIInput):
    provider: str = Field(pattern="^(openai|anthropic|gemini|ollama|openai-compatible)$")
    model_name: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=64)
    metadata: dict[str, object] = Field(default_factory=dict)


class AIModelEnabledInput(APIInput):
    enabled: bool


class AIModelLifecycleInput(APIInput):
    target_stage: str = Field(pattern="^(development|candidate|production|retired)$")
    reason: str = Field(min_length=5, max_length=500)


class AIModelEvaluationInput(APIInput):
    suite_name: str = Field(default="nexora_core_smoke_v1", min_length=1, max_length=80)
    cases: list[AIEvaluationCaseInput] = Field(default_factory=list, max_length=20)


@router.get("/ai/models", tags=["ai-model-registry"])
def list_registered_ai_models() -> dict[str, object]:
    from nexora.ai.model_registry import list_models
    from nexora.ai.governance import provider_registry
    return {"providers": provider_registry(), "registered_models": list_models()}


@router.post("/ai/models", tags=["ai-model-registry"], status_code=201)
def register_ai_model(payload: AIModelRegisterInput, request: Request) -> dict[str, object]:
    import sqlite3
    from nexora.ai.model_registry import register_model
    actor = getattr(request.state, "principal", {}).get("email", "admin")
    try:
        return register_model(payload.provider, payload.model_name, payload.version,
                              payload.metadata, actor)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="This provider/model/version is already registered") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/ai/models/{model_id}", tags=["ai-model-registry"])
def update_ai_model(model_id: str, payload: AIModelEnabledInput) -> dict[str, object]:
    from nexora.ai.model_registry import set_model_enabled
    model = set_model_enabled(model_id, payload.enabled)
    if model is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    return model


@router.post("/ai/models/{model_id}/lifecycle", tags=["ai-model-registry"])
def transition_registered_ai_model(model_id: str, payload: AIModelLifecycleInput,
                                   request: Request) -> dict[str, object]:
    from nexora.ai.model_registry import transition_model_stage
    actor = getattr(request.state, "principal", {}).get("email", "admin")
    try:
        model = transition_model_stage(
            model_id, payload.target_stage, actor, payload.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if model is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    return model


@router.get("/ai/models/{model_id}/lifecycle/history", tags=["ai-model-registry"])
def list_ai_model_lifecycle_history(model_id: str) -> dict[str, object]:
    from nexora.ai.model_registry import get_model, list_model_stage_history
    if get_model(model_id) is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    items = list_model_stage_history(model_id)
    return {"count": len(items), "items": items}


@router.post("/ai/models/{model_id}/evaluate", tags=["ai-model-registry"])
def evaluate_registered_ai_model(model_id: str, payload: AIModelEvaluationInput,
                                 request: Request) -> dict[str, object]:
    from nexora.ai.governance import EvaluationCase
    from nexora.ai.model_registry import evaluate_registered_model
    actor = getattr(request.state, "principal", {}).get("email", "operator")
    cases = [EvaluationCase(**item.model_dump()) for item in payload.cases]
    try:
        return evaluate_registered_model(model_id, payload.suite_name, cases, actor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Model evaluation could not be completed") from exc


@router.get("/ai/models/{model_id}/evaluations", tags=["ai-model-registry"])
def list_registered_model_evaluations(model_id: str,
                                      limit: int = Query(default=50, ge=1, le=200)) -> dict[str, object]:
    from nexora.ai.model_registry import get_model, list_evaluation_runs
    if get_model(model_id) is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    items = list_evaluation_runs(model_id, limit)
    return {"count": len(items), "items": items}


@router.post("/auth/email-verification/request", tags=["identity"])
def request_email_verification(payload: PasswordResetRequestInput) -> dict[str, str]:
    from nexora.security.email import send_email_verification_email, smtp_configured
    if not smtp_configured():
        raise HTTPException(status_code=503, detail="Email verification delivery is not configured")
    try:
        verification = identity_store.create_email_verification_token(payload.email)
    except ValueError:
        verification = None
    if verification:
        try:
            send_email_verification_email(verification["email"], verification["token"])
        except Exception as exc:
            identity_store.revoke_email_verification_token(verification["token"])
            raise HTTPException(status_code=503, detail="Verification email could not be sent") from exc
    return {"message": "If the account needs verification, a verification email has been sent."}


@router.post("/auth/email-verification/confirm", tags=["identity"])
def confirm_email_verification(payload: EmailVerificationConfirmInput) -> dict[str, str]:
    if not identity_store.verify_email_token(payload.token):
        raise HTTPException(status_code=400, detail="Email verification token is invalid or expired")
    return {"message": "Email verified. You can now sign in."}


@router.get("/auth/oidc/login", tags=["identity"])
async def oidc_login(request: Request):
    import secrets
    from nexora.config import settings
    from nexora.security.oidc import create_oidc_client, oidc_configured
    if not oidc_configured():
        raise HTTPException(status_code=503, detail="OpenID Connect is not configured")
    try:
        client = create_oidc_client()
        nonce = secrets.token_urlsafe(32)
        return await client.authorize_redirect(
            request, redirect_uri=settings.oidc_redirect_uri, nonce=nonce
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="OpenID Connect authorization could not start") from exc


@router.get("/auth/oidc/callback", tags=["identity"])
async def oidc_callback(request: Request):
    from urllib.parse import quote
    from fastapi.responses import RedirectResponse
    from nexora.config import settings
    from nexora.security.oidc import create_oidc_client, oidc_configured
    if not oidc_configured():
        raise HTTPException(status_code=503, detail="OpenID Connect is not configured")
    try:
        client = create_oidc_client()
        token = await client.authorize_access_token(request)
        userinfo = token.get("userinfo")
        if not userinfo:
            userinfo = await client.userinfo(token=token)
        issuer_claim = userinfo.get("iss")
        if issuer_claim and issuer_claim.rstrip("/") != settings.oidc_issuer.rstrip("/"):
            raise PermissionError("OIDC issuer mismatch")
        subject = userinfo.get("sub")
        email = userinfo.get("email")
        email_verified = userinfo.get("email_verified") in (True, "true", "True", 1)
        amr = userinfo.get("amr", [])
        if isinstance(amr, str):
            amr = [amr]
        idp_mfa = bool(set(amr or []) & {"mfa", "otp", "hwk", "swk"})
        if not subject or not email or not email_verified:
            raise PermissionError("OIDC identity must include a verified email and subject")
        result = identity_store.login_oidc(
            settings.oidc_issuer, str(subject), str(email), True,
            settings.oidc_default_workspace_id, idp_mfa,
        )
        request.session.clear()
        return RedirectResponse(
            url=f"/dashboard#oidc_access_token={quote(result['access_token'])}",
            status_code=303,
        )
    except Exception as exc:
        request.session.clear()
        raise HTTPException(
            status_code=401,
            detail="OpenID Connect sign-in failed or the identity claims were rejected",
        ) from exc


@router.get("/ai/metrics/runtime", tags=["ai-observability"])
def get_ai_runtime_metrics(
    window_hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, object]:
    from nexora.ai.observability import runtime_metrics
    return runtime_metrics(window_hours)


@router.get("/ai/models/{model_id}/health", tags=["ai-observability"])
def get_ai_model_health(model_id: str) -> dict[str, object]:
    from nexora.ai.observability import model_health
    health = model_health(model_id)
    if health is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    return health


@router.get("/ai/benchmarks", tags=["ai-model-registry"])
def list_ai_benchmark_suites() -> dict[str, object]:
    from nexora.ai.benchmarks import list_benchmark_suites
    items = list_benchmark_suites()
    return {"count": len(items), "items": items,
            "note": "Built-in smoke suites are reproducible internal checks, not external standardized benchmarks."}


@router.get("/scim/v2/ServiceProviderConfig", tags=["SCIM"])
def scim_service_provider_config() -> dict[str, object]:
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
        "patch": {"supported": True},
        "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "filter": {"supported": True, "maxResults": 200},
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        "etag": {"supported": False},
        "authenticationSchemes": [{
            "type": "oauthbearertoken", "name": "SCIM Bearer Token",
            "description": "Dedicated workspace-scoped SCIM service bearer token.",
            "primary": True,
        }],
    }


@router.get("/scim/v2/ResourceTypes", tags=["SCIM"])
def scim_resource_types() -> dict[str, object]:
    resources = [
        {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"],
            "id": "User", "name": "User", "endpoint": "/api/v1/scim/v2/Users",
            "schema": "urn:ietf:params:scim:schemas:core:2.0:User",
            "schemaExtensions": [],
        },
        {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"],
            "id": "Group", "name": "Group", "endpoint": "/api/v1/scim/v2/Groups",
            "schema": "urn:ietf:params:scim:schemas:core:2.0:Group",
            "schemaExtensions": [],
        },
    ]
    return {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
        "totalResults": len(resources), "startIndex": 1,
        "itemsPerPage": len(resources), "Resources": resources,
    }


@router.get("/scim/v2/Schemas", tags=["SCIM"])
def scim_schemas() -> dict[str, object]:
    user_attributes = [
        {"name": "id", "type": "string", "multiValued": False, "required": True,
         "mutability": "readOnly", "returned": "always", "uniqueness": "global"},
        {"name": "userName", "type": "string", "multiValued": False,
         "required": True, "caseExact": False, "mutability": "readWrite",
         "returned": "always", "uniqueness": "server"},
        {"name": "displayName", "type": "string", "multiValued": False,
         "required": False, "caseExact": False, "mutability": "readWrite",
         "returned": "default"},
        {"name": "externalId", "type": "string", "multiValued": False,
         "required": True, "caseExact": True, "mutability": "readWrite",
         "returned": "default", "uniqueness": "server"},
        {"name": "active", "type": "boolean", "multiValued": False,
         "required": False, "mutability": "readWrite", "returned": "default"},
        {"name": "emails", "type": "complex", "multiValued": True,
         "required": False, "mutability": "readOnly", "returned": "default",
         "subAttributes": [
             {"name": "value", "type": "string", "multiValued": False},
             {"name": "type", "type": "string", "multiValued": False},
             {"name": "primary", "type": "boolean", "multiValued": False},
         ]},
    ]
    group_attributes = [
        {"name": "id", "type": "string", "multiValued": False, "required": True,
         "mutability": "readOnly", "returned": "always", "uniqueness": "global"},
        {"name": "externalId", "type": "string", "multiValued": False,
         "required": True, "caseExact": True, "mutability": "readWrite",
         "returned": "default", "uniqueness": "server"},
        {"name": "displayName", "type": "string", "multiValued": False,
         "required": True, "caseExact": False, "mutability": "readWrite",
         "returned": "always"},
        {"name": "members", "type": "complex", "multiValued": True,
         "required": False, "mutability": "readWrite", "returned": "default",
         "subAttributes": [
             {"name": "value", "type": "string", "multiValued": False},
             {"name": "$ref", "type": "reference", "referenceTypes": ["User"]},
             {"name": "type", "type": "string", "multiValued": False},
             {"name": "display", "type": "string", "multiValued": False},
         ]},
    ]
    resources = [
        {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"],
         "id": "urn:ietf:params:scim:schemas:core:2.0:User", "name": "User",
         "description": "NEXORA-X workspace user resource",
         "attributes": user_attributes, "meta": {"resourceType": "Schema"}},
        {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"],
         "id": "urn:ietf:params:scim:schemas:core:2.0:Group", "name": "Group",
         "description": "NEXORA-X workspace group resource",
         "attributes": group_attributes, "meta": {"resourceType": "Schema"}},
    ]
    return {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
        "totalResults": len(resources), "startIndex": 1,
        "itemsPerPage": len(resources), "Resources": resources,
    }


class SCIMUserInput(APIInput):
    model_config = ConfigDict(populate_by_name=True, extra="ignore", allow_inf_nan=False)
    external_id: str = Field(alias="externalId", min_length=1, max_length=255)
    user_name: str = Field(alias="userName", min_length=3, max_length=254)
    display_name: str = Field(default="", alias="displayName", max_length=200)
    active: bool = True


class SCIMPatchInput(APIInput):
    Operations: list[dict[str, object]] = Field(min_length=1, max_length=20)


def _scim_user_resource(item: dict[str, object]) -> dict[str, object]:
    user = item["user"]
    email = user["email"]
    resource_id = item["id"]
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "id": resource_id,
        "externalId": item["external_id"],
        "userName": email,
        "displayName": item["display_name"],
        "active": item["active"],
        "emails": [{"value": email, "type": "work", "primary": True}],
        "meta": {
            "resourceType": "User",
            "created": item["created_at"],
            "lastModified": item["updated_at"],
            "location": f"/api/v1/scim/v2/Users/{resource_id}",
        },
    }


@router.get("/scim/v2/Users", tags=["SCIM"])
def scim_list_users(
    filter: str | None = None,
    startIndex: int = Query(default=1, ge=1, le=1000000),
    count: int = Query(default=100, ge=0, le=200),
) -> dict[str, object]:
    workspace_id = settings.scim_workspace_id
    email = None
    if filter:
        match = re.fullmatch(r'\s*userName\s+eq\s+"([^"]{1,254})"\s*', filter, re.I)
        if not match:
            raise HTTPException(status_code=400, detail="Only SCIM userName eq filters are supported")
        email = match.group(1).strip().lower()
    total = identity_store.count_scim_users(workspace_id, email)
    page = identity_store.list_scim_users(
        limit=count, workspace_id=workspace_id, offset=startIndex - 1,
        user_name=email,
    ) if count else []
    return {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
        "totalResults": total,
        "startIndex": startIndex,
        "itemsPerPage": len(page),
        "Resources": [_scim_user_resource(item) for item in page],
    }


@router.post("/scim/v2/Users", tags=["SCIM"], status_code=201)
def scim_create_user(payload: SCIMUserInput, response: Response) -> dict[str, object]:
    try:
        item = identity_store.provision_scim_user(
            payload.external_id, payload.user_name, payload.display_name,
            payload.active, settings.scim_workspace_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    response.headers["Location"] = f"/api/v1/scim/v2/Users/{item['id']}"
    return _scim_user_resource(item)


@router.get("/scim/v2/Users/{scim_id}", tags=["SCIM"])
def scim_get_user(scim_id: str) -> dict[str, object]:
    item = identity_store.get_scim_user(scim_id, settings.scim_workspace_id)
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM user not found")
    return _scim_user_resource(item)


@router.put("/scim/v2/Users/{scim_id}", tags=["SCIM"])
def scim_replace_user(scim_id: str, payload: SCIMUserInput) -> dict[str, object]:
    existing = identity_store.get_scim_user(scim_id, settings.scim_workspace_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="SCIM user not found")
    if (payload.external_id != existing["external_id"]
            or payload.user_name.strip().lower() != existing["user"]["email"].lower()):
        raise HTTPException(status_code=400, detail="SCIM replacement cannot change externalId or userName")
    try:
        item = identity_store.update_scim_user(
            scim_id, settings.scim_workspace_id,
            active=payload.active, display_name=payload.display_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM user not found")
    return _scim_user_resource(item)


@router.patch("/scim/v2/Users/{scim_id}", tags=["SCIM"])
def scim_patch_user(scim_id: str, payload: SCIMPatchInput) -> dict[str, object]:
    active = None
    display_name = None
    for operation in payload.Operations:
        op = str(operation.get("op", "")).lower()
        path = str(operation.get("path", "")).lower()
        value = operation.get("value")
        if op not in {"replace", "add"}:
            raise HTTPException(status_code=400, detail="SCIM supports replace/add operations only")
        if path == "active" and isinstance(value, bool):
            active = value
        elif path == "displayname" and isinstance(value, str):
            display_name = value
        else:
            raise HTTPException(status_code=400, detail="Unsupported SCIM patch path or value")
    try:
        item = identity_store.update_scim_user(
            scim_id, settings.scim_workspace_id, active, display_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM user not found")
    return _scim_user_resource(item)


@router.delete("/scim/v2/Users/{scim_id}", tags=["SCIM"], status_code=204)
def scim_deactivate_user(scim_id: str) -> Response:
    try:
        item = identity_store.update_scim_user(
            scim_id, settings.scim_workspace_id, active=False
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM user not found")
    return Response(status_code=204)



class SCIMGroupInput(APIInput):
    model_config = ConfigDict(populate_by_name=True, extra="ignore", allow_inf_nan=False)
    external_id: str = Field(alias="externalId", min_length=1, max_length=255)
    display_name: str = Field(alias="displayName", min_length=1, max_length=200)
    members: list[dict[str, object]] = Field(default_factory=list, max_length=500)


def _scim_group_resource(item: dict[str, object]) -> dict[str, object]:
    group_id = item["id"]
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
        "id": group_id,
        "externalId": item["external_id"],
        "displayName": item["display_name"],
        "members": item["members"],
        "meta": {
            "resourceType": "Group",
            "created": item["created_at"],
            "lastModified": item["updated_at"],
            "location": f"/api/v1/scim/v2/Groups/{group_id}",
        },
    }


def _scim_member_ids(members: list[dict[str, object]]) -> list[str]:
    result = []
    for member in members:
        value = member.get("value")
        if not isinstance(value, str) or not value:
            raise HTTPException(status_code=400, detail="Each SCIM group member requires a user resource value")
        result.append(value)
    return result


@router.get("/scim/v2/Groups", tags=["SCIM"])
def scim_list_groups(
    filter: str | None = None,
    startIndex: int = Query(default=1, ge=1, le=1000000),
    count: int = Query(default=100, ge=0, le=200),
) -> dict[str, object]:
    workspace_id = settings.scim_workspace_id
    display_name = None
    external_id = None
    if filter:
        match = re.fullmatch(r'\s*(displayName|externalId)\s+eq\s+"([^"]{1,255})"\s*',
                             filter, re.I)
        if not match:
            raise HTTPException(status_code=400, detail="Only SCIM displayName eq and externalId eq filters are supported")
        if match.group(1).lower() == "displayname":
            display_name = match.group(2)
        else:
            external_id = match.group(2)
    total = identity_store.count_scim_groups(workspace_id, display_name, external_id)
    items = identity_store.list_scim_groups(
        limit=count, offset=startIndex - 1, workspace_id=workspace_id,
        display_name=display_name, external_id=external_id,
    ) if count else []
    return {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
        "totalResults": total, "startIndex": startIndex,
        "itemsPerPage": len(items),
        "Resources": [_scim_group_resource(item) for item in items],
    }


@router.post("/scim/v2/Groups", tags=["SCIM"], status_code=201)
def scim_create_group(payload: SCIMGroupInput, response: Response) -> dict[str, object]:
    try:
        item = identity_store.create_scim_group(
            payload.external_id, payload.display_name,
            _scim_member_ids(payload.members), settings.scim_workspace_id,
            role_mapping=settings.scim_role_mapping_data(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response.headers["Location"] = f"/api/v1/scim/v2/Groups/{item['id']}"
    return _scim_group_resource(item)


@router.get("/scim/v2/Groups/{group_id}", tags=["SCIM"])
def scim_get_group(group_id: str) -> dict[str, object]:
    item = identity_store.get_scim_group(group_id, settings.scim_workspace_id)
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM group not found")
    return _scim_group_resource(item)


@router.put("/scim/v2/Groups/{group_id}", tags=["SCIM"])
def scim_replace_group(group_id: str, payload: SCIMGroupInput) -> dict[str, object]:
    existing = identity_store.get_scim_group(group_id, settings.scim_workspace_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="SCIM group not found")
    if payload.external_id != existing["external_id"]:
        raise HTTPException(status_code=400, detail="SCIM replacement cannot change externalId")
    try:
        item = identity_store.update_scim_group(
            group_id, settings.scim_workspace_id,
            display_name=payload.display_name,
            replace_members=_scim_member_ids(payload.members),
            role_mapping=settings.scim_role_mapping_data(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM group not found")
    return _scim_group_resource(item)


@router.patch("/scim/v2/Groups/{group_id}", tags=["SCIM"])
def scim_patch_group(group_id: str, payload: SCIMPatchInput) -> dict[str, object]:
    display_name = None
    add_members: list[str] = []
    remove_members: list[str] = []
    replace_members: list[str] | None = None
    for operation in payload.Operations:
        op = str(operation.get("op", "")).lower()
        path = str(operation.get("path", "")).lower()
        value = operation.get("value")
        if op not in {"add", "replace", "remove"}:
            raise HTTPException(status_code=400, detail="Unsupported SCIM group patch operation")
        if path == "displayname" and op in {"add", "replace"} and isinstance(value, str):
            display_name = value
        elif path == "members" and op in {"add", "replace"} and isinstance(value, list):
            member_ids = _scim_member_ids(value)
            if op == "replace":
                replace_members = member_ids
            else:
                add_members.extend(member_ids)
        elif path.startswith("members[") and op == "remove":
            match = re.fullmatch(r'members\[value\s+eq\s+"([^"]{1,255})"\]', path, re.I)
            if not match:
                raise HTTPException(status_code=400, detail="Unsupported SCIM member removal filter")
            remove_members.append(match.group(1))
        else:
            raise HTTPException(status_code=400, detail="Unsupported SCIM group patch path or value")
    try:
        item = identity_store.update_scim_group(
            group_id, settings.scim_workspace_id, display_name,
            add_members, remove_members, replace_members,
            role_mapping=settings.scim_role_mapping_data(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="SCIM group not found")
    return _scim_group_resource(item)


@router.delete("/scim/v2/Groups/{group_id}", tags=["SCIM"], status_code=204)
def scim_delete_group(group_id: str) -> Response:
    if not identity_store.delete_scim_group(
            group_id, settings.scim_workspace_id,
            role_mapping=settings.scim_role_mapping_data(),
        ):
        raise HTTPException(status_code=404, detail="SCIM group not found")
    return Response(status_code=204)


# General-purpose state-space simulation; execution is numerical only.
class StateSpaceSimulationInput(APIInput):
    A: list[list[float]] = Field(min_length=1, max_length=32)
    B: list[list[float]] = Field(min_length=1, max_length=32)
    C: list[list[float]] = Field(min_length=1, max_length=32)
    D: list[list[float]] = Field(min_length=1, max_length=32)
    initial_state: list[float] = Field(min_length=1, max_length=32)
    input_vector: list[float] = Field(min_length=1, max_length=32)
    input_sequence: list[list[float]] | None = Field(default=None, max_length=5000)
    dt: float = Field(gt=0, le=10)
    steps: int = Field(ge=1, le=5000)

@router.post("/simulation/state-space", tags=["simulation"])
def run_state_space_simulation(payload: StateSpaceSimulationInput) -> dict[str, object]:
    from nexora.simulation.state_space import simulate_state_space
    try:
        return simulate_state_space(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.post("/digital-twins/{twin_id}/simulate", tags=["digital-twins"])
def simulate_digital_twin(twin_id: str, payload: StateSpaceSimulationInput) -> dict[str, object]:
    snapshot = digital_twin.get(twin_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Digital twin not found")
    state = snapshot.get("state", {})
    initial_state = state.get("state_vector") if isinstance(state, dict) else None
    if initial_state is None:
        initial_state = payload.initial_state
    from nexora.simulation.state_space import simulate_state_space
    try:
        model = payload.model_dump()
        model["initial_state"] = initial_state
        result = simulate_state_space(**model)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "twin_id": twin_id,
        "source_snapshot_updated_at": snapshot.get("updated_at"),
        "initial_state_source": "digital_twin_state_vector" if isinstance(state, dict) and state.get("state_vector") is not None else "request_payload",
        "simulation": result,
        "state_persisted": False,
    }


class AIProviderProbeInput(APIInput):
    provider: str = Field(pattern="^(ollama|openai|anthropic|gemini|openai-compatible)$")


@router.post("/ai/providers/probe", tags=["ai"])
def probe_ai_provider(payload: AIProviderProbeInput, request: Request) -> dict[str, object]:
    """Perform one explicit minimal generation request to verify provider reachability."""
    from time import perf_counter
    from datetime import datetime, timezone
    from nexora.security.audit import audit_log
    from nexora.ai.governance import _record_runtime_event

    actor = getattr(request.state, "principal", {}).get("user_id", "unknown")
    started = perf_counter()
    model = "unknown"
    try:
        provider = get_provider(payload.provider)
        model = str(getattr(provider, "model", "configured"))
        result = provider.generate("Reply with exactly: NEXORA_PROVIDER_READY")
        elapsed = round((perf_counter() - started) * 1000, 2)
        matches = result.text.strip() == "NEXORA_PROVIDER_READY"
        _record_runtime_event(payload.provider, result.model or model, "success", elapsed)
        audit_log.record(actor, "ai_provider_probe", payload.provider,
                         details={"model": result.model, "matched_probe": matches})
        return {
            "provider": payload.provider, "model": result.model,
            "status": "reachable", "latency_ms": elapsed,
            "probe_response_matched": matches,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "note": "A minimal provider request completed. This does not certify model quality.",
        }
    except Exception as exc:
        elapsed = round((perf_counter() - started) * 1000, 2)
        _record_runtime_event(payload.provider, model, "failed", elapsed, type(exc).__name__)
        audit_log.record(actor, "ai_provider_probe", payload.provider,
                         outcome="failed", details={"error_type": type(exc).__name__})
        raise HTTPException(status_code=503, detail={
            "message": "AI provider probe failed", "error_type": type(exc).__name__,
            "provider": payload.provider, "latency_ms": elapsed,
        }) from None


// Tenant-scoped backup operations. Restore is intentionally an offline maintenance
// operation: replacing a live SQLite database from an API request is unsafe.
class WorkspaceBackupInput(APIInput):
    mode: str = Field(default="full", pattern="^(full|incremental)$")
    parent_id: str | None = Field(default=None, min_length=32, max_length=32)


def _workspace_backup_engine():
    from nexora.storage.backup_engine import BackupEngine
    if settings.backup_encryption_key is None:
        raise HTTPException(status_code=503, detail="NEXORA_BACKUP_ENCRYPTION_KEY must be configured before backups are enabled")
    key = settings.backup_encryption_key.get_secret_value().encode("utf-8")
    try:
        return BackupEngine(settings.backup_directory, encryption_key=key, immutable=True)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Backup encryption configuration is invalid") from exc


@router.get("/backups", tags=["backup"])
def list_workspace_backups(request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    tenant_id = str(principal.get("workspace_id", "default"))
    engine = _workspace_backup_engine()
    items = engine.list_backups(tenant_id=tenant_id)
    return {
        "tenant_id": tenant_id,
        "count": len(items),
        "items": items,
        "encryption_configured": settings.backup_encryption_key is not None,
        "repository": settings.backup_directory,
        "note": "Only this workspace's backup manifests are listed.",
    }


@router.post("/backups", tags=["backup"], status_code=201)
def create_workspace_backup(payload: WorkspaceBackupInput, request: Request) -> dict[str, object]:
    import tempfile
    from pathlib import Path
    from nexora.storage.maintenance import backup_database
    from nexora.storage.workspace_maintenance import workspace_database_path
    principal = getattr(request.state, "principal", {})
    tenant_id = str(principal.get("workspace_id", "default"))
    source = (Path(settings.database_path) if tenant_id == "default"
              else workspace_database_path(settings.database_path, tenant_id))
    if not source.is_file():
        raise HTTPException(status_code=404, detail="Workspace database does not exist")
    engine = _workspace_backup_engine()
    if payload.mode == "incremental" and not payload.parent_id:
        raise HTTPException(status_code=422, detail="Incremental backup requires parent_id")
    if payload.mode == "full" and payload.parent_id:
        raise HTTPException(status_code=422, detail="Full backup cannot specify parent_id")
    try:
        with tempfile.TemporaryDirectory(prefix="nexora-db-snapshot-") as temporary:
            snapshot = Path(temporary) / "workspace.sqlite"
            backup_database(str(source), str(snapshot))
            result = engine.create_backup(
                {"database/workspace.sqlite": snapshot},
                tenant_id=tenant_id, mode=payload.mode,
                parent_id=payload.parent_id,
                metadata={"source_type": "sqlite-online-backup"},
            )
        from nexora.security.audit import audit_log
        audit_log.record(principal.get("user_id", "unknown"), "workspace_backup_created",
                         result["backup_id"], details={
                             "tenant_id": tenant_id, "mode": payload.mode,
                             "encrypted": result["encrypted"],
                         })
        return result
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/backups/{backup_id}/verify", tags=["backup"])
def verify_workspace_backup(backup_id: str, request: Request) -> dict[str, object]:
    principal = getattr(request.state, "principal", {})
    tenant_id = str(principal.get("workspace_id", "default"))
    try:
        result = _workspace_backup_engine().verify_backup(backup_id, tenant_id=tenant_id)
        from nexora.security.audit import audit_log
        audit_log.record(principal.get("user_id", "unknown"), "workspace_backup_verified",
                         backup_id, details={"tenant_id": tenant_id, "integrity": result["integrity"]})
        return result
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail="Backup not found") from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
