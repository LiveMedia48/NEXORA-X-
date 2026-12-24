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

    def read(self, amount=-1):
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

    class FakeOpener:
        def open(self, request, timeout):
            return fake_urlopen(request, timeout)
    monkeypatch.setattr("nexora.ai.providers.build_opener", lambda *args, **kwargs: FakeOpener())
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

    class FakeOpener:
        def open(self, request, timeout):
            return fake_urlopen(request, timeout)
    monkeypatch.setattr("nexora.ai.providers.build_opener", lambda *args, **kwargs: FakeOpener())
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


def test_provider_http_client_blocks_redirects_and_bounds_responses(monkeypatch):
    from urllib.error import HTTPError
    from nexora.ai import providers

    class OversizedResponse:
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False
        def read(self, amount=-1):
            return b"x" * (amount + 1)

    captured = {}
    class FakeOpener:
        def open(self, request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return OversizedResponse()

    monkeypatch.setattr(providers, "build_opener", lambda *args, **kwargs: FakeOpener())
    with pytest.raises(RuntimeError, match="size limit"):
        providers._post_json("https://api.openai.com/v1/responses", {}, {}, max_response=8)

