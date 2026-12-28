"""Append-only audit event writer backed by SQLite."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid


class AuditLog:
    def record(self, actor: str, action: str, resource: str,
               outcome: str = "success", details: dict[str, Any] | None = None) -> dict[str, Any]:
        from nexora.security.hardening import redact_event_fields
        event = {
            "event_id": str(uuid.uuid4()),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor": str(actor)[:128],
            "action": str(action)[:128],
            "resource": str(resource)[:256],
            "outcome": str(outcome)[:32],
            "details": redact_event_fields(details or {}),
        }
        from nexora.storage.sqlite import store
        return store.create_audit_event(event)

    def list_events(self, limit: int = 100) -> list[dict[str, Any]]:
        from nexora.storage.sqlite import store
        return store.list_audit_events(limit)


audit_log = AuditLog()
