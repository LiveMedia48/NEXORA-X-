"""Small deterministic digital-twin state engine; not a live hardware connection."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from nexora.storage.sqlite import store

class DigitalTwinEngine:
    def create_or_update(self, twin_id: str, state: dict[str, Any]) -> dict[str, Any]:
        if not twin_id.strip():
            raise ValueError("twin_id must not be empty")
        snapshot = {"twin_id": twin_id, "state": state,
                    "updated_at": datetime.now(timezone.utc).isoformat()}
        store.save_twin(twin_id, state, snapshot["updated_at"])
        return snapshot

    def get(self, twin_id: str) -> dict[str, Any] | None:
        return store.get_twin(twin_id)

    def list_summary(self) -> dict[str, str]:
        return {"engine": "sqlite-state-v1", "mode": "simulation",
                "hardware_connected": "false"}

digital_twin = DigitalTwinEngine()
