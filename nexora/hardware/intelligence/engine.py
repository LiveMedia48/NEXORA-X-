"""Evidence-weighted device identification; unknowns are never guessed."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .models import DeviceObservation, DeviceProfile, Evidence
from .knowledge import HardwareKnowledgeBase

_FIELD_WEIGHTS = {"vid_pid": 0.45, "pci_vendor_device": 0.45, "manufacturer": 0.20,
                  "model": 0.25, "bluetooth_uuid": 0.35, "network_service": 0.20,
                  "serial_identity": 0.30, "firmware": 0.10}


def _usb_id(value: Any) -> int:
    if isinstance(value, str):
        token = value.strip().lower()
        if token.startswith("0x"):
            return int(token, 16)
        if len(token) <= 4 and all(char in "0123456789abcdef" for char in token):
            return int(token, 16)
        return int(token, 10)
    return int(value)


def _normalise_evidence(observation: DeviceObservation) -> list[Evidence]:
    evidence = list(observation.evidence)
    ids = observation.identifiers
    if observation.transport == "pcie" and ids.get("vendor_id") is not None and ids.get("device_id") is not None:
        evidence.append(Evidence("os-enumeration", "pci_vendor_device",
                                 f"{_usb_id(ids['vendor_id']):04x}:{_usb_id(ids['device_id']):04x}", 0.9))
    elif ids.get("vid") is not None and ids.get("pid") is not None:
        evidence.append(Evidence("os-enumeration", "vid_pid",
                                 f"{_usb_id(ids['vid']):04x}:{_usb_id(ids['pid']):04x}", 0.9))
    for key in ("manufacturer", "model", "firmware"):
        value = observation.metadata.get(key)
        if isinstance(value, str) and value.strip():
            evidence.append(Evidence("device-metadata", key, value.strip(), 0.65))
    for uuid in observation.identifiers.get("service_uuids", []) or []:
        evidence.append(Evidence("ble-advertisement", "bluetooth_uuid", str(uuid).lower(), 0.7))
    return evidence


def identify_device(observation: DeviceObservation,
                    known_profiles: list[dict[str, Any]] | None = None) -> DeviceProfile:
    evidence = _normalise_evidence(observation)
    candidates: list[tuple[float, dict[str, Any]]] = []
    for candidate in known_profiles or []:
        if candidate.get("identification_status") != "verified":
            continue
        candidate_ids = candidate.get("identifiers", {})
        score = 0.0
        total = 0.0
        for key, weight in _FIELD_WEIGHTS.items():
            left = candidate_ids.get(key, candidate.get(key))
            if key == "vid_pid" and left is None and candidate_ids.get("vid") is not None and candidate_ids.get("pid") is not None:
                left = f"{_usb_id(candidate_ids['vid']):04x}:{_usb_id(candidate_ids['pid']):04x}"
            if key == "pci_vendor_device" and left is None and candidate_ids.get("vendor_id") is not None and candidate_ids.get("device_id") is not None:
                left = f"{_usb_id(candidate_ids['vendor_id']):04x}:{_usb_id(candidate_ids['device_id']):04x}"
            right = (f"{_usb_id(observation.identifiers.get('vid')):04x}:{_usb_id(observation.identifiers.get('pid')):04x}"
                     if key == "vid_pid" and observation.identifiers.get("vid") is not None
                     and observation.identifiers.get("pid") is not None
                     else observation.identifiers.get(key))
            if right is None:
                right = next((item.value for item in evidence if item.field == key), None)
            if left is not None and right is not None:
                total += weight
                if str(left).casefold() == str(right).casefold():
                    score += weight
        if total:
            candidates.append((score / total, candidate))
    candidates.sort(key=lambda item: item[0], reverse=True)
    confidence, matched = candidates[0] if candidates else (0.0, {})
    # A match needs at least one strong identity and corroboration. Otherwise preserve unknown.
    strong = any(item.field in {"vid_pid", "pci_vendor_device", "serial_identity"} and item.confidence >= 0.85
                 for item in evidence) or any(
        item.field == "model" and item.confidence >= 0.9 and item.verified
        for item in evidence
    )
    status = "identified" if matched and confidence >= 0.85 and strong else "unknown"
    profile_id = DeviceProfile.stable_id(observation.transport, observation.identifiers)
    protocols = list(dict.fromkeys([observation.transport] + [
        str(item) for item in observation.capabilities.get("protocols", [])
    ]))
    return DeviceProfile(
        profile_id=profile_id,
        manufacturer=matched.get("manufacturer") if status == "identified" else None,
        brand=matched.get("brand") if status == "identified" else None,
        model=matched.get("model") if status == "identified" else None,
        category=matched.get("category", "unknown") if status == "identified" else "unknown",
        hardware_revision=observation.metadata.get("hardware_revision"),
        firmware_version=observation.metadata.get("firmware"),
        identifiers=dict(observation.identifiers), protocols=protocols,
        capabilities=dict(observation.capabilities),
        evidence=[asdict(item) for item in evidence],
        confidence=round(confidence, 4) if status == "identified" else
                   round(max((item.confidence * 0.5 for item in evidence), default=0.0), 4),
        identification_status=status,
        compatibility={"status": "unverified", "requirements": []},
    )


class HardwareIntelligenceEngine:
    def __init__(self, knowledge_base: HardwareKnowledgeBase | None = None):
        self.knowledge_base = knowledge_base or HardwareKnowledgeBase()

    def identify(self, observation: DeviceObservation, *, learn: bool = True) -> dict[str, Any]:
        profile = identify_device(observation, self.knowledge_base.list())
        row = self.knowledge_base.upsert(profile) if learn else profile.to_dict()
        return row
