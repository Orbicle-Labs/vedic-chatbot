"""A1.5 on the real export: same-text groups, neighbours and coverage. Reads the local database.

    uv run pytest -m data tests/integration/library/test_structure_data.py -s

Prints IDs and counts only, never text.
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

SAME_TEXT_MANTRAS = 2755  # as C2 found
SERIES = "rigveda-hindi"


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("mantras", schema="lib"):
        connection.close()
        pytest.skip("migration 0002 is not applied to this database")
    if not connection.execute(select(func.count()).select_from(lib.mantras)).scalar_one():
        connection.close()
        pytest.skip("nothing ingested yet")
    yield connection
    connection.close()


def test_2755_mantras_sit_in_a_same_text_group(conn: Connection) -> None:
    in_group = conn.execute(
        text(
            "select count(*) from lib.mantras m where exists (select 1 from lib.mantras o"
            " where o.group_id = m.group_id and o.mantra_id <> m.mantra_id)"
        )
    ).scalar_one()
    cross_veda = conn.execute(
        text(
            "select count(*) from lib.mantras m where exists (select 1 from lib.mantras o"
            " where o.group_id = m.group_id and o.veda <> m.veda)"
        )
    ).scalar_one()
    print(f"\nin a same-text group {in_group:,}, with another Veda {cross_veda:,}")
    assert in_group == SAME_TEXT_MANTRAS


def test_a_group_is_named_by_its_first_mantra_in_veda_order(conn: Connection) -> None:
    wrong = conn.execute(
        text(
            "select count(*) from lib.mantras m join lib.mantras g on g.mantra_id = m.group_id"
            " where g.group_id <> g.mantra_id"
            " or array_position(array['rig','sama','yajur','atharva'], g.veda)"
            "  > array_position(array['rig','sama','yajur','atharva'], m.veda)"
        )
    ).scalar_one()
    assert wrong == 0


def test_same_text_mantras_are_symmetric(conn: Connection) -> None:
    some = (
        conn.execute(text("select mantra_id from lib.mantras where group_id <> mantra_id limit 20"))
        .scalars()
        .all()
    )
    groups = lib_read.same_text_mantras(some)
    for mid, others in groups.items():
        assert others, mid
        back = lib_read.same_text_mantras(others)
        assert all(mid in back[other] for other in others)
    assert lib_read.same_text_mantras(["rig/99/1/1"]) == {}


def test_neighbours_follow_the_reference_inside_a_hymn(conn: Connection) -> None:
    found = lib_read.neighbours(["rig/1/1/1", "rig/1/1/2", "rig/1/2/1", "atharva/1/16/0/3"])
    assert found["rig/1/1/1"][0] is None
    assert found["rig/1/1/1"][1] == "rig/1/1/2"
    assert found["rig/1/1/2"][0] == "rig/1/1/1"
    assert found["rig/1/2/1"][0] is None  # a new hymn starts
    prev, nxt = found["atharva/1/16/0/3"]
    assert prev is None or prev.startswith("atharva/1/16/0/")
    assert nxt is None or nxt.startswith("atharva/1/16/0/")


def test_coverage_names_every_work_that_comments_on_a_mantra(conn: Connection) -> None:
    works = lib_read.works_for_mantra("rig/1/1/1")
    assert works and all(w.title for w in works)
    coverage = lib_read.coverage_by_work()
    series = (
        conn.execute(select(lib.works.c.work_id).where(lib.works.c.series_id == SERIES))
        .scalars()
        .all()
    )
    print(f"\nworks with coverage {len(coverage)}, series works {len(series)}")
    assert all(coverage[work] > 0 for work in series)
    assert sum(1 for w in works if w.work_id in series) == 1  # the series covers it once
