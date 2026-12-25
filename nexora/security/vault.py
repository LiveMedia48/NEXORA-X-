"""Optional HashiCorp Vault KV v2 startup secret provider."""
from __future__ import annotations
import re
from urllib.parse import quote, urlparse
import httpx
from pydantic import SecretStr

_SECRET_FIELDS = {
 "API_ACCESS_TOKEN":"api_access_token","OPENAI_API_KEY":"openai_api_key",
 "ANTHROPIC_API_KEY":"anthropic_api_key","GOOGLE_AI_API_KEY":"google_ai_api_key",
 "MFA_ENCRYPTION_KEY":"mfa_encryption_key","SESSION_SECRET":"session_secret",
 "OIDC_CLIENT_SECRET":"oidc_client_secret","SMTP_PASSWORD":"smtp_password",
 "SCIM_TOKEN":"scim_token","POSTGRES_QUEUE_URL":"postgres_queue_url",
    "DATABASE_ENCRYPTION_KEY":"database_encryption_key",
    "MQTT_PASSWORD":"mqtt_password",
    "NEXORA_DEVICE_API_TOKEN":"device_api_token",
    "OTEL_EXPORTER_OTLP_HEADERS":"otel_exporter_otlp_headers",
 "NEXORA_REFERENCE_GATEWAY_TOKEN":"reference_gateway_token",
 **{f"NEXORA_BRIDGE_{n}_TOKEN":f"bridge_{n.lower()}_token" for n in
 ("ROBOTICS","QUANTUM","BCI","XR","IOT","LAB","SPACE","SIEM","CYBERSECURITY",
  "BIOTECH","MATERIALS","ENERGY","DIGITAL_TWINS","ADVANCED_COMPUTING")},
}
_PATH=re.compile(r"^[A-Za-z0-9._/-]{1,240}$")

def _validate(s):
 address=(s.vault_addr or "").rstrip("/")
 parsed=urlparse(address)
 if parsed.scheme not in {"https","http"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
  raise RuntimeError("VAULT_ADDR must be an absolute HTTP(S) URL without credentials or query")
 if s.app_env.lower()=="production" and parsed.scheme!="https":
  raise RuntimeError("VAULT_ADDR must use HTTPS in production")
 mount,path=s.vault_kv_mount.strip("/"),s.vault_kv_path.strip("/")
 if not _PATH.fullmatch(mount) or not _PATH.fullmatch(path) or ".." in mount.split("/") or ".." in path.split("/"):
  raise RuntimeError("Vault KV mount and path contain invalid characters or traversal")
 if s.vault_kv_version!=2: raise RuntimeError("Only Vault KV version 2 is supported")
 if not s.vault_token or len(s.vault_token.get_secret_value())<16:
  raise RuntimeError("VAULT_TOKEN is required and must contain at least 16 characters")
 return address,mount,path

def load_vault_secrets(settings, *, transport=None)->int:
 """Load allow-listed KV v2 values once; environment and file secrets win."""
 if not settings.vault_addr: return 0
 address,mount,path=_validate(settings)
 headers={"X-Vault-Token":settings.vault_token.get_secret_value()}
 if settings.vault_namespace: headers["X-Vault-Namespace"]=settings.vault_namespace
 url=f"{address}/v1/{quote(mount,safe='')}/data/{quote(path,safe='/')}"
 with httpx.Client(timeout=settings.vault_timeout_seconds,verify=True,transport=transport,follow_redirects=False) as client:
  response=client.get(url,headers=headers); response.raise_for_status(); payload=response.json()
 try: values=payload["data"]["data"]
 except (KeyError,TypeError) as exc: raise RuntimeError("Vault KV v2 response has an invalid data envelope") from exc
 if not isinstance(values,dict): raise RuntimeError("Vault KV v2 secret data must be an object")
 loaded=0
 for external,field in _SECRET_FIELDS.items():
  value=values.get(external)
  if value is None or getattr(settings,field) is not None: continue
  if not isinstance(value,str) or not value: raise RuntimeError(f"Vault secret {external} must be a non-empty string")
  setattr(settings,field,value if field=="api_access_token" else SecretStr(value)); loaded+=1
 return loaded
