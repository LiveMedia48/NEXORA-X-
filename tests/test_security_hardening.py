from pathlib import Path

import pytest

from nexora.security.hardening import (
    SlidingWindowRateLimiter,
    build_argv,
    emit_security_event,
    redact_event_fields,
    resolve_under_root,
    validate_external_url,
    validate_sql_identifier,
)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/admin",
    "https://10.0.0.8/private",
    "https://169.254.169.254/latest/meta-data",
    "https://[::1]/",
    "https://localhost/",
    "https://user:pass@example.com/",
    "file:///etc/passwd",
])
def test_external_url_rejects_local_or_unsafe_targets(url):
    with pytest.raises(ValueError):
        validate_external_url(url)


def test_external_url_requires_https_and_can_enforce_host_allowlist():
    assert validate_external_url(
        "https://identity.example.com/callback",
        allowed_hosts={"identity.example.com"},
    )
    with pytest.raises(ValueError):
        validate_external_url("http://example.com")
    with pytest.raises(ValueError):
        validate_external_url(
            "https://evil.example/callback",
            allowed_hosts={"identity.example.com"},
        )


def test_path_resolution_rejects_traversal_and_absolute_paths(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    assert resolve_under_root(root, "safe/file.txt") == root / "safe/file.txt"
    with pytest.raises(ValueError):
        resolve_under_root(root, "")
    with pytest.raises(ValueError):
        resolve_under_root(root, "../outside.txt")
    with pytest.raises(ValueError):
        resolve_under_root(root, str(tmp_path / "outside.txt"))


def test_path_resolution_rejects_symlink_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = root / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")
    with pytest.raises(ValueError):
        resolve_under_root(root, "escape/file.txt")


@pytest.mark.parametrize("name", ["users", "workspace_1", "_private", "a" * 63])
def test_sql_identifier_accepts_simple_identifiers(name):
    assert validate_sql_identifier(name) == name


@pytest.mark.parametrize("name", ["users; DROP TABLE users", "a.b", "x--", ""])
def test_sql_identifier_rejects_sql_syntax(name):
    with pytest.raises(ValueError):
        validate_sql_identifier(name)


def test_build_argv_never_interprets_shell_metacharacters():
    argv = build_argv("git", ["status", ";", "echo pwned"])
    assert argv == ["git", "status", ";", "echo pwned"]
    with pytest.raises(TypeError):
        build_argv("git", "status")
    with pytest.raises(ValueError):
        build_argv("git", ["bad\x00arg"])


def test_security_events_redact_secrets_and_strip_log_injection(caplog):
    fields = redact_event_fields({
        "api_token": "secret-value",
        "message": "login failed\nforged event",
    })
    assert fields["api_token"] == "[REDACTED]"
    assert fields["message"] == "login failed forged event"
    nested = redact_event_fields({"details": {"authorization": "Bearer secret", "count": 2}})
    assert nested["details"]["authorization"] == "[REDACTED]"
    with caplog.at_level("WARNING", logger="nexora.security.events"):
        emit_security_event("auth.login_failed", actor_id="user-1",
                            workspace_id="ws-1", password="do-not-log")
    assert "do-not-log" not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_sliding_window_rate_limiter_enforces_window_and_expires():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(
        limit=2, window_seconds=10, clock=lambda: now[0]
    )
    assert limiter.allow("user-1")
    assert limiter.allow("user-1")
    assert not limiter.allow("user-1")
    now[0] = 111.0
    assert limiter.allow("user-1")


def test_rate_limiter_bounds_keys_and_validates_input():
    limiter = SlidingWindowRateLimiter(limit=1, window_seconds=5, max_keys=1)
    assert limiter.allow("first")
    assert not limiter.allow("second")
    with pytest.raises(ValueError):
        limiter.allow("")
