import httpx
import pytest
from pydantic import SecretStr
from nexora.config import Settings
from nexora.security.vault import load_vault_secrets

def cfg(**kw):
 d=dict(vault_addr="https://vault.example.test",vault_token=SecretStr("v"*32),vault_kv_mount="secret",vault_kv_path="nexora/production",app_env="production"); d.update(kw); return Settings(**d)

def test_kv2_allowlist_and_precedence():
 def handler(r):
  assert r.url.path=="/v1/secret/data/nexora/production"
  assert r.headers["X-Vault-Token"]=="v"*32
  return httpx.Response(200,json={"data":{"data":{"API_ACCESS_TOKEN":"vault-token","OPENAI_API_KEY":"vault-key","UNRECOGNIZED":"ignored"}}})
 s=cfg(api_access_token="e"*40)
 assert load_vault_secrets(s,transport=httpx.MockTransport(handler))==1
 assert s.api_access_token=="e"*40 and s.openai_api_key.get_secret_value()=="vault-key"
 assert not hasattr(s,"unrecognized")

def test_namespace():
 def handler(r):
  assert r.headers["X-Vault-Namespace"]=="org/team"
  return httpx.Response(200,json={"data":{"data":{}}})
 assert load_vault_secrets(cfg(vault_namespace="org/team"),transport=httpx.MockTransport(handler))==0

def test_https_required():
 with pytest.raises(RuntimeError,match="HTTPS"): load_vault_secrets(cfg(vault_addr="http://vault.example.test"))
def test_token_required():
 with pytest.raises(RuntimeError,match="VAULT_TOKEN"): load_vault_secrets(cfg(vault_token=None))
def test_traversal_rejected():
 with pytest.raises(RuntimeError,match="invalid characters"): load_vault_secrets(cfg(vault_kv_path="../x"))
def test_bad_envelope():
 def handler(r): return httpx.Response(200,json={"data":[]})
 with pytest.raises(RuntimeError,match="invalid data envelope"): load_vault_secrets(cfg(),transport=httpx.MockTransport(handler))
def test_http_error():
 def handler(r): return httpx.Response(403,json={"errors":["denied"]})
 with pytest.raises(httpx.HTTPStatusError): load_vault_secrets(cfg(),transport=httpx.MockTransport(handler))
def test_disabled_without_address(): assert load_vault_secrets(Settings(vault_token=SecretStr("v"*32)))==0

def test_api_access_token_keeps_string_type():
 def handler(r): return httpx.Response(200,json={"data":{"data":{"API_ACCESS_TOKEN":"x"*40}}})
 s=cfg()
 assert load_vault_secrets(s,transport=httpx.MockTransport(handler))==1
 assert isinstance(s.api_access_token,str) and s.api_access_token=="x"*40

def test_database_encryption_key_can_be_loaded_from_vault():
 def handler(request):
  return httpx.Response(200,json={"data":{"data":{"DATABASE_ENCRYPTION_KEY":"k"*48}}})
 s=cfg()
 assert load_vault_secrets(s,transport=httpx.MockTransport(handler))==1
 assert s.database_encryption_key.get_secret_value()=="k"*48
