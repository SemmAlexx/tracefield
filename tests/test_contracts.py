import sqlite3

import pytest

from tracefield.readers import InvalidInput, read_cells
from tracefield.rules import observations


@pytest.mark.parametrize(
    "value,field,rule",
    [
        ("demo@example.test", "contact", "email"),
        ("AAAAA1234A", "notes", "pan"),
        ("9999 1111 2222", "aadhaar_reference", "aadhaar"),
        ("999911112222", "AADHAR", "aadhaar"),
        ("+1 202 555 0112", "phone", "phone"),
        ("202-555-0112", "mobile", "phone"),
    ],
)
def test_candidate_patterns(value, field, rule):
    assert any(r[0] == rule for r in observations(value, field))


@pytest.mark.parametrize(
    "value,field,rule",
    [
        ("123456789012", "order_number", "aadhaar"),
        ("aaaaa1234a", "notes", "pan"),
        ("AAAAA1234AB", "notes", "pan"),
        ("1234", "phone", "phone"),
        ("9999111122223", "aadhaar", "aadhaar"),
        ("not-an-address", "email", "email"),
    ],
)
def test_bounded_rules_do_not_assert_unmatched_context(value, field, rule):
    assert not any(r[0] == rule for r in observations(value, field))


@pytest.mark.parametrize(
    "kind,text",
    [
        ("csv", "a,a\n1,2\n"),
        ("csv", "a,b\n1\n"),
        ("csv", 'a\n"broken'),
        ("csv", "a\n"),
        ("jsonl", '{"a":1,"a":2}\n'),
        ("jsonl", '{"a":{"b":"nested"}}\n'),
        ("jsonl", "[1,2]\n"),
        ("jsonl", '{"a":NaN}\n'),
        ("jsonl", '{"a":Infinity}\n'),
        ("jsonl", '{}\n{"a":"' + ("x" * 8193) + '"}\n'),
    ],
)
def test_invalid_sources_are_not_partial_success(tmp_path, kind, text):
    p = tmp_path / ("input." + kind)
    p.write_text(text)
    with pytest.raises(InvalidInput):
        read_cells(p, kind)


def test_csv_unicode_quoted_newline_and_bom(tmp_path):
    p = tmp_path / "source.csv"
    p.write_text('\ufeffname,notes\n"Синтетичний приклад","line one\nline two"\n')
    summary, cells = read_cells(p, "csv")
    assert summary["rows"] == 1 and summary["cells"] == 2
    assert cells[1][2] == "line one\nline two"


def test_row_limit_is_refused(tmp_path):
    p = tmp_path / "too-many.csv"
    p.write_text("a\n" + "demo\n" * 5001)
    with pytest.raises(InvalidInput, match="5,000"):
        read_cells(p, "csv")


def test_many_columns_are_refused(tmp_path):
    p = tmp_path / "wide.csv"
    p.write_text(
        ",".join("col" + str(i) for i in range(81)) + "\n" + ",".join("x" for _ in range(81)) + "\n"
    )
    with pytest.raises(InvalidInput, match="80"):
        read_cells(p, "csv")


def test_non_utf8_refused(tmp_path):
    p = tmp_path / "invalid.csv"
    p.write_bytes(b"name\n\xff\n")
    with pytest.raises(InvalidInput, match="UTF-8"):
        read_cells(p, "csv")


@pytest.mark.parametrize(
    "definition",
    [
        "CREATE TABLE contacts(email TEXT)",
        "CREATE TABLE contacts(id INTEGER PRIMARY KEY,email TEXT); CREATE VIEW hidden AS SELECT email FROM contacts",
        "CREATE TABLE contacts(id INTEGER PRIMARY KEY,email TEXT,derived TEXT GENERATED ALWAYS AS (email) VIRTUAL)",
        "CREATE VIRTUAL TABLE contacts USING fts5(email)",
    ],
)
def test_sqlite_unsupported_objects_refused(tmp_path, definition):
    p = tmp_path / "snapshot.sqlite"
    c = sqlite3.connect(p)
    c.executescript(definition)
    c.commit()
    c.close()
    with pytest.raises(InvalidInput):
        read_cells(p, "sqlite")


def test_sqlite_reads_real_rows_without_modification(tmp_path):
    p = tmp_path / "snapshot.sqlite"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE contacts(id INTEGER PRIMARY KEY,email TEXT)")
    c.execute("INSERT INTO contacts VALUES (1,?)", ("reader@example.test",))
    c.commit()
    c.close()
    before = p.read_bytes()
    summary, cells = read_cells(p, "sqlite")
    assert summary["rows"] == 1 and cells[-1][2] == "reader@example.test"
    assert p.read_bytes() == before


def test_json_numeric_overflow_is_refused(tmp_path):
    path = tmp_path / "overflow.jsonl"
    path.write_text('{"amount":1e9999}\n')
    with pytest.raises(InvalidInput, match="Non-finite"):
        read_cells(path, "jsonl")


def test_wal_mode_requires_consistent_portable_export(tmp_path):
    path = tmp_path / "wal.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("CREATE TABLE contacts(id INTEGER PRIMARY KEY,email TEXT)")
    connection.execute("INSERT INTO contacts VALUES (1,'portable@example.test')")
    connection.commit()
    with pytest.raises(InvalidInput, match="WAL-mode"):
        read_cells(path, "sqlite")
    exported = tmp_path / "exported.sqlite"
    destination = sqlite3.connect(exported)
    connection.backup(destination)
    destination.execute("PRAGMA journal_mode=DELETE")
    destination.close()
    connection.close()
    assert read_cells(exported, "sqlite")[0]["rows"] == 1
