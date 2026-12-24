import pytest
from nexora.security import saml

def _set(monkeypatch,**values):
 defaults={"saml_idp_entity_id":"idp","saml_idp_sso_url":"https://idp.example/sso",
 "saml_idp_x509_cert":"A"*180,"saml_sp_entity_id":"sp","saml_acs_url":"https://app.example/acs",
 "session_secret":"s"*40,"app_env":"development"}
 defaults.update(values)
 for k,v in defaults.items():monkeypatch.setattr(saml.settings,k,v)

def test_saml_disabled_by_default(monkeypatch):
 _set(monkeypatch,saml_idp_entity_id=None,saml_idp_sso_url=None,saml_idp_x509_cert=None,saml_sp_entity_id=None,saml_acs_url=None,session_secret=None)
 assert not saml.saml_configured()

def test_saml_https_required_in_production(monkeypatch):
 _set(monkeypatch,saml_idp_sso_url="http://idp.example/sso",app_env="production")
 with pytest.raises(RuntimeError,match="HTTPS"):saml.validate_saml_settings()

def test_saml_requires_certificate_and_private_key_pair(monkeypatch):
 _set(monkeypatch,saml_sp_x509_cert="cert",saml_sp_private_key=None)
 with pytest.raises(RuntimeError,match="configured together"):saml.saml_settings()

def test_saml_signed_response_assertion_and_unsolicited_rejection(monkeypatch):
 _set(monkeypatch)
 cfg=saml.saml_settings()
 assert cfg["strict"] is True
 assert cfg["security"]["wantMessagesSigned"] is True
 assert cfg["security"]["wantAssertionsSigned"] is True
 assert cfg["security"]["rejectUnsolicitedResponsesWithInResponseTo"] is True

def test_saml_email_verification_attribute_must_be_explicit():
 assert saml.verified_attribute({"verified":["true"]},"verified")
 assert not saml.verified_attribute({"verified":["false"]},"verified")
 assert not saml.verified_attribute({"verified":["true"]},"")
