"""Provider-neutral AI interface with bounded, redirect-safe HTTP clients."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nexora.config import settings

_MAX_RESPONSE = 4 * 1024 * 1024
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}$")


@dataclass(frozen=True)
class AIResult:
    provider: str
    text: str
    model: str
    disclaimer: str = "Generated output may be incorrect; verify before use."


class AIProvider(Protocol):
    def generate(self, prompt: str) -> AIResult: ...


def _prompt(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 12000:
        raise ValueError("prompt must contain 1 to 12000 characters")
    return value


def _post_json(url: str, payload: dict, headers: dict[str, str], *,
               timeout: int = 60, max_response: int = _MAX_RESPONSE) -> dict:
    body = json.dumps(payload, allow_nan=False).encode("utf-8")
    request = Request(url, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json", **headers
    }, method="POST")

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, response_headers, newurl):
            return None

    try:
        with build_opener(_NoRedirect).open(request, timeout=timeout) as response:
            raw = response.read(max_response + 1)
    except HTTPError as exc:
        raise RuntimeError(f"AI provider returned HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("AI provider is unavailable") from None
    if len(raw) > max_response:
        raise RuntimeError("AI provider response exceeds the configured size limit")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("AI provider returned invalid JSON") from None
    if not isinstance(data, dict):
        raise RuntimeError("AI provider returned an invalid response")
    return data


class LocalEchoProvider:
    """Deterministic connectivity demo; this is not a language model."""
    def generate(self, prompt: str) -> AIResult:
        value = _prompt(prompt)
        return AIResult("local-echo", f"Local test response: {value}", "echo-v1")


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
        data = _post_json(self.base_url + "/api/generate",
                          {"model": self.model, "prompt": _prompt(prompt), "stream": False},
                          {}, timeout=120)
        text = data.get("response")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Ollama returned no text content")
        return AIResult("ollama", text, self.model)


class OpenAIProvider:
    """Optional OpenAI Responses API adapter; uses the operator's own key."""
    def __init__(self, api_key: str | None = None, model: str = "gpt-4.1-mini") -> None:
        self.api_key = api_key or (settings.openai_api_key.get_secret_value() if settings.openai_api_key else None)
        self.model = model
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for the OpenAI provider")
        if not isinstance(model, str) or not _MODEL.fullmatch(model):
            raise ValueError("OpenAI model identifier is invalid")

    def generate(self, prompt: str) -> AIResult:
        data = _post_json("https://api.openai.com/v1/responses",
                          {"model": self.model, "input": _prompt(prompt)},
                          {"Authorization": f"Bearer {self.api_key}"}, timeout=45)
        parts = [
            content.get("text", "")
            for item in data.get("output", []) if isinstance(item, dict)
            for content in item.get("content", []) if isinstance(content, dict)
            if content.get("type") == "output_text" and isinstance(content.get("text"), str)
        ]
        text = "\n".join(parts).strip()
        if not text:
            raise ValueError("OpenAI returned no text content")
        return AIResult("openai", text, self.model)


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
        if not isinstance(self.model, str) or not _MODEL.fullmatch(self.model):
            raise ValueError("ANTHROPIC_MODEL must be a valid model name")

    def generate(self, prompt: str) -> AIResult:
        data = _post_json("https://api.anthropic.com/v1/messages", {
            "model": self.model, "max_tokens": 1024,
            "messages": [{"role": "user", "content": _prompt(prompt)}],
        }, {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
            timeout=60)
        parts = [
            item.get("text", "") for item in data.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
            and isinstance(item.get("text"), str)
        ]
        text = "\n".join(parts).strip()
        if not text:
            raise ValueError("Anthropic returned no text content")
        return AIResult("anthropic", text, self.model)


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
        if not isinstance(self.model, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", self.model):
            raise ValueError("GOOGLE_AI_MODEL must be a valid model identifier")

    def generate(self, prompt: str) -> AIResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        data = _post_json(url, {
            "contents": [{"role": "user", "parts": [{"text": _prompt(prompt)}]}],
            "generationConfig": {"maxOutputTokens": 1024},
        }, {"x-goog-api-key": self.api_key}, timeout=60)
        candidates = data.get("candidates", [])
        parts = [
            part.get("text", "")
            for candidate in candidates if isinstance(candidate, dict)
            for part in candidate.get("content", {}).get("parts", [])
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        text = "\n".join(parts).strip()
        if not text:
            raise ValueError("Gemini returned no text content")
        return AIResult("gemini", text, self.model)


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
    if name in {"openai-compatible", "openai_compatible"}:
        from nexora.ai.compat import OpenAICompatibleProvider
        return OpenAICompatibleProvider()
    raise ValueError(f"Unsupported AI provider: {name}")
