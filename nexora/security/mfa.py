"""Encrypted TOTP MFA with one-time recovery codes (RFC 6238)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from nexora.config import settings


def _fernet() -> Fernet:
    key = settings.mfa_encryption_key
    raw = key.get_secret_value() if key else ""
    if not raw:
        raise ValueError("MFA_ENCRYPTION_KEY must be configured before enabling MFA")
    try:
        return Fernet(raw.encode("ascii"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("MFA_ENCRYPTION_KEY must be a valid Fernet key") from exc


def generate_totp(secret: str, timestamp: float | None = None) -> str:
    counter = int((time.time() if timestamp is None else timestamp) // 30)
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def verify_totp(secret: str, code: str, timestamp: float | None = None) -> bool:
    if not isinstance(code, str) or not code.isdigit() or len(code) != 6:
        return False
    now = time.time() if timestamp is None else timestamp
    return any(hmac.compare_digest(generate_totp(secret, now + offset * 30), code)
               for offset in (-1, 0, 1))


class MFAService:
    """MFA data shares the identity SQLite database; TOTP secrets are Fernet-encrypted."""

    def __init__(self, identities) -> None:
        self.identities = identities
        with identities._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS user_mfa (
                user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
                encrypted_secret TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
                recovery_hashes_json TEXT NOT NULL DEFAULT '[]',
                pending_expires_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")

    def status(self, user_id: str) -> dict[str, bool]:
        with self.identities._db() as db:
            row = db.execute("SELECT enabled FROM user_mfa WHERE user_id=?", (user_id,)).fetchone()
        return {"enabled": bool(row and row["enabled"])}

    def begin_setup(self, user_id: str, email: str) -> dict[str, str]:
        cipher = _fernet()
        with self.identities._db() as db:
            user = db.execute("SELECT 1 FROM users WHERE user_id=? AND disabled=0",
                              (user_id,)).fetchone()
            if user is None:
                raise ValueError("Active user account not found")
            existing = db.execute("SELECT enabled FROM user_mfa WHERE user_id=?",
                                  (user_id,)).fetchone()
            if existing and existing["enabled"]:
                raise ValueError("Disable MFA before starting a new enrollment")
            secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
            now = datetime.now(timezone.utc)
            expires = (now + timedelta(minutes=10)).isoformat()
            db.execute("""INSERT INTO user_mfa
                (user_id,encrypted_secret,enabled,recovery_hashes_json,pending_expires_at,created_at,updated_at)
                VALUES(?,?,0,'[]',?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET encrypted_secret=excluded.encrypted_secret,
                enabled=0,recovery_hashes_json='[]',pending_expires_at=excluded.pending_expires_at,
                updated_at=excluded.updated_at""",
                (user_id, cipher.encrypt(secret.encode()).decode(), expires,
                 now.isoformat(), now.isoformat()))
        issuer = quote("NEXORA-X", safe="")
        label = quote(f"NEXORA-X:{email}", safe="")
        uri = (f"otpauth://totp/{label}?secret={secret}&issuer={issuer}"
               "&algorithm=SHA1&digits=6&period=30")
        return {"secret": secret, "otpauth_uri": uri,
                "expires_at": expires, "algorithm": "TOTP-SHA1-6digits-30seconds"}

    def confirm_setup(self, user_id: str, code: str) -> dict[str, object]:
        cipher = _fernet()
        with self.identities._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM user_mfa WHERE user_id=? AND enabled=0",
                             (user_id,)).fetchone()
            if row is None or not row["pending_expires_at"]:
                raise ValueError("No pending MFA enrollment")
            if row["pending_expires_at"] <= datetime.now(timezone.utc).isoformat():
                db.execute("DELETE FROM user_mfa WHERE user_id=?", (user_id,))
                raise ValueError("MFA enrollment expired; start again")
            try:
                secret = cipher.decrypt(row["encrypted_secret"].encode()).decode()
            except (InvalidToken, UnicodeError) as exc:
                raise ValueError("MFA secret cannot be decrypted; check MFA_ENCRYPTION_KEY") from exc
            if not verify_totp(secret, code):
                raise ValueError("Invalid authenticator code")
            recovery_codes = [secrets.token_hex(8).upper() for _ in range(10)]
            hashes = [hashlib.sha256(item.encode()).hexdigest() for item in recovery_codes]
            now = datetime.now(timezone.utc).isoformat()
            db.execute("""UPDATE user_mfa SET enabled=1,recovery_hashes_json=?,
                pending_expires_at=NULL,updated_at=? WHERE user_id=?""",
                (json.dumps(hashes), now, user_id))
        return {"enabled": True, "recovery_codes": recovery_codes,
                "recovery_codes_remaining": len(recovery_codes),
                "warning": "Recovery codes are shown once. Store them offline."}

    @staticmethod
    def verify_code(db, user_id: str, code: str) -> bool:
        row = db.execute("SELECT * FROM user_mfa WHERE user_id=? AND enabled=1",
                         (user_id,)).fetchone()
        if row is None or not isinstance(code, str):
            return False
        try:
            secret = _fernet().decrypt(row["encrypted_secret"].encode()).decode()
        except (InvalidToken, ValueError, UnicodeError):
            return False
        if verify_totp(secret, code):
            return True
        normalized = code.replace("-", "").strip().upper()
        if len(normalized) != 16:
            return False
        candidate = hashlib.sha256(normalized.encode()).hexdigest()
        try:
            hashes = json.loads(row["recovery_hashes_json"])
        except (TypeError, json.JSONDecodeError):
            return False
        match = next((item for item in hashes if hmac.compare_digest(item, candidate)), None)
        if match is None:
            return False
        hashes.remove(match)
        db.execute("UPDATE user_mfa SET recovery_hashes_json=?,updated_at=? WHERE user_id=?",
                   (json.dumps(hashes), datetime.now(timezone.utc).isoformat(), user_id))
        return True

    def disable(self, user_id: str, password: str, code: str) -> bool:
        with self.identities._db() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT * FROM users WHERE user_id=? AND disabled=0",
                              (user_id,)).fetchone()
            if user is None or not self.identities_password_ok(password, user):
                return False
            if not self.verify_code(db, user_id, code):
                return False
            db.execute("DELETE FROM user_mfa WHERE user_id=?", (user_id,))
            # Sessions created after an MFA challenge must not remain privileged
            # after the account's MFA factor has been removed.
            db.execute(
                "UPDATE api_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                (datetime.now(timezone.utc).isoformat(), user_id),
            )
            return True

    @staticmethod
    def identities_password_ok(password: str, user) -> bool:
        from nexora.security.identity import _verify_password
        return _verify_password(password, user["password_hash"], user["password_salt"])
