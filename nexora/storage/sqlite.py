"""SQLite persistence for research notes and digital-twin snapshots."""
from __future__ import annotations
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Any

class SQLiteStore:
    def __init__(self, database_path: str = "data/nexora.db") -> None:
        self.path = database_path
        self._lock = RLock()
        if database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _db(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._lock, self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS research_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                body TEXT NOT NULL, tags_json TEXT NOT NULL, created_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS twin_snapshots (
                twin_id TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")

    def create_note(self, title: str, body: str, tags: list[str], created_at: str) -> dict[str, Any]:
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "INSERT INTO research_notes(title,body,tags_json,created_at) VALUES(?,?,?,?)",
                (title, body, json.dumps(tags), created_at))
            return {"id": cursor.lastrowid, "title": title, "body": body,
                    "tags": tags, "created_at": created_at}

    def list_notes(self, query: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM research_notes"
        params: tuple[Any, ...] = ()
        if query:
            sql += " WHERE title LIKE ? OR body LIKE ?"
            params = (f"%{query}%", f"%{query}%")
        sql += " ORDER BY id DESC"
        with self._lock, self._connect() as db:
            rows = db.execute(sql, params).fetchall()
        return [{"id": r["id"], "title": r["title"], "body": r["body"],
                 "tags": json.loads(r["tags_json"]), "created_at": r["created_at"]} for r in rows]

    def save_twin(self, twin_id: str, state: dict[str, Any], updated_at: str) -> None:
        with self._lock, self._connect() as db:
            db.execute("""INSERT INTO twin_snapshots(twin_id,state_json,updated_at)
                VALUES(?,?,?) ON CONFLICT(twin_id) DO UPDATE SET
                state_json=excluded.state_json, updated_at=excluded.updated_at""",
                (twin_id, json.dumps(state), updated_at))

    def get_twin(self, twin_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as db:
            row = db.execute("SELECT * FROM twin_snapshots WHERE twin_id=?", (twin_id,)).fetchone()
        if row is None:
            return None
        return {"twin_id": row["twin_id"], "state": json.loads(row["state_json"]),
                "updated_at": row["updated_at"]}

store = SQLiteStore()
