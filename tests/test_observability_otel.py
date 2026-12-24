import pytest
from nexora.config import settings
from nexora.observability_otel import validate_otel_endpoint, _headers, configure_otel

def test_otel_disabled_without_endpoint(monkeypatch):
 monkeypatch.setattr(settings,"otel_exporter_otlp_endpoint",None)
 assert configure_otel(object()) is None

def test_otel_endpoint_requires_https_in_production(monkeypatch):
 monkeypatch.setattr(settings,"app_env","production")
 with pytest.raises(RuntimeError,match="HTTPS"):
  validate_otel_endpoint("http://collector.example:4318")

def test_otel_allows_loopback_http_in_development(monkeypatch):
 monkeypatch.setattr(settings,"app_env","development")
 assert validate_otel_endpoint("http://127.0.0.1:4318/")=="http://127.0.0.1:4318"

def test_otel_rejects_credentials_and_query(monkeypatch):
 monkeypatch.setattr(settings,"app_env","production")
 with pytest.raises(RuntimeError): validate_otel_endpoint("https://user:pass@collector.example:4318")
 with pytest.raises(RuntimeError): validate_otel_endpoint("https://collector.example:4318?token=x")

def test_otel_header_parser(monkeypatch):
 from pydantic import SecretStr
 monkeypatch.setattr(settings,"otel_exporter_otlp_headers",SecretStr("Authorization=Bearer abc, x-tenant=demo"))
 assert _headers()=={"Authorization":"Bearer abc","x-tenant":"demo"}
 monkeypatch.setattr(settings,"otel_exporter_otlp_headers",SecretStr("bad-header"))
 with pytest.raises(RuntimeError,match="key=value"): _headers()
