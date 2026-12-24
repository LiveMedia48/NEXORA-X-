"""OpenAI-compatible chat-completions adapter for self-hosted and hosted gateways.

The endpoint is operator-configured only. Public endpoints must use HTTPS; plain
HTTP is accepted only for loopback development servers. Credentials are read
from the process environment and are never returned by the API.
"""
from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from nexora.ai.providers import AIResult


class OpenAICompatibleProvider:
    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 model: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("NEXORA_OPENAI_COMPAT_BASE_URL", "")).strip().rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("NEXORA_OPENAI_COMPAT_API_KEY", "")
        self.model = (model or os.getenv("NEXORA_OPENAI_COMPAT_MODEL", "")).strip()
        parsed = urlparse(self.base_url)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("NEXORA_OPENAI_COMPAT_BASE_URL must be an absolute HTTP(S) URL")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("HTTP is permitted only for loopback OpenAI-compatible endpoints")
        if parsed.path not in {"", "/", "/v1"}:
            raise ValueError("OpenAI-compatible base URL path must be empty, '/' or '/v1'")
        if not self.model or len(self.model) > 160:
            raise ValueError("NEXORA_OPENAI_COMPAT_MODEL must be configured")
        if len(self.api_key) > 4096:
            raise ValueError("OpenAI-compatible API key is too long")

    def generate(self, prompt: str) -> AIResult:
        endpoint = self.base_url.rstrip("/") + "/v1/chat/completions"
        if self.base_url.endswith("/v1"):
            endpoint = self.base_url + "/chat/completions"
        payload = json.dumps({
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }, allow_nan=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = Request(endpoint, data=payload, headers=headers, method="POST")
        try:
            # Do not follow redirects: an operator-configured endpoint must not
            # redirect requests (or bearer credentials) to another host.
            class _NoRedirect(HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None

            opener = build_opener(_NoRedirect)
            with opener.open(request, timeout=90) as response:
                body = response.read(8 * 1024 * 1024 + 1)
                if len(body) > 8 * 1024 * 1024:
                    raise ValueError("OpenAI-compatible response exceeds 8 MiB")
                data = json.loads(body.decode("utf-8"))
        except HTTPError as exc:
            # Do not expose response bodies, which may contain provider diagnostics or secrets.
            raise RuntimeError(f"OpenAI-compatible endpoint returned HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError("OpenAI-compatible endpoint is unavailable") from exc
        if not isinstance(data, dict):
            raise ValueError("OpenAI-compatible endpoint returned an invalid response")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ValueError("OpenAI-compatible endpoint returned no choices")
        message = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise ValueError("OpenAI-compatible endpoint returned no text content")
        returned_model = data.get("model")
        return AIResult("openai-compatible", text, str(returned_model or self.model))
