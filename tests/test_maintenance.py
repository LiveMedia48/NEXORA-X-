from nexora.storage.maintenance import backup_database, check_database
from nexora.storage.sqlite import SQLiteStore


def test_sqlite_backup_and_integrity_check(tmp_path):
    source = tmp_path / "source.db"
    destination = tmp_path / "backup" / "copy.db"
    store = SQLiteStore(str(source))
    store.create_note("backup-test", "durable", [], "2026-12-23T00:00:00Z")
    result = backup_database(str(source), str(destination))
    assert result["integrity"] == "ok"
    assert check_database(str(destination))["integrity"] == "ok"
    copied = SQLiteStore(str(destination))
    assert copied.list_notes()[0]["title"] == "backup-test"


def test_sqlite_backup_refuses_overwrite(tmp_path):
    import pytest
    source = tmp_path / "source.db"
    destination = tmp_path / "backup.db"
    SQLiteStore(str(source))
    destination.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        backup_database(str(source), str(destination))
    assert destination.read_text(encoding="utf-8") == "keep"


def test_sqlite_restore_replaces_database_atomically(tmp_path):
    from nexora.storage.maintenance import restore_database

    source = tmp_path / "source.db"
    backup = tmp_path / "backup.db"
    destination = tmp_path / "live.db"
    original = SQLiteStore(str(source))
    original.create_note("restored-note", "from backup", [], "2026-12-23T00:00:00Z")
    backup_database(str(source), str(backup))

    live = SQLiteStore(str(destination))
    live.create_note("old-note", "must be replaced", [], "2026-12-23T00:00:01Z")

    result = restore_database(str(backup), str(destination))
    assert result["integrity"] == "ok"
    restored = SQLiteStore(str(destination))
    assert [note["title"] for note in restored.list_notes()] == ["restored-note"]


def test_sqlite_restore_refuses_missing_backup(tmp_path):
    import pytest
    from nexora.storage.maintenance import restore_database

    destination = tmp_path / "live.db"
    with pytest.raises(FileNotFoundError):
        restore_database(str(tmp_path / "missing.db"), str(destination))
    assert not destination.exists()


def test_sqlite_restore_rejects_newer_schema(tmp_path):
    import sqlite3
    import pytest
    from nexora.storage.maintenance import restore_database

    backup = tmp_path / "future.db"
    destination = tmp_path / "live.db"
    with sqlite3.connect(backup) as connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(ValueError, match="newer than supported"):
        restore_database(str(backup), str(destination), expected_schema_version=1)
    assert not destination.exists()
