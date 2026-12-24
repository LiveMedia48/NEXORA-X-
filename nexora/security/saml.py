"""Strict SAML 2.0 service-provider integration (optional python3-saml extra)."""
from __future__ import annotations
from urllib.parse import urlparse
from nexora.config import settings

def saml_configured() -> bool:
    return bool(settings.saml_idp_entity_id and settings.saml_idp_sso_url
                and settings.saml_idp_x509_cert and settings.saml_sp_entity_id
                and settings.saml_acs_url and settings.session_secret)

def _valid_url(value: str, production: bool) -> bool:
    p=urlparse(value); local=(p.hostname or "").lower() in {"localhost","127.0.0.1","::1"}
    valid=p.scheme=="https" or (not production and p.scheme=="http" and local)
    return bool(valid and p.hostname and not p.username and not p.password and not p.query and not p.fragment)

def validate_saml_settings() -> None:
    if not saml_configured():
        raise RuntimeError("SAML requires IdP entity ID, SSO URL, IdP certificate, SP entity ID, ACS URL and SESSION_SECRET")
    production=settings.app_env.lower()=="production"
    for name,value in (("SAML_IDP_SSO_URL",settings.saml_idp_sso_url),("SAML_ACS_URL",settings.saml_acs_url)):
        if not _valid_url(value,production): raise RuntimeError(f"{name} must use HTTPS in production and cannot contain credentials or query")
    if not settings.saml_idp_entity_id.strip() or not settings.saml_sp_entity_id.strip():
        raise RuntimeError("SAML entity IDs must be non-empty")
    cert=settings.saml_idp_x509_cert.replace("-----BEGIN CERTIFICATE-----","").replace("-----END CERTIFICATE-----","").replace("\n","").strip()
    if len(cert)<128: raise RuntimeError("SAML IdP X.509 certificate is missing or malformed")
    if bool(settings.saml_sp_x509_cert)!=bool(settings.saml_sp_private_key):
        raise RuntimeError("SAML SP certificate and private key must be configured together")

def saml_settings() -> dict:
    validate_saml_settings()
    cert=settings.saml_idp_x509_cert.replace("-----BEGIN CERTIFICATE-----","").replace("-----END CERTIFICATE-----","").replace("\\n","").strip()
    return {
      "strict":True,"debug":False,
      "sp":{"entityId":settings.saml_sp_entity_id,
        "assertionConsumerService":{"url":settings.saml_acs_url,"binding":"urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"},
        "singleLogoutService":{"url":settings.saml_slo_url or settings.saml_acs_url,"binding":"urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
        "x509cert":settings.saml_sp_x509_cert or "","privateKey":settings.saml_sp_private_key or ""},
      "idp":{"entityId":settings.saml_idp_entity_id,
        "singleSignOnService":{"url":settings.saml_idp_sso_url,"binding":"urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
        "singleLogoutService":{"url":settings.saml_idp_slo_url or settings.saml_idp_sso_url,"binding":"urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
        "x509cert":cert},
      "security":{
        "nameIdEncrypted":False,"authnRequestsSigned":bool(settings.saml_sp_private_key),
        "logoutRequestSigned":bool(settings.saml_sp_private_key),"logoutResponseSigned":bool(settings.saml_sp_private_key),
        "signMetadata":bool(settings.saml_sp_private_key),"wantMessagesSigned":True,
        "wantAssertionsSigned":True,"wantAssertionsEncrypted":False,"wantNameId":True,
        "wantNameIdEncrypted":False,"wantAttributeStatement":True,
        "rejectUnsolicitedResponsesWithInResponseTo":True,"requestedAuthnContext":False,
        "signatureAlgorithm":"http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
        "digestAlgorithm":"http://www.w3.org/2001/04/xmlenc#sha256"}}

def build_saml_auth(request, *, post_data: dict | None=None):
    try: from onelogin.saml2.auth import OneLogin_Saml2_Auth
    except ImportError as exc: raise RuntimeError("Install SAML support with pip install -e '.[saml]'") from exc
    # Derive the canonical origin from the configured ACS URL, never from
    # caller-controlled Host or X-Forwarded-* headers.
    acs=urlparse(settings.saml_acs_url)
    scheme=acs.scheme
    host=acs.hostname or "localhost"; port=acs.port
    http_host=host+(f":{port}" if port else "")
    data={"https":"on" if scheme=="https" else "off","http_host":http_host,
      "server_port":str(port or (443 if scheme=="https" else 80)),"script_name":request.url.path,
      "get_data":dict(request.query_params),"post_data":post_data or {},"query_string":request.url.query}
    return OneLogin_Saml2_Auth(data,saml_settings())

def verified_attribute(attributes: dict, name: str) -> bool:
    if not name:return False
    values=attributes.get(name,[])
    if not isinstance(values,list):values=[values]
    return any(str(v).strip().lower() in {"true","1","yes","verified"} for v in values)
