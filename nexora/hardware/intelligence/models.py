"""Typed, transport-neutral hardware intelligence models."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
import hashlib
import json


@dataclass(frozen=True)
class Evidence:
    source: str
    field: str
    value: str
    confidence: float
    verified: bool = False

    def __post_init__(self):
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("evidence confidence must be between 0 and 1")
        if not self.source or not self.field or not self.value:
            raise ValueError("evidence source, field and value are required")


@dataclass
class DeviceObservation:
    transport: str
    identifiers: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    capabilities: dict[str, Any] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)

    def __post_init__(self):
        self.transport = self.transport.strip().lower()
        if not self.transport:
            raise ValueError("transport is required")
        if len(json.dumps(asdict(self), default=str)) > 32768:
            raise ValueError("device observation exceeds 32 KiB")


@dataclass
class DeviceProfile:
    profile_id: str
    manufacturer: str | None
    brand: str | None
    model: str | None
    category: str
    hardware_revision: str | None
    firmware_version: str | None
    identifiers: dict[str, Any]
    protocols: list[str]
    capabilities: dict[str, Any]
    evidence: list[dict[str, Any]]
    confidence: float
    identification_status: str
    compatibility: dict[str, Any] = field(default_factory=dict)
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @staticmethod
    def stable_id(transport: str, identifiers: dict[str, Any]) -> str:
        material = json.dumps({"transport": transport, "identifiers": identifiers},
                              sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(material.encode()).hexdigest()[:24]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
