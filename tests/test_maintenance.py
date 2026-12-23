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
