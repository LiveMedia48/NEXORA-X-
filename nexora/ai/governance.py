"""AI provider registry, deterministic evaluation and policy-based routing."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4
from typing import Any, Iterable

from nexora.ai.providers import AIResult, get_provider
from nexora.config import settings
from nexora.storage.sqlite import store


PROVIDERS = ("openai", "anthropic", "gemini", "ollama", "openai-compatible", "local")


def _secret_configured(value: Any) -> bool:
    if value is None:
        return False
    getter = getattr(value, "get_secret_value", None)
    raw = getter() if callable(getter) else value
    return isinstance(raw, str) and bool(raw.strip())


def provider_registry() -> list[dict[str, Any]]:
    """Describe configuration state without exposing credentials or claiming reachability."""
    configured = {
        "local": True,
        "ollama": bool(settings.ollama_base_url and settings.ollama_model),
        "openai": _secret_configured(settings.openai_api_key),
        "anthropic": _secret_configured(settings.anthropic_api_key),
        "gemini": _secret_configured(settings.google_ai_api_key),
        "openai-compatible": bool(
            __import__("os").getenv("NEXORA_OPENAI_COMPAT_BASE_URL", "").strip()
            and __import__("os").getenv("NEXORA_OPENAI_COMPAT_MODEL", "").strip()
        ),
    }
    models = {
        "local": "echo-v1",
        "ollama": settings.ollama_model,
        "openai": "gpt-4.1-mini",
        "anthropic": settings.anthropic_model,
        "gemini": settings.google_ai_model,
        "openai-compatible": __import__("os").getenv("NEXORA_OPENAI_COMPAT_MODEL", "not-configured"),
    }
    return [{
        "provider": name,
        "model": models[name],
        "configured": configured[name],
        "kind": "demo" if name == "local" else ("local" if name in {"ollama", "openai-compatible"} else "cloud"),
        "credential_source": "none" if name == "local" else (
            "local service configuration" if name == "ollama" else "server environment"
        ),
        "reachability": "not_checked",
    } for name in PROVIDERS]


def _provider_order() -> list[str]:
    raw = settings.ai_provider_order
    order = [str(item).strip().lower() for item in raw]
    if not order or any(item not in PROVIDERS or item == "local" for item in order):
        raise ValueError("AI_PROVIDER_ORDER must contain supported non-demo providers")
    return list(dict.fromkeys(order))


def _record_runtime_event(provider: str, model_name: str, status: str,
                          latency_ms: float, error_type: str = "") -> None:
    try:
        store.record_ai_runtime_event({
            "event_id": str(uuid4()), "provider": provider, "model_name": model_name,
            "status": status, "latency_ms": max(0.0, float(latency_ms)),
            "error_type": error_type, "occurred_at": datetime.now(timezone.utc).isoformat(),
        })
    except Exception:
        # Observability storage must never change the outcome of an AI request.
        return


def generate_with_policy(prompt: str) -> tuple[AIResult, list[dict[str, str]]]:
    """Try configured providers in policy order; never silently downgrade to demo output."""
    registry = {item["provider"]: item for item in provider_registry()}
    attempts: list[dict[str, str]] = []
    for name in _provider_order():
        if not registry[name]["configured"]:
            _record_runtime_event(name, str(registry[name]["model"] or "unknown"),
                                  "skipped", 0.0, "not_configured")
            attempts.append({"provider": name, "status": "skipped", "reason": "not_configured"})
            continue
        started = perf_counter()
        model_name = str(registry[name]["model"] or "unknown")
        try:
            provider = get_provider(name)
            model_name = str(getattr(provider, "model", model_name))
            result = provider.generate(prompt)
            elapsed_ms = round((perf_counter() - started) * 1000, 2)
            if not result.text.strip():
                raise ValueError("Provider returned empty text")
            _record_runtime_event(name, str(result.model or model_name),
                                  "success", elapsed_ms)
            attempts.append({"provider": name, "status": "success"})
            return result, attempts
        except Exception as exc:
            elapsed_ms = round((perf_counter() - started) * 1000, 2)
            _record_runtime_event(name, model_name, "failed", elapsed_ms,
                                  type(exc).__name__)
            # Deliberately omit exception text: HTTP clients may include request URLs or secrets.
            attempts.append({"provider": name, "status": "failed",
                             "reason": type(exc).__name__})
    raise RuntimeError("No configured AI provider completed the request: " + ", ".join(
        f"{item['provider']}={item['status']}" for item in attempts
    ))


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    prompt: str
    expected_contains: str | None = None
    expected_exact: str | None = None


def evaluate_provider(provider: str, cases: Iterable[EvaluationCase],
                      model_override: str | None = None) -> dict[str, Any]:
    """Run bounded operator-supplied checks and return reproducible per-case measurements."""
    if provider not in PROVIDERS:
        raise ValueError("Unsupported AI provider")
    provider_instance = get_provider(provider)
    if model_override is not None and hasattr(provider_instance, "model"):
        provider_instance.model = model_override
    results: list[dict[str, Any]] = []
    for case in cases:
        started = perf_counter()
        try:
            generated = provider_instance.generate(case.prompt)
            elapsed_ms = round((perf_counter() - started) * 1000, 2)
            output = generated.text.strip()
            checks = {
                "non_empty": bool(output),
                "contains": (case.expected_contains is None
                             or case.expected_contains.casefold() in output.casefold()),
                "exact": (case.expected_exact is None or case.expected_exact == output),
            }
            results.append({
                "case_id": case.case_id,
                "provider": generated.provider,
                "model": generated.model,
                "latency_ms": elapsed_ms,
                "passed": all(checks.values()),
                "checks": checks,
            })
        except Exception as exc:
            results.append({
                "case_id": case.case_id,
                "provider": provider,
                "latency_ms": round((perf_counter() - started) * 1000, 2),
                "passed": False,
                "checks": {"execution": False},
                "error_type": type(exc).__name__,
            })
    passed = sum(1 for item in results if item["passed"])
    return {
        "provider": provider,
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round(passed / len(results), 4) if results else 0.0,
        "results": results,
        "limitations": [
            "This is a user-supplied smoke/evaluation suite, not a standardized benchmark.",
            "Model outputs can vary; record provider and model versions when comparing runs.",
            "Provider calls may incur charges and transmit prompts to the selected provider.",
        ],
    }
