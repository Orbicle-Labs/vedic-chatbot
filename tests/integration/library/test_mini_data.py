"""A1.6 on the real export: the mini list in config/tables.yaml is C2's test corpus, and the
database marks exactly those mantras. Reads the local database.

    uv run pytest -m data tests/integration/library/test_mini_data.py

Compares IDs and counts only, never text.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, func, inspect, select
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib
from vedic.library.mini import MINI_SIZE, mini_order
from vedic.library.tables import load_tables

pytestmark = pytest.mark.data

ELIGIBLE_MANTRAS = 20380  # every mantra has a Hindi, Sanskrit or English passage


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


def test_the_config_list_is_the_first_1012_mantras_in_c2s_order(conn: Connection) -> None:
    p = lib.passages
    eligible = [
        row.mantra_id
        for row in conn.execute(
            select(p.c.mantra_id).where(p.c.lang.in_(("hi", "sa", "en"))).distinct()
        )
        if row.mantra_id is not None
    ]
    assert len(eligible) == ELIGIBLE_MANTRAS
    assert list(load_tables().mini_library) == mini_order(eligible)[:MINI_SIZE]


def test_the_database_marks_exactly_the_mini_mantras(conn: Connection) -> None:
    m = lib.mantras
    marked = {row.mantra_id for row in conn.execute(select(m.c.mantra_id).where(m.c.in_mini))}
    assert marked == set(load_tables().mini_library)
