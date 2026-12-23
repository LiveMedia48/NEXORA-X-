"""Append-only in-memory audit events for local development."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Any
import uuid


@dataclass(frozen=True)
class AuditEvent:
    event_id: str
    timestamp: str
    actor: str
    action: str
    resource: str
    outcome: str
    details: dict[str, Any]


class AuditLog:
    def __init__(self, max_events: int = 2000) -> None:
        self._events: list[AuditEvent] = []
        self._max_events = max_events
        self._lock = Lock()

    def record(self, actor: str, action: str, resource: str,
               outcome: str = "success", details: dict[str, Any] | None = None) -> dict[str, Any]:
        event = AuditEvent(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc).isoformat(),
            actor=actor,
            action=action,
            resource=resource,
            outcome=outcome,
            details=details or {},
        )
        with self._lock:
            self._events.append(event)
            self._events = self._events[-self._max_events:]
        return asdict(event)

    def list_events(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return [asdict(e) for e in self._events[-max(1, min(limit, 500)):]]


audit_log = AuditLog()
