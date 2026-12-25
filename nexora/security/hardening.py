"""Reusable defensive primitives for request, filesystem and process boundaries.

These helpers fail closed. They do not replace framework-level authentication,
authorization, database parameterization, or network egress controls.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Iterable
from urllib.parse import urlsplit


_LOG = logging.getLogger("nexora.security.events")
_SQL_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_SENSITIVE_KEYS = re.compile(
    r"(?:password|passwd|secret|token|authorization|api[_-]?key|cookie)",
    re.IGNORECASE,
)


def validate_external_url(
    value: str,
    *,
    allowed_hosts: Iterable[str] | None = None,
    allow_http: bool = False,
) -> str:
    """Validate an outbound URL and reject local/private literal destinations.

    DNS names must additionally be resolved and checked at connection time by
    the HTTP transport to prevent DNS rebinding; callers should use an egress
    proxy or a pinned resolver for untrusted destinations.
    """
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise ValueError("URL must be a non-empty string of at most 2048 characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("URL contains control characters")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL is malformed") from exc
    schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme.lower() not in schemes or not parsed.hostname:
        raise ValueError("URL must use an allowed scheme and include a hostname")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL credentials are not allowed")
    if parsed.fragment:
        raise ValueError("URL fragments are not allowed")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
        raise ValueError("Local destinations are not allowed")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and (
        not address.is_global or address.is_multicast or address.is_unspecified
    ):
        raise ValueError("Non-public IP destinations are not allowed")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("URL port is invalid")
    if allowed_hosts is not None:
        permitted = {item.rstrip(".").lower() for item in allowed_hosts}
        if host not in permitted:
            raise ValueError("URL host is not allow-listed")
    return value


def resolve_under_root(root: str | Path, candidate: str | Path) -> Path:
    """Resolve a user-controlled path and ensure it remains under root."""
    base = Path(root).resolve(strict=True)
    if not isinstance(candidate, (str, Path)) or not str(candidate).strip():
        raise ValueError("Path must not be empty")
    raw = Path(candidate)
    if raw.is_absolute():
        raise ValueError("Absolute paths are not allowed")
    if any(part in {"..", ""} for part in raw.parts):
        raise ValueError("Path traversal is not allowed")
    resolved = (base / raw).resolve(strict=False)
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise ValueError("Path escapes the permitted root") from exc
    return resolved


def validate_sql_identifier(value: str) -> str:
    """Validate an SQL identifier; values must still use bound parameters."""
    if not isinstance(value, str) or not _SQL_IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid SQL identifier")
    return value


def build_argv(executable: str, arguments: Iterable[str]) -> list[str]:
    """Build a subprocess argv vector; callers must use shell=False."""
    if not isinstance(executable, str) or not executable or "\x00" in executable:
        raise ValueError("Executable must be a non-empty string without NUL")
    if isinstance(arguments, (str, bytes)):
        raise TypeError("Arguments must be an iterable of strings, not one string")
    result = [executable]
    for argument in arguments:
        if not isinstance(argument, str) or "\x00" in argument:
            raise ValueError("Every process argument must be a string without NUL")
        result.append(argument)
    return result


def _redact_value(value, depth: int = 0):
    if depth > 4:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        return redact_event_fields(value, _depth=depth + 1)
    if isinstance(value, (list, tuple)):
        return [_redact_value(item, depth + 1) for item in list(value)[:64]]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = str(value).replace("\r", " ").replace("\n", " ")
    return text[:512]


def redact_event_fields(fields: dict, *, _depth: int = 0) -> dict:
    """Return bounded, recursively log-safe fields with credentials redacted."""
    if not isinstance(fields, dict):
        raise TypeError("event fields must be a dictionary")
    if _depth > 4:
        return {"_truncated": True}
    safe = {}
    for key, value in list(fields.items())[:64]:
        name = str(key).replace("\\r", " ").replace("\\n", " ")[:80]
        safe[name] = "[REDACTED]" if _SENSITIVE_KEYS.search(name) else _redact_value(value, _depth)
    return safe

def emit_security_event(event: str, *, actor_id: str | None = None,
                        workspace_id: str | None = None, **fields) -> None:
    """Emit structured security telemetry without recording credentials."""
    if not isinstance(event, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,79}", event):
        raise ValueError("Invalid security event name")
    payload = redact_event_fields(fields)
    payload.update({
        "event": event,
        "actor_id": _redact_value(str(actor_id)[:128]) if actor_id else None,
        "workspace_id": _redact_value(str(workspace_id)[:128]) if workspace_id else None,
    })
    _LOG.warning("security_event %s", payload)


class SlidingWindowRateLimiter:
    """Thread-safe process-local rate limiter.

    For multi-worker deployments use the existing Redis-backed limiter or an
    equivalent shared store; this class is intentionally not distributed.
    """
    def __init__(self, *, limit: int, window_seconds: float,
                 clock=time.monotonic, max_keys: int = 10000) -> None:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        if window_seconds <= 0 or max_keys < 1:
            raise ValueError("window_seconds and max_keys must be positive")
        self.limit = limit
        self.window_seconds = float(window_seconds)
        self.max_keys = max_keys
        self._clock = clock
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if not isinstance(key, str) or not key or len(key) > 256:
            raise ValueError("rate-limit key must contain 1 to 256 characters")
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._events and len(self._events) >= self.max_keys:
                stale = [item for item, events in self._events.items()
                         if not events or events[-1] <= cutoff]
                for item in stale:
                    self._events.pop(item, None)
                if len(self._events) >= self.max_keys:
                    return False
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)
