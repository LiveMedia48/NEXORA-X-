import sqlite3

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from nexora.security.identity import IdentityStore
from nexora.security.mfa import MFAService, generate_totp


def test_totp_matches_rfc6238_sha1_vector():
    # RFC 6238 test secret for SHA-1, timestamp 59 seconds.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert generate_totp(secret, 59) == "287082"


def test_mfa_enrollment_encrypts_secret_and_requires_code_for_login(tmp_path, monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode()))
    identities = IdentityStore(str(tmp_path / "mfa.db"))
    service = MFAService(identities)
    owner = identities.bootstrap("mfa@example.test", "a-strong-password-for-mfa")
    user_id = owner["user"]["user_id"]

    setup = service.begin_setup(user_id, "mfa@example.test")
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    code = generate_totp(setup["secret"])
    confirmed = service.confirm_setup(user_id, code)
    assert confirmed["enabled"] is True
    assert len(confirmed["recovery_codes"]) == 10
    assert service.status(user_id) == {"enabled": True}

    with sqlite3.connect(identities.path) as db:
        encrypted = db.execute(
            "SELECT encrypted_secret FROM user_mfa WHERE user_id=?", (user_id,)
        ).fetchone()[0]
    assert setup["secret"] not in encrypted

    challenge = identities.login("mfa@example.test", "a-strong-password-for-mfa")
    assert challenge == {"mfa_required": True}
    assert identities.login("mfa@example.test", "a-strong-password-for-mfa", "000000") is None
    session = identities.login("mfa@example.test", "a-strong-password-for-mfa", generate_totp(setup["secret"]))
    assert session and session["access_token"]


def test_mfa_recovery_codes_are_single_use_and_can_disable_mfa(tmp_path, monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "mfa_encryption_key", SecretStr(Fernet.generate_key().decode()))
    identities = IdentityStore(str(tmp_path / "recovery.db"))
    service = MFAService(identities)
    owner = identities.bootstrap("recovery@example.test", "a-strong-password-for-mfa")
    user_id = owner["user"]["user_id"]
    setup = service.begin_setup(user_id, "recovery@example.test")
    codes = service.confirm_setup(user_id, generate_totp(setup["secret"]))["recovery_codes"]

    session = identities.login("recovery@example.test", "a-strong-password-for-mfa", codes[0])
    assert session and session["access_token"]
    assert identities.login("recovery@example.test", "a-strong-password-for-mfa", codes[0]) is None

    assert service.disable(user_id, "a-strong-password-for-mfa", codes[1]) is True
    assert service.status(user_id) == {"enabled": False}
    assert identities.login("recovery@example.test", "a-strong-password-for-mfa")["access_token"]


def test_mfa_setup_requires_encryption_key(tmp_path, monkeypatch):
    from nexora.config import settings
    monkeypatch.setattr(settings, "mfa_encryption_key", None)
    identities = IdentityStore(str(tmp_path / "no-key.db"))
    owner = identities.bootstrap("nokey@example.test", "a-strong-password-for-mfa")
    service = MFAService(identities)
    with pytest.raises(ValueError, match="MFA_ENCRYPTION_KEY"):
        service.begin_setup(owner["user"]["user_id"], "nokey@example.test")
