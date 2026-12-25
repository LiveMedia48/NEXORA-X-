from pathlib import Path
from nexora.deployment.validation import validate_production_environment

def test_production_environment_accepts_secret_file(tmp_path: Path):
    (tmp_path / "api_access_token").write_text("x" * 48, encoding="utf-8")
    assert validate_production_environment(
        {"APP_ENV": "production", "APP_PUBLIC_URL": "https://nexora.example.com"}, tmp_path
    ) == []

def test_production_environment_requires_api_token(tmp_path: Path):
    errors = validate_production_environment({"APP_ENV": "production"}, tmp_path)
    assert any("API_ACCESS_TOKEN is required" in item for item in errors)

def test_production_environment_rejects_short_secrets(tmp_path: Path):
    errors = validate_production_environment(
        {"APP_ENV": "production", "API_ACCESS_TOKEN": "short"}, tmp_path
    )
    assert any("API_ACCESS_TOKEN must contain at least 32 characters" in item for item in errors)

def test_production_environment_requires_https(tmp_path: Path):
    errors = validate_production_environment({
        "APP_ENV": "production", "API_ACCESS_TOKEN": "x" * 48,
        "APP_PUBLIC_URL": "http://example.com",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318",
    }, tmp_path)
    assert any("APP_PUBLIC_URL must use HTTPS" in item for item in errors)
    assert any("OTEL_EXPORTER_OTLP_ENDPOINT must use HTTPS" in item for item in errors)

def test_production_environment_validates_proxy_cidrs(tmp_path: Path):
    errors = validate_production_environment({
        "APP_ENV": "production", "API_ACCESS_TOKEN": "x" * 48,
        "TRUSTED_PROXY_IPS": '["not-a-cidr"]',
    }, tmp_path)
    assert any("TRUSTED_PROXY_IPS" in item for item in errors)
