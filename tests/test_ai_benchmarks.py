from types import SimpleNamespace

from fastapi.testclient import TestClient

from nexora.ai import governance, model_registry
from nexora.ai.providers import AIResult


def test_builtin_benchmark_is_versioned_and_repeatable(tmp_path, monkeypatch):
    from nexora.storage.sqlite import SQLiteStore
    monkeypatch.setattr(model_registry, "store", SQLiteStore(str(tmp_path / "bench.db")))

    def generate(prompt):
        if "NEXORA_READY" in prompt:
            answer = "NEXORA_READY"
        elif "17 multiplied" in prompt:
            answer = "323"
        else:
            answer = "42"
        return AIResult("openai", answer, "gpt-benchmark")

    monkeypatch.setattr(governance, "get_provider",
                        lambda name: SimpleNamespace(model="default", generate=generate))
    model = model_registry.register_model("openai", "gpt-benchmark", "v1", {}, "admin")
    result = model_registry.evaluate_registered_model(
        model["model_id"], "nexora_core_smoke_v1", [], "operator"
    )
    assert result["total"] == 3
    assert result["passed"] == 3
    assert result["pass_rate"] == 1.0
    assert result["suite_name"] == "nexora_core_smoke_v1"


def test_benchmark_catalog_and_default_evaluation_api(monkeypatch):
    client = TestClient(__import__("nexora.main", fromlist=["app"]).app)
    catalog = client.get("/api/v1/ai/benchmarks")
    assert catalog.status_code == 200
    assert catalog.json()["items"][0]["suite_name"] == "nexora_core_smoke_v1"

    created = client.post("/api/v1/ai/models", json={
        "provider": "openai", "model_name": "gpt-built-in-benchmark", "version": "v1"
    })
    assert created.status_code == 201
    model_id = created.json()["model_id"]

    def generate(prompt):
        answer = ("NEXORA_READY" if "NEXORA_READY" in prompt else
                  "323" if "17 multiplied" in prompt else "42")
        return AIResult("openai", answer, "gpt-built-in-benchmark")

    monkeypatch.setattr(governance, "get_provider",
                        lambda name: SimpleNamespace(model="default", generate=generate))
    result = client.post(f"/api/v1/ai/models/{model_id}/evaluate", json={})
    assert result.status_code == 200
    assert result.json()["total"] == 3
    assert result.json()["passed"] == 3
