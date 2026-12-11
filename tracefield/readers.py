"""Bounded CSV/JSONL/read-only SQLite snapshot adapters; no directory crawling."""

from __future__ import annotations

import csv
import io
import json
import math
import sqlite3
import time
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 5000
MAX_CELLS = 50000
MAX_COLUMNS = 80
MAX_CELL_CHARS = 8192


class InvalidInput(ValueError):
    pass


def fail(message):
    raise InvalidInput(message)


def scalar(value):
    if isinstance(value, (dict, list, bytes)):
        fail(
            "Use flat scalar columns; nested objects, arrays and binary cells are outside this contract."
        )
    if isinstance(value, float) and not math.isfinite(value):
        fail("Non-finite numeric values are unsupported.")
    text = "" if value is None else str(value)
    if len(text) > MAX_CELL_CHARS:
        fail("A cell exceeds the 8,192-character limit.")
    return text


def field_name(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 120
        or any(ord(c) < 32 for c in value)
    ):
        fail("Field names need 1–120 printable characters.")
    return value


def read_cells(path: Path, kind: str):
    if path.stat().st_size > MAX_BYTES:
        fail("A source exceeds the 8 MiB limit.")
    rows = 0
    cells = []
    fields = set()
    tables = []

    def add(record, location):
        nonlocal rows
        rows += 1
        if rows > MAX_ROWS:
            fail("A source exceeds 5,000 rows.")
        if len(record) > MAX_COLUMNS:
            fail("A row exceeds 80 columns.")
        for key, value in record.items():
            field_name(key)
            text = scalar(value)
            fields.add(key)
            cells.append((location + "/" + key, key, text))
            if len(cells) > MAX_CELLS:
                fail("A source exceeds 50,000 cells.")

    if kind == "csv":
        try:
            stream = io.StringIO(path.read_text(encoding="utf-8-sig"), newline="")
            reader = csv.reader(stream, strict=True)
            headers = next(reader, None)
            if not headers or len(headers) != len(set(headers)):
                fail("CSV needs unique nonempty column names.")
            for name in headers:
                field_name(name)
            if len(headers) > MAX_COLUMNS:
                fail("CSV exceeds 80 columns.")
            for row in reader:
                if not row:
                    continue
                if len(row) != len(headers):
                    fail("Every CSV row must match the header width.")
                add(dict(zip(headers, row)), "row:" + str(rows + 1))
        except (UnicodeError, csv.Error) as exc:
            raise InvalidInput("CSV must be valid UTF-8 with consistent quoted fields.") from exc
    elif kind == "jsonl":
        try:
            for line_number, line in enumerate(
                path.read_text(encoding="utf-8-sig").splitlines(), 1
            ):
                if not line.strip():
                    continue

                def unique(pairs):
                    out = {}
                    for key, value in pairs:
                        if key in out:
                            fail("JSONL objects cannot contain duplicate keys.")
                        out[key] = value
                    return out

                record = json.loads(
                    line,
                    object_pairs_hook=unique,
                    parse_constant=lambda _: fail("Non-finite JSON values are unsupported."),
                )
                if not isinstance(record, dict):
                    fail("Each JSONL line must be one flat object.")
                add(record, "line:" + str(line_number))
        except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
            raise InvalidInput("JSONL must contain valid UTF-8 flat objects.") from exc
    elif kind == "sqlite":
        with path.open("rb") as snapshot:
            header = snapshot.read(20)
        if header[:16] != b"SQLite format 3\x00" or header[18:20] != b"\x01\x01":
            fail(
                "Supply a standalone rollback-journal SQLite snapshot; WAL-mode files need a consistent backup export first."
            )
        deadline = time.monotonic() + 3
        connection = None
        try:
            connection = sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, timeout=1
            )
            connection.enable_load_extension(False)
            connection.execute("PRAGMA query_only=ON")
            connection.execute("PRAGMA trusted_schema=OFF")
            connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_CELL_CHARS * 4)
            connection.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, MAX_COLUMNS)
            connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                fail("SQLite integrity check did not pass.")
            if connection.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='view' LIMIT 1"
            ).fetchone():
                fail(
                    "Views are outside this standalone-table snapshot contract; export ordinary tables instead."
                )
            table_names = [
                r[0]
                for r in connection.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            if len(table_names) > 30:
                fail("SQLite snapshots support at most 30 ordinary tables.")
            for name in table_names:
                # Table definitions never execute. Virtual tables and views are not supported.
                table_type = connection.execute(
                    "SELECT type FROM pragma_table_list WHERE schema='main' AND name=?",
                    (name,),
                ).fetchone()
                if not table_type or table_type[0] != "table":
                    fail(
                        "Virtual/shadow SQLite tables are outside the read-only snapshot contract."
                    )
                quoted = '"' + name.replace('"', '""') + '"'
                extended = connection.execute("PRAGMA table_xinfo(" + quoted + ")").fetchall()
                if any(r[6] != 0 for r in extended):
                    fail("Generated or hidden SQLite columns are unsupported.")
                columns = connection.execute("PRAGMA table_info(" + quoted + ")").fetchall()
                if any(r[1] == "" for r in columns):
                    fail("SQLite columns must have names.")
                tables.append(name)
                # A deterministic primary-key order is required to preserve finding identity.
                primary = [r[1] for r in sorted(columns, key=lambda x: x[5]) if r[5]]
                if not primary:
                    fail(
                        "Each SQLite table needs an explicit primary key for stable evidence locations."
                    )
                order = ",".join('"' + x.replace('"', '""') + '"' for x in primary)
                cursor = connection.execute("SELECT * FROM " + quoted + " ORDER BY " + order)
                keys = [r[0] for r in cursor.description]
                index = 0
                for row in cursor:
                    index += 1
                    add(dict(zip(keys, row)), "table:" + name + "/row:" + str(index))
        except sqlite3.Error as exc:
            raise InvalidInput(
                "SQLite snapshot is unreadable, unsupported or exceeded its read deadline."
            ) from exc
        finally:
            if connection:
                connection.close()
    else:
        fail("Supported sources are CSV, JSONL and standalone SQLite snapshots.")
    if not rows:
        fail("Supply at least one data row.")
    return {
        "rows": rows,
        "cells": len(cells),
        "fields": sorted(fields),
        "tables": tables,
    }, cells
