"""Provider-neutral AI interface. Local mode works without credentials or network."""
from __future__ import annotations
from dataclasses import dataclass
import os
from typing import Protocol

@dataclass(frozen=True)
class AIResult:
    provider: str
    text: str
    model: str
    disclaimer: str = "Generated output may be incorrect; verify before use."

class AIProvider(Protocol):
    def generate(self, prompt: str) -> AIResult: ...

class LocalEchoProvider:
    def generate(self, prompt: str) -> AIResult:
        return AIResult("local-echo", f"Local test response: {prompt}", "echo-v1")

class OpenAIProvider:
    """Optional OpenAI adapter; uses the caller's key and Python stdlib HTTP."""
    def __init__(self, api_key: str | None = None, model: str = "gpt-4.1-mini") -> None:
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for the OpenAI provider")

    def generate(self, prompt: str) -> AIResult:
        import json
        from urllib.request import Request, urlopen
        payload = json.dumps({"model": self.model, "input": prompt}).encode()
        request = Request("https://api.openai.com/v1/responses", data=payload,
                          headers={"Authorization": f"Bearer {self.api_key}",
                                   "Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=45) as response:
            data = json.loads(response.read().decode("utf-8"))
        parts = []
        for item in data.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    parts.append(content.get("text", ""))
        return AIResult("openai", "\n".join(parts), self.model)

def get_provider(name: str = "local") -> AIProvider:
    if name == "local":
        return LocalEchoProvider()
    if name == "openai":
        return OpenAIProvider()
    raise ValueError(f"Unsupported AI provider: {name}")
