"""Read-only API for platform inventory and technology compatibility profiles."""
from fastapi import APIRouter, HTTPException, Query

from nexora.technology.interoperability import (
    CompatibilityStatus,
    collect_platform_inventory,
    technology_registry,
)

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
            "partial": "Only a documented subset of the integration is supported.",
            "experimental": "Prototype or unqualified integration; production use is not implied.",
            "unsupported": "No supported adapter is available for this profile.",
        },
    }
