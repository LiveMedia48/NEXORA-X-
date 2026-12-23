from types import SimpleNamespace

import pytest

from nexora.ai.governance import evaluate_provider, model_catalog


def test_model_catalog_never_exposes_secrets():
    settings = SimpleNamespace(
        ollama_model="qwen2.5:3b", ollama_base_url="http://127.0.0.1:11434",
        openai_api_key=SimpleNamespace(get_secret_value=lambda: "secret-openai"),
        anthropic_model="claude-test",
        anthropic_api_key=SimpleNamespace(get_secret_value=lambda: "secret-anthropic"),
        google_ai_model="gemini-test",
        google_ai_api_key=SimpleNamespace(get_secret_value=lambda: "secret-google"),
    )
    result = model_catalog(settings)
    assert [item["provider"] for item in result] == [
        "local", "ollama", "openai", "anthropic", "gemini"
    ]
    assert all("secret" not in repr(item) for item in result)
    assert all(item["configured"] for item in result)


def test_evaluation_reports_pass_rate_without_echoing_output():
    def generate(prompt):
        return SimpleNamespace(text="The answer is 42", provider="local", model="test-model")
    report = evaluate_provider("local", [
        {"prompt": "calculate", "expected_text": "42"},
        {"prompt": "other", "expected_text": "missing"},
    ], generate)
    assert report["total"] == 2
    assert report["passed"] == 1
    assert report["failed"] == 1
    assert report["pass_rate"] == 0.5
    assert "output" not in report["results"][0]


def test_evaluation_bounds_and_invalid_cases():
    with pytest.raises(ValueError):
        evaluate_provider("local", [], lambda prompt: None)
    with pytest.raises(ValueError):
        evaluate_provider("local", [{"prompt": "", "expected_text": "x"}], lambda prompt: None)


def test_evaluation_captures_provider_failure():
    def fail(_):
        raise TimeoutError()
    report = evaluate_provider("cloud", [{"prompt": "x", "expected_text": "y"}], fail)
    assert report["failed"] == 1
    assert report["results"][0]["error"] == "TimeoutError"
