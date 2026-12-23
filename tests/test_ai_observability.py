from types import SimpleNamespace

import pytest

from nexora.ai import governance, model_registry, observability
from nexora.ai.providers import AIResult
from nexora.storage.sqlite import SQLiteStore


def test_runtime_metrics_record_success_without_prompts_or_outputs(tmp_path, monkeypatch):
    database = SQLiteStore(str(tmp_path / "runtime-success.db"))
    monkeypatch.setattr(governance, "store", database)
    monkeypatch.setattr(observability, "store", database)
    monkeypatch.setattr(governance, "_provider_order", lambda: ["openai"])
    monkeypatch.setattr(governance, "provider_registry", lambda: [{
        "provider": "openai", "configured": True, "model": "gpt-runtime"
    }])
    monkeypatch.setattr(governance, "get_provider", lambda name: SimpleNamespace(
        model="gpt-runtime",
        generate=lambda prompt: AIResult(name, "private generated output", "gpt-runtime"),
    ))

    result, attempts = governance.generate_with_policy("private user prompt")
    assert result.text == "private generated output"
    assert attempts[0]["status"] == "success"
    metrics = observability.runtime_metrics(24)
    assert metrics["event_count"] == 1
    from fastapi.testclient import TestClient
    from nexora.main import app
    api_metrics = TestClient(app).get("/api/v1/ai/metrics/runtime?window_hours=24")
    assert api_metrics.status_code == 200
    assert api_metrics.json()["event_count"] == 1
    item = metrics["items"][0]
    assert item["successes"] == 1
    assert item["failures"] == 0
    assert item["success_rate"] == 1.0
    raw_events = database.list_ai_runtime_events("0000", 100)
    assert "private user prompt" not in repr(raw_events)
    assert "private generated output" not in repr(raw_events)


def test_runtime_metrics_record_failures_and_unconfigured_skips(tmp_path, monkeypatch):
    database = SQLiteStore(str(tmp_path / "runtime-failures.db"))
    monkeypatch.setattr(governance, "store", database)
    monkeypatch.setattr(observability, "store", database)
    monkeypatch.setattr(governance, "_provider_order", lambda: ["openai", "gemini"])
    monkeypatch.setattr(governance, "provider_registry", lambda: [
        {"provider": "openai", "configured": True, "model": "gpt-failure"},
        {"provider": "gemini", "configured": False, "model": "gemini-flash"},
    ])

    def fail(_name):
        raise TimeoutError("sensitive URL and credentials must not be stored")

    monkeypatch.setattr(governance, "get_provider", fail)
    with pytest.raises(RuntimeError, match="No configured AI provider"):
        governance.generate_with_policy("private prompt")
    metrics = observability.runtime_metrics(24)
    statuses = {item["model_name"]: item for item in metrics["items"]}
    assert statuses["gpt-failure"]["failures"] == 1
    assert statuses["gpt-failure"]["error_types"] == {"TimeoutError": 1}
    assert statuses["gemini-flash"]["skipped"] == 1
    assert "sensitive URL" not in repr(metrics)


def test_model_health_detects_same_suite_quality_drift(tmp_path, monkeypatch):
    database = SQLiteStore(str(tmp_path / "model-health.db"))
    monkeypatch.setattr(model_registry, "store", database)
    calls = {"count": 0}

    def generate(_prompt):
        calls["count"] += 1
        # First run passes all 10 cases; second run fails one case (90%).
        text = "wrong" if calls["count"] == 20 else "expected"
        return AIResult("openai", text, "gpt-health")

    monkeypatch.setattr(governance, "get_provider", lambda name: SimpleNamespace(
        model="default", generate=generate
    ))
    model = model_registry.register_model("openai", "gpt-health", "v1", {}, "admin")
    cases = [
        governance.EvaluationCase(f"case-{i}", f"prompt-{i}", expected_exact="expected")
        for i in range(10)
    ]
    first = model_registry.evaluate_registered_model(model["model_id"], "release-suite", cases, "admin")
    second = model_registry.evaluate_registered_model(model["model_id"], "release-suite", cases, "admin")
    assert first["pass_rate"] == 1.0
    assert second["pass_rate"] == 0.9

    health = observability.model_health(model["model_id"])
    assert health["status"] == "drift_detected"
    from fastapi.testclient import TestClient
    from nexora.main import app
    api_health = TestClient(app).get(f"/api/v1/ai/models/{model['model_id']}/health")
    assert api_health.status_code == 200
    assert api_health.json()["status"] == "drift_detected"
    assert health["alert"] is True
    assert health["runs_compared"] == 2
    assert health["drift_delta"] == -0.1



def test_runtime_event_retention_prunes_records_older_than_90_days(tmp_path):
    from datetime import datetime, timedelta, timezone
    database = SQLiteStore(str(tmp_path / "runtime-retention.db"))
    old = (datetime.now(timezone.utc) - timedelta(days=91)).isoformat()
    now = datetime.now(timezone.utc).isoformat()
    database.record_ai_runtime_event({
        "event_id": "old-event", "provider": "openai", "model_name": "gpt-old",
        "status": "success", "latency_ms": 10, "occurred_at": old,
    })
    database.record_ai_runtime_event({
        "event_id": "new-event", "provider": "openai", "model_name": "gpt-new",
        "status": "success", "latency_ms": 10, "occurred_at": now,
    })
    events = database.list_ai_runtime_events("0000")
    assert [item["model_name"] for item in events] == ["gpt-new"]
