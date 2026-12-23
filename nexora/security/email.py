"""SMTP delivery for account-security notifications."""
from __future__ import annotations

from email.message import EmailMessage
import smtplib
import ssl
from urllib.parse import quote

from nexora.config import settings


def smtp_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def send_password_reset_email(recipient: str, token: str) -> None:
    if not smtp_configured():
        raise RuntimeError("SMTP_HOST and SMTP_FROM must be configured for password recovery")
    if settings.smtp_use_ssl and settings.smtp_use_tls:
        raise ValueError("Configure either SMTP implicit SSL or STARTTLS, not both")
    base_url = settings.app_public_url.rstrip("/")
    reset_url = f"{base_url}/dashboard?password_reset_token={quote(token)}"
    message = EmailMessage()
    message["Subject"] = "NEXORA-X account password reset"
    message["From"] = settings.smtp_from
    message["To"] = recipient
    message.set_content(
        "A password reset was requested for your NEXORA-X account.\n\n"
        f"Open this link and complete the reset within 15 minutes:\n{reset_url}\n\n"
        "If you did not request this, ignore this message. Your current password remains unchanged."
    )
    context = ssl.create_default_context()
    password = (settings.smtp_password.get_secret_value()
                if settings.smtp_password else None)
    if settings.smtp_use_ssl:
        client = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port,
                                  timeout=15, context=context)
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    try:
        client.ehlo()
        if settings.smtp_use_tls:
            client.starttls(context=context)
            client.ehlo()
        if settings.smtp_username:
            client.login(settings.smtp_username,
                         password or "")
        client.send_message(message)
    finally:
        try:
            client.quit()
        except (OSError, smtplib.SMTPException):
            client.close()
