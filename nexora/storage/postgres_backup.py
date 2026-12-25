"""PostgreSQL logical backup and restore helpers using pg_dump/pg_restore."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit


def _tool(name: str) -> str:
    executable = shutil.which(name)
    if executable is None:
        raise RuntimeError(f"{name} is required; install PostgreSQL client tools")
    return executable


def _environment(database_url: str) -> tuple[dict[str, str], str]:
    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise ValueError("A valid PostgreSQL URL is required")
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    host = parsed.hostname
    port = str(parsed.port or 5432)
    database = parsed.path.lstrip("/")
    user = parsed.username or ""
    if not database or not user:
        raise ValueError("PostgreSQL URL must include database and username")
    host_part = f"[{host}]" if ":" in host else host
    safe_netloc = f"{quote(unquote(user), safe='')}@{host_part}:{port}"
    # Preserve sslmode and other libpq options while keeping the password out
    # of process arguments; libpq reads it from PGPASSWORD.
    safe_url = urlunsplit((parsed.scheme, safe_netloc, parsed.path, parsed.query, ""))
    return env, safe_url


def backup_postgres(database_url: str, destination: str) -> dict[str, str | int]:
    env, conninfo = _environment(database_url)
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".dump", dir=target.parent)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        subprocess.run([_tool("pg_dump"), "--format=custom", "--no-owner",
                        "--no-acl", "--file", str(temporary), "--dbname", conninfo],
                       env=env, check=True, capture_output=True, text=True, timeout=3600)
        if temporary.stat().st_size < 64:
            raise RuntimeError("pg_dump produced an unexpectedly small backup")
        os.replace(temporary, target)
        return {"destination": str(target), "size_bytes": target.stat().st_size,
                "format": "custom"}
    finally:
        temporary.unlink(missing_ok=True)


def verify_postgres_backup(database_url: str, backup_path: str) -> dict[str, str]:
    env, _ = _environment(database_url)
    path = Path(backup_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    subprocess.run([_tool("pg_restore"), "--list", str(path)], env=env,
                   check=True, capture_output=True, text=True, timeout=120)
    return {"backup": str(path), "verification": "archive-readable"}


def restore_postgres(database_url: str, backup_path: str, *, confirm: bool = False) -> None:
    """Restore into the explicitly configured target; this overwrites matching objects."""
    if not confirm:
        raise PermissionError("Restore is destructive; pass confirm=True after validating target and backup")
    env, conninfo = _environment(database_url)
    path = Path(backup_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    subprocess.run([_tool("pg_restore"), "--clean", "--if-exists", "--single-transaction", "--no-owner",
                    "--no-acl", "--exit-on-error", "--dbname", conninfo, str(path)],
                   env=env, check=True, capture_output=True, text=True, timeout=7200)
