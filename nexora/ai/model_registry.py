"""Persistent AI model inventory and privacy-preserving evaluation history."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from statistics import mean
from uuid import uuid4
from typing import Any

from nexora.ai.governance import EvaluationCase, evaluate_provider
from nexora.storage.sqlite import store


_PROVIDERS = {"openai", "anthropic", "gemini", "ollama", "openai-compatible"}
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,119}$")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")


def _has_sensitive_metadata(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).casefold()
            if any(term in lowered for term in ("secret", "token", "password", "credential", "api_key")):
                return True
            if _has_sensitive_metadata(item):
                return True
    elif isinstance(value, list):
        return any(_has_sensitive_metadata(item) for item in value)
    return False


def register_model(provider: str, model_name: str, version: str,
                   metadata: dict[str, Any] | None, created_by: str) -> dict[str, Any]:
    if provider not in _PROVIDERS:
        raise ValueError("Model registry supports openai, anthropic, gemini and ollama")
    if not isinstance(model_name, str) or not _MODEL_NAME.fullmatch(model_name):
        raise ValueError("model_name contains unsupported characters")
    if provider == "gemini" and ":" in model_name:
        raise ValueError("Gemini model_name must be a valid model identifier")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError("version must be a short model/version label")
    metadata = metadata or {}
    if not isinstance(metadata, dict) or len(metadata) > 20:
        raise ValueError("metadata must be an object with at most 20 keys")
    if _has_sensitive_metadata(metadata):
        raise ValueError("metadata must not contain credentials, tokens or secret values")
    encoded = json.dumps(metadata, allow_nan=False)
    if len(encoded.encode("utf-8")) > 4096:
        raise ValueError("metadata exceeds 4 KiB")
    now = datetime.now(timezone.utc).isoformat()
    return store.create_ai_model({
        "model_id": str(uuid4()), "provider": provider, "model_name": model_name,
        "version": version, "enabled": True, "metadata": metadata,
        "created_by": created_by, "created_at": now, "updated_at": now,
    })


def set_model_enabled(model_id: str, enabled: bool) -> dict[str, Any] | None:
    if not store.set_ai_model_enabled(model_id, enabled):
        return None
    return store.get_ai_model(model_id)


def get_model(model_id: str) -> dict[str, Any] | None:
    return store.get_ai_model(model_id)


def list_models(limit: int = 100) -> list[dict[str, Any]]:
    return store.list_ai_models(limit)


def evaluate_registered_model(model_id: str, suite_name: str,
                              cases: list[EvaluationCase],
                              created_by: str) -> dict[str, Any]:
    model = store.get_ai_model(model_id)
    if model is None:
        raise KeyError("Registered model not found")
    if not model["enabled"]:
        raise ValueError("Registered model is disabled")
    clean_suite = suite_name.strip() if isinstance(suite_name, str) else ""
    if not 1 <= len(clean_suite) <= 80:
        raise ValueError("suite_name must contain 1 to 80 characters")
    if not cases:
        from nexora.ai.benchmarks import get_benchmark_suite
        suite = get_benchmark_suite(clean_suite)
        if suite is None:
            raise ValueError("Provide 1 to 20 cases or select a built-in benchmark suite")
        cases = suite["cases"]
    if not 1 <= len(cases) <= 20:
        raise ValueError("Evaluation suite must contain 1 to 20 cases")
    started = datetime.now(timezone.utc).isoformat()
    result = evaluate_provider(model["provider"], cases, model_override=model["model_name"])
    finished = datetime.now(timezone.utc).isoformat()
    latencies = sorted(float(item.get("latency_ms", 0)) for item in result["results"])
    latency_mean = round(mean(latencies), 2) if latencies else 0.0
    p95_index = max(0, min(len(latencies) - 1, int((len(latencies) * 0.95) + 0.999999) - 1))
    latency_p95 = round(latencies[p95_index], 2) if latencies else 0.0
    run = {
        "run_id": str(uuid4()), "model_id": model_id, "suite_name": clean_suite,
        "started_at": started, "finished_at": finished,
        "total": result["total"], "passed": result["passed"], "failed": result["failed"],
        "pass_rate": result["pass_rate"], "latency_mean_ms": latency_mean,
        "latency_p95_ms": latency_p95,
        # Store case IDs and metrics only; prompts and generated text are deliberately omitted.
        "results": result["results"], "created_by": created_by,
    }
    store.create_ai_evaluation_run(run)
    return {**run, "provider": model["provider"], "model_name": model["model_name"],
            "version": model["version"], "limitations": result["limitations"]}


def list_evaluation_runs(model_id: str | None = None,
                         limit: int = 50) -> list[dict[str, Any]]:
    return store.list_ai_evaluation_runs(model_id, limit)



def transition_model_stage(model_id: str, target_stage: str,
                           changed_by: str, reason: str) -> dict[str, Any] | None:
    from nexora.config import settings
    return store.transition_ai_model_stage(
        model_id, target_stage, changed_by, reason,
        settings.ai_model_promotion_min_pass_rate,
    )


def list_model_stage_history(model_id: str, limit: int = 50) -> list[dict[str, Any]]:
    return store.list_ai_model_stage_history(model_id, limit)
