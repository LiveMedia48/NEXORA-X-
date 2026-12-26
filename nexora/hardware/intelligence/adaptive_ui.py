"""Compose a device workspace only from observed capabilities; never invent telemetry."""
from __future__ import annotations
import re
import math
from datetime import datetime, timezone
from typing import Any

STATUSES={"verified","partial","experimental","unknown","unsupported"}
ROLES={"viewer":0,"operator":1,"admin":2}

def _records(data: Any, keys: tuple[str,...]) -> list[dict[str,Any]]:
    if not isinstance(data,dict): return []
    out=[]
    for key in keys:
        value=data.get(key)
        if isinstance(value,list): out.extend(x for x in value if isinstance(x,dict))
        elif isinstance(value,dict):
            out.extend({"id":name,**item} for name,item in value.items() if isinstance(item,dict))
    return out[:128]

def _status(value: Any, default="partial") -> str:
    value=str(value or default).lower()
    return value if value in STATUSES else default

def _id(prefix: str, value: str) -> str:
    slug=re.sub(r"[^a-zA-Z0-9_-]+","-",value).strip("-").lower()[:80] or "item"
    return f"{prefix}:{slug}"

def build_adaptive_dashboard(profile: dict[str,Any], *, intent="", role="viewer",
                             saved_component_ids: list[str]|None=None,
                             telemetry_values: dict[str,Any]|None=None,
                             telemetry_observed_at: str|None=None,
                             telemetry_stale_after_seconds: int=120) -> dict[str,Any]:
    if not isinstance(profile,dict) or not profile.get("profile_id"):
        raise ValueError("valid device profile required")
    state=str(profile.get("identification_status") or "unknown").lower()
    identity_status="verified" if state=="verified" else "partial" if state in {"identified","partial"} else "unknown"
    try:
        confidence=float(profile.get("confidence") or 0.0)
    except (TypeError, ValueError, OverflowError):
        confidence=0.0
    if not math.isfinite(confidence):
        confidence=0.0
    confidence=max(0.0,min(1.0,confidence))
    components=[{
        "id":"device:identity","type":"device_identity",
        "title":profile.get("model") or profile.get("product_name") or "Unidentified technology",
        "manufacturer":profile.get("manufacturer") or profile.get("brand"),
        "model":profile.get("model"),"category":profile.get("category") or "unknown",
        "profile_id":profile["profile_id"],"status":identity_status,
        "confidence":confidence
    }]
    caps=profile.get("capabilities") if isinstance(profile.get("capabilities"),dict) else {}
    telemetry=[]
    seen=set()
    for item in _records(caps,("telemetry","metrics","sensors")):
        key=str(item.get("id") or item.get("key") or item.get("name") or "").strip()
        if not key or key in seen or not (item.get("readable") is True or item.get("access")=="read"):
            continue
        seen.add(key)
        telemetry.append({"id":_id("telemetry",key),"type":"telemetry_metric",
            "title":item.get("label") or item.get("name") or key,"capability_id":key,
            "description":item.get("description",""),"unit":item.get("unit"),
            "source":item.get("source") or item.get("source_protocol"),
            "status":_status(item.get("status")),"data_binding":"telemetry."+key,
            "latest_value":(telemetry_values or {}).get(key),"state":"live" if key in (telemetry_values or {}) else "awaiting_live_telemetry"})
    for item in telemetry:
        key=item["capability_id"]
        stamp=(telemetry_observed_at or {}).get(key) if isinstance(telemetry_observed_at,dict) else telemetry_observed_at
        observed=None
        if stamp:
            try:
                observed=datetime.fromisoformat(stamp.replace("Z","+00:00"))
                if observed.tzinfo is None: observed=None
            except (TypeError,ValueError): observed=None
        age=(datetime.now(timezone.utc)-observed.astimezone(timezone.utc)).total_seconds() if observed else None
        item["state"]=("live" if 0 <= age <= telemetry_stale_after_seconds else "stale") if key in (telemetry_values or {}) and age is not None else "awaiting_live_telemetry"
        item["observed_at"]=stamp if key in (telemetry_values or {}) else None
    components.extend(telemetry)
    for item in _records(caps,("operations","controls","functions")):
        key=str(item.get("id") or item.get("name") or "").strip()
        if not key or not (item.get("writable") is True or item.get("kind")=="operation"): continue
        required=str(item.get("required_role") or "operator").lower()
        safety=str(item.get("safety_classification") or "unknown").lower()
        components.append({"id":_id("operation",key),"type":"operation",
            "title":item.get("label") or item.get("name") or key,"operation_id":key,
            "status":_status(item.get("status")),"safety_classification":safety,
            "enabled":item.get("available") is True and item.get("authorized") is True
                and ROLES.get(role,-1)>=ROLES.get(required,99),
            "approval_required":item.get("requires_approval") is not False or safety in {"high","unknown","safety-critical"},
            "execution_endpoint":None})
    protocols=profile.get("protocols") or caps.get("protocols")
    if isinstance(protocols,list) and protocols:
        components.append({"id":"device:protocols","type":"protocol_inventory",
            "title":"Discovered protocols","items":[str(x)[:80] for x in protocols[:64]],
            "status":"partial"})
    evidence=profile.get("evidence")
    if isinstance(evidence,list) and evidence:
        components.append({"id":"device:evidence","type":"identity_evidence",
            "title":"Identification evidence","items":[x for x in evidence[:64] if isinstance(x,dict)],
            "status":identity_status})
    if identity_status=="unknown":
        components.append({"id":"device:unknown","type":"unknown_discovery",
            "title":"Further identification required",
            "description":"Device detected, exact identity not verified. Collect manufacturer/model evidence and qualify an adapter before exposing device-specific telemetry or controls.",
            "status":"unknown"})
    if not telemetry:
        components.append({"id":"device:no-telemetry","type":"information",
            "title":"No readable telemetry descriptors",
            "description":"No verified sensor or metric descriptors were supplied. No temperature, speed, pressure, weight or other live values are fabricated.",
            "status":"unknown"})
    if not any(x["type"]=="operation" for x in components):
        components.append({"id":"device:no-controls","type":"information",
            "title":"No verified control operations",
            "description":"No explicit supported operations are available. NEXORA-X will not invent controls or send commands.",
            "status":"unsupported"})
    query=str(intent or "").strip().lower()[:240]
    if query:
        terms=[x for x in re.split(r"\s+",query) if len(x)>1]
        kept=[]
        for item in components:
            hay=" ".join(str(item.get(k,"")) for k in ("title","description","capability_id","operation_id","category","manufacturer","model","type")).lower()
            if item["id"] in {"device:identity","device:unknown"} or any(t in hay for t in terms): kept.append(item)
        components=kept
        if len(components)==1:
            components.append({"id":"workspace:no-match","type":"information",
                "title":"No matching capability","description":"No discovered capability matches this request.","status":"unknown"})
    if saved_component_ids:
        by_id={x["id"]:x for x in components}
        ordered=[by_id[x] for x in saved_component_ids if x in by_id]
        mandatory=[x for x in components if x["id"] in {"device:identity","device:unknown"} and x["id"] not in {y["id"] for y in ordered}]
        components=mandatory+ordered
    return {"schema_version":1,"generated_at":datetime.now(timezone.utc).isoformat(),
        "composition":"capability_driven","fixed_device_template":False,"profile_id":profile["profile_id"],
        "user_role":role if role in ROLES else "viewer","intent":query,
        "component_count":len(components),"components":components,
        "telemetry_policy":"values require an authenticated live telemetry source",
        "control_policy":"no execution from UI schema; existing authorization, approvals and safety interlocks remain mandatory"}

def validate_component_layout(ids: list[str], dashboard: dict[str,Any]) -> list[str]:
    if not isinstance(ids,list) or not 1<=len(ids)<=128:
        raise ValueError("layout must contain 1 to 128 component IDs")
    if any(not isinstance(x,str) or not x.strip() or len(x)>128 for x in ids):
        raise ValueError("component IDs must be non-empty strings of at most 128 characters")
    if len(set(ids))!=len(ids):
        raise ValueError("duplicate component IDs")
    available={x["id"] for x in dashboard.get("components",[]) if isinstance(x,dict) and isinstance(x.get("id"),str)}
    if any(x not in available for x in ids):
        raise ValueError("layout references unavailable capabilities")
    return list(ids)
