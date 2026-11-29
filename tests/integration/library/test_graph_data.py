"""A2.6 on the real library: the graph queries B and C call, so they write no SQL of their own.
Reads the local database.

    uv run pytest -m data tests/integration/library/test_graph_data.py -s

Compares IDs and counts only, never text.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, func, inspect, select, text
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_read
from vedic.db import lib_tables as lib

pytestmark = pytest.mark.data

SERIES = "rigveda-hindi"
SERIES_WORKS = 5
TWIN_PAIRS = 9  # every Sanskrit work has a Hindi twin (A1.3)


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("passages", schema="lib"):
        connection.close()
        pytest.skip("migration 0002 is not applied to this database")
    if not connection.execute(select(func.count()).select_from(lib.passages)).scalar_one():
        connection.close()
        pytest.skip("no passages yet")
    yield connection
    connection.close()


def test_commentaries_for_a_mantra_are_its_records_with_text(conn: Connection) -> None:
    mantras = ["rig/1/1/1", "atharva/1/16/0/3", "sama/1"]
    found = lib_read.commentaries_for([*mantras, "rig/99/1/1"])
    assert set(found) == set(mantras)  # an unknown mantra is left out
    for mantra_id, rows in found.items():
        expected = conn.execute(
            text("select count(*) from lib.records where mantra_id = :m and text <> ''"),
            {"m": mantra_id},
        ).scalar_one()
        assert len(rows) == expected
        assert [(r.work_id, r.occurrence) for r in rows] == sorted(
            (r.work_id, r.occurrence) for r in rows
        )
    assert {r.lang for r in found["rig/1/1/1"]} > {"hi", "sa", "en"}  # every language
    print(f"\ncommentaries on rig/1/1/1: {len(found['rig/1/1/1'])}")


def test_the_mini_scope_gives_only_mini_mantras(conn: Connection) -> None:
    mini = conn.execute(select(lib.mantras.c.mantra_id).where(lib.mantras.c.in_mini).limit(1))
    other = conn.execute(
        select(lib.mantras.c.mantra_id).where(lib.mantras.c.in_mini.is_(False)).limit(1)
    )
    inside, outside = mini.scalar_one(), other.scalar_one()
    found = lib_read.commentaries_for([inside, outside], scope="mini")
    assert set(found) == {inside}


def test_a_twin_passage_comes_from_the_twin_work_on_the_same_mantra(conn: Connection) -> None:
    pairs = conn.execute(
        text(
            "select w.work_id, w.twin_work_id from lib.works w where w.twin_work_id is not null"
            " order by w.work_id"
        )
    ).all()
    assert len(pairs) == TWIN_PAIRS
    for sanskrit, hindi in pairs:
        for asked_work, twin_work in ((sanskrit, hindi), (hindi, sanskrit)):
            passage = conn.execute(
                text(
                    "select p.passage_id, p.mantra_id from lib.passages p where p.work_id = :w"
                    " and p.searched and exists (select 1 from lib.passages t"
                    " where t.work_id = :t and t.mantra_id = p.mantra_id and t.searched)"
                    " order by p.passage_id limit 1"
                ),
                {"w": asked_work, "t": twin_work},
            ).one()
            twins = lib_read.twin_passages([passage.passage_id])[passage.passage_id]
            assert twins, (asked_work, twin_work)
            assert {t.work_id for t in twins} == {twin_work}
            assert {t.mantra_id for t in twins} == {passage.mantra_id}


def test_a_passage_without_a_twin_work_gets_none(conn: Connection) -> None:
    passage_id = conn.execute(
        text(
            "select p.passage_id from lib.passages p join lib.works w on w.work_id = p.work_id"
            " where w.twin_work_id is null and not exists (select 1 from lib.works o"
            " where o.twin_work_id = w.work_id) order by p.passage_id limit 1"
        )
    ).scalar_one()
    assert lib_read.twin_passages([passage_id, "0" * 20]) == {passage_id: []}


def test_the_series_holds_its_five_works_in_order(conn: Connection) -> None:
    works = (
        conn.execute(
            select(lib.works.c.work_id)
            .where(lib.works.c.series_id == SERIES)
            .order_by(lib.works.c.series_order)
        )
        .scalars()
        .all()
    )
    assert len(works) == SERIES_WORKS
    found = lib_read.series_for([works[2], "rig-nothing"])
    assert found == {works[2]: list(works)}
    alone = conn.execute(
        select(lib.works.c.work_id).where(lib.works.c.series_id.is_(None)).limit(1)
    ).scalar_one()
    assert lib_read.series_for([alone]) == {alone: [alone]}
