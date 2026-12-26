"""Read-only HTTP API for universal hardware intelligence."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
import time
import re
from datetime import datetime, timezone, timedelta
from .agent_auth import get_agent_config, verify_agent_signature
from pydantic import BaseModel, Field

from nexora.hardware.discovery import discover
from .adapters import AdapterRegistry
from .engine import HardwareIntelligenceEngine
from .engineering import create_driver_proposal
from .persistence import AdaptiveUIStore, PersistentHardwareKnowledgeBase, HardwareAgentStore
from .adaptive_ui import build_adaptive_dashboard, validate_component_layout
from .models import DeviceObservation
from .research import build_vendor_research_plan
from . import probes
from .ai import AIHardwareAssistant
from nexora.edge_iot.telemetry import validate_telemetry

router = APIRouter(prefix="/api/v1/hardware-intelligence", tags=["hardware-intelligence"])
knowledge = PersistentHardwareKnowledgeBase()
adaptive_ui_store = AdaptiveUIStore()
agent_store = HardwareAgentStore()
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
def register_vendor_catalog_entry(payload: CatalogEntryRequest, request: Request):
    principal = getattr(request.state, "principal", {}) or {}
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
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
    if principal.get("role") != "admin":
        raise HTTPException(status_code=403, detail="admin role required to verify device identity")
    operator = str(principal.get("user_id") or principal.get("email") or "authenticated-operator")
    try:
        return knowledge.verify(profile_id, operator=operator,
                                evidence_note=payload.evidence_note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Device profile not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class AdaptiveLayoutRequest(BaseModel):
    component_ids: list[str] = Field(min_length=1, max_length=128)

class CapabilityRegistrationRequest(BaseModel):
    telemetry: list[dict] = Field(default_factory=list,max_length=128)
    operations: list[dict] = Field(default_factory=list,max_length=128)
    protocols: list[str] = Field(default_factory=list,max_length=64)
    source_url: str = Field(min_length=9,max_length=2048)
    evidence_note: str = Field(min_length=10,max_length=1000)




@router.get("/devices/{profile_id}/capabilities")
def get_device_capability_descriptors(profile_id: str):
    profile=knowledge.get(profile_id)
    if profile is None: raise HTTPException(status_code=404,detail="Device profile not found")
    return {"profile_id":profile_id,"capabilities":profile.get("capabilities",{}),
            "evidence":[x for x in profile.get("evidence",[]) if isinstance(x,dict)
                        and x.get("source")=="administrator_capability_registration"]}


@router.post("/devices/{profile_id}/capabilities")
def register_device_capability_descriptors(profile_id: str,payload: CapabilityRegistrationRequest,request: Request):
    principal=getattr(request.state,"principal",{}) or {}
    if principal.get("role")!="admin":
        raise HTTPException(status_code=403,detail="admin role required to register capability descriptors")
    if not payload.source_url.startswith("https://"):
        raise HTTPException(status_code=422,detail="capability evidence source must use HTTPS")
    profile=knowledge.get(profile_id)
    if profile is None: raise HTTPException(status_code=404,detail="Device profile not found")
    telemetry=[];operations=[];protocols=[]
    existing_caps=profile.get("capabilities") if isinstance(profile.get("capabilities"),dict) else {}
    for item in payload.telemetry:
        key=str(item.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}",key):
            raise HTTPException(status_code=422,detail="telemetry descriptor requires a valid id")
        if item.get("readable") is not True:
            raise HTTPException(status_code=422,detail="telemetry descriptors must explicitly declare readable=true")
        unit=item.get("unit")
        if unit is not None and (not isinstance(unit,str) or len(unit)>32):
            raise HTTPException(status_code=422,detail="invalid telemetry unit")
        telemetry.append({"id":key,"label":str(item.get("label") or key)[:120],
            "description":str(item.get("description") or "")[:500],"unit":unit,
            "readable":True,"status":"partial","source":"administrator-supplied-vendor-evidence",
            "source_protocol":str(item.get("source_protocol") or "")[:80]})
    for item in payload.operations:
        key=str(item.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}",key):
            raise HTTPException(status_code=422,detail="operation descriptor requires a valid id")
        operations.append({"id":key,"name":key,"label":str(item.get("label") or key)[:120],
            "kind":"operation","writable":True,"available":False,"authorized":False,
            "required_role":"operator","status":"partial",
            "safety_classification":"unknown","requires_approval":True})
    for value in payload.protocols:
        protocol=value.strip()
        if not protocol or len(protocol)>80: raise HTTPException(status_code=422,detail="invalid protocol name")
        if protocol not in protocols: protocols.append(protocol)
    capabilities={**existing_caps,"telemetry":telemetry,"operations":operations,
        "protocols":protocols or existing_caps.get("protocols",[]),
        "registration_status":"partial","source_url":payload.source_url}
    try:
        operator=str(principal.get("user_id") or principal.get("email") or "administrator")
        row=knowledge.update_capabilities(profile_id,capabilities,operator=operator,
            evidence_note=payload.evidence_note,source_url=payload.source_url)
        return {"profile_id":profile_id,"capabilities":row["capabilities"],
                "note":"Descriptors are registered as partial evidence. No driver was installed, no telemetry connection was made, and no operation was enabled."}
    except (KeyError,ValueError) as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc

@router.post("/discover/identify")
def discover_and_identify(scan_bluetooth: bool = False, probe_video: bool = False):
    """Persist observations from local read-only discovery; active probes are opt-in."""
    try:
        report = discover(scan_bluetooth=scan_bluetooth, probe_video=probe_video)
        sources = (("serial_ports","serial"),("usb_devices","usb"),("pci_devices","pcie"),("usb_hid_devices","usb-hid"),
                   ("audio_devices","audio"),("bluetooth_le_devices","ble-gatt"),
                   ("video_capture_devices","video-capture"),("network_interfaces","network-interface"))
        rows=[]
        for group,transport in sources:
            for item in report.get(group,[])[:512]:
                if not isinstance(item,dict): continue
                ids={}
                vid=item.get("vid",item.get("vendor_id"));pid=item.get("pid",item.get("product_id",item.get("device_id")))
                if transport=="pcie":
                    if vid is not None and pid is not None: ids.update({"vendor_id":vid,"device_id":pid})
                elif vid is not None and pid is not None:
                    ids.update({"vid":vid,"pid":pid})
                for key in ("port","index","usage_page","interface_number","instance_hint","bus_path"):
                    if item.get(key) is not None: ids[key]=item[key]
                if item.get("address"):
                    import hashlib
                    ids["address_hash"]=hashlib.sha256(str(item["address"]).encode()).hexdigest()[:24]
                meta={}
                for target,source in (("manufacturer","manufacturer"),("model","product")):
                    if isinstance(item.get(source),str) and item[source].strip(): meta[target]=item[source][:160]
                if "model" not in meta:
                    value=item.get("name") or item.get("description")
                    if value: meta["model"]=str(value)[:160]
                obs=DeviceObservation(transport,ids,meta,{"protocols":item.get("transport_hints",[])})
                rows.append(engine.identify(obs))
        return {"count":len(rows),"profiles":rows,"discovery_mode":report.get("mode"),
                "safety":report.get("safety",{}),
                "note":"Local observations only. Unknown identities remain unknown; no device commands were sent."}
    except (OSError,RuntimeError,ValueError,TypeError) as exc:
        raise HTTPException(status_code=503,detail=f"local discovery unavailable: {type(exc).__name__}") from exc


@router.get("/devices/{profile_id}/dashboard")
def adaptive_device_dashboard(profile_id: str, request: Request,
                               intent: str = Query(default="", max_length=240)):
    profile=knowledge.get(profile_id)
    if profile is None: raise HTTPException(status_code=404,detail="Device profile not found")
    principal=getattr(request.state,"principal",{}) or {}
    user_id=str(principal.get("user_id") or "authenticated-user")
    role=str(principal.get("role") or "viewer")
    latest=agent_store.latest_telemetry(profile_id,limit=1)
    telemetry_values=latest[0]["metrics"] if latest else {}
    dashboard=build_adaptive_dashboard(profile,intent=intent,role=role,
        saved_component_ids=adaptive_ui_store.get_layout(user_id,profile_id),
        telemetry_values=telemetry_values)
    return {"device":{"profile_id":profile_id,"manufacturer":profile.get("manufacturer"),
        "model":profile.get("model"),"status":dashboard["components"][0]["status"]},**dashboard}


@router.put("/devices/{profile_id}/dashboard/layout")
def save_adaptive_device_layout(profile_id: str,payload: AdaptiveLayoutRequest,request: Request):
    profile=knowledge.get(profile_id)
    if profile is None: raise HTTPException(status_code=404,detail="Device profile not found")
    principal=getattr(request.state,"principal",{}) or {}
    user_id=str(principal.get("user_id") or "")
    if not user_id: raise HTTPException(status_code=401,detail="authenticated user required")
    dashboard=build_adaptive_dashboard(profile,role=str(principal.get("role") or "viewer"))
    try:
        ids=validate_component_layout(payload.component_ids,dashboard)
        return adaptive_ui_store.save_layout(user_id,profile_id,ids)
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc


@router.delete("/devices/{profile_id}/dashboard/layout")
def reset_adaptive_device_layout(profile_id: str, request: Request):
    principal=getattr(request.state,"principal",{}) or {}
    user_id=str(principal.get("user_id") or "")
    if not user_id: raise HTTPException(status_code=401,detail="authenticated user required")
    return {"deleted":adaptive_ui_store.delete_layout(user_id,profile_id)}


class AgentTelemetrySample(BaseModel):
    profile_id: str = Field(min_length=1,max_length=64)
    timestamp: str = Field(min_length=20,max_length=40)
    metrics: dict[str,float] = Field(min_length=1,max_length=64)

class AgentIngestRequest(BaseModel):
    host_id: str = Field(min_length=1,max_length=128)
    inventory: list[dict] = Field(default_factory=list,max_length=512)
    telemetry: list[AgentTelemetrySample] = Field(default_factory=list,max_length=256)

@router.post("/agents/ingest")
async def ingest_remote_agent_report(request: Request):
    """Accept only signed, replay-protected inventory/telemetry from enrolled agents."""
    agent_id=request.headers.get("x-nexora-agent","")
    timestamp=request.headers.get("x-nexora-timestamp","")
    nonce=request.headers.get("x-nexora-nonce","")
    signature=request.headers.get("x-nexora-signature","")
    config=get_agent_config(agent_id)
    if config is None:
        raise HTTPException(status_code=401,detail="unknown hardware agent")
    try:
        epoch=int(timestamp)
    except (TypeError,ValueError):
        raise HTTPException(status_code=401,detail="invalid agent timestamp")
    if abs(int(time.time())-epoch)>60:
        raise HTTPException(status_code=401,detail="expired agent request")
    body=await request.body()
    if len(body)>1024*1024:
        raise HTTPException(status_code=413,detail="agent report exceeds 1 MiB")
    if not verify_agent_signature(config["secret"],timestamp,nonce,body,signature):
        raise HTTPException(status_code=401,detail="invalid agent signature")
    try:
        payload=AgentIngestRequest.model_validate_json(body)
        telemetry=[]
        for item in payload.telemetry:
            profile=knowledge.get(item.profile_id)
            if profile is None:
                raise ValueError("telemetry references an unknown workspace device profile")
            caps=profile.get("capabilities") if isinstance(profile.get("capabilities"),dict) else {}
            descriptors=caps.get("telemetry",[]) if isinstance(caps.get("telemetry"),list) else []
            allowed={str(x.get("id")) for x in descriptors if isinstance(x,dict) and x.get("readable") is True}
            if not item.metrics or not set(item.metrics).issubset(allowed):
                raise ValueError("telemetry metrics must match readable capability descriptors registered for this device")
            normalized=validate_telemetry(item.profile_id,item.timestamp,item.metrics)
            telemetry.append({"profile_id":item.profile_id,"timestamp":normalized["timestamp"],
                              "metrics":normalized["metrics"]})
        result=agent_store.ingest(agent_id,payload.host_id,nonce,payload.inventory,telemetry,
                                  timestamp_epoch=epoch)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc

@router.get("/agents/hosts")
def list_remote_agent_hosts(limit: int = Query(default=100,ge=1,le=500)):
    return {"items":agent_store.list_hosts(limit)}

@router.get("/devices/{profile_id}/telemetry")
def get_device_telemetry(profile_id: str,request: Request,limit: int=Query(default=20,ge=1,le=100)):
    if knowledge.get(profile_id) is None:
        raise HTTPException(status_code=404,detail="Device profile not found")
    caps=profile.get("capabilities") if isinstance(profile.get("capabilities"),dict) else {}
    descriptors=caps.get("telemetry",[]) if isinstance(caps.get("telemetry"),list) else []
    allowed={str(x.get("id")) for x in descriptors if isinstance(x,dict) and x.get("readable") is True}
    rows=agent_store.latest_telemetry(profile_id,limit)
    for row in rows: row["metrics"]={k:v for k,v in row["metrics"].items() if k in allowed}
    return {"profile_id":profile_id,"items":rows}
