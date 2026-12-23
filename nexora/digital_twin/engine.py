"""SQLite-backed digital-twin state and snapshot engine."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from nexora.storage.sqlite import store


class DigitalTwinEngine:
    def create_or_update(self, twin_id: str, state: dict[str, Any]) -> dict[str, Any]:
        normalized_id = twin_id.strip()
        if not normalized_id or len(normalized_id) > 120:
            raise ValueError("twin_id must contain 1 to 120 characters")
        try:
            serialized = json.dumps(state, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise ValueError("Digital twin state must be valid finite JSON data") from exc
        if len(serialized.encode("utf-8")) > 65_536:
            raise ValueError("Digital twin state must not exceed 64 KiB")
        snapshot = {"twin_id": normalized_id, "state": state,
                    "updated_at": datetime.now(timezone.utc).isoformat()}
        store.save_twin(normalized_id, state, snapshot["updated_at"])
        return snapshot

    def get(self, twin_id: str) -> dict[str, Any] | None:
        return store.get_twin(twin_id.strip())

    def list_summary(self) -> dict[str, str]:
        return {"engine": "sqlite-state-v1", "mode": "simulation",
                "hardware_connected": "false"}


digital_twin = DigitalTwinEngine()
