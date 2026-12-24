from fastapi.testclient import TestClient

from nexora.main import app


client = TestClient(app)


def test_ai_provider_registry_endpoint_hides_secrets(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "openai_api_key", "test-secret-key")
    response = client.get("/api/v1/ai/providers")
    assert response.status_code == 200
    rows = response.json()["items"]
    assert {item["provider"] for item in rows} == {
        "local", "ollama", "openai", "anthropic", "gemini", "openai-compatible"
    }
    assert next(item for item in rows if item["provider"] == "openai")["configured"]
    assert "test-secret-key" not in response.text


def test_ai_auto_generation_uses_policy_router(monkeypatch):
    from nexora.ai import governance
    from nexora.ai.providers import AIResult
    monkeypatch.setattr(governance, "generate_with_policy", lambda prompt: (
        AIResult("anthropic", "policy response", "test-model"),
        [{"provider": "anthropic", "status": "success"}],
    ))
    response = client.post("/api/v1/ai/generate/auto", json={"prompt": "hello"})
    assert response.status_code == 200
    assert response.json()["provider"] == "anthropic"
    assert response.json()["text"] == "policy response"


def test_ai_evaluation_api_returns_only_case_ids_and_metrics(monkeypatch):
    from nexora.ai import governance
    from nexora.ai.providers import AIResult
    monkeypatch.setattr(governance, "get_provider", lambda name: type(
        "Provider", (), {"generate": lambda self, prompt: AIResult(name, "expected result", "test-model")}
    )())
    response = client.post("/api/v1/ai/evaluate", json={
        "provider": "local",
        "cases": [{
            "case_id": "smoke-1", "prompt": "sensitive test prompt",
            "expected_contains": "expected"
        }]
    })
    assert response.status_code == 200
    assert response.json()["passed"] == 1
    assert response.json()["results"][0]["case_id"] == "smoke-1"
    assert "sensitive test prompt" not in response.text


def test_ai_evaluation_api_bounds_cases():
    response = client.post("/api/v1/ai/evaluate", json={
        "provider": "local", "cases": []
    })
    assert response.status_code == 422


def test_ai_provider_probe_is_explicit_and_does_not_return_generated_output(monkeypatch):
    from nexora.api import routes
    from nexora.ai.providers import AIResult

    class FakeProvider:
        model = "probe-model"
        def generate(self, prompt):
            assert prompt == "Reply with exactly: NEXORA_PROVIDER_READY"
            return AIResult("ollama", "NEXORA_PROVIDER_READY", self.model)

    monkeypatch.setattr(routes, "get_provider", lambda name: FakeProvider())
    response = client.post("/api/v1/ai/providers/probe", json={"provider": "ollama"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "reachable"
    assert body["probe_response_matched"] is True
    assert "NEXORA_PROVIDER_READY" not in response.text
