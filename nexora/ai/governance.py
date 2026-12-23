"""Explicit model catalog and repeatable, operator-supplied AI evaluations.

Evaluation cases are intentionally caller-supplied: the package ships no claims
about benchmark quality and never silently treats a connectivity check as a score.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ModelProfile:
    provider: str
    model: str
    capability: str
    configured: bool
    default: bool = False


def model_catalog(settings: Any) -> list[dict[str, object]]:
    """Return configured provider/model profiles without exposing credentials."""
    profiles = [
        ModelProfile("local", "local-echo", "connectivity-only", True, True),
        ModelProfile("ollama", settings.ollama_model, "text-generation",
                     settings.ollama_base_url.startswith(("http://127.0.0.1:", "http://localhost:"))),
        ModelProfile("openai", "responses-api-default", "text-generation",
                     bool(settings.openai_api_key and settings.openai_api_key.get_secret_value().strip())),
        ModelProfile("anthropic", settings.anthropic_model, "text-generation",
                     bool(settings.anthropic_api_key and settings.anthropic_api_key.get_secret_value().strip())),
        ModelProfile("gemini", settings.google_ai_model, "text-generation",
                     bool(settings.google_ai_api_key and settings.google_ai_api_key.get_secret_value().strip())),
    ]
    return [
        {"provider": p.provider, "model": p.model, "capability": p.capability,
         "configured": p.configured, "default": p.default}
        for p in profiles
    ]


def evaluate_provider(provider_name: str, cases: list[dict[str, str]],
                      generate: Callable[[str], Any]) -> dict[str, object]:
    """Run deterministic prompt/expectation checks and return an auditable report.

    Each case must contain prompt and expected_text. Matching is case-insensitive
    substring matching; this is a smoke/regression metric, not semantic validation.
    """
    if not isinstance(cases, list) or not 1 <= len(cases) <= 25:
        raise ValueError("Evaluation requires 1 to 25 cases")
    results: list[dict[str, object]] = []
    for index, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            raise ValueError("Each evaluation case must be an object")
        prompt = case.get("prompt", "")
        expected = case.get("expected_text", "")
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 4000:
            raise ValueError(f"Case {index}: prompt must contain 1 to 4000 characters")
        if not isinstance(expected, str) or not 1 <= len(expected) <= 1000:
            raise ValueError(f"Case {index}: expected_text must contain 1 to 1000 characters")
        try:
            response = generate(prompt)
            output = getattr(response, "text", "")
            passed = isinstance(output, str) and expected.casefold() in output.casefold()
            results.append({"case": index, "passed": passed,
                            "expected_text": expected, "output_length": len(output),
                            "provider": getattr(response, "provider", provider_name),
                            "model": getattr(response, "model", "unknown")})
        except Exception as exc:
            results.append({"case": index, "passed": False,
                            "error": type(exc).__name__, "provider": provider_name})
    passed_count = sum(bool(item["passed"]) for item in results)
    return {
        "provider": provider_name, "total": len(results), "passed": passed_count,
        "failed": len(results) - passed_count,
        "pass_rate": round(passed_count / len(results), 4),
        "metric": "case-insensitive expected-substring match",
        "results": results,
        "disclaimer": "This is a deterministic smoke test, not a semantic quality or safety benchmark.",
    }
