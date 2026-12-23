import json

import pytest
from fastapi.testclient import TestClient

from nexora.main import app


client = TestClient(app)


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


def test_anthropic_provider_parses_messages_response(monkeypatch):
    from urllib.request import Request
    from nexora.ai.providers import AnthropicProvider

    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse({"content": [
            {"type": "text", "text": "Claude response"},
            {"type": "tool_use", "name": "not-executed"}
        ]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = AnthropicProvider(api_key="test-anthropic-key").generate("hello")
    assert result.provider == "anthropic"
    assert result.text == "Claude response"
    assert captured["request"].full_url == "https://api.anthropic.com/v1/messages"
    assert captured["request"].get_header("X-api-key") == "test-anthropic-key"
    assert captured["timeout"] == 60


def test_gemini_provider_parses_generate_content_response(monkeypatch):
    from nexora.ai.providers import GeminiProvider

    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return FakeResponse({"candidates": [{
            "content": {"parts": [{"text": "Gemini response"}]}
        }]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = GeminiProvider(api_key="test-google-key").generate("hello")
    assert result.provider == "gemini"
    assert result.text == "Gemini response"
    assert captured["request"].full_url.endswith("/models/gemini-2.5-flash:generateContent")
    assert captured["request"].get_header("X-goog-api-key") == "test-google-key"


def test_cloud_ai_providers_require_server_side_credentials(monkeypatch):
    from nexora.ai.providers import AnthropicProvider, GeminiProvider
    from nexora.config import settings

    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "google_ai_api_key", None)
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider()
    with pytest.raises(ValueError, match="GOOGLE_AI_API_KEY"):
        GeminiProvider()


def test_ai_generate_api_accepts_anthropic_and_gemini(monkeypatch):
    from nexora.api import routes
    from nexora.ai.providers import AIResult

    class FakeProvider:
        def __init__(self, name):
            self.name = name

        def generate(self, prompt):
            return AIResult(self.name, f"response:{prompt}", "test-model")

    monkeypatch.setattr(routes, "get_provider", lambda name: FakeProvider(name))
    for name in ("anthropic", "gemini"):
        response = client.post("/api/v1/ai/generate", json={
            "provider": name, "prompt": "hello"
        })
        assert response.status_code == 200
        assert response.json()["provider"] == name
        assert response.json()["text"] == "response:hello"


def test_integration_registry_reports_configured_ai_providers(monkeypatch):
    from nexora.config import settings
    from nexora.integrations.registry import integration_registry

    monkeypatch.setattr(settings, "anthropic_api_key", "configured")
    monkeypatch.setattr(settings, "google_ai_api_key", "configured")
    items = {item["provider_id"]: item for item in integration_registry.list()}
    assert items["anthropic"]["configured"] is True
    assert items["anthropic"]["enabled"] is True
    assert items["gemini"]["configured"] is True
    assert items["gemini"]["enabled"] is True


def test_ai_model_registry_and_evaluation_endpoints(monkeypatch):
    from nexora.api import routes
    from nexora.ai.providers import AIResult

    class FakeProvider:
        def generate(self, prompt):
            return AIResult("local", "expected phrase", "fake-model")

    monkeypatch.setattr(routes, "get_provider", lambda _name: FakeProvider())
    registry = client.get("/api/v1/ai/models")
    assert registry.status_code == 200
    assert {item["provider"] for item in registry.json()["items"]} >= {
        "local", "ollama", "openai", "anthropic", "gemini"
    }
    evaluation = client.post("/api/v1/ai/evaluate", json={
        "provider": "local",
        "cases": [{"prompt": "say expected phrase", "expected_text": "EXPECTED PHRASE"}],
    })
    assert evaluation.status_code == 200
    assert evaluation.json()["pass_rate"] == 1.0
    assert evaluation.json()["results"][0]["passed"] is True


def test_ai_evaluation_rejects_empty_cases():
    response = client.post("/api/v1/ai/evaluate", json={
        "provider": "local", "cases": []
    })
    assert response.status_code == 422
