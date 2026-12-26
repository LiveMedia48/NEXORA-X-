"""Idempotent, bounded-batch SQLite-to-PostgreSQL preservation importer.

Rows are staged as JSONB instead of being silently coerced into an incomplete
PostgreSQL model. This preserves legacy application and identity records while
schema-specific adapters are validated for the eventual live cutover.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from urllib.parse import quote
from typing import Any

from psycopg.types.json import Jsonb

from nexora.storage.database import connect, sqlite3
from nexora.storage.postgres import PostgresApplicationStore


def _json_value(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return {"__nexora_nonfinite_float__": str(value)}
    if isinstance(value, bytes):
        return {"__nexora_bytes_base64__": __import__("base64").b64encode(value).decode("ascii")}
    return value


def _canonical(row: dict[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=_json_value)


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def migrate_sqlite_database(
    source_path: str,
    target: PostgresApplicationStore,
    *,
    workspace_id: str = "default",
    source_label: str | None = None,
    batch_size: int = 500,
) -> dict[str, Any]:
    """Copy every user table into tenant-scoped JSONB staging, idempotently.

    Run separately for each workspace database. Re-running the same source is safe:
    identical rows are skipped; a changed source row with the same primary key
    raises a conflict instead of overwriting already-imported data.
    """
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not 1 <= batch_size <= 5000:
        raise ValueError("batch_size must be between 1 and 5000")
    label = source_label or source.name
    if not label or len(label) > 200:
        raise ValueError("source_label must contain 1 to 200 characters")
    target.ensure_workspace(workspace_id, workspace_id)

    connection = connect(f"file:{quote(source.as_posix())}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    table_counts: dict[str, int] = {}
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if not integrity or integrity[0] != "ok" or foreign_key_errors:
            raise RuntimeError("SQLite source failed integrity or foreign-key validation")
        connection.execute("BEGIN")
        tables = connection.execute("""
            SELECT name FROM sqlite_master
            WHERE type='table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()
        for table_row in tables:
            table = str(table_row["name"])
            quoted = _quote_identifier(table)
            columns = connection.execute(f"PRAGMA table_info({quoted})").fetchall()
            primary_key = [str(col["name"]) for col in sorted(columns, key=lambda c: c["pk"]) if col["pk"]]
            cursor = connection.execute(f"SELECT * FROM {quoted}")
            imported = 0
            row_number = 0
            while True:
                batch = cursor.fetchmany(batch_size)
                if not batch:
                    break
                with target.transaction(workspace_id) as db:
                    for source_row in batch:
                        row_number += 1
                        record = {key: _json_value(source_row[key]) for key in source_row.keys()}
                        encoded = _canonical(record)
                        checksum = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
                        if primary_key:
                            key_value = [record[key] for key in primary_key]
                        else:
                            key_value = [row_number, checksum]
                        # Use the same lossless canonical encoding as row payloads.\n                        # SQLite permits BLOB values in composite/non-integer primary keys;\n                        # plain json.dumps() would raise TypeError and abort the import.\n                        source_key = _canonical({"primary_key": key_value})
                        result = db.execute("""
                            INSERT INTO nexora_legacy_rows
                                (workspace_id,source_label,source_table,source_key,payload,checksum)
                            VALUES (%s,%s,%s,%s,%s,%s)
                            ON CONFLICT(workspace_id,source_label,source_table,source_key)
                            DO NOTHING
                            RETURNING checksum
                        """, (workspace_id, label, table, source_key, Jsonb(record), checksum)).fetchone()
                        if result is None:
                            existing = db.execute("""
                                SELECT checksum FROM nexora_legacy_rows
                                WHERE workspace_id=%s AND source_label=%s
                                  AND source_table=%s AND source_key=%s
                            """, (workspace_id, label, table, source_key)).fetchone()
                            if not existing or existing["checksum"].strip() != checksum:
                                raise RuntimeError(
                                    f"Source changed during import: {label}:{table}:{source_key}"
                                )
                        else:
                            imported += 1
                # Commit each batch; interrupted imports can resume safely.
            table_counts[table] = imported
    finally:
        connection.close()
    return {
        "source": label,
        "workspace_id": workspace_id,
        "tables": table_counts,
        "rows_imported": sum(table_counts.values()),
        "batch_size": batch_size,
        "mode": "tenant-scoped-staging",
    }
