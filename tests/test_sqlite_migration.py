from __future__ import annotations

import sqlite3
from contextlib import contextmanager

import pytest

from nexora.storage.sqlite_migration import migrate_sqlite_database


class _Cursor:
    def __init__(self, row=None):
        self.row = row
    def fetchone(self):
        return self.row


class _Connection:
    def __init__(self, rows):
        self.rows = rows
    def execute(self, query, params):
        key = tuple(params[:4])
        if query.lstrip().startswith("INSERT INTO nexora_legacy_rows"):
            checksum = params[5]
            if key in self.rows:
                return _Cursor()
            self.rows[key] = checksum
            return _Cursor({"checksum": checksum})
        if query.lstrip().startswith("SELECT checksum"):
            checksum = self.rows.get(key)
            return _Cursor({"checksum": checksum} if checksum else None)
        raise AssertionError(query)


class _Target:
    def __init__(self):
        self.rows = {}
    def ensure_workspace(self, workspace_id, name):
        self.workspace = workspace_id
    @contextmanager
    def transaction(self, workspace_id):
        assert workspace_id == self.workspace
        yield _Connection(self.rows)


def test_sqlite_import_is_resumable_and_preserves_duplicate_keyless_rows(tmp_path):
    source = tmp_path / "legacy.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE users(id TEXT PRIMARY KEY,email TEXT NOT NULL)")
        db.execute("INSERT INTO users VALUES('u1','one@example.test')")
        db.execute("CREATE TABLE events(kind TEXT,payload BLOB)")
        db.executemany("INSERT INTO events VALUES(?,?)", [
            ("same", b"identical"), ("same", b"identical")
        ])
    target = _Target()
    first = migrate_sqlite_database(str(source), target, workspace_id="tenant-a", batch_size=1)
    assert first["rows_imported"] == 3
    second = migrate_sqlite_database(str(source), target, workspace_id="tenant-a", batch_size=2)
    assert second["rows_imported"] == 0
    assert len(target.rows) == 3


def test_sqlite_import_detects_source_mutation_for_existing_primary_key(tmp_path):
    source = tmp_path / "legacy.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE users(id TEXT PRIMARY KEY,email TEXT NOT NULL)")
        db.execute("INSERT INTO users VALUES('u1','before@example.test')")
    target = _Target()
    migrate_sqlite_database(str(source), target, workspace_id="tenant-a")
    with sqlite3.connect(source) as db:
        db.execute("UPDATE users SET email='after@example.test' WHERE id='u1'")
    with pytest.raises(RuntimeError, match="Source changed"):
        migrate_sqlite_database(str(source), target, workspace_id="tenant-a")


def test_sqlite_import_validates_batch_size_and_source(tmp_path):
    source = tmp_path / "empty.db"
    sqlite3.connect(source).close()
    target = _Target()
    with pytest.raises(ValueError, match="batch_size"):
        migrate_sqlite_database(str(source), target, batch_size=0)


def test_sqlite_import_supports_binary_primary_keys_and_is_resumable(tmp_path):
    source = tmp_path / "binary-key.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE binary_records(record_key BLOB PRIMARY KEY,value TEXT NOT NULL)")
        db.execute("INSERT INTO binary_records VALUES(?,?)", (b"\\x00\\xffkey", "preserved"))
    target = _Target()
    first = migrate_sqlite_database(str(source), target, workspace_id="tenant-binary")
    assert first["rows_imported"] == 1
    second = migrate_sqlite_database(str(source), target, workspace_id="tenant-binary")
    assert second["rows_imported"] == 0
    assert len(target.rows) == 1
