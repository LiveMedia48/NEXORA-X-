"""Provider-neutral text embeddings for supported API and local model backends."""
from __future__ import annotations

import json
import math
import os
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nexora.config import settings

_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}$")
_MAX_RESPONSE = 2 * 1024 * 1024


def _secret(value: Any) -> str | None:
    if value is None:
        return None
    getter = getattr(value, "get_secret_value", None)
    raw = getter() if callable(getter) else value
    return raw if isinstance(raw, str) and raw.strip() else None


def _post(url: str, payload: dict[str, Any], headers: dict[str, str],
          *, timeout: int = 45) -> dict[str, Any]:
    body = json.dumps(payload, allow_nan=False).encode("utf-8")
    request = Request(url, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json", **headers
    }, method="POST")

    class _NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, response_headers, newurl):
            return None

    try:
        opener = build_opener(_NoRedirect)
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(_MAX_RESPONSE + 1)
    except HTTPError as exc:
        raise RuntimeError(f"Embedding provider returned HTTP {exc.code}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("Embedding provider is unavailable") from None
    if len(raw) > _MAX_RESPONSE:
        raise ValueError("Embedding response exceeds 2 MiB")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("Embedding provider returned invalid JSON") from None
    if not isinstance(data, dict):
        raise ValueError("Embedding provider returned an invalid response")
    return data


def _normalize(vector: Any) -> list[float]:
    if not isinstance(vector, list) or not 1 <= len(vector) <= 4096:
        raise ValueError("Embedding must contain 1 to 4096 dimensions")
    result = []
    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Embedding contains a non-finite or non-numeric value")
        result.append(float(value))
    if math.sqrt(sum(item * item for item in result)) == 0.0:
        raise ValueError("Embedding provider returned a zero vector")
    return result


from threading import RLock
from typing import Protocol


class EmbeddingProvider(Protocol):
    """Adapter contract for third-party embedding implementations."""
    def embed(self, text: str, model: str | None = None) -> dict[str, Any]: ...


_PROVIDER_LOCK = RLock()
_CUSTOM_PROVIDERS: dict[str, EmbeddingProvider] = {}


def register_embedding_provider(name: str, adapter: EmbeddingProvider, *,
                                replace: bool = False) -> None:
    """Register an embedding adapter without changing built-in provider behavior."""
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,63}", name):
        raise ValueError("Provider name must be 2 to 64 lowercase safe characters")
    if name in {"openai", "ollama", "gemini", "openai-compatible"}:
        raise ValueError("Built-in embedding provider names cannot be overridden")
    if not callable(getattr(adapter, "embed", None)):
        raise TypeError("Embedding adapter must implement embed(text, model)")
    with _PROVIDER_LOCK:
        if name in _CUSTOM_PROVIDERS and not replace:
            raise ValueError("Embedding provider is already registered")
        _CUSTOM_PROVIDERS[name] = adapter


def unregister_embedding_provider(name: str) -> bool:
    """Remove a process-local custom provider registration."""
    with _PROVIDER_LOCK:
        return _CUSTOM_PROVIDERS.pop(name, None) is not None


def embed_text(text: str, *, provider: str, model: str | None = None) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip() or len(text) > 20000:
        raise ValueError("text must contain 1 to 20000 characters")
    provider = provider.strip().lower() if isinstance(provider, str) else ""
    if provider not in {"openai", "ollama", "gemini", "openai-compatible"}:
        with _PROVIDER_LOCK:
            adapter = _CUSTOM_PROVIDERS.get(provider)
        if adapter is None:
            raise ValueError("Embedding provider is not registered")
        result = adapter.embed(text, model)
        if not isinstance(result, dict):
            raise ValueError("Custom embedding adapter must return a mapping")
        selected_model = result.get("model") or model
        if not isinstance(selected_model, str) or not selected_model.strip():
            raise ValueError("Custom embedding adapter must identify its model")
        return {"provider": provider, "model": selected_model,
                "vector": _normalize(result.get("vector"))}

    if provider == "openai":
        key = _secret(settings.openai_api_key)
        if not key:
            raise ValueError("OPENAI_API_KEY is required for embeddings")
        selected_model = model or "text-embedding-3-small"
        if not _MODEL.fullmatch(selected_model):
            raise ValueError("Invalid embedding model identifier")
        data = _post("https://api.openai.com/v1/embeddings",
                     {"model": selected_model, "input": text},
                     {"Authorization": "Bearer " + key})
        rows = data.get("data")
        vector = rows[0].get("embedding") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None

    elif provider == "gemini":
        key = _secret(settings.google_ai_api_key)
        if not key:
            raise ValueError("GOOGLE_AI_API_KEY is required for embeddings")
        selected_model = model or "gemini-embedding-001"
        if not _MODEL.fullmatch(selected_model):
            raise ValueError("Invalid embedding model identifier")
        data = _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{selected_model}:embedContent",
            {"model": "models/" + selected_model, "content": {"parts": [{"text": text}]}},
            {"x-goog-api-key": key},
        )
        vector = data.get("embedding", {}).get("values") if isinstance(data.get("embedding"), dict) else None

    elif provider == "ollama":
        selected_model = model or "nomic-embed-text"
        if not _MODEL.fullmatch(selected_model or ""):
            raise ValueError("Invalid Ollama embedding model identifier")
        base = settings.ollama_base_url.rstrip("/")
        parsed = urlparse(base)
        if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in {"", "/"}):
            raise ValueError("OLLAMA_BASE_URL must be a plain HTTP loopback URL")
        data = _post(base + "/api/embed", {"model": selected_model, "input": text}, {}, timeout=90)
        rows = data.get("embeddings")
        vector = rows[0] if isinstance(rows, list) and rows else None

    else:
        base = os.getenv("NEXORA_OPENAI_COMPAT_BASE_URL", "").strip().rstrip("/")
        key = os.getenv("NEXORA_OPENAI_COMPAT_API_KEY", "")
        selected_model = model or os.getenv("NEXORA_OPENAI_COMPAT_EMBEDDING_MODEL", "")
        parsed = urlparse(base)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in {"", "/", "/v1"}):
            raise ValueError("OpenAI-compatible base URL is not configured correctly")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("HTTP is permitted only for loopback embedding endpoints")
        if not _MODEL.fullmatch(selected_model or ""):
            raise ValueError("NEXORA_OPENAI_COMPAT_EMBEDDING_MODEL or model override is required")
        endpoint = base + "/embeddings" if base.endswith("/v1") else base + "/v1/embeddings"
        headers = {"Authorization": "Bearer " + key} if key else {}
        data = _post(endpoint, {"model": selected_model, "input": text}, headers)
        rows = data.get("data")
        vector = rows[0].get("embedding") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None

    if vector is None:
        raise ValueError("Embedding provider returned no vector")
    return {"provider": provider, "model": selected_model, "vector": _normalize(vector)}
