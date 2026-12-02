"""Writing lib rows: a second write of the same rows changes nothing. Needs Postgres with
migration 0002. Everything happens in a transaction that is rolled back. Invented rows only,
and the tests read back only their own invented work, so they pass on the scratch database
and on one that holds the library alike.

    uv run pytest -m data tests/integration/db
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Connection, inspect, select
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib
from vedic.db import lib_write

pytestmark = pytest.mark.data


@pytest.fixture
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("works", schema="lib"):
        connection.close()
        pytest.skip("migration 0002 is not applied to this database")
    connection.rollback()  # the inspector's read opened a transaction
    transaction = connection.begin()
    yield connection
    transaction.rollback()
    connection.close()


WORK = "InventedWorkHindi"
OURS = lib.works.c.work_id == WORK


def _work(**change: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "work_id": WORK,
        "veda": "rig",
        "lang": "hi",
        "files": ["bhashyas/rigved/InventedWorkHindi.xlsx"],
        "file_sha256": "0" * 64,
        "data_rows": 2,
        "display_title": "Invented Work Hindi",
        "display_author": None,
        "status": "pending",
        "exclude_reason": None,
        "searched": True,
    }
    row.update(change)
    return row


def test_a_second_write_of_the_same_rows_changes_nothing(conn: Connection) -> None:
    first = lib_write.start_run(conn, {"a.xlsx": "0" * 64}, None)
    assert lib_write.upsert(conn, "works", [_work()], first) == 1
    second = lib_write.start_run(conn, {"a.xlsx": "0" * 64}, None)
    assert lib_write.upsert(conn, "works", [_work()], second) == 0
    stored = conn.execute(select(lib.works.c.ingest_run_id).where(OURS)).scalar_one()
    assert stored == first  # an unchanged row keeps the run that last changed it


def test_a_changed_row_is_updated_and_names_the_run_that_changed_it(conn: Connection) -> None:
    first = lib_write.start_run(conn, {}, None)
    lib_write.upsert(conn, "works", [_work()], first)
    second = lib_write.start_run(conn, {}, None)
    assert lib_write.upsert(conn, "works", [_work(data_rows=3)], second) == 1
    row = conn.execute(select(lib.works.c.data_rows, lib.works.c.ingest_run_id).where(OURS)).one()
    assert tuple(row) == (3, second)


def test_a_run_records_its_outcome(conn: Connection) -> None:
    run = lib_write.start_run(conn, {"a.xlsx": "1" * 64}, "abc1234")
    lib_write.finish_run(conn, run, "done", {"built": {"works": 1}})
    row = conn.execute(
        select(
            lib.ingest_runs.c.status, lib.ingest_runs.c.counts, lib.ingest_runs.c.finished_at
        ).where(lib.ingest_runs.c.run_id == run)
    ).one()
    assert row.status == "done"
    assert row.counts == {"built": {"works": 1}}
    assert row.finished_at is not None
