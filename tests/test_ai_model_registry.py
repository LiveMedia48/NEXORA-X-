from types import SimpleNamespace

import pytest

from nexora.ai import governance, model_registry


def test_model_registry_persists_versions_and_enable_state(tmp_path, monkeypatch):
    from nexora.storage.sqlite import SQLiteStore
    import nexora.ai.model_registry as registry_module

    database = SQLiteStore(str(tmp_path / "models.db"))
    monkeypatch.setattr(registry_module, "store", database)
    first = model_registry.register_model(
        "openai", "gpt-4.1-mini", "2026-04", {"purpose": "smoke"}, "admin@example.test"
    )
    assert first["version"] == "2026-04"
    assert first["metadata"]["purpose"] == "smoke"
    assert model_registry.set_model_enabled(first["model_id"], False)["enabled"] is False
    assert model_registry.list_models()[0]["model_id"] == first["model_id"]
    with pytest.raises(Exception):
        model_registry.register_model(
            "openai", "gpt-4.1-mini", "2026-04", {}, "admin@example.test"
        )


def test_model_registration_validates_provider_and_model_name():
    with pytest.raises(ValueError, match="supports"):
        model_registry.register_model("local", "echo", "1", {}, "admin")
    with pytest.raises(ValueError, match="characters"):
        model_registry.register_model("gemini", "../bad-model", "1", {}, "admin")


def test_model_evaluation_persists_metrics_without_prompts(tmp_path, monkeypatch):
    from nexora.ai.providers import AIResult
    from nexora.storage.sqlite import SQLiteStore

    database = SQLiteStore(str(tmp_path / "eval.db"))
    monkeypatch.setattr(model_registry, "store", database)
    monkeypatch.setattr(governance, "get_provider", lambda name: SimpleNamespace(
        model="default-model",
        generate=lambda prompt: AIResult(name, "NEXORA ready", "registered-model-v2"),
    ))
    model = model_registry.register_model(
        "openai", "gpt-test", "v2", {}, "operator@example.test"
    )
    result = model_registry.evaluate_registered_model(
        model["model_id"], "release-smoke-v2", [
            governance.EvaluationCase("case-1", "secret prompt", expected_contains="ready")
        ], "operator@example.test"
    )
    assert result["passed"] == 1
    assert result["model_name"] == "gpt-test"
    assert result["version"] == "v2"
    assert result["latency_p95_ms"] >= 0
    assert "secret prompt" not in repr(result)
    history = model_registry.list_evaluation_runs(model["model_id"])
    assert len(history) == 1
    assert history[0]["results"][0]["case_id"] == "case-1"
    assert "secret prompt" not in repr(history)


def test_disabled_model_cannot_be_evaluated(tmp_path, monkeypatch):
    from nexora.storage.sqlite import SQLiteStore
    database = SQLiteStore(str(tmp_path / "disabled.db"))
    monkeypatch.setattr(model_registry, "store", database)
    model = model_registry.register_model("openai", "gpt-test", "v1", {}, "admin")
    model_registry.set_model_enabled(model["model_id"], False)
    with pytest.raises(ValueError, match="disabled"):
        model_registry.evaluate_registered_model(
            model["model_id"], "suite", [governance.EvaluationCase("c1", "prompt")], "admin"
        )


def test_model_registry_api_lifecycle(monkeypatch):
    from fastapi.testclient import TestClient
    from nexora.main import app
    from nexora.ai import model_registry as registry_module

    client = TestClient(app)
    created = client.post("/api/v1/ai/models", json={
        "provider": "openai", "model_name": "gpt-api-test", "version": "v1",
        "metadata": {"purpose": "api-test"}
    })
    assert created.status_code == 403
    assert created.json()["reason"] == "privileged_operation_requires_approval"


def test_registered_model_evaluation_api_persists_run(monkeypatch):
    from fastapi.testclient import TestClient
    from nexora.main import app
    from nexora.ai.providers import AIResult

    client = TestClient(app)
    from nexora.ai import model_registry
    model = model_registry.register_model("openai", "gpt-eval-api", "v3", {}, "test")
    model_id = model["model_id"]
    monkeypatch.setattr(governance, "get_provider", lambda name: SimpleNamespace(
        model="default", generate=lambda prompt: AIResult(name, "ready", "gpt-eval-api")
    ))
    result = client.post(f"/api/v1/ai/models/{model_id}/evaluate", json={
        "suite_name": "api-smoke",
        "cases": [{"case_id": "case-api", "prompt": "secret user prompt",
                   "expected_contains": "ready"}]
    })
    assert result.status_code == 200
    assert result.json()["passed"] == 1
    assert "secret user prompt" not in result.text
    history = client.get(f"/api/v1/ai/models/{model_id}/evaluations")
    assert history.status_code == 200
    assert history.json()["count"] == 1


