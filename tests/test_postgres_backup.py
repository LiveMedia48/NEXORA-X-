from __future__ import annotations

import pytest

from nexora.storage.postgres_backup import _environment, restore_postgres


def test_backup_environment_keeps_tls_options_and_hides_password():
    env, safe_url = _environment(
        "postgresql://operator:p%40ssword@db.example:5433/nexora?sslmode=verify-full&application_name=nexora-backup"
    )
    assert env["PGPASSWORD"] == "p@ssword"
    assert "p%40ssword" not in safe_url
    assert "sslmode=verify-full" in safe_url
    assert "application_name=nexora-backup" in safe_url


def test_backup_environment_rejects_invalid_url():
    with pytest.raises(ValueError, match="PostgreSQL URL"):
        _environment("sqlite:///local.db")


def test_restore_requires_explicit_destructive_confirmation(tmp_path):
    with pytest.raises(PermissionError, match="destructive"):
        restore_postgres(
            "postgresql://operator:secret@localhost/nexora",
            str(tmp_path / "missing.dump"),
        )
