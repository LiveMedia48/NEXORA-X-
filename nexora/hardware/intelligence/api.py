"""Read-only HTTP API for universal hardware intelligence."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from nexora.hardware.discovery import discover
from .adapters import AdapterRegistry
from .engine import HardwareIntelligenceEngine
from .engineering import create_driver_proposal
from .knowledge import HardwareKnowledgeBase
from .models import DeviceObservation
from .research import build_vendor_research_plan
from . import probes
from .ai import AIHardwareAssistant

router = APIRouter(prefix="/api/v1/hardware-intelligence", tags=["hardware-intelligence"])
knowledge = HardwareKnowledgeBase()
engine = HardwareIntelligenceEngine(knowledge)
ai_assistant = AIHardwareAssistant()


class IdentifyRequest(BaseModel):
    transport: str = Field(min_length=1, max_length=40)
    identifiers: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)
    capabilities: dict = Field(default_factory=dict)


class ProposalRequest(BaseModel):
    profile_id: str = Field(min_length=1, max_length=64)
    protocol: str = Field(min_length=1, max_length=80)
    operations: list[str] = Field(min_length=1, max_length=12)


class VerifyRequest(BaseModel):
    evidence_note: str = Field(min_length=1, max_length=1000)


class AIAnalysisRequest(BaseModel):
    profile_id: str = Field(min_length=1, max_length=64)
    provider: str = Field(pattern="^(openai|anthropic|gemini|ollama)$")


class BleGattProbeRequest(BaseModel):
    address: str = Field(min_length=1, max_length=64)
    timeout_seconds: float = Field(default=8.0, ge=1.0, le=15.0)


class CatalogEntryRequest(BaseModel):
    manufacturer: str = Field(min_length=1, max_length=160)
    model: str = Field(min_length=1, max_length=160)
    category: str = Field(min_length=1, max_length=80)
    identifiers: dict = Field(default_factory=dict)
    source_url: str = Field(min_length=9, max_length=2048)
    source_title: str = Field(min_length=1, max_length=240)
    protocols: list[str] = Field(default_factory=list, max_length=32)


@router.get("/discover")
def discover_hardware(scan_usb: bool = False, scan_mdns: bool = False,
                      scan_ssdp: bool = False, probe_timeout: float = Query(default=2.0, ge=0.5, le=5.0)):
    """Local metadata by default; optional bounded discovery probes require explicit flags."""
    report = discover()
    report["extended_probes"] = {"mode": "explicit_opt_in", "usb": [],
                                 "mdns": [], "ssdp": []}
    for enabled, name, probe in (
        (scan_usb, "usb", probes.discover_usb_descriptors),
        (scan_mdns, "mdns", lambda: probes.discover_mdns(probe_timeout)),
        (scan_ssdp, "ssdp", lambda: probes.discover_ssdp(probe_timeout)),
    ):
        if enabled:
            try:
                report["extended_probes"][name] = probe()
            except (OSError, RuntimeError, ValueError) as exc:
                report["extended_probes"][name] = {
                    "status": "probe_failed", "error_type": type(exc).__name__
                }
    report["safety"]["network_discovery_sent"] = bool(scan_mdns or scan_ssdp)
    report["safety"]["usb_descriptors_enumerated"] = bool(scan_usb)
    return report


@router.post("/probe/ble-gatt")
async def probe_ble_services(payload: BleGattProbeRequest):
    """Connect to one explicitly named BLE device and enumerate GATT descriptors only."""
    return await probes.discover_ble_gatt(payload.address, payload.timeout_seconds)


@router.get("/protocols")
def protocol_catalog():
    return {"count": len(AdapterRegistry.catalog()), "items": AdapterRegistry.catalog()}


@router.get("/devices")
def list_known_devices(limit: int = 200):
    try:
        rows = knowledge.list(limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"count": len(rows), "items": rows}


@router.post("/identify")
def identify_hardware(payload: IdentifyRequest):
    try:
        observation = DeviceObservation(payload.transport, payload.identifiers,
                                        payload.metadata, payload.capabilities)
        return engine.identify(observation)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/ai-analyze")
def ai_analyze_hardware(payload: AIAnalysisRequest):
    profile = knowledge.get(payload.profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Device profile not found")
    safe_profile = {
        "transport": profile.get("protocols", [""])[0] if profile.get("protocols") else "",
        "identifiers": profile.get("identifiers", {}),
        "metadata": {"manufacturer": profile.get("manufacturer"),
                     "model": profile.get("model"),
                     "hardware_revision": profile.get("hardware_revision"),
                     "firmware": profile.get("firmware_version")},
        "protocols": profile.get("protocols", []),
        "capabilities": profile.get("capabilities", {}),
    }
    try:
        return ai_assistant.analyze(safe_profile, payload.provider)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Selected AI provider is unavailable") from exc


@router.get("/devices/{profile_id}/research-plan")
def vendor_research_plan(profile_id: str):
    profile = knowledge.get(profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Device profile not found")
    return build_vendor_research_plan(profile)


@router.post("/driver-proposals")
def driver_proposal(payload: ProposalRequest):
    profile = knowledge.get(payload.profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Device profile not found")
    try:
        return create_driver_proposal(profile, payload.protocol, payload.operations)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/catalog")
def register_vendor_catalog_entry(payload: CatalogEntryRequest):
    try:
        return knowledge.register_catalog_candidate(
            manufacturer=payload.manufacturer, model=payload.model,
            category=payload.category, identifiers=payload.identifiers,
            source_url=payload.source_url, source_title=payload.source_title,
            protocols=payload.protocols,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/devices/{profile_id}/verify")
def verify_device_profile(profile_id: str, payload: VerifyRequest, request: Request):
    principal = getattr(request.state, "principal", {}) or {}
    operator = str(principal.get("user_id") or principal.get("email") or "authenticated-operator")
    try:
        return knowledge.verify(profile_id, operator=operator,
                                evidence_note=payload.evidence_note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Device profile not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
