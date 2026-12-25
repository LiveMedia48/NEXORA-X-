"""Workspace-scoped append-only digital-twin synchronization and scenario execution.

All state changes are recorded as events. This module is deliberately isolated
from hardware drivers: telemetry is ingest-only and simulations are pure functions.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from nexora.storage.sqlite import store

_TWIN_TAG = "nexora-twin-event-v2"
_SCENARIO_TAG = "nexora-scenario-event-v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any, maximum: int = 65536) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must be finite JSON data") from exc
    if len(encoded.encode("utf-8")) > maximum:
        raise ValueError(f"payload exceeds {maximum} bytes")
    return encoded


def _events(tag: str, prefix: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in store.list_notes(prefix):
        if tag not in row.get("tags", []):
            continue
        try:
            value = json.loads(row["body"])
        except (KeyError, TypeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            result.append(value)
    return result


def _append(tag: str, prefix: str, entity: str, event: dict[str, Any]) -> None:
    body = _json(event, 70000)
    store.create_note(
        title=f"{prefix}{entity}",
        body=body,
        tags=[tag, f"entity:{entity}", f"event:{event['event_type']}"],
        created_at=event["timestamp"],
    )


def _twin_events(twin_id: str) -> list[dict[str, Any]]:
    items = [e for e in _events(_TWIN_TAG, "NEXORA twin event:") if e.get("twin_id") == twin_id]
    return sorted(items, key=lambda e: (int(e.get("version", 0)), e.get("timestamp", "")))


def get_twin(twin_id: str) -> dict[str, Any] | None:
    events = _twin_events(twin_id)
    if not events:
        return None
    state = {}
    version = 0
    for event in events:
        if event["event_type"] == "state_sync":
            state = event["state"]
            version = event["version"]
    return {"twin_id": twin_id, "version": version, "state": state,
            "updated_at": events[-1]["timestamp"], "mode": "digital_twin_only"}


def sync_twin(twin_id: str, state: dict[str, Any], expected_version: int | None = None,
              actor: str = "api") -> dict[str, Any]:
    if not isinstance(twin_id, str) or not 1 <= len(twin_id.strip()) <= 120:
        raise ValueError("twin_id must contain 1 to 120 characters")
    if not isinstance(state, dict):
        raise ValueError("state must be a JSON object")
    _json(state)
    current = get_twin(twin_id.strip())
    version = current["version"] if current else 0
    if expected_version is not None and expected_version != version:
        raise RuntimeError(f"version conflict: expected {expected_version}, current {version}")
    event = {"event_id": str(uuid4()), "event_type": "state_sync", "twin_id": twin_id.strip(),
             "version": version + 1, "state": state, "actor": actor[:120], "timestamp": _now(),
             "origin": "api_or_telemetry", "hardware_write": False}
    _append(_TWIN_TAG, "NEXORA twin event:", twin_id.strip(), event)
    return {"twin_id": twin_id.strip(), "version": version + 1, "state": state,
            "updated_at": event["timestamp"], "mode": "digital_twin_only"}


def ingest_telemetry(twin_id: str, source_id: str, metrics: dict[str, float],
                     observed_at: str | None = None) -> dict[str, Any]:
    if not isinstance(source_id, str) or not 1 <= len(source_id.strip()) <= 120:
        raise ValueError("source_id must contain 1 to 120 characters")
    if not isinstance(metrics, dict) or not metrics or len(metrics) > 128:
        raise ValueError("metrics must contain 1 to 128 numeric values")
    clean: dict[str, float] = {}
    for key, value in metrics.items():
        if not isinstance(key, str) or not 1 <= len(key) <= 100:
            raise ValueError("metric names must contain 1 to 100 characters")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"metric {key} must be a finite number")
        clean[key] = float(value)
    timestamp = observed_at or _now()
    try:
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("observed_at must be an ISO-8601 timestamp") from exc
    event = {"event_id": str(uuid4()), "event_type": "telemetry", "twin_id": twin_id,
             "source_id": source_id.strip(), "metrics": clean, "observed_at": timestamp,
             "timestamp": _now(), "ingest_only": True, "hardware_write": False}
    _append(_TWIN_TAG, "NEXORA twin event:", twin_id, event)
    return event


def twin_history(twin_id: str, after_version: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    if not 0 <= after_version or not 1 <= limit <= 1000:
        raise ValueError("invalid history range")
    return [e for e in _twin_events(twin_id)
            if e.get("event_type") == "state_sync" and e.get("version", 0) > after_version][-limit:]


def replay_twin(twin_id: str, version: int | None = None) -> dict[str, Any] | None:
    events = twin_history(twin_id, 0, 1000)
    if version is not None:
        events = [e for e in events if e["version"] <= version]
    if not events:
        return None
    event = events[-1]
    return {"twin_id": twin_id, "version": event["version"], "state": event["state"],
            "replayed": True, "hardware_write": False}


def run_scenario(scenario_id: str, kind: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Execute a deterministic allow-listed model; never invokes hardware."""
    if not isinstance(scenario_id, str) or not 1 <= len(scenario_id.strip()) <= 120:
        raise ValueError("scenario_id must contain 1 to 120 characters")
    _json(inputs)
    if kind == "energy_balance":
        from nexora.simulation.scenarios import simulate_energy_balance
        result = simulate_energy_balance(**inputs)
        outputs = result.outputs
        model = result.scenario
    elif kind == "linear_state_space":
        from nexora.simulation.state_space import simulate_state_space
        result = simulate_state_space(**inputs)
        outputs = {"final_state": result["final_state"],
                   "max_absolute_state": result["max_absolute_state"],
                   "duration_seconds": result["duration_seconds"]}
        model = result["model"]
    else:
        raise ValueError("unsupported scenario kind")
    run = {"run_id": str(uuid4()), "scenario_id": scenario_id.strip(), "kind": kind,
           "model": model, "inputs": inputs, "outputs": outputs, "timestamp": _now(),
           "execution_mode": "simulation_only", "hardware_write": False}
    _append(_SCENARIO_TAG, "NEXORA scenario event:", scenario_id.strip(), run)
    return run


def scenario_runs(scenario_id: str, limit: int = 100) -> list[dict[str, Any]]:
    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    events = [e for e in _events(_SCENARIO_TAG, "NEXORA scenario event:")
              if e.get("scenario_id") == scenario_id]
    return sorted(events, key=lambda e: e.get("timestamp", ""))[-limit:]


def compare_scenarios(left_run_id: str, right_run_id: str) -> dict[str, Any]:
    all_runs = _events(_SCENARIO_TAG, "NEXORA scenario event:")
    by_id = {item.get("run_id"): item for item in all_runs}
    left, right = by_id.get(left_run_id), by_id.get(right_run_id)
    if left is None or right is None:
        raise KeyError("scenario run not found in this workspace")
    if left["kind"] != right["kind"]:
        raise ValueError("scenario runs must use the same model kind")
    deltas: dict[str, float] = {}
    for key, value in left["outputs"].items():
        other = right["outputs"].get(key)
        if isinstance(value, (int, float)) and isinstance(other, (int, float)):
            deltas[key] = float(other) - float(value)
    return {"left_run_id": left_run_id, "right_run_id": right_run_id,
            "numeric_output_deltas_right_minus_left": deltas,
            "comparison_mode": "read_only_simulation", "hardware_write": False}
