"""Writes to the lib tables. Session A's code is the only writer of lib.

`upsert` inserts new rows and updates changed ones by their primary key. A stored row that
equals the new one is left alone, its `ingest_run_id` too. So a run over an unchanged export
writes nothing, and `ingest_run_id` names the run that last changed a row.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Connection, func, insert, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from vedic.db import lib_tables as lib

BATCH = 2000


def upsert(
    conn: Connection, table_name: str, rows: Sequence[Mapping[str, Any]], run_id: int
) -> int:
    """Insert or update rows of one lib table. Returns how many were new or changed.

    Every row must carry the same columns. `ingest_run_id` is added here.
    """
    if not rows:
        return 0
    table = lib.metadata.tables[f"{lib.SCHEMA}.{table_name}"]
    key = [column.name for column in table.primary_key]
    compared = [name for name in rows[0] if name not in key]
    new = pg_insert(table)
    stmt = new.on_conflict_do_update(
        index_elements=key,
        set_={name: new.excluded[name] for name in [*compared, "ingest_run_id"]},
        where=tuple_(*(table.c[name] for name in compared)).is_distinct_from(
            tuple_(*(new.excluded[name] for name in compared))
        ),
    ).returning(table.c[key[0]])
    changed = 0
    for start in range(0, len(rows), BATCH):
        batch = [{**row, "ingest_run_id": run_id} for row in rows[start : start + BATCH]]
        changed += len(conn.execute(stmt, batch).all())
    return changed


ISSUE_KEY = "uq_data_issues_kind_work_id_mantra_table_excel_row_column_name"
ISSUE_FIELDS = ("ref_cell", "record_id", "detail")


def upsert_issues(conn: Connection, rows: Sequence[Mapping[str, Any]], run_id: int) -> int:
    """Insert new data issues and update changed ones. Returns how many were new or changed.

    An issue is known by its kind, its work or mantra table, its Excel row and its column. Its
    `status` and `found_in_run` are never touched here, so a fix marked by hand survives a run.
    """
    if not rows:
        return 0
    table = lib.data_issues
    new = pg_insert(table)
    stmt = new.on_conflict_do_update(
        constraint=ISSUE_KEY,
        set_={name: new.excluded[name] for name in ISSUE_FIELDS},
        where=tuple_(*(table.c[name] for name in ISSUE_FIELDS)).is_distinct_from(
            tuple_(*(new.excluded[name] for name in ISSUE_FIELDS))
        ),
    ).returning(table.c.issue_id)
    changed = 0
    for start in range(0, len(rows), BATCH):
        batch = [{**row, "found_in_run": run_id} for row in rows[start : start + BATCH]]
        changed += len(conn.execute(stmt, batch).all())
    return changed


def start_run(conn: Connection, file_hashes: dict[str, str], code_commit: str | None) -> int:
    """Record the start of an ingest run and return its ID."""
    stmt = insert(lib.ingest_runs).values(file_hashes=file_hashes, code_commit=code_commit)
    run_id: int = conn.execute(stmt.returning(lib.ingest_runs.c.run_id)).scalar_one()
    return run_id


def finish_run(conn: Connection, run_id: int, status: str, counts: dict[str, Any]) -> None:
    conn.execute(
        update(lib.ingest_runs)
        .where(lib.ingest_runs.c.run_id == run_id)
        .values(status=status, counts=counts, finished_at=func.now())
    )
