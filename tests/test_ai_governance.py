import pytest

from nexora.ai import governance


def test_registry_never_exposes_api_keys(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "openai_api_key", "super-secret-key")
    rows = governance.provider_registry()
    openai = next(row for row in rows if row["provider"] == "openai")
    assert openai["configured"] is True
    assert "super-secret-key" not in repr(rows)
    assert openai["reachability"] == "not_checked"


def test_policy_skips_unconfigured_and_uses_first_configured(monkeypatch):
    from nexora.ai.providers import AIResult
    from nexora.config import settings
    monkeypatch.setattr(settings, "ai_provider_order", ["openai", "anthropic"])
    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr(settings, "anthropic_api_key", "configured")
    monkeypatch.setattr(governance, "get_provider", lambda name: type(
        "Provider", (), {"generate": lambda self, prompt: AIResult(name, "answer", "test")}
    )())
    result, attempts = governance.generate_with_policy("question")
    assert result.provider == "anthropic"
    assert attempts == [
        {"provider": "openai", "status": "skipped", "reason": "not_configured"},
        {"provider": "anthropic", "status": "success"},
    ]


def test_policy_does_not_fall_back_to_demo(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "ai_provider_order", ["openai"])
    monkeypatch.setattr(settings, "openai_api_key", None)
    with pytest.raises(RuntimeError, match="No configured AI provider"):
        governance.generate_with_policy("question")


def test_policy_hides_provider_exception_details(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "ai_provider_order", ["openai"])
    monkeypatch.setattr(settings, "openai_api_key", "configured")
    monkeypatch.setattr(governance, "get_provider", lambda _name: type(
        "Provider", (), {"generate": lambda self, prompt: (_ for _ in ()).throw(
            RuntimeError("secret=do-not-leak"))}
    )())
    with pytest.raises(RuntimeError) as error:
        governance.generate_with_policy("question")
    assert "do-not-leak" not in str(error.value)


def test_evaluation_reports_checks_without_returning_prompts(monkeypatch):
    from nexora.ai.providers import AIResult
    monkeypatch.setattr(governance, "get_provider", lambda name: type(
        "Provider", (), {"generate": lambda self, prompt: AIResult(name, "A safe answer", "test-model")}
    )())
    result = governance.evaluate_provider("local", [
        governance.EvaluationCase("case-1", "private prompt", expected_contains="safe")
    ])
    assert result["passed"] == 1
    assert result["results"][0]["checks"]["contains"] is True
    assert "private prompt" not in repr(result)
