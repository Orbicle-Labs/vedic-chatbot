"""The kb tables that migration 0005 builds match vedic.db.kb_tables. Needs Postgres.

    $env:VEDIC_PG_DB = "vedic_scratch"
    uv run poe migrate
    uv run pytest -m data tests/integration/db

Reads the catalogue only. No rows are written.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import CheckConstraint, Connection, Inspector, Table, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import kb_tables as kb

pytestmark = pytest.mark.data

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]
S = "kb"


@pytest.fixture(scope="module")
def inspector() -> Iterator[Inspector]:
    try:
        conn: Connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    found = inspect(conn)
    if not found.has_table("pada_words", schema=S):
        conn.close()
        pytest.skip("migration 0005 is not applied to this database")
    yield found
    conn.close()


def _names_in_module(table: Table) -> set[str]:
    """The names the lib naming convention gives, worked out without compiling the DDL: a
    foreign key into lib cannot be compiled without the lib tables in the same MetaData."""
    names = {f"pk_{table.name}", *(str(index.name) for index in table.indexes)}
    names |= {f"fk_{table.name}_{fk.parent.name}" for fk in table.foreign_keys}
    names |= {str(c.name) for c in table.constraints if isinstance(c, CheckConstraint)}
    return names


def _names_in_database(inspector: Inspector, name: str) -> set[str]:
    found = {inspector.get_pk_constraint(name, schema=S)["name"]}
    found |= {fk["name"] for fk in inspector.get_foreign_keys(name, schema=S)}
    found |= {ck["name"] for ck in inspector.get_check_constraints(name, schema=S)}
    found |= {
        ix["name"]
        for ix in inspector.get_indexes(name, schema=S)
        if not ix.get("duplicates_constraint")
    }
    return {str(n) for n in found if n}


def test_the_database_has_exactly_the_kb_tables_of_the_module(inspector: Inspector) -> None:
    assert set(inspector.get_table_names(schema=S)) == {t.name for t in kb.TABLES}


def test_every_column_has_the_name_type_and_nullability_of_the_module(
    inspector: Inspector,
) -> None:
    problems: list[str] = []
    for table in kb.TABLES:
        found = {c["name"]: c for c in inspector.get_columns(table.name, schema=S)}
        if list(found) != [c.name for c in table.columns]:
            problems.append(f"{table.name}: columns {list(found)}")
            continue
        for column in table.columns:
            db = found[column.name]
            want = column.type.compile(dialect=DIALECT)
            got = db["type"].compile(dialect=DIALECT)
            if want != got or db["nullable"] != column.nullable:
                problems.append(f"{table.name}.{column.name}: {got} {db['nullable']}")
    assert problems == []


def test_every_key_constraint_and_index_has_the_name_of_the_module(inspector: Inspector) -> None:
    for table in kb.TABLES:
        assert _names_in_database(inspector, table.name) == _names_in_module(table), table.name


def test_every_primary_key_has_the_columns_of_the_module(inspector: Inspector) -> None:
    for table in kb.TABLES:
        found = inspector.get_pk_constraint(table.name, schema=S)["constrained_columns"]
        assert found == [c.name for c in table.primary_key], table.name


def test_the_kb_rows_go_with_their_lib_rows(inspector: Inspector) -> None:
    cascades = {
        (table, fk["referred_table"])
        for table in ("pada_words", "word_meanings", "qa_sets")
        for fk in inspector.get_foreign_keys(table, schema=S)
        if fk["options"].get("ondelete") == "CASCADE"
    }
    assert cascades == {
        ("pada_words", "mantras"),
        ("word_meanings", "records"),
        ("qa_sets", "passages"),
    }
