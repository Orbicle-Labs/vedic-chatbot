"""A2.1 on the real library: every mantra's words are in kb.pada_words with a search key.
Reads the local database.

    uv run vedic lib words
    uv run pytest -m data tests/integration/library/test_words_data.py -s

Compares counts only, never text.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, func, inspect, select, text
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import kb_tables as kb
from vedic.db import lib_tables as lib
from vedic.library.words import word_rows

pytestmark = pytest.mark.data

MANTRAS = 20_380
WITHOUT_PADA = 5


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("pada_words", schema="kb"):
        connection.close()
        pytest.skip("migration 0005 is not applied to this database")
    if not connection.execute(select(func.count()).select_from(kb.pada_words)).scalar_one():
        connection.close()
        pytest.skip("run `vedic lib words` first")
    yield connection
    connection.close()


def test_every_mantra_with_pada_text_has_its_words(conn: Connection) -> None:
    with_words = conn.execute(
        select(func.count(func.distinct(kb.pada_words.c.mantra_id)))
    ).scalar_one()
    without = conn.execute(
        select(func.count()).select_from(lib.mantras).where(lib.mantras.c.pada == "")
    ).scalar_one()
    print(f"\nmantras with words {with_words:,}, without pada text {without}")
    assert with_words + without == MANTRAS
    assert without == WITHOUT_PADA


def test_the_stored_words_are_the_words_of_the_pada_text(conn: Connection) -> None:
    m, w = lib.mantras, kb.pada_words
    stored: dict[str, list[tuple[int, str, str]]] = {}
    for row in conn.execute(select(w.c.mantra_id, w.c.position, w.c.form, w.c.search_key)):
        stored.setdefault(row.mantra_id, []).append((row.position, row.form, row.search_key))
    wrong = 0
    for mantra_id, pada in conn.execute(select(m.c.mantra_id, m.c.pada)):
        want = [(r["position"], r["form"], r["search_key"]) for r in word_rows(mantra_id, pada)]
        wrong += sorted(stored.get(mantra_id, [])) != want
    assert wrong == 0


def test_every_word_has_a_search_key(conn: Connection) -> None:
    empty = conn.execute(
        text("select count(*) from kb.pada_words where search_key = '' or form = ''")
    ).scalar_one()
    assert empty == 0
