"""The draft lib schema compiles for Postgres and has the keys and links agreed. No database."""

from __future__ import annotations

import re

from sqlalchemy import CheckConstraint, Table
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from vedic.core.ids import content_hash
from vedic.db import lib_tables as lib

TABLES = ("ingest_runs", "works", "mantras", "records", "sections", "passages", "data_issues")


def _ddl(table: Table) -> str:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    parts = [str(CreateTable(table).compile(dialect=dialect))]
    parts += [str(CreateIndex(index).compile(dialect=dialect)) for index in table.indexes]
    return "\n".join(parts)


def _fk(table: Table, column: str) -> str:
    [key] = table.c[column].foreign_keys
    return f"{key.column.table.fullname}.{key.column.name}"


def test_every_table_is_in_the_lib_schema_and_nowhere_else() -> None:
    assert set(lib.metadata.tables) == {f"lib.{name}" for name in TABLES}
    assert all(table.schema == "lib" for table in lib.metadata.tables.values())


def test_every_table_compiles_to_postgres_ddl() -> None:
    for table in lib.metadata.sorted_tables:
        ddl = _ddl(table)
        assert f"CREATE TABLE lib.{table.name}" in ddl
        assert "public." not in ddl


def test_tables_are_created_after_the_tables_they_point_to() -> None:
    order = [table.name for table in lib.metadata.sorted_tables]
    assert order.index("ingest_runs") < order.index("works") < order.index("records")
    assert order.index("mantras") < order.index("records") < order.index("passages")


def test_the_keys_are_the_ids_from_the_architecture() -> None:
    keys = {
        name: [c.name for c in lib.metadata.tables[f"lib.{name}"].primary_key] for name in TABLES
    }
    assert keys == {
        "ingest_runs": ["run_id"],
        "works": ["work_id"],
        "mantras": ["mantra_id"],
        "records": ["record_id"],
        "sections": ["record_id", "ordinal"],
        "passages": ["passage_id"],
        "data_issues": ["issue_id"],
    }


def test_records_and_passages_point_to_their_work_and_mantra() -> None:
    assert _fk(lib.records, "work_id") == "lib.works.work_id"
    assert _fk(lib.records, "mantra_id") == "lib.mantras.mantra_id"
    assert _fk(lib.passages, "record_id") == "lib.records.record_id"
    assert _fk(lib.passages, "work_id") == "lib.works.work_id"
    assert _fk(lib.passages, "mantra_id") == "lib.mantras.mantra_id"
    assert _fk(lib.sections, "record_id") == "lib.records.record_id"
    assert _fk(lib.works, "twin_work_id") == "lib.works.work_id"
    assert _fk(lib.mantras, "group_id") == "lib.mantras.mantra_id"


def test_a_record_may_lack_a_mantra_but_a_passage_may_not() -> None:
    assert lib.records.c.mantra_id.nullable
    assert not lib.passages.c.mantra_id.nullable


def test_every_mantra_has_a_group_and_the_link_is_checked_at_commit() -> None:
    assert not lib.mantras.c.group_id.nullable
    assert "DEFERRABLE INITIALLY DEFERRED" in _ddl(lib.mantras)


def test_mini_library_mantras_are_marked_in_the_same_table() -> None:
    assert not lib.mantras.c.in_mini.nullable
    assert "in_mini BOOLEAN DEFAULT false NOT NULL" in _ddl(lib.mantras)


def test_one_excel_row_is_one_record_of_its_work() -> None:
    ddl = _ddl(lib.records)
    assert "UNIQUE (work_id, excel_row)" in ddl
    assert "UNIQUE (work_id, mantra_id, occurrence)" in ddl


def test_every_constraint_has_a_stable_name() -> None:
    for table in lib.metadata.sorted_tables:
        for constraint in table.constraints:
            assert constraint.name, f"{table.name} has an unnamed constraint"
        assert all(index.name for index in table.indexes)


def test_the_passage_id_check_accepts_the_ids_the_cutter_makes() -> None:
    [check] = [
        c
        for c in lib.passages.constraints
        if isinstance(c, CheckConstraint) and c.name == "ck_passages_passage_id"
    ]
    pattern = re.search(r"'(.+)'", str(check.sqltext))
    assert pattern is not None
    assert re.fullmatch(pattern.group(1), content_hash("invented passage", "W|rig/1/1/1|1"))
    assert not re.fullmatch(pattern.group(1), "not-an-id")


def test_issue_kinds_include_every_kind_c2_reported() -> None:
    c2_kinds = {
        "unreadable_reference",
        "unclear_veda",
        "verse_missing",
        "duplicate_reference_in_work",
        "cell_cut_at_32767",
        "yajurveda_extra_row",
    }
    assert c2_kinds <= set(lib.ISSUE_KINDS)
    assert "NULLS NOT DISTINCT" in _ddl(lib.data_issues)
