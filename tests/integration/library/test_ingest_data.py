"""What `uv run vedic lib ingest` left in the local database. Reads only. Needs the ingest to
have run twice on the real export with the same code, so it never runs in CI.

    uv run vedic lib ingest
    uv run vedic lib ingest
    uv run pytest -m data tests/integration/library/test_ingest_data.py -s

Prints counts only, never text.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, any_, func, inspect, literal, select
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib

pytestmark = pytest.mark.data

MANTRAS = 20_380
WORKS = 107
RECORDS = 208_521  # every data row of every work, each anthology counted once
# 515 with an unclear Veda less the 124 their own text names (D-70, A3.2), 95 missing, 3 unreadable
NO_SINGLE_MANTRA = 489  # DATA_SCOPE 5
SHIFTED = 776  # Atharvaveda mantras left out of the name lists (D-59, D-66)
# What one run builds: the full export, or the mini library's records only (A1.6). The issues
# of the mantra tables are counted in both.
FULL_BUILT = {
    "mantras": MANTRAS,
    "works": WORKS,
    "records": RECORDS,
    "sections": 453_782,
    "data_issues": 877 + SHIFTED,
}
MINI_BUILT = {**FULL_BUILT, "records": 7_774, "sections": 17_692, "data_issues": 12 + SHIFTED}


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("records", schema="lib"):
        connection.close()
        pytest.skip("migration 0002 is not applied to this database")
    if not connection.execute(select(func.count()).select_from(lib.records)).scalar_one():
        connection.close()
        pytest.skip("nothing ingested yet")
    yield connection
    connection.close()


def _count(conn: Connection, table: object, *where: object) -> int:
    stmt = select(func.count()).select_from(table)  # type: ignore[arg-type]
    for condition in where:
        stmt = stmt.where(condition)  # type: ignore[arg-type]
    return int(conn.execute(stmt).scalar_one())


def test_every_mantra_work_and_excel_row_is_loaded(conn: Connection) -> None:
    counts = (
        _count(conn, lib.mantras),
        _count(conn, lib.works),
        _count(conn, lib.records),
    )
    print(f"\nmantras {counts[0]:,}, works {counts[1]:,}, records {counts[2]:,}")
    assert counts == (MANTRAS, WORKS, RECORDS)
    data_rows = conn.execute(select(func.sum(lib.works.c.data_rows))).scalar_one()
    assert data_rows == RECORDS


def test_the_rows_that_name_no_single_mantra_are_the_ones_the_audit_found(
    conn: Connection,
) -> None:
    flagged = _count(conn, lib.records, literal("no_single_mantra") == any_(lib.records.c.flags))
    unlinked = _count(conn, lib.records, lib.records.c.mantra_id.is_(None))
    assert flagged == unlinked == NO_SINGLE_MANTRA


def test_every_work_language_is_stored_and_only_hi_sa_en_are_searched(conn: Connection) -> None:
    rows = conn.execute(select(lib.works.c.lang, lib.works.c.searched, lib.works.c.status)).all()
    searched = {row.lang for row in rows if row.searched}
    assert searched == {"hi", "sa", "en"}
    assert len({row.lang for row in rows}) == 10
    assert [row.status for row in rows if row.status == "excluded"] == ["excluded"]


def test_the_latest_run_over_an_unchanged_export_changed_nothing(conn: Connection) -> None:
    # Only a second run of the same code over the same export must change nothing. A run on new
    # code may change rows on purpose: the run for D-66 changed 776 data issues (#262).
    runs = conn.execute(
        select(
            lib.ingest_runs.c.run_id,
            lib.ingest_runs.c.file_hashes,
            lib.ingest_runs.c.code_commit,
            lib.ingest_runs.c.counts,
        )
        .where(lib.ingest_runs.c.status == "done")
        .order_by(lib.ingest_runs.c.run_id.desc())
        .limit(2)
    ).all()
    if len(runs) < 2 or runs[0].file_hashes != runs[1].file_hashes:
        pytest.skip("run the ingest twice on the same export first")
    if runs[0].code_commit is None or runs[0].code_commit != runs[1].code_commit:
        pytest.skip("the last two runs used different code: run the ingest again on this commit")
    latest = runs[0].counts
    print(f"\nrun {runs[0].run_id}: built {latest['built']}, changed {latest['changed']}")
    assert latest["built"] in (FULL_BUILT, MINI_BUILT)  # a full or a mini build, exactly
    assert set(latest["changed"].values()) == {0}
