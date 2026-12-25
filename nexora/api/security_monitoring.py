"""Central security event ingestion and read-only audit APIs."""
from __future__ import annotations
import asyncio, contextlib, hashlib, hmac, ipaddress, json, logging, os, sqlite3
from datetime import datetime, timezone
from uuid import UUID
from pathlib import Path
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from nexora.config import settings
from nexora.distributed.registry import node_registry
from nexora.security.remote_audit import RemoteAuditLedger, canonical_json

router = APIRouter(prefix="/api/v1/security", tags=["security-monitoring"])
audit_database_path = os.getenv("NEXORA_SECURITY_AUDIT_DB") or str(
    Path(settings.database_path).expanduser().with_name("nexora-security-audit.db"))
ledger = RemoteAuditLedger(
    audit_database_path,
    bytes.fromhex(os.environ["NEXORA_AUDIT_CHECKPOINT_KEY"])
    if os.getenv("NEXORA_AUDIT_CHECKPOINT_KEY") else None)

class SecurityEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    event_id: str
    sequence: int = Field(strict=True, ge=1)
    occurred_at: str
    category: str = Field(min_length=1, max_length=64)
    severity: str = Field(pattern="^(info|low|medium|high|critical)$")
    event_type: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=128)
    details: dict[str, object] = Field(default_factory=dict)

    @field_validator("event_id")
    @classmethod
    def valid_uuid(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("occurred_at")
    @classmethod
    def utc_timestamp(cls, value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("occurred_at must be an ISO-8601 timestamp") from exc
        if parsed.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        return value

    @model_validator(mode="after")
    def bounded_details(self):
        encoded = json.dumps(self.details, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(encoded) > 16384:
            raise ValueError("details must not exceed 16 KiB")
        return self

class SignedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: SecurityEvent
    signature: str = Field(pattern="^[0-9a-f]{64}$")

class CertificateBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint_sha256: str = Field(pattern="(?i)^([0-9a-f]{2}:?){32}$")

def _principal(request: Request) -> dict:
    principal = getattr(request.state, "principal", None)
    if not principal:
        raise HTTPException(401, "Authenticated user required")
    return principal

def _trusted_proxy(request: Request) -> bool:
    peer = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(peer)
        return any(address in ipaddress.ip_network(item, strict=False)
                   for item in settings.trusted_proxy_ips)
    except ValueError:
        return False

def _require_client_certificate(request: Request, workspace_id: str, node_id: str) -> None:
    required = os.getenv("NEXORA_REQUIRE_CLIENT_MTLS", "true").lower() in {"1", "true", "yes"}
    if not required:
        if settings.app_env.lower() == "production":
            raise HTTPException(503, "Client mTLS cannot be disabled in production")
        return
    if not _trusted_proxy(request):
        raise HTTPException(401, "A trusted mTLS-terminating gateway is required")
    fingerprint = request.headers.get("x-nexora-client-cert-sha256", "")
    if not ledger.certificate_matches(workspace_id, node_id, fingerprint):
        raise HTTPException(401, "Client certificate is missing, untrusted or revoked")

@router.post("/nodes/{node_id}/certificate", status_code=201)
def bind_node_certificate(node_id: str, payload: CertificateBinding,
                          request: Request) -> dict:
    principal = _principal(request)
    if principal.get("role") != "admin":
        raise HTTPException(403, "admin role required")
    workspace_id = str(principal.get("workspace_id") or "default")
    node = next((item for item in node_registry.list_nodes(workspace_id)
                 if item["node_id"] == node_id), None)
    if node is None:
        raise HTTPException(404, "Node not found")
    ledger.bind_certificate(workspace_id, node_id, payload.fingerprint_sha256,
                            datetime.now(timezone.utc).isoformat())
    return {"status": "bound", "node_id": node_id,
            "fingerprint_sha256": payload.fingerprint_sha256.replace(":", "").lower()}

@router.post("/nodes/events", status_code=202)
def ingest_security_event(payload: SignedEvent, request: Request) -> dict:
    authorization = request.headers.get("authorization", "")
    token = authorization[7:] if authorization.startswith("Bearer ") else ""
    node = node_registry.authenticate(token)
    if node is None:
        raise HTTPException(401, "Valid node credential required")
    workspace_id, node_id = str(node["workspace_id"]), str(node["node_id"])
    _require_client_certificate(request, workspace_id, node_id)
    event = payload.event.model_dump(mode="json")
    expected = hmac.new(token.encode("utf-8"), canonical_json(event), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, payload.signature):
        raise HTTPException(401, "Invalid event signature")
    try:
        result = ledger.append(workspace_id, node_id, event)
    except (ValueError, KeyError, TypeError, sqlite3.IntegrityError) as exc:
        raise HTTPException(409, "Duplicate sequence or invalid event") from exc
    try:
        archive = ledger.flush_archive(limit=1)
    except RuntimeError:
        archive = {"status": "error"}
    return {"accepted": True, **result, "archive": archive, "archive_status": ledger.archive_status()}


@router.get("/nodes")
def list_security_nodes(request: Request) -> dict:
    principal = _principal(request)
    workspace_id = str(principal.get("workspace_id") or "default")
    timeout = max(30, min(3600, int(os.getenv("NEXORA_NODE_HEARTBEAT_TIMEOUT_SECONDS", "90"))))
    now = datetime.now(timezone.utc)
    items = node_registry.list_nodes(workspace_id)
    for item in items:
        last_seen = item.get("last_seen_at")
        if item.get("status") != "revoked":
            try:
                seen = datetime.fromisoformat(str(last_seen).replace("Z", "+00:00"))
                age = max(0, int((now - seen.astimezone(timezone.utc)).total_seconds()))
            except (ValueError, TypeError):
                age = None
            item["heartbeat_age_seconds"] = age
            if age is None or age > timeout:
                item["status"] = "offline"
        else:
            item["heartbeat_age_seconds"] = None
    return {"count": len(items), "items": items, "heartbeat_timeout_seconds": timeout}

@router.get("/events")
def list_security_events(request: Request, node_id: str | None = None,
                         severity: str | None = None,
                         limit: int = Query(default=100, ge=1, le=500)) -> dict:
    principal = _principal(request)
    workspace_id = str(principal.get("workspace_id") or "default")
    items = ledger.list_events(workspace_id, node_id=node_id, severity=severity, limit=limit)
    return {"count": len(items), "items": items}

@router.get("/integrity")
def security_integrity(request: Request) -> dict:
    principal = _principal(request)
    workspace_id = str(principal.get("workspace_id") or "default")
    return {**ledger.verify_chain(workspace_id), "archive": ledger.archive_status()}

@router.post("/checkpoints", status_code=201)
def create_security_checkpoint(request: Request) -> dict:
    principal = _principal(request)
    if principal.get("role") != "admin":
        raise HTTPException(403, "admin role required")
    try:
        return ledger.create_checkpoint(str(principal.get("workspace_id") or "default"))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

@router.post("/archive/flush")
def flush_security_archive(request: Request, limit: int = Query(default=50, ge=1, le=500)) -> dict:
    principal = _principal(request)
    if principal.get("role") != "admin":
        raise HTTPException(403, "admin role required")
    try:
        return ledger.flush_archive(limit)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc

_archive_task: asyncio.Task | None = None

async def _archive_retry_worker() -> None:
    while True:
        try:
            await asyncio.to_thread(ledger.flush_archive, 100)
        except Exception:
            logging.exception("NEXORA independent audit archive retry failed")
        await asyncio.sleep(30)

@router.on_event("startup")
async def start_archive_retry_worker() -> None:
    global _archive_task
    if _archive_task is None or _archive_task.done():
        _archive_task = asyncio.create_task(_archive_retry_worker())

@router.on_event("shutdown")
async def stop_archive_retry_worker() -> None:
    global _archive_task
    if _archive_task is not None:
        _archive_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _archive_task
        _archive_task = None
