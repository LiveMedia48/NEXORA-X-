"""Read-only API for platform inventory and technology compatibility profiles."""
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from nexora.technology.interoperability import (
    CompatibilityStatus,
    collect_platform_inventory,
    profile_from_manifest,
    technology_registry,
)
from nexora.hardware.discovery import discover as discover_local_hardware
from nexora.security.audit import audit_log

router = APIRouter(prefix="/api/v1/technology", tags=["technology-interoperability"])


@router.get("/inventory")
def platform_inventory() -> dict:
    """Return local OS/CPU/board/BIOS and supported PCIe/USB metadata."""
    return collect_platform_inventory()


@router.get("/profiles")
def list_technology_profiles(
    category: str | None = Query(default=None, max_length=40),
    status: CompatibilityStatus | None = None,
) -> dict:
    try:
        items = technology_registry.list(category=category, status=status)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "count": len(items),
        "items": items,
        "status_definitions": {
            "verified": "Verified against identified versions, authoritative evidence and qualification tests.",
            "unknown": "Identity or compatibility has not been established; no support is implied.",
            "partial": "Only a documented subset of the integration is supported.",
            "experimental": "Prototype or unqualified integration; production use is not implied.",
            "unsupported": "No supported adapter is available for this profile.",
        },
    }


@router.get("/discovery")
def discover_local_devices(
    request: Request,
    scan_bluetooth: bool = False,
    probe_video: bool = False,
    scan_network_services: bool = False,
    bluetooth_timeout: float = Query(default=5.0, ge=1.0, le=15.0),
    max_video_index: int = Query(default=4, ge=0, le=16),
) -> dict:
    """Discover local interfaces; active BLE/video probes require an administrator."""
    principal = getattr(request.state, "principal", {})
    if (scan_bluetooth or probe_video or scan_network_services) and principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required for active discovery")
    try:
        return discover_local_hardware(
            scan_bluetooth=scan_bluetooth,
            probe_video=probe_video,
            scan_network_services=scan_network_services,
            bluetooth_timeout=bluetooth_timeout,
            max_video_index=max_video_index,
        )
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class TechnologyProfileInput(BaseModel):
    manifest: dict[str, object] = Field(min_length=1)


@router.post("/profiles", status_code=201)
def register_technology_profile(payload: TechnologyProfileInput, request: Request) -> dict:
    """Register a reviewed profile in this API process; administrator-only."""
    principal = getattr(request.state, "principal", {})
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    try:
        profile = profile_from_manifest(payload.manifest)
        technology_registry.register(profile)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit_log.record(
        str(principal.get("user_id", "unknown")),
        "technology_profile_registered",
        profile.profile_id,
        outcome="success",
        details={
            "category": profile.category,
            "compatibility_status": profile.compatibility_status.value,
            "qualification_status": profile.qualification_status,
        },
    )
    return technology_registry.serialize(profile)
