"""`lib_read.word_meaning_passages` (#342) on the local database: the dictionary of A2.2 read by
search key on given mantras. Needs the library and `kb.word_meanings` built.

    uv run pytest -m data tests/integration/library/test_word_meanings_read_data.py -s

Prints counts only, never text.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_read

pytestmark = pytest.mark.data

SAMPLE = 200

# Entries in searched passages, spread over the dictionary by a hash of their key columns.
_ENTRIES = (
    "select e.search_key, e.mantra_id, p.passage_id, m.in_mini from kb.word_meanings e"
    " join lib.passages p on p.record_id = e.record_id"
    " and e.word_start >= p.start_pos and e.word_start < p.end_pos"
    " join lib.mantras m on m.mantra_id = e.mantra_id"
    " where p.searched"
    " order by md5(e.record_id || ':' || e.position || ':' || e.profile) limit :n"
)


@pytest.fixture(scope="module")
def conn() -> Iterator[Connection]:
    try:
        connection = get_engine().connect()
    except OperationalError:
        pytest.skip("no database")
    if not inspect(connection).has_table("word_meanings", schema="kb"):
        connection.close()
        pytest.skip("the kb migration is not applied to this database")
    if connection.execute(text("select count(*) from kb.word_meanings")).scalar_one() == 0:
        connection.close()
        pytest.skip("build the dictionary first")
    yield connection
    connection.close()


def test_each_entry_is_found_in_the_passage_that_holds_its_word(conn: Connection) -> None:
    entries = conn.execute(text(_ENTRIES), {"n": SAMPLE}).all()
    assert len(entries) == SAMPLE
    for entry in entries:
        found = lib_read.word_meaning_passages(entry.search_key, [entry.mantra_id])
        ids = [row.passage_id for row in found]
        assert entry.passage_id in ids
        assert len(ids) == len(set(ids))
        assert all(row.mantra_id == entry.mantra_id for row in found)
    print(f"\n{len(entries)} entries, each found in its passage")


def test_every_passage_found_holds_an_entry_of_the_key(conn: Connection) -> None:
    entry = conn.execute(text(_ENTRIES), {"n": 1}).one()
    found = lib_read.word_meaning_passages(entry.search_key, [entry.mantra_id])
    holding = conn.execute(
        text(
            "select count(*) from lib.passages p where p.passage_id = any(:ids) and exists ("
            " select 1 from kb.word_meanings e where e.record_id = p.record_id"
            " and e.search_key = :key and e.word_start >= p.start_pos"
            " and e.word_start < p.end_pos)"
        ),
        {"ids": [row.passage_id for row in found], "key": entry.search_key},
    ).scalar_one()
    assert found and holding == len(found)


def test_a_key_no_entry_has_and_a_mantra_outside_the_scope_give_nothing(conn: Connection) -> None:
    entries = conn.execute(text(_ENTRIES), {"n": SAMPLE}).all()
    assert lib_read.word_meaning_passages("no such key at all", [entries[0].mantra_id]) == []
    outside = next(entry for entry in entries if not entry.in_mini)
    assert lib_read.word_meaning_passages(outside.search_key, [outside.mantra_id], "mini") == []
    assert lib_read.word_meaning_passages(outside.search_key, [outside.mantra_id], "full")
