"""HTTP API for exact-request, two-person privileged-operation approvals."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from nexora.config import settings
from nexora.security.approvals import ApprovalStore
from nexora.security.audit import audit_log

router = APIRouter(prefix="/api/v1/security/approvals", tags=["security-approvals"])
approval_store = ApprovalStore(
    settings.zero_trust_database_path
    or str(Path(settings.database_path).with_name("nexora-zero-trust.db"))
)


class ApprovalRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: str = Field(pattern="^(POST|PUT|PATCH|DELETE|post|put|patch|delete)$")
    path: str = Field(min_length=10, max_length=255)
    payload: dict[str, Any] = Field(default_factory=dict)
    executor_id: Literal["scim-service"] | None = None


class ApprovalDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str = Field(min_length=5, max_length=500)


def _principal(request: Request) -> dict[str, Any]:
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, dict) or principal.get("auth_type") != "session":
        raise HTTPException(status_code=401, detail="Authenticated user session required")
    return principal


@router.post("", status_code=201)
def create_approval(payload: ApprovalRequestInput, request: Request) -> dict[str, Any]:
    principal = _principal(request)
    if principal.get("role") not in {"admin", "operator"}:
        raise HTTPException(status_code=403, detail="operator role required")
    tenant_id = str(principal.get("workspace_id", "default"))
    scim_mutation = payload.path.startswith("/api/v1/scim/v2/")
    if scim_mutation != (payload.executor_id == "scim-service"):
        raise HTTPException(
            status_code=422,
            detail="SCIM mutations must name scim-service as executor; other routes must omit executor_id",
        )
    try:
        created = approval_store.create(
            requester_id=str(principal["user_id"]), tenant_id=tenant_id,
            method=payload.method, path=payload.path, payload=payload.payload,
            executor_id=payload.executor_id,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit_log.record(str(principal.get("email", "unknown")),
                     "security_approval_requested", created["approval_id"],
                     details={"method": created["method"], "path": created["path"],
                              "tenant_id": tenant_id})
    return created


@router.get("")
def list_approvals(request: Request, limit: int = 100) -> dict[str, Any]:
    principal = _principal(request)
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    items = approval_store.list(
        tenant_id=str(principal.get("workspace_id", "default")), limit=limit
    )
    return {"count": len(items), "items": items}


@router.post("/{approval_id}/decision")
def decide_approval(approval_id: str, payload: ApprovalDecisionInput,
                    request: Request) -> dict[str, Any]:
    principal = _principal(request)
    try:
        result = approval_store.decide(
            approval_id, approver_id=str(principal["user_id"]),
            tenant_id=str(principal.get("workspace_id", "default")),
            decision=payload.decision, reason=payload.reason,
            approver_role=str(principal.get("role", "")),
            mfa_verified=bool(principal.get("mfa_verified")),
            mfa_verified_at=principal.get("mfa_verified_at"),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Approval not found in this workspace")
    if result["status"] == "expired":
        audit_log.record(str(principal.get("email", "admin")),
                         "security_approval_expired", approval_id,
                         outcome="expired")
        raise HTTPException(status_code=409, detail="Approval request has expired")
    audit_log.record(str(principal.get("email", "admin")),
                     "security_approval_" + payload.decision,
                     approval_id, details={"reason": payload.reason})
    return result