def test_model_lifecycle_transition_api_requires_mfa_approval(monkeypatch):
    from fastapi.testclient import TestClient
    from nexora.main import app

    client = TestClient(app)
    from nexora.ai import model_registry
    model = model_registry.register_model("openai", "gpt-lifecycle-api", "v1", {}, "test")
    model_id = model["model_id"]
    rejected = client.post(f"/api/v1/ai/models/{model_id}/lifecycle", json={
        "target_stage": "production", "reason": "Promote without evaluation"
    })
    assert rejected.status_code == 403
    assert rejected.json()["reason"] == "privileged_operation_requires_approval"


def test_model_registry_rejects_secret_metadata():
    with pytest.raises(ValueError, match="credentials"):
        model_registry.register_model(
            "openai", "gpt-private", "v1",
            {"provider": {"api_key": "must-not-be-stored"}}, "admin"
        )



def test_model_lifecycle_requires_passing_evaluation_and_tracks_promotion(tmp_path, monkeypatch):
    from nexora.ai.providers import AIResult
    from nexora.storage.sqlite import SQLiteStore

    database = SQLiteStore(str(tmp_path / "lifecycle.db"))
    monkeypatch.setattr(model_registry, "store", database)
    monkeypatch.setattr(governance, "get_provider", lambda name: SimpleNamespace(
        model="default",
        generate=lambda prompt: AIResult(name, ("NEXORA_READY" if "NEXORA_READY" in prompt else "323" if "17 multiplied" in prompt else "42"), "lifecycle-model"),
    ))
    model = model_registry.register_model(
        "openai", "gpt-lifecycle-a", "v1", {}, "admin"
    )
    assert model["lifecycle_stage"] == "development"
    with pytest.raises(ValueError, match="latest evaluation"):
        model_registry.transition_model_stage(
            model["model_id"], "candidate", "admin", "Request candidate review"
        )

    result = model_registry.evaluate_registered_model(
        model["model_id"], "nexora_core_smoke_v1", [], "operator"
    )
    assert result["pass_rate"] == 1.0
    candidate = model_registry.transition_model_stage(
        model["model_id"], "candidate", "admin", "Candidate passed smoke suite"
    )
    assert candidate["lifecycle_stage"] == "candidate"
    production = model_registry.transition_model_stage(
        model["model_id"], "production", "admin", "Approved for production traffic"
    )
    assert production["lifecycle_stage"] == "production"

    second = model_registry.register_model(
        "openai", "gpt-lifecycle-b", "v2", {}, "admin"
    )
    model_registry.evaluate_registered_model(
        second["model_id"], "nexora_core_smoke_v1", [], "operator"
    )
    model_registry.transition_model_stage(
        second["model_id"], "candidate", "admin", "Candidate passed smoke suite"
    )
    model_registry.transition_model_stage(
        second["model_id"], "production", "admin", "Promote replacement model"
    )
    assert model_registry.get_model(model["model_id"])["lifecycle_stage"] == "candidate"
    assert model_registry.get_model(second["model_id"])["lifecycle_stage"] == "production"

    model_registry.set_model_enabled(second["model_id"], False)
    assert model_registry.get_model(second["model_id"])["lifecycle_stage"] == "candidate"
    history = model_registry.list_model_stage_history(second["model_id"])
    assert [item["to_stage"] for item in history][:2] == ["candidate", "production"] or            history[0]["to_stage"] == "candidate"
    with pytest.raises(ValueError, match="Disabled models"):
        model_registry.transition_model_stage(
            second["model_id"], "production", "admin", "Try disabled promotion"
        )


def test_model_lifecycle_transition_api_and_admin_policy(monkeypatch):
    from fastapi.testclient import TestClient
    from nexora.main import app
    from nexora.ai.providers import AIResult

    client = TestClient(app)
    created = client.post("/api/v1/ai/models", json={
        "provider": "openai", "model_name": "gpt-lifecycle-api", "version": "v1"
    })
    assert created.status_code == 201
    model_id = created.json()["model_id"]

    rejected = client.post(f"/api/v1/ai/models/{model_id}/lifecycle", json={
        "target_stage": "production", "reason": "Promote without evaluation"
    })
    assert rejected.status_code == 409

    monkeypatch.setattr(governance, "get_provider", lambda name: SimpleNamespace(
        model="default", generate=lambda prompt: AIResult(name, ("NEXORA_READY" if "NEXORA_READY" in prompt else "323" if "17 multiplied" in prompt else "42"), "api-model")
    ))
    evaluated = client.post(f"/api/v1/ai/models/{model_id}/evaluate", json={})
    assert evaluated.status_code == 200
    candidate = client.post(f"/api/v1/ai/models/{model_id}/lifecycle", json={
        "target_stage": "candidate", "reason": "Smoke evaluation passed"
    })
    assert candidate.status_code == 200
    production = client.post(f"/api/v1/ai/models/{model_id}/lifecycle", json={
        "target_stage": "production", "reason": "Approved for production"
    })
    assert production.status_code == 200
    assert production.json()["lifecycle_stage"] == "production"
    history = client.get(f"/api/v1/ai/models/{model_id}/lifecycle/history")
    assert history.status_code == 200
    assert history.json()["count"] == 2
