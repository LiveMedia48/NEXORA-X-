from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from nexora.security import email as email_service


class FakeSMTP:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.tls = False
        self.logged_in = False
        self.sent = None

    def ehlo(self):
        return None

    def starttls(self, context=None):
        self.tls = True

    def login(self, username, password):
        self.logged_in = (username, password)

    def send_message(self, message):
        self.sent = message

    def quit(self):
        return None

    def close(self):
        return None


def test_password_reset_email_uses_starttls_and_https_link(monkeypatch):
    from nexora.config import settings
    fake = FakeSMTP()
    monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *a, **k: fake)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_from", "noreply@example.test")
    monkeypatch.setattr(settings, "smtp_username", "mailer")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("smtp-secret"))
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr(settings, "smtp_use_ssl", False)
    monkeypatch.setattr(settings, "app_public_url", "https://nexora.example.test")
    monkeypatch.setattr(settings, "app_env", "production")

    email_service.send_password_reset_email("user@example.test", "opaque-reset-token")
    assert fake.tls is True
    assert fake.logged_in == ("mailer", "smtp-secret")
    assert fake.sent["To"] == "user@example.test"
    assert "password_reset_token=opaque-reset-token" in fake.sent.get_content()


def test_password_reset_email_rejects_insecure_production_link(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_from", "noreply@example.test")
    monkeypatch.setattr(settings, "app_public_url", "http://nexora.example.test")
    monkeypatch.setattr(settings, "app_env", "production")
    with pytest.raises(ValueError, match="HTTPS"):
        email_service.send_password_reset_email("user@example.test", "opaque-token")


def test_password_reset_email_requires_encrypted_smtp(monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_from", "noreply@example.test")
    monkeypatch.setattr(settings, "smtp_use_tls", False)
    monkeypatch.setattr(settings, "smtp_use_ssl", False)
    with pytest.raises(ValueError, match="SSL or STARTTLS"):
        email_service.send_password_reset_email("user@example.test", "opaque-token")


def test_email_verification_delivery_uses_tls_and_fragment_token(monkeypatch):
    from nexora.config import settings
    fake = FakeSMTP()
    monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *a, **k: fake)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_from", "noreply@example.test")
    monkeypatch.setattr(settings, "smtp_username", None)
    monkeypatch.setattr(settings, "smtp_password", None)
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr(settings, "smtp_use_ssl", False)
    monkeypatch.setattr(settings, "app_public_url", "https://nexora.example.test")
    monkeypatch.setattr(settings, "app_env", "production")

    email_service.send_email_verification_email("new-user@example.test", "opaque-verification-token")
    assert fake.tls is True
    assert fake.sent["To"] == "new-user@example.test"
    assert "#email_verification_token=opaque-verification-token" in fake.sent.get_content()
