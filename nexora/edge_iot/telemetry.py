"""Strict validation and normalization for incoming IoT telemetry records."""
from __future__ import annotations
from datetime import datetime, timezone
import math
from typing import Any


def validate_telemetry(device_id: str, timestamp: str, metrics: dict[str, float]) -> dict[str, Any]:
    if not device_id.strip() or len(device_id) > 120:
        raise ValueError("device_id must contain 1 to 120 characters")
    if not metrics or len(metrics) > 64:
        raise ValueError("metrics must contain 1 to 64 values")
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("timestamp must be an ISO-8601 datetime") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include an explicit timezone")
    normalized: dict[str, float] = {}
    for key, value in metrics.items():
        if not key or len(key) > 80:
            raise ValueError("Metric names must contain 1 to 80 characters")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"Metric '{key}' must be finite")
        normalized[key] = number
    return {
        "device_id": device_id.strip(),
        "timestamp": parsed.astimezone(timezone.utc).isoformat(),
        "metrics": normalized,
        "metric_count": len(normalized),
        "validated": True,
        "mode": "validation-only; no device connection or command was made",
    }
