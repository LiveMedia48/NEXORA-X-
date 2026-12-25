"""Multi-user identity, password hashing, bearer sessions and role management."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from nexora.storage.database import sqlite3, connect
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from nexora.config import settings


_EMAIL = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,63}$")
_ROLES = {"admin", "operator", "viewer"}
_PBKDF2_ROUNDS = 310_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _password_record(password: str, salt: bytes | None = None) -> tuple[str, str]:
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Password must contain 12 to 256 characters")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS)
    return digest.hex(), salt.hex()


def _verify_password(password: str, password_hash: str, salt_hex: str) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ROUNDS)
        return hmac.compare_digest(digest.hex(), password_hash)
    except (ValueError, TypeError, UnicodeError):
        return False


class IdentityStore:
    """SQLite-backed identity store. Raw session tokens are never persisted."""

    def __init__(self, database_path: str | None = None) -> None:
        path = database_path or settings.database_path
        self._uri = path == ":memory:"
        self.path = f"file:nexora_identity_{uuid4().hex}?mode=memory&cache=shared" if self._uri else path
        self._lock = RLock()
        self._anchor = connect(self.path, uri=True, check_same_thread=False) if self._uri else None
        if not self._uri:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS workspaces (
                workspace_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
            db.execute("INSERT OR IGNORE INTO workspaces(workspace_id,name,created_at) VALUES('default','Default workspace',?)", (_now(),))
            db.execute("""CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','operator','viewer')),
                disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0,1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                workspace_id TEXT,
                email_verified INTEGER NOT NULL DEFAULT 1 CHECK(email_verified IN (0,1))
            )""")
            user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
            if "workspace_id" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN workspace_id TEXT")
            if "email_verified" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1")
            db.execute("UPDATE users SET workspace_id='default' WHERE workspace_id IS NULL OR workspace_id=''")
            db.execute("CREATE INDEX IF NOT EXISTS idx_users_workspace ON users(workspace_id,created_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS api_sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_used_at TEXT,
                revoked_at TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_api_sessions_user ON api_sessions(user_id)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_api_sessions_expiry ON api_sessions(expires_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS user_mfa (
                user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
                encrypted_secret TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
                recovery_hashes_json TEXT NOT NULL DEFAULT '[]',
                pending_expires_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS password_reset_tokens (
                reset_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_password_reset_user ON password_reset_tokens(user_id,created_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS email_verification_tokens (
                verification_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_email_verification_user ON email_verification_tokens(user_id,created_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS oidc_identities (
                issuer TEXT NOT NULL,
                subject TEXT NOT NULL,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                PRIMARY KEY(issuer,subject),
                UNIQUE(issuer,user_id)
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_oidc_identity_user ON oidc_identities(user_id)")
            db.execute("""CREATE TABLE IF NOT EXISTS scim_identities (
                scim_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                external_id TEXT NOT NULL,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                display_name TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id,scim_id),
                UNIQUE(workspace_id,external_id),
                UNIQUE(workspace_id,user_id)
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_scim_identity_user ON scim_identities(user_id)")
            db.execute("""CREATE TABLE IF NOT EXISTS scim_groups (
                group_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                external_id TEXT NOT NULL,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id,group_id),
                UNIQUE(workspace_id,external_id)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS scim_group_members (
                workspace_id TEXT NOT NULL,
                group_id TEXT NOT NULL,
                scim_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(workspace_id,group_id,scim_id),
                FOREIGN KEY(workspace_id,group_id)
                    REFERENCES scim_groups(workspace_id,group_id) ON DELETE CASCADE,
                FOREIGN KEY(workspace_id,scim_id)
                    REFERENCES scim_identities(workspace_id,scim_id) ON DELETE CASCADE
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_scim_group_members_user ON scim_group_members(workspace_id,scim_id)")

    def _connect(self) -> sqlite3.Connection:
        db = connect(self.path, uri=self._uri, check_same_thread=False, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @contextmanager
    def _db(self):
        with self._lock:
            db = self._connect()
            try:
                with db:
                    yield db
            finally:
                db.close()

    @staticmethod
    def _email(value: str) -> str:
        email = value.strip().lower() if isinstance(value, str) else ""
        if len(email) > 254 or not _EMAIL.fullmatch(email):
            raise ValueError("A valid email address is required")
        return email

    @staticmethod
    def _public_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "user_id": row["user_id"], "email": row["email"], "role": row["role"],
            "disabled": bool(row["disabled"]), "created_at": row["created_at"],
            "workspace_id": row["workspace_id"] if "workspace_id" in row.keys() else "default",
            "email_verified": bool(row["email_verified"]) if "email_verified" in row.keys() else True,
        }

    def _new_session(self, db: sqlite3.Connection, user_id: str) -> dict[str, Any]:
        token = secrets.token_urlsafe(48)
        created = datetime.now(timezone.utc)
        expires = created + timedelta(hours=settings.session_ttl_hours)
        db.execute(
            """INSERT INTO api_sessions
               (session_id,user_id,token_hash,created_at,expires_at,last_used_at,revoked_at)
               VALUES(?,?,?,?,?,?,NULL)""",
            (str(uuid4()), user_id, hashlib.sha256(token.encode()).hexdigest(),
             created.isoformat(), expires.isoformat(), created.isoformat()),
        )
        return {"access_token": token, "token_type": "bearer",
                "expires_at": expires.isoformat()}

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM workspaces WHERE workspace_id=?",
                             (workspace_id,)).fetchone()
        return ({"workspace_id": row["workspace_id"], "name": row["name"],
                 "created_at": row["created_at"]} if row else None)

    def list_workspace_ids(self) -> list[str]:
        with self._db() as db:
            rows = db.execute("SELECT workspace_id FROM workspaces ORDER BY created_at").fetchall()
        return [row["workspace_id"] for row in rows]

    def create_workspace(self, name: str, owner_email: str,
                         owner_password: str) -> dict[str, Any]:
        clean_name = name.strip() if isinstance(name, str) else ""
        if not 1 <= len(clean_name) <= 120:
            raise ValueError("Workspace name must contain 1 to 120 characters")
        normalized = self._email(owner_email)
        password_hash, salt = _password_record(owner_password)
        workspace_id, user_id, now = str(uuid4()), str(uuid4()), _now()
        try:
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT INTO workspaces(workspace_id,name,created_at) VALUES(?,?,?)",
                           (workspace_id, clean_name, now))
                db.execute("""INSERT INTO users
                    (user_id,email,password_hash,password_salt,role,disabled,created_at,updated_at,workspace_id,email_verified)
                    VALUES(?,?,?,?, 'admin',0,?,?,?,?)""",
                    (user_id, normalized, password_hash, salt, now, now, workspace_id,
                     int(not settings.require_email_verification)))
                user = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError("A user with this email already exists") from exc
        return {"workspace": {"workspace_id": workspace_id, "name": clean_name,
                              "created_at": now},
                "owner": self._public_user(user)}

    def bootstrap(self, email: str, password: str) -> dict[str, Any]:
        normalized = self._email(email)
        password_hash, salt = _password_record(password)
        now = _now()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise RuntimeError("Initial administrator is already configured")
            user_id = str(uuid4())
            db.execute(
                """INSERT INTO users(user_id,email,password_hash,password_salt,role,disabled,created_at,updated_at,workspace_id,email_verified)
                   VALUES(?,?,?,?, 'admin',0,?,?, 'default',1)""",
                (user_id, normalized, password_hash, salt, now, now),
            )
            session = self._new_session(db, user_id)
            row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        return {"user": self._public_user(row), **session}

    def create_user(self, email: str, password: str, role: str = "viewer",
                    workspace_id: str = "default") -> dict[str, Any]:
        normalized = self._email(email)
        if not self.get_workspace(workspace_id):
            raise ValueError("Workspace not found")
        if role not in _ROLES:
            raise ValueError("role must be admin, operator or viewer")
        password_hash, salt = _password_record(password)
        now, user_id = _now(), str(uuid4())
        try:
            with self._db() as db:
                db.execute(
                    """INSERT INTO users(user_id,email,password_hash,password_salt,role,disabled,created_at,updated_at,workspace_id,email_verified)
                       VALUES(?,?,?,?,?,0,?,?,?,?)""",
                    (user_id, normalized, password_hash, salt, role, now, now, workspace_id,
                     int(not settings.require_email_verification)),
                )
                row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError("A user with this email already exists") from exc
        return self._public_user(row)

    def provision_scim_user(self, external_id: str, email: str,
                            display_name: str = "", active: bool = True,
                            workspace_id: str = "default") -> dict[str, Any]:
        clean_external = external_id.strip() if isinstance(external_id, str) else ""
        clean_name = display_name.strip() if isinstance(display_name, str) else ""
        if not 1 <= len(clean_external) <= 255:
            raise ValueError("SCIM externalId must contain 1 to 255 characters")
        if len(clean_name) > 200:
            raise ValueError("SCIM displayName must not exceed 200 characters")
        normalized = self._email(email)
        now = _now()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM workspaces WHERE workspace_id=?",
                              (workspace_id,)).fetchone():
                raise ValueError("SCIM workspace not found")
            mapping = db.execute(
                "SELECT * FROM scim_identities WHERE workspace_id=? AND external_id=?",
                (workspace_id, clean_external),
            ).fetchone()
            if mapping:
                user = db.execute("SELECT * FROM users WHERE user_id=?",
                                  (mapping["user_id"],)).fetchone()
                if user is None or user["email"] != normalized:
                    raise ValueError("SCIM externalId is already linked to a different account")
                scim_id = mapping["scim_id"]
            else:
                user = db.execute(
                    "SELECT * FROM users WHERE email=? AND workspace_id=?",
                    (normalized, workspace_id),
                ).fetchone()
                if user is not None and not user["email_verified"]:
                    raise PermissionError("SCIM can link only an email-verified existing account")
                if user is None:
                    elsewhere = db.execute(
                        "SELECT workspace_id FROM users WHERE email=?", (normalized,)
                    ).fetchone()
                    if elsewhere is not None:
                        raise PermissionError("SCIM cannot link an account from another workspace")
                    password_hash, salt = _password_record(secrets.token_urlsafe(48))
                    user_id = str(uuid4())
                    db.execute("""INSERT INTO users
                        (user_id,email,password_hash,password_salt,role,disabled,created_at,
                         updated_at,workspace_id,email_verified)
                        VALUES(?,?,?,?, 'viewer',?,?,?, ?,1)""",
                        (user_id, normalized, password_hash, salt, int(not active),
                         now, now, workspace_id))
                    user = db.execute("SELECT * FROM users WHERE user_id=?",
                                      (user_id,)).fetchone()
                scim_id = str(uuid4())
                db.execute("""INSERT INTO scim_identities
                    (scim_id,workspace_id,external_id,user_id,display_name,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    (scim_id, workspace_id, clean_external, user["user_id"],
                     clean_name, now, now))
            if bool(user["disabled"]) != (not active):
                if not active and user["role"] == "admin":
                    admins = db.execute(
                        "SELECT COUNT(*) FROM users WHERE workspace_id=? AND role='admin' AND disabled=0",
                        (workspace_id,),
                    ).fetchone()[0]
                    if admins <= 1:
                        raise ValueError("SCIM cannot deactivate the last active workspace administrator")
                db.execute("UPDATE users SET disabled=?,updated_at=? WHERE user_id=?",
                           (int(not active), now, user["user_id"]))
                if not active:
                    db.execute("UPDATE api_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                               (now, user["user_id"]))
            db.execute("""UPDATE scim_identities SET display_name=?,updated_at=?
                          WHERE workspace_id=? AND scim_id=?""",
                       (clean_name, now, workspace_id, scim_id))
            mapping = db.execute(
                "SELECT * FROM scim_identities WHERE workspace_id=? AND scim_id=?",
                (workspace_id, scim_id),
            ).fetchone()
            user = db.execute("SELECT * FROM users WHERE user_id=?",
                              (mapping["user_id"],)).fetchone()
        return self._public_scim_user(mapping, user)

    @staticmethod
    def _public_scim_user(mapping: sqlite3.Row,
                          user: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": mapping["scim_id"],
            "external_id": mapping["external_id"],
            "display_name": mapping["display_name"],
            "active": not bool(user["disabled"]),
            "user": IdentityStore._public_user(user),
            "created_at": mapping["created_at"],
            "updated_at": mapping["updated_at"],
        }

    def get_scim_user(self, scim_id: str,
                      workspace_id: str = "default") -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("""SELECT s.*,u.* FROM scim_identities s
                JOIN users u ON u.user_id=s.user_id
                WHERE s.workspace_id=? AND s.scim_id=?""",
                (workspace_id, scim_id)).fetchone()
        if row is None:
            return None
        return {
            "id": row["scim_id"], "external_id": row["external_id"],
            "display_name": row["display_name"], "active": not bool(row["disabled"]),
            "user": self._public_user(row), "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_scim_users(self, limit: int = 100, workspace_id: str = "default",
                        offset: int = 0, user_name: str | None = None) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        safe_offset = max(0, min(int(offset), 1000000))
        normalized = self._email(user_name) if user_name else None
        with self._db() as db:
            rows = db.execute("""SELECT s.*,u.* FROM scim_identities s
                JOIN users u ON u.user_id=s.user_id
                WHERE s.workspace_id=? AND (? IS NULL OR u.email=?)
                ORDER BY s.created_at LIMIT ? OFFSET ?""",
                (workspace_id, normalized, normalized, bounded, safe_offset)).fetchall()
        return [{
            "id": row["scim_id"], "external_id": row["external_id"],
            "display_name": row["display_name"], "active": not bool(row["disabled"]),
            "user": self._public_user(row), "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        } for row in rows]

    def count_scim_users(self, workspace_id: str = "default",
                         user_name: str | None = None) -> int:
        normalized = self._email(user_name) if user_name else None
        with self._db() as db:
            return int(db.execute("""SELECT COUNT(*) FROM scim_identities s
                JOIN users u ON u.user_id=s.user_id
                WHERE s.workspace_id=? AND (? IS NULL OR u.email=?)""",
                (workspace_id, normalized, normalized)).fetchone()[0])

    def update_scim_user(self, scim_id: str, workspace_id: str = "default",
                         active: bool | None = None,
                         display_name: str | None = None) -> dict[str, Any] | None:
        if active is None and display_name is None:
            raise ValueError("SCIM update must change active or displayName")
        clean_name = None
        if display_name is not None:
            clean_name = display_name.strip()
            if len(clean_name) > 200:
                raise ValueError("SCIM displayName must not exceed 200 characters")
        now = _now()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT s.*,u.* FROM scim_identities s
                JOIN users u ON u.user_id=s.user_id
                WHERE s.workspace_id=? AND s.scim_id=?""",
                (workspace_id, scim_id)).fetchone()
            if row is None:
                return None
            if active is not None and bool(row["disabled"]) == active:
                if not active and row["role"] == "admin":
                    admins = db.execute(
                        "SELECT COUNT(*) FROM users WHERE workspace_id=? AND role='admin' AND disabled=0",
                        (workspace_id,),
                    ).fetchone()[0]
                    if admins <= 1:
                        raise ValueError("SCIM cannot deactivate the last active workspace administrator")
                db.execute("UPDATE users SET disabled=?,updated_at=? WHERE user_id=?",
                           (int(not active), now, row["user_id"]))
                if not active:
                    db.execute("UPDATE api_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                               (now, row["user_id"]))
            if clean_name is not None:
                db.execute("""UPDATE scim_identities SET display_name=?,updated_at=?
                              WHERE workspace_id=? AND scim_id=?""",
                           (clean_name, now, workspace_id, scim_id))
            updated = db.execute("""SELECT s.*,u.* FROM scim_identities s
                JOIN users u ON u.user_id=s.user_id
                WHERE s.workspace_id=? AND s.scim_id=?""",
                (workspace_id, scim_id)).fetchone()
        return {
            "id": updated["scim_id"], "external_id": updated["external_id"],
            "display_name": updated["display_name"], "active": not bool(updated["disabled"]),
            "user": self._public_user(updated), "created_at": updated["created_at"],
            "updated_at": updated["updated_at"],
        }

    @staticmethod
    def _apply_scim_role_mapping_db(db: sqlite3.Connection, workspace_id: str,
                                    scim_ids: set[str],
                                    role_mapping: dict[str, str] | None) -> None:
        if not role_mapping or not scim_ids:
            return
        mapping = {str(name).strip().casefold(): str(role).strip().lower()
                   for name, role in role_mapping.items()}
        if any(not name or role not in _ROLES for name, role in mapping.items()):
            raise ValueError("SCIM role mapping contains an invalid group name or role")
        rank = {"viewer": 0, "operator": 1, "admin": 2}
        now = _now()
        for scim_id in sorted(scim_ids):
            row = db.execute("""SELECT u.* FROM scim_identities s
                JOIN users u ON u.user_id=s.user_id
                WHERE s.workspace_id=? AND s.scim_id=?""",
                (workspace_id, scim_id)).fetchone()
            if row is None:
                continue
            groups = db.execute("""SELECT g.external_id FROM scim_group_members m
                JOIN scim_groups g ON g.workspace_id=m.workspace_id AND g.group_id=m.group_id
                WHERE m.workspace_id=? AND m.scim_id=?""",
                (workspace_id, scim_id)).fetchall()
            mapped_roles = [mapping[name["external_id"].strip().casefold()]
                            for name in groups
                            if name["external_id"].strip().casefold() in mapping]
            desired = max(mapped_roles, key=lambda role: rank[role]) if mapped_roles else "viewer"
            if row["role"] == desired:
                continue
            if row["role"] == "admin" and desired != "admin" and not row["disabled"]:
                active_admins = db.execute(
                    "SELECT COUNT(*) FROM users WHERE workspace_id=? AND role='admin' AND disabled=0",
                    (workspace_id,),
                ).fetchone()[0]
                if active_admins <= 1:
                    raise ValueError("SCIM role mapping cannot demote the last active workspace administrator")
            db.execute("UPDATE users SET role=?,updated_at=? WHERE user_id=?",
                       (desired, now, row["user_id"]))

    def create_scim_group(self, external_id: str, display_name: str,
                          members: list[str] | None = None,
                          workspace_id: str = "default",
                          role_mapping: dict[str, str] | None = None) -> dict[str, Any]:
        clean_external = external_id.strip() if isinstance(external_id, str) else ""
        clean_name = display_name.strip() if isinstance(display_name, str) else ""
        if not 1 <= len(clean_external) <= 255:
            raise ValueError("SCIM group externalId must contain 1 to 255 characters")
        if not 1 <= len(clean_name) <= 200:
            raise ValueError("SCIM group displayName must contain 1 to 200 characters")
        member_ids = sorted(set(members or []))
        if len(member_ids) > 500:
            raise ValueError("SCIM group cannot contain more than 500 members")
        now, group_id = _now(), str(uuid4())
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM workspaces WHERE workspace_id=?",
                              (workspace_id,)).fetchone():
                raise ValueError("SCIM workspace not found")
            if db.execute("SELECT 1 FROM scim_groups WHERE workspace_id=? AND external_id=?",
                          (workspace_id, clean_external)).fetchone():
                raise ValueError("SCIM group externalId already exists")
            for scim_id in member_ids:
                if not db.execute(
                    "SELECT 1 FROM scim_identities WHERE workspace_id=? AND scim_id=?",
                    (workspace_id, scim_id),
                ).fetchone():
                    raise ValueError("SCIM group member must be a provisioned user in this workspace")
            db.execute("""INSERT INTO scim_groups
                (group_id,workspace_id,external_id,display_name,created_at,updated_at)
                VALUES(?,?,?,?,?,?)""",
                (group_id, workspace_id, clean_external, clean_name, now, now))
            db.executemany("""INSERT INTO scim_group_members
                (workspace_id,group_id,scim_id,created_at) VALUES(?,?,?,?)""",
                [(workspace_id, group_id, scim_id, now) for scim_id in member_ids])
            self._apply_scim_role_mapping_db(db, workspace_id, set(member_ids), role_mapping)
        return self.get_scim_group(group_id, workspace_id)

    def get_scim_group(self, group_id: str,
                       workspace_id: str = "default") -> dict[str, Any] | None:
        with self._db() as db:
            group = db.execute(
                "SELECT * FROM scim_groups WHERE workspace_id=? AND group_id=?",
                (workspace_id, group_id),
            ).fetchone()
            if group is None:
                return None
            rows = db.execute("""SELECT s.scim_id,s.external_id,u.email
                FROM scim_group_members m
                JOIN scim_identities s ON s.workspace_id=m.workspace_id AND s.scim_id=m.scim_id
                JOIN users u ON u.user_id=s.user_id
                WHERE m.workspace_id=? AND m.group_id=? ORDER BY u.email""",
                (workspace_id, group_id)).fetchall()
        return {
            "id": group["group_id"], "external_id": group["external_id"],
            "display_name": group["display_name"], "created_at": group["created_at"],
            "updated_at": group["updated_at"],
            "members": [{"value": row["scim_id"], "display": row["email"],
                         "type": "User",
                         "$ref": f"/api/v1/scim/v2/Users/{row['scim_id']}"}
                        for row in rows],
        }

    def list_scim_groups(self, limit: int = 100, offset: int = 0,
                         workspace_id: str = "default",
                         display_name: str | None = None,
                         external_id: str | None = None) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        safe_offset = max(0, min(int(offset), 1000000))
        with self._db() as db:
            rows = db.execute("""SELECT group_id FROM scim_groups
                WHERE workspace_id=?
                  AND (? IS NULL OR display_name=? COLLATE NOCASE)
                  AND (? IS NULL OR external_id=? COLLATE NOCASE)
                ORDER BY display_name LIMIT ? OFFSET ?""",
                (workspace_id, display_name, display_name, external_id, external_id,
                 bounded, safe_offset)).fetchall()
        return [self.get_scim_group(row["group_id"], workspace_id) for row in rows]

    def count_scim_groups(self, workspace_id: str = "default",
                          display_name: str | None = None,
                          external_id: str | None = None) -> int:
        with self._db() as db:
            return int(db.execute("""SELECT COUNT(*) FROM scim_groups
                WHERE workspace_id=?
                  AND (? IS NULL OR display_name=? COLLATE NOCASE)
                  AND (? IS NULL OR external_id=? COLLATE NOCASE)""",
                (workspace_id, display_name, display_name, external_id, external_id)
            ).fetchone()[0])

    def update_scim_group(self, group_id: str, workspace_id: str = "default",
                          display_name: str | None = None,
                          add_members: list[str] | None = None,
                          remove_members: list[str] | None = None,
                          replace_members: list[str] | None = None,
                          role_mapping: dict[str, str] | None = None) -> dict[str, Any] | None:
        clean_name = None
        if display_name is not None:
            clean_name = display_name.strip()
            if not 1 <= len(clean_name) <= 200:
                raise ValueError("SCIM group displayName must contain 1 to 200 characters")
        additions = sorted(set(add_members or []))
        removals = sorted(set(remove_members or []))
        replacements = sorted(set(replace_members)) if replace_members is not None else None
        if len(additions) + len(removals) + len(replacements or []) > 500:
            raise ValueError("SCIM group membership operation exceeds 500 members")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM scim_groups WHERE workspace_id=? AND group_id=?",
                (workspace_id, group_id),
            ).fetchone():
                return None
            previous_members = {row["scim_id"] for row in db.execute(
                "SELECT scim_id FROM scim_group_members WHERE workspace_id=? AND group_id=?",
                (workspace_id, group_id),
            ).fetchall()}
            requested = set(additions + (replacements or []))
            for scim_id in requested:
                if not db.execute(
                    "SELECT 1 FROM scim_identities WHERE workspace_id=? AND scim_id=?",
                    (workspace_id, scim_id),
                ).fetchone():
                    raise ValueError("SCIM group member must be a provisioned user in this workspace")
            now = _now()
            if clean_name is not None:
                db.execute("UPDATE scim_groups SET display_name=?,updated_at=? WHERE workspace_id=? AND group_id=?",
                           (clean_name, now, workspace_id, group_id))
            if replacements is not None:
                db.execute("DELETE FROM scim_group_members WHERE workspace_id=? AND group_id=?",
                           (workspace_id, group_id))
                additions = replacements
            if removals:
                db.executemany("""DELETE FROM scim_group_members
                    WHERE workspace_id=? AND group_id=? AND scim_id=?""",
                    [(workspace_id, group_id, scim_id) for scim_id in removals])
            if additions:
                db.executemany("""INSERT OR IGNORE INTO scim_group_members
                    (workspace_id,group_id,scim_id,created_at) VALUES(?,?,?,?)""",
                    [(workspace_id, group_id, scim_id, now) for scim_id in additions])
            current_members = {row["scim_id"] for row in db.execute(
                "SELECT scim_id FROM scim_group_members WHERE workspace_id=? AND group_id=?",
                (workspace_id, group_id),
            ).fetchall()}
            self._apply_scim_role_mapping_db(
                db, workspace_id, previous_members | current_members, role_mapping
            )
        return self.get_scim_group(group_id, workspace_id)

    def delete_scim_group(self, group_id: str,
                          workspace_id: str = "default",
                          role_mapping: dict[str, str] | None = None) -> bool:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            members = {row["scim_id"] for row in db.execute(
                "SELECT scim_id FROM scim_group_members WHERE workspace_id=? AND group_id=?",
                (workspace_id, group_id),
            ).fetchall()}
            cursor = db.execute(
                "DELETE FROM scim_groups WHERE workspace_id=? AND group_id=?",
                (workspace_id, group_id),
            )
            if cursor.rowcount:
                self._apply_scim_role_mapping_db(db, workspace_id, members, role_mapping)
            return cursor.rowcount > 0

    def login_oidc(self, issuer: str, subject: str, email: str,
                   email_verified: bool, workspace_id: str = "default",
                   idp_mfa: bool = False) -> dict[str, Any]:
        if not email_verified:
            raise PermissionError("Identity provider did not verify the email address")
        if not isinstance(issuer, str) or not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
            raise ValueError("Invalid OIDC issuer or subject")
        from urllib.parse import urlsplit
        try:
            parsed_issuer = urlsplit(issuer)
            _ = parsed_issuer.port
        except ValueError as exc:
            raise ValueError("Invalid OIDC issuer URL") from exc
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        local_http = (
            settings.app_env.lower() != "production"
            and parsed_issuer.scheme == "http"
            and (parsed_issuer.hostname or "").lower() in local_hosts
        )
        if (
            not parsed_issuer.hostname
            or parsed_issuer.username is not None
            or parsed_issuer.password is not None
            or parsed_issuer.query
            or parsed_issuer.fragment
            or (parsed_issuer.scheme != "https" and not local_http)
        ):
            raise ValueError("OIDC issuer must be HTTPS (HTTP is allowed only for local development)")
        normalized = self._email(email)
        normalized_issuer = issuer.rstrip("/")
        now = _now()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM workspaces WHERE workspace_id=?",
                              (workspace_id,)).fetchone():
                raise ValueError("OIDC workspace does not exist")
            identity = db.execute(
                "SELECT user_id FROM oidc_identities WHERE issuer=? AND subject=?",
                (normalized_issuer, subject),
            ).fetchone()
            if identity:
                row = db.execute("SELECT * FROM users WHERE user_id=?",
                                 (identity["user_id"],)).fetchone()
                if row is None or row["workspace_id"] != workspace_id:
                    raise PermissionError("OIDC identity is not linked to this workspace")
            else:
                row = db.execute("SELECT * FROM users WHERE email=?",
                                 (normalized,)).fetchone()
                if row is not None:
                    if row["workspace_id"] != workspace_id:
                        raise PermissionError("OIDC cannot link an account from another workspace")
                    if row["disabled"] or not row["email_verified"]:
                        raise PermissionError("Existing account cannot be linked to this identity")
                else:
                    user_id = str(uuid4())
                    password_hash, salt = _password_record(secrets.token_urlsafe(48))
                    db.execute("""INSERT INTO users
                        (user_id,email,password_hash,password_salt,role,disabled,created_at,
                         updated_at,workspace_id,email_verified)
                        VALUES(?,?,?,?, 'viewer',0,?,?,?,1)""",
                        (user_id, normalized, password_hash, salt, now, now, workspace_id))
                    row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
                if row is None:
                    raise PermissionError("Identity account is unavailable")
                db.execute("INSERT INTO oidc_identities(issuer,subject,user_id,created_at) VALUES(?,?,?,?)",
                           (normalized_issuer, subject, row["user_id"], now))
            if row is None or row["disabled"] or not row["email_verified"]:
                raise PermissionError("Identity account is unavailable")
            mfa = db.execute("SELECT enabled FROM user_mfa WHERE user_id=?",
                             (row["user_id"],)).fetchone()
            if mfa and mfa["enabled"] and not idp_mfa:
                raise PermissionError("This account requires an MFA-authenticated identity provider session")
            session = self._new_session(db, row["user_id"])
            user = self._public_user(row)
        return {"user": user, **session}

    def create_email_verification_token(self, email: str) -> dict[str, str] | None:
        normalized = self._email(email)
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        cutoff = (now_dt - timedelta(seconds=60)).isoformat()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute(
                "SELECT user_id,email,email_verified FROM users WHERE email=? AND disabled=0",
                (normalized,),
            ).fetchone()
            if user is None or user["email_verified"]:
                return None
            latest = db.execute(
                "SELECT MAX(created_at) FROM email_verification_tokens WHERE user_id=?",
                (user["user_id"],),
            ).fetchone()[0]
            if latest and latest > cutoff:
                return None
            db.execute("DELETE FROM email_verification_tokens WHERE expires_at<=? OR used_at IS NOT NULL",
                       (now,))
            token = secrets.token_urlsafe(32)
            expires = (now_dt + timedelta(minutes=30)).isoformat()
            db.execute("""INSERT INTO email_verification_tokens
                (verification_id,user_id,token_hash,created_at,expires_at,used_at)
                VALUES(?,?,?,?,?,NULL)""",
                (str(uuid4()), user["user_id"], hashlib.sha256(token.encode()).hexdigest(),
                 now, expires))
        return {"email": user["email"], "token": token, "expires_at": expires}

    def verify_email_token(self, token: str) -> bool:
        if not isinstance(token, str) or not 20 <= len(token) <= 256:
            return False
        now = _now()
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT user_id FROM email_verification_tokens
                   WHERE token_hash=? AND used_at IS NULL AND expires_at>?""",
                (token_hash, now),
            ).fetchone()
            if row is None:
                return False
            db.execute("UPDATE users SET email_verified=1,updated_at=? WHERE user_id=?",
                       (now, row["user_id"]))
            db.execute("DELETE FROM email_verification_tokens WHERE user_id=?",
                       (row["user_id"],))
        return True

    def revoke_email_verification_token(self, token: str) -> bool:
        if not token:
            return False
        with self._db() as db:
            result = db.execute("DELETE FROM email_verification_tokens WHERE token_hash=?",
                                (hashlib.sha256(token.encode()).hexdigest(),))
            return result.rowcount == 1

    def create_password_reset_token(self, email: str) -> dict[str, str] | None:
        normalized = self._email(email)
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        cutoff = (now_dt - timedelta(seconds=60)).isoformat()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT user_id,email FROM users WHERE email=? AND disabled=0",
                              (normalized,)).fetchone()
            if user is None:
                return None
            latest = db.execute(
                "SELECT MAX(created_at) FROM password_reset_tokens WHERE user_id=?",
                (user["user_id"],),
            ).fetchone()[0]
            if latest and latest > cutoff:
                return None
            db.execute("DELETE FROM password_reset_tokens WHERE expires_at<=? OR used_at IS NOT NULL",
                       (now,))
            token = secrets.token_urlsafe(32)
            expires = (now_dt + timedelta(minutes=15)).isoformat()
            db.execute("""INSERT INTO password_reset_tokens
                (reset_id,user_id,token_hash,created_at,expires_at,used_at)
                VALUES(?,?,?,?,?,NULL)""",
                (str(uuid4()), user["user_id"], hashlib.sha256(token.encode()).hexdigest(),
                 now, expires))
        return {"email": user["email"], "token": token, "expires_at": expires}

    def revoke_password_reset_token(self, token: str) -> bool:
        if not token:
            return False
        with self._db() as db:
            result = db.execute("DELETE FROM password_reset_tokens WHERE token_hash=?",
                                (hashlib.sha256(token.encode()).hexdigest(),))
            return result.rowcount == 1

    def reset_password(self, token: str, new_password: str) -> bool:
        if not isinstance(token, str) or not 20 <= len(token) <= 256:
            return False
        password_hash, salt = _password_record(new_password)
        now = _now()
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT user_id FROM password_reset_tokens
                   WHERE token_hash=? AND used_at IS NULL AND expires_at>?""",
                (token_hash, now),
            ).fetchone()
            if row is None:
                return False
            db.execute("UPDATE users SET password_hash=?,password_salt=?,updated_at=? WHERE user_id=?",
                       (password_hash, salt, now, row["user_id"]))
            db.execute("UPDATE api_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                       (now, row["user_id"]))
            db.execute("DELETE FROM password_reset_tokens WHERE user_id=?", (row["user_id"],))
        return True

    def login(self, email: str, password: str, otp_code: str | None = None) -> dict[str, Any] | None:
        normalized = self._email(email)
        with self._db() as db:
            row = db.execute("SELECT * FROM users WHERE email=?", (normalized,)).fetchone()
            if row is None or row["disabled"] or not _verify_password(
                password, row["password_hash"], row["password_salt"]
            ):
                return None
            if not row["email_verified"]:
                return {"email_verification_required": True}
            mfa = db.execute("SELECT enabled FROM user_mfa WHERE user_id=?",
                             (row["user_id"],)).fetchone()
            if mfa and mfa["enabled"]:
                if not otp_code:
                    return {"mfa_required": True}
                from nexora.security.mfa import MFAService
                if not MFAService.verify_code(db, row["user_id"], otp_code):
                    return None
            session = self._new_session(db, row["user_id"])
            user = self._public_user(row)
        return {"user": user, **session}

    def authenticate(self, token: str) -> dict[str, Any] | None:
        if not token or len(token) > 256:
            return None
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = _now()
        with self._db() as db:
            row = db.execute(
                """SELECT u.*,s.session_id,s.expires_at,s.revoked_at
                   FROM api_sessions s JOIN users u ON u.user_id=s.user_id
                   WHERE s.token_hash=?""", (token_hash,)
            ).fetchone()
            if row is None or row["disabled"] or row["revoked_at"] is not None or row["expires_at"] <= now:
                return None
            db.execute("UPDATE api_sessions SET last_used_at=? WHERE session_id=?",
                       (now, row["session_id"]))
            return {**self._public_user(row), "auth_type": "session",
                    "session_id": row["session_id"], "expires_at": row["expires_at"]}

    def revoke(self, token: str) -> bool:
        if not token:
            return False
        with self._db() as db:
            changed = db.execute(
                "UPDATE api_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                (_now(), hashlib.sha256(token.encode("utf-8")).hexdigest()),
            )
            return changed.rowcount == 1

    def list_users(self, limit: int = 100, workspace_id: str = "default") -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._db() as db:
            rows = db.execute("SELECT * FROM users WHERE workspace_id=? ORDER BY created_at LIMIT ?",
                              (workspace_id, bounded)).fetchall()
        return [self._public_user(row) for row in rows]

    def update_role(self, user_id: str, role: str,
                    workspace_id: str = "default") -> dict[str, Any] | None:
        if role not in _ROLES:
            raise ValueError("role must be admin, operator or viewer")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM users WHERE user_id=? AND workspace_id=?",
                             (user_id, workspace_id)).fetchone()
            if row is None:
                return None
            if row["role"] == "admin" and role != "admin" and not row["disabled"]:
                admins = db.execute("SELECT COUNT(*) FROM users WHERE workspace_id=? AND role='admin' AND disabled=0",
                                    (workspace_id,)).fetchone()[0]
                if admins <= 1:
                    raise ValueError("The last active administrator cannot be demoted")
            db.execute("UPDATE users SET role=?,updated_at=? WHERE user_id=?",
                       (role, _now(), user_id))
            updated = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        return self._public_user(updated)

    def set_disabled(self, user_id: str, disabled: bool,
                     workspace_id: str = "default") -> bool:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM users WHERE user_id=? AND workspace_id=?",
                             (user_id, workspace_id)).fetchone()
            if row is None:
                return False
            if disabled and row["role"] == "admin" and not row["disabled"]:
                admins = db.execute("SELECT COUNT(*) FROM users WHERE workspace_id=? AND role='admin' AND disabled=0",
                                    (workspace_id,)).fetchone()[0]
                if admins <= 1:
                    raise ValueError("The last active administrator cannot be disabled")
            db.execute("UPDATE users SET disabled=?,updated_at=? WHERE user_id=?",
                       (int(disabled), _now(), user_id))
            if disabled:
                db.execute("UPDATE api_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                           (_now(), user_id))
        return True


identity_store = IdentityStore()
