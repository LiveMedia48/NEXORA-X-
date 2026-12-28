"""Fail-closed validation for production deployment inputs."""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
from typing import Mapping


_SECRET_NAMES = (
    "api_access_token",
    "session_secret",
    "mfa_encryption_key",
    "database_encryption_key",
    "oidc_client_secret",
)


def _read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _value(env: Mapping[str, str], name: str, secrets_dir: Path) -> str | None:
    value = env.get(name.upper(), "").strip()
    if value:
        return value
    try:
        candidate = secrets_dir / name.lower()
        return candidate.read_text(encoding="utf-8").strip() if candidate.is_file() else None
    except OSError:
        return None


def validate_production_environment(
    environ: Mapping[str, str] | None = None,
    secrets_dir: str | Path | None = None,
) -> list[str]:
    """Return safe errors naming settings only; never disclose secret values."""
    env = dict(_read_dotenv(Path(".env")))
    env.update(os.environ if environ is None else environ)
    secret_path = Path(secrets_dir or os.environ.get(
        "NEXORA_SECRETS_DIR", "secrets" if Path("secrets").is_dir() else "/run/secrets"
    ))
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

    oidc_enabled = any(env.get(name, "").strip() for name in (
        "OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_REDIRECT_URI"
    ))
    if oidc_enabled:
        for name in ("OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_REDIRECT_URI"):
            if not env.get(name, "").strip() and not _value(env, name.lower(), secret_path):
                errors.append(f"{name} is required when OIDC is enabled.")
        if not _value(env, "session_secret", secret_path):
            errors.append("SESSION_SECRET is required when OIDC is enabled.")

    endpoint = env.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if endpoint and not endpoint.startswith("https://"):
        errors.append("OTEL_EXPORTER_OTLP_ENDPOINT must use HTTPS in production.")

    raw_proxies = env.get("TRUSTED_PROXY_IPS", "").strip()
    if raw_proxies:
        try:
            proxies = json.loads(raw_proxies)
            if not isinstance(proxies, list) or not proxies:
                raise ValueError
            for item in proxies:
                if not isinstance(item, str):
                    raise ValueError
                ipaddress.ip_network(item, strict=False)
        except (ValueError, TypeError, json.JSONDecodeError):
            errors.append("TRUSTED_PROXY_IPS must be a JSON array of valid IP addresses/CIDRs.")
    return errors


def main() -> int:
    errors = validate_production_environment()
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print("Production environment validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
