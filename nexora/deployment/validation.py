"""Fail-closed validation for production deployment inputs."""
from __future__ import annotations
import ipaddress, json, os
from pathlib import Path
from typing import Mapping

_SECRET_NAMES = ("api_access_token", "session_secret", "mfa_encryption_key", "database_encryption_key")

def _value(env: Mapping[str, str], name: str, secrets_dir: Path) -> str | None:
    value = env.get(name.upper(), "").strip()
    if value:
        return value
    candidate = secrets_dir / name.lower()
    try:
        return candidate.read_text(encoding="utf-8").strip() if candidate.is_file() else None
    except OSError:
        return None

def validate_production_environment(environ: Mapping[str, str] | None = None,
                                    secrets_dir: str | Path = "/run/secrets") -> list[str]:
    """Return safe errors naming settings only; never disclose secret values."""
    env = os.environ if environ is None else environ
    secret_path = Path(secrets_dir)
    errors: list[str] = []
    if env.get("APP_ENV", "development").strip().lower() != "production":
        errors.append("APP_ENV must be set to production for this validator.")
    for name in _SECRET_NAMES:
        value = _value(env, name, secret_path)
        if name == "api_access_token" and not value:
            errors.append("API_ACCESS_TOKEN is required (environment or secrets/api_access_token).")
        elif value and len(value) < 32:
            errors.append(f"{name.upper()} must contain at least 32 characters.")
    public_url = env.get("APP_PUBLIC_URL", "").strip()
    if public_url and not public_url.startswith("https://"):
        errors.append("APP_PUBLIC_URL must use HTTPS in production.")
    oidc_enabled = any(env.get(name, "").strip() for name in
        ("OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_REDIRECT_URI"))
    if oidc_enabled:
        for name in ("OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_REDIRECT_URI"):
            if not env.get(name, "").strip() and not (name == "OIDC_CLIENT_SECRET" and _value(env, "oidc_client_secret", secret_path)):
                errors.append(f"{name} is required when OIDC is enabled.")
        if not _value(env, "session_secret", secret_path):
            errors.append("SESSION_SECRET is required when OIDC is enabled.")
    endpoint = env.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if endpoint and not endpoint.startswith("https://"):
        errors.append("OTEL_EXPORTER_OTLP_ENDPOINT must use HTTPS in production.")
    raw = env.get("TRUSTED_PROXY_IPS", "").strip()
    if raw:
        try:
            proxies = json.loads(raw)
            if not isinstance(proxies, list) or not proxies:
                raise ValueError
            for item in proxies:
                if not isinstance(item, str): raise ValueError
                ipaddress.ip_network(item, strict=False)
        except (ValueError, TypeError, json.JSONDecodeError):
            errors.append("TRUSTED_PROXY_IPS must be a JSON array of valid IP addresses/CIDRs.")
    return errors

def main() -> int:
    errors = validate_production_environment()
    if errors:
        for error in errors: print(f"ERROR: {error}")
        return 1
    print("Production environment validation passed.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
