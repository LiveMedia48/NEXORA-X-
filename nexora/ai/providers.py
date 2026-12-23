"""Provider-neutral AI interface with local demo and optional real providers."""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Protocol
from urllib.parse import urlparse

from nexora.config import settings


@dataclass(frozen=True)
class AIResult:
    provider: str
    text: str
    model: str
    disclaimer: str = "Generated output may be incorrect; verify before use."


class AIProvider(Protocol):
    def generate(self, prompt: str) -> AIResult: ...


class LocalEchoProvider:
    """Deterministic connectivity demo; this is not a language model."""
    def generate(self, prompt: str) -> AIResult:
        return AIResult("local-echo", f"Local test response: {prompt}", "echo-v1")


class OllamaProvider:
    """Optional local Ollama server; restricted to loopback to prevent SSRF."""
    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_model
        parsed = urlparse(self.base_url)
        if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in {"", "/"}):
            raise ValueError("OLLAMA_BASE_URL must be a plain HTTP loopback URL")
        if not self.model or len(self.model) > 120:
            raise ValueError("OLLAMA_MODEL must be a valid model name")

    def generate(self, prompt: str) -> AIResult:
        from urllib.request import Request, urlopen
        payload = json.dumps({
            "model": self.model, "prompt": prompt, "stream": False
        }).encode("utf-8")
        request = Request(
            self.base_url + "/api/generate", data=payload,
            headers={"Content-Type": "application/json"}, method="POST"
        )
        with urlopen(request, timeout=120) as response:
            data = json.loads(response.read().decode("utf-8"))
        return AIResult("ollama", data.get("response", ""), self.model)


class OpenAIProvider:
    """Optional OpenAI Responses API adapter; uses the operator's own key."""
    def __init__(self, api_key: str | None = None, model: str = "gpt-4.1-mini") -> None:
        self.api_key = api_key or (settings.openai_api_key.get_secret_value() if settings.openai_api_key else None)
        self.model = model
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for the OpenAI provider")

    def generate(self, prompt: str) -> AIResult:
        from urllib.request import Request, urlopen
        payload = json.dumps({"model": self.model, "input": prompt}).encode()
        request = Request(
            "https://api.openai.com/v1/responses", data=payload,
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json"}, method="POST"
        )
        with urlopen(request, timeout=45) as response:
            data = json.loads(response.read().decode("utf-8"))
        parts = []
        for item in data.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    parts.append(content.get("text", ""))
        return AIResult("openai", "\n".join(parts), self.model)


class AnthropicProvider:
    """Anthropic Messages API adapter; the API key remains server-side."""
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or (
            settings.anthropic_api_key.get_secret_value()
            if settings.anthropic_api_key else None
        )
        self.model = model or settings.anthropic_model
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for the Anthropic provider")
        if not self.model or len(self.model) > 120:
            raise ValueError("ANTHROPIC_MODEL must be a valid model name")

    def generate(self, prompt: str) -> AIResult:
        from urllib.request import Request, urlopen
        payload = json.dumps({
            "model": self.model, "max_tokens": 1024,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        request = Request(
            "https://api.anthropic.com/v1/messages", data=payload,
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }, method="POST",
        )
        with urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
        parts = [
            item.get("text", "") for item in data.get("content", [])
            if item.get("type") == "text"
        ]
        if not parts:
            raise ValueError("Anthropic returned no text content")
        return AIResult("anthropic", "\n".join(parts), self.model)


class GeminiProvider:
    """Google Gemini generateContent adapter using a server-side API key."""
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or (
            settings.google_ai_api_key.get_secret_value()
            if settings.google_ai_api_key else None
        )
        self.model = model or settings.google_ai_model
        if not self.api_key:
            raise ValueError("GOOGLE_AI_API_KEY is required for the Gemini provider")
        if (not self.model or len(self.model) > 100
                or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in self.model)):
            raise ValueError("GOOGLE_AI_MODEL must be a valid model identifier")

    def generate(self, prompt: str) -> AIResult:
        from urllib.request import Request, urlopen
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 1024},
        }).encode("utf-8")
        request = Request(
            url, data=payload,
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
        candidates = data.get("candidates", [])
        parts = [
            part.get("text", "")
            for candidate in candidates
            for part in candidate.get("content", {}).get("parts", [])
            if isinstance(part.get("text"), str)
        ]
        if not parts:
            raise ValueError("Gemini returned no text content")
        return AIResult("gemini", "\n".join(parts), self.model)


def get_provider(name: str = "local") -> AIProvider:
    if name == "local":
        return LocalEchoProvider()
    if name == "ollama":
        return OllamaProvider()
    if name == "openai":
        return OpenAIProvider()
    if name == "anthropic":
        return AnthropicProvider()
    if name in {"gemini", "google"}:
        return GeminiProvider()
    raise ValueError(f"Unsupported AI provider: {name}")
    if name == "local":
        return LocalEchoProvider()
    if name == "ollama":
        return OllamaProvider()
    if name == "openai":
        return OpenAIProvider()
    raise ValueError(f"Unsupported AI provider: {name}")
