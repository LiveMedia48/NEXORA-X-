"""Privacy-preserving runtime metrics and basic evaluation drift indicators."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean
from typing import Any

from nexora.config import settings
from nexora.storage.sqlite import store


def runtime_metrics(window_hours: int = 24) -> dict[str, Any]:
    if not 1 <= int(window_hours) <= 720:
        raise ValueError("window_hours must be between 1 and 720")
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=int(window_hours))).isoformat()
    events = store.list_ai_runtime_events(since, limit=50000)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        grouped[(event["provider"], event["model_name"])].append(event)
    items = []
    for (provider, model_name), records in sorted(grouped.items()):
        successes = sum(item["status"] == "success" for item in records)
        failures = sum(item["status"] == "failed" for item in records)
        skipped = sum(item["status"] == "skipped" for item in records)
        attempted = successes + failures
        latencies = sorted(float(item["latency_ms"]) for item in records
                           if item["status"] in {"success", "failed"})
        p95_index = max(0, min(len(latencies) - 1, int(len(latencies) * 0.95 + 0.999999) - 1))
        errors: dict[str, int] = {}
        for item in records:
            if item["error_type"]:
                errors[item["error_type"]] = errors.get(item["error_type"], 0) + 1
        items.append({
            "provider": provider, "model_name": model_name,
            "requests": attempted, "successes": successes, "failures": failures,
            "skipped": skipped,
            "success_rate": round(successes / attempted, 4) if attempted else None,
            "latency_mean_ms": round(mean(latencies), 2) if latencies else None,
            "latency_p95_ms": round(latencies[p95_index], 2) if latencies else None,
            "error_types": errors,
            "last_seen": max(item["occurred_at"] for item in records),
        })
    return {
        "window_hours": int(window_hours),
        "since": since,
        "event_count": len(events),
        "items": items,
        "privacy": "Prompts, generated outputs, credentials and request bodies are not stored.",
        "limitations": [
            "Metrics are local to the current workspace database and are not centrally aggregated.",
            "The API runtime metrics are operational indicators, not a quality or safety certification.",
        ],
    }


def model_health(model_id: str) -> dict[str, Any] | None:
    from nexora.ai.model_registry import get_model, list_evaluation_runs

    model = get_model(model_id)
    if model is None:
        return None
    runs = list_evaluation_runs(model_id, limit=50)
    latest = runs[0] if runs else None
    threshold = float(settings.ai_model_promotion_min_pass_rate)
    drift_threshold = float(settings.ai_model_drift_drop_threshold)
    if latest is None:
        return {
            "model_id": model_id, "lifecycle_stage": model["lifecycle_stage"],
            "status": "not_evaluated", "alert": True,
            "latest_pass_rate": None, "baseline_pass_rate": None,
            "drift_delta": None, "runs_compared": 0,
            "minimum_pass_rate": threshold,
            "drift_drop_threshold": drift_threshold,
        }
    comparable = [item for item in runs if item["suite_name"] == latest["suite_name"]]
    baseline_runs = comparable[1:]
    baseline = mean(float(item["pass_rate"]) for item in baseline_runs) if baseline_runs else None
    latest_rate = float(latest["pass_rate"])
    delta = round(latest_rate - baseline, 4) if baseline is not None else None
    if latest_rate < threshold:
        status = "below_minimum_quality_gate"
    elif delta is not None and delta <= -drift_threshold:
        status = "drift_detected"
    else:
        status = "healthy" if baseline is not None else "insufficient_history"
    return {
        "model_id": model_id, "provider": model["provider"],
        "model_name": model["model_name"], "version": model["version"],
        "lifecycle_stage": model["lifecycle_stage"],
        "status": status, "alert": status in {"below_minimum_quality_gate", "drift_detected"},
        "latest_suite": latest["suite_name"], "latest_run_id": latest["run_id"],
        "latest_pass_rate": latest_rate,
        "baseline_pass_rate": round(baseline, 4) if baseline is not None else None,
        "drift_delta": delta, "runs_compared": len(comparable),
        "minimum_pass_rate": threshold, "drift_drop_threshold": drift_threshold,
        "limitations": [
            "Baseline comparison uses prior runs of the same suite only.",
            "This is a simple drift signal, not a statistically powered quality test.",
        ],
    }
