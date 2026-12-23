from pathlib import Path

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


def test_restore_uses_current_schema_version_by_default(tmp_path):
    from nexora.storage.maintenance import restore_database
    from nexora.storage.schema_version import SCHEMA_VERSION
    source = tmp_path / "source-current.db"
    backup = tmp_path / "backup-current.db"
    destination = tmp_path / "destination-current.db"
    SQLiteStore(str(source))
    backup_database(str(source), str(backup))
    result = restore_database(str(backup), str(destination))
    assert result["schema_version"] == SCHEMA_VERSION


def test_restore_aborts_when_destination_has_exclusive_writer_lock(tmp_path):
    import sqlite3
    import pytest
    from nexora.storage.maintenance import restore_database
    source = tmp_path / "source-lock.db"
    backup = tmp_path / "backup-lock.db"
    destination = tmp_path / "destination-lock.db"
    SQLiteStore(str(source))
    backup_database(str(source), str(backup))
    SQLiteStore(str(destination))
    blocker = sqlite3.connect(destination, isolation_level=None, timeout=0.1)
    blocker.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(RuntimeError, match="database is locked"):
            restore_database(str(backup), str(destination))
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert destination.exists()


def test_restore_removes_stale_wal_sidecars(tmp_path):
    import shutil
    import sqlite3
    from nexora.storage.maintenance import restore_database
    source = tmp_path / "source-wal.db"
    backup = tmp_path / "backup-wal.db"
    destination = tmp_path / "destination-wal.db"
    source_store = SQLiteStore(str(source))
    source_store.create_note("fresh", "from backup", [], "2026-12-23T00:00:00Z")
    backup_database(str(source), str(backup))

    fixture = tmp_path / "stale-fixture.db"
    connection = sqlite3.connect(fixture)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA wal_autocheckpoint=0")
    connection.execute("CREATE TABLE stale_data(value TEXT)")
    connection.execute("INSERT INTO stale_data VALUES('must-not-replay')")
    connection.commit()
    wal_fixture = Path(f"{fixture}-wal")
    shm_fixture = Path(f"{fixture}-shm")
    assert wal_fixture.exists() and shm_fixture.exists()
    destination.write_bytes(fixture.read_bytes())
    shutil.copy2(wal_fixture, Path(f"{destination}-wal"))
    shutil.copy2(shm_fixture, Path(f"{destination}-shm"))
    connection.close()

    wal = Path(f"{destination}-wal")
    shm = Path(f"{destination}-shm")
    restore_database(str(backup), str(destination))
    assert not wal.exists()
    assert not shm.exists()
    assert SQLiteStore(str(destination)).list_notes()[0]["title"] == "fresh"
