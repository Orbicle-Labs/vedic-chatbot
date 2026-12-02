"""The lib tables that migration 0002 builds match vedic.db.lib_tables. Needs Postgres.

    $env:VEDIC_PG_DB = "vedic_scratch"
    uv run poe migrate
    uv run pytest -m data tests/integration/db

Every write happens inside a transaction that is rolled back. Rows are invented, with mantra
IDs and order numbers that the library cannot hold, so the tests pass on the scratch database
and on one that holds the library alike.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Connection, Inspector, Table, insert, inspect, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.schema import CreateIndex, CreateTable

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib

pytestmark = pytest.mark.data

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]
# The Atharvaveda has 20 kands and 5,977 mantras, so neither the IDs nor the order numbers can
# meet a stored mantra. The shape keeps a paryay part 0, as 18 real IDs have.
FIRST, SECOND = "atharva/99/16/0/3", "atharva/99/16/0/4"
SEQ = 900_000


@pytest.fixture(scope="module")
def connection() -> Iterator[Connection]:
    try:
        conn = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(conn).has_table("passages", schema="lib"):
        conn.close()
        pytest.skip("migration 0002 is not applied to this database")
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def inspector(connection: Connection) -> Inspector:
    return inspect(connection)


def _names_in_module(table: Table) -> set[str]:
    ddl = str(CreateTable(table).compile(dialect=DIALECT))
    names = set(re.findall(r"CONSTRAINT (\w+)", ddl))
    names |= {str(CreateIndex(i).compile(dialect=DIALECT)).split()[2] for i in table.indexes}
    return names


def _names_in_database(inspector: Inspector, name: str) -> set[str]:
    found = {inspector.get_pk_constraint(name, schema="lib")["name"]}
    found |= {fk["name"] for fk in inspector.get_foreign_keys(name, schema="lib")}
    found |= {uq["name"] for uq in inspector.get_unique_constraints(name, schema="lib")}
    found |= {ck["name"] for ck in inspector.get_check_constraints(name, schema="lib")}
    found |= {
        ix["name"]
        for ix in inspector.get_indexes(name, schema="lib")
        if not ix.get("duplicates_constraint")
    }
    return {str(n) for n in found if n}


def test_the_database_has_exactly_the_tables_of_the_module(inspector: Inspector) -> None:
    expected = {table.name for table in lib.metadata.sorted_tables}
    assert set(inspector.get_table_names(schema="lib")) == expected


def test_every_column_has_the_name_type_and_nullability_of_the_module(
    inspector: Inspector,
) -> None:
    problems: list[str] = []
    for table in lib.metadata.sorted_tables:
        found = {c["name"]: c for c in inspector.get_columns(table.name, schema="lib")}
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
    for table in lib.metadata.sorted_tables:
        assert _names_in_database(inspector, table.name) == _names_in_module(table), table.name


def test_the_mantra_group_link_is_checked_at_commit(inspector: Inspector) -> None:
    [group] = [
        fk
        for fk in inspector.get_foreign_keys("mantras", schema="lib")
        if fk["constrained_columns"] == ["group_id"]
    ]
    assert group["options"].get("deferrable") is True
    assert group["options"].get("initially") == "DEFERRED"


def test_a_data_issue_with_empty_parts_is_still_unique(connection: Connection) -> None:
    row = connection.execute(
        text(
            "select i.indnullsnotdistinct from pg_index i join pg_class c on c.oid = i.indexrelid "
            "where c.relname = 'uq_data_issues_kind_work_id_mantra_table_excel_row_column_name'"
        )
    ).one()
    assert row[0] is True


def _invented_rows(connection: Connection) -> dict[str, Any]:
    run = connection.execute(
        insert(lib.ingest_runs).returning(lib.ingest_runs.c.run_id)
    ).scalar_one()
    work = "InventedWorkHindi"
    connection.execute(
        insert(lib.works).values(
            work_id=work,
            veda="atharva",
            lang="hi",
            files=[f"bhashyas/atharvaved/{work}.xlsx"],
            file_sha256="0" * 64,
            data_rows=2,
            display_title="Invented Work Hindi",
            searched=True,
            ingest_run_id=run,
        )
    )
    for seq, (mid, parts) in enumerate(
        ((FIRST, [99, 16, 0, 3]), (SECOND, [99, 16, 0, 4])), start=1
    ):
        connection.execute(
            insert(lib.mantras).values(
                mantra_id=mid,
                veda="atharva",
                ref_parts=parts,
                seq=SEQ + seq,
                excel_row=seq + 1,
                text="t",
                text_accented="t",
                pada="p",
                pada_accented="p",
                text_key="t",
                group_id=FIRST,
                ingest_run_id=run,
            )
        )
    record = f"{work}|{FIRST}|1"
    connection.execute(
        insert(lib.records).values(
            record_id=record,
            work_id=work,
            mantra_id=FIRST,
            excel_row=2,
            ref_cell="99/16/0/3",
            text="invented words",
            text_hash="h",
            ingest_run_id=run,
        )
    )
    return {"run": run, "work": work, "record": record}


def _passage(ids: dict[str, Any], **change: Any) -> dict[str, Any]:
    row = dict(
        passage_id="0123456789abcdef0123",
        record_id=ids["record"],
        ordinal=1,
        work_id=ids["work"],
        mantra_id=FIRST,
        veda="atharva",
        lang="hi",
        start_pos=0,
        end_pos=14,
        sections=["Meaning"],
        text="invented words",
        searched=True,
    )
    row.update(change)
    return row


def test_valid_rows_go_in_and_bad_rows_are_refused(connection: Connection) -> None:
    if connection.in_transaction():
        connection.rollback()  # the inspector's reads opened one
    outer = connection.begin()
    try:
        ids = _invented_rows(connection)
        connection.execute(insert(lib.passages).values(**_passage(ids)))
        connection.execute(
            insert(lib.records).values(
                record_id=f"{ids['work']}|row/9|1",
                work_id=ids["work"],
                excel_row=9,
                ref_cell="9/9/9",
                text="",
                text_hash="h",
                flags=["no_single_mantra"],
                ingest_run_id=ids["run"],
            )
        )
        bad: dict[str, tuple[Table, dict[str, Any]]] = {
            "a record with no mantra and no flag": (
                lib.records,
                dict(
                    record_id=f"{ids['work']}|row/10|1",
                    work_id=ids["work"],
                    excel_row=10,
                    ref_cell="",
                    text="",
                    text_hash="h",
                    ingest_run_id=ids["run"],
                ),
            ),
            "a passage whose text does not fill its span": (
                lib.passages,
                _passage(ids, passage_id="0123456789abcdef0124", ordinal=2, end_pos=3),
            ),
            "a passage ID that is not 20 hex characters": (
                lib.passages,
                _passage(ids, passage_id="not-an-id", ordinal=3),
            ),
            "a second record for the same Excel row": (
                lib.records,
                dict(
                    record_id=f"{ids['work']}|{SECOND}|1",
                    work_id=ids["work"],
                    mantra_id=SECOND,
                    excel_row=2,
                    ref_cell="",
                    text="",
                    text_hash="h",
                    ingest_run_id=ids["run"],
                ),
            ),
            "an unknown issue kind": (
                lib.data_issues,
                dict(
                    kind="something_else", work_id=ids["work"], excel_row=2, found_in_run=ids["run"]
                ),
            ),
        }
        accepted = []
        for name, (table, row) in bad.items():
            savepoint = connection.begin_nested()
            try:
                connection.execute(insert(table).values(**row))
                accepted.append(name)
            except IntegrityError:
                pass
            savepoint.rollback()
        assert accepted == []
    finally:
        outer.rollback()
