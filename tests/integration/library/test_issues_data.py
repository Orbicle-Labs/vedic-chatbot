"""A1.3 on the real export: the issue rows, the twins, the series and the read functions.
Reads the local database only. Needs `uv run vedic lib ingest` to have run with A1.3's code.

    uv run pytest -m data tests/integration/library/test_issues_data.py -s

Prints names and counts only, never text.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, func, inspect, select, text
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_read
from vedic.db import lib_tables as lib
from vedic.library.shifted import SHIFTED_KIND

pytestmark = pytest.mark.data

# What the C2 file data-issues.csv held, 821 rows in all (DATA_SCOPE 5 and legacy/c2/C).
C2_KINDS = {
    "unclear_veda": 515,
    "verse_missing": 95,
    "unreadable_reference": 3,
    "duplicate_reference_in_work": 205,
    "cell_cut_at_32767": 1,
    "yajurveda_extra_row": 2,
}
SERIES_MANTRAS = 10_548  # the five Hindi Rigveda works together (ARCHITECTURE 4.6)


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("data_issues", schema="lib"):
        connection.close()
        pytest.skip("migration 0002 is not applied to this database")
    if not connection.execute(select(func.count()).select_from(lib.data_issues)).scalar_one():
        connection.close()
        pytest.skip("run the ingest with A1.3's code first")
    yield connection
    connection.close()


def test_the_issue_rows_match_the_821_rows_of_c2(conn: Connection) -> None:
    rows = conn.execute(
        select(lib.data_issues.c.kind, func.count()).group_by(lib.data_issues.c.kind)
    ).all()
    kinds = {row[0]: row[1] for row in rows}
    print(f"\nissue kinds {kinds}")
    assert {kind: kinds.get(kind, 0) for kind in C2_KINDS} == C2_KINDS
    assert sum(C2_KINDS.values()) == 821
    assert set(kinds) - set(C2_KINDS) <= {"filler_only", SHIFTED_KIND}


def test_the_shifted_atharvaveda_mantras_have_their_issue(conn: Connection) -> None:
    """D-59 and D-66: one issue per left-out mantra, all in the Atharvaveda table, none in a
    work."""
    rows = conn.execute(
        select(lib.data_issues.c.mantra_table, lib.data_issues.c.work_id).where(
            lib.data_issues.c.kind == SHIFTED_KIND
        )
    ).all()
    if not rows:
        pytest.skip("run the ingest with A2.0's code first")
    assert len(rows) == 776  # D-66 (#224)
    assert {(row.mantra_table, row.work_id) for row in rows} == {("atharva", None)}


def test_every_unlinked_record_has_its_issue(conn: Connection) -> None:
    missing = conn.execute(
        text(
            "select count(*) from lib.records r where r.mantra_id is null and not exists ("
            " select 1 from lib.data_issues i where i.record_id = r.record_id"
            " and i.kind in ('unreadable_reference', 'unclear_veda', 'verse_missing'))"
        )
    ).scalar_one()
    assert missing == 0


def test_the_nine_sanskrit_works_point_to_a_hindi_twin(conn: Connection) -> None:
    rows = conn.execute(
        text(
            "select s.work_id, h.lang from lib.works s left join lib.works h"
            " on h.work_id = s.twin_work_id where s.lang = 'sa'"
        )
    ).all()
    assert len(rows) == 9
    assert all(row.lang == "hi" for row in rows)


def test_the_five_hindi_rigveda_works_form_one_series(conn: Connection) -> None:
    works = conn.execute(
        select(lib.works.c.work_id, lib.works.c.series_order)
        .where(lib.works.c.series_id == "rigveda-hindi")
        .order_by(lib.works.c.series_order)
    ).all()
    assert [row.series_order for row in works] == [1, 2, 3, 4, 5]
    covered = conn.execute(
        select(func.count(func.distinct(lib.records.c.mantra_id))).where(
            lib.records.c.work_id.in_([row.work_id for row in works]),
            lib.records.c.text != "",
        )
    ).scalar_one()
    print(f"\nseries covers {covered:,} mantras")
    assert covered == SERIES_MANTRAS


def test_the_read_functions_return_names_and_text_by_id(conn: Connection) -> None:
    some_works = [r[0] for r in conn.execute(select(lib.works.c.work_id).limit(3)).all()]
    names = lib_read.works_by_ids([*some_works, "NoSuchWork"])
    assert set(names) == set(some_works)
    assert all(row.title and row.work_id == key for key, row in names.items())
    mantras = lib_read.mantras_by_ids(["rig/1/1/1", "atharva/1/16/0/3", "rig/99/1/1"])
    assert set(mantras) == {"rig/1/1/1", "atharva/1/16/0/3"}
    assert all(row.text and row.pada for row in mantras.values())
    assert lib_read.works_by_ids([]) == {} and lib_read.mantras_by_ids([]) == {}


def test_the_work_names_give_each_twin_either_way_round(conn: Connection) -> None:
    w = lib.works
    pairs = conn.execute(
        select(w.c.work_id, w.c.twin_work_id).where(w.c.twin_work_id.is_not(None))
    ).all()
    assert len(pairs) == 9
    names = lib_read.works_by_ids([work for pair in pairs for work in pair])
    assert all(names[sa].twin == hi and names[hi].twin == sa for sa, hi in pairs)
    sanskrit, hindi = pairs[0]
    assert lib_read.works_by_ids([hindi])[hindi].twin == sanskrit  # asked from the Hindi side
    alone = conn.execute(
        select(w.c.work_id)
        .where(
            w.c.twin_work_id.is_(None),
            w.c.work_id.not_in(select(w.c.twin_work_id).where(w.c.twin_work_id.is_not(None))),
        )
        .limit(1)
    ).scalar_one()
    assert lib_read.works_by_ids([alone])[alone].twin is None
