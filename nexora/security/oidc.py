"""Optional standards-based OpenID Connect authorization-code flow."""
from __future__ import annotations

from authlib.integrations.starlette_client import OAuth

from nexora.config import settings


def oidc_configured() -> bool:
    return bool(
        settings.oidc_issuer and settings.oidc_client_id
        and settings.oidc_client_secret and settings.oidc_redirect_uri
        and settings.session_secret
    )


def create_oidc_client():
    if not oidc_configured():
        raise RuntimeError("OpenID Connect is not fully configured")
    oauth = OAuth()
    issuer = settings.oidc_issuer.rstrip("/")
    oauth.register(
        name="nexora",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret.get_secret_value(),
        server_metadata_url=f"{issuer}/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )
    return oauth.nexora
