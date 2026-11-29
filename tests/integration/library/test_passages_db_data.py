"""A1.4 on the real export: the passages stored in lib. Reads the local database only. Needs
`uv run vedic lib ingest` and `uv run vedic lib passages` to have run.

    uv run pytest -m data tests/integration/library/test_passages_db_data.py -s

Prints counts only, never text.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, func, inspect, select, text
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_read
from vedic.db import lib_tables as lib
from vedic.library.build import passage_rows
from vedic.library.records import Section

pytestmark = pytest.mark.data
LANGS = frozenset({"hi", "sa", "en"})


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
        pytest.skip("run uv run vedic lib passages first")
    yield connection
    connection.close()


def test_every_passage_is_the_record_text_at_its_stored_position(conn: Connection) -> None:
    wrong = conn.execute(
        text(
            "select count(*) from lib.passages p join lib.records r using (record_id)"
            " where substr(r.text, p.start_pos + 1, p.end_pos - p.start_pos) <> p.text"
        )
    ).scalar_one()
    total, searched = conn.execute(
        select(func.count(), func.count().filter(lib.passages.c.searched))
    ).one()
    print(f"\npassages {total:,}, searched {searched:,}")
    assert wrong == 0


def test_only_records_that_name_one_mantra_and_have_text_have_passages(conn: Connection) -> None:
    stray = conn.execute(
        text(
            "select count(*) from lib.passages p join lib.records r using (record_id)"
            " where r.mantra_id is null or r.text = '' or r.mantra_id <> p.mantra_id"
        )
    ).scalar_one()
    missing = conn.execute(
        text(
            "select count(*) from lib.records r where r.mantra_id is not null and r.text <> ''"
            " and not exists (select 1 from lib.passages p where p.record_id = r.record_id)"
        )
    ).scalar_one()
    assert (stray, missing) == (0, 0)


def test_cutting_again_gives_exactly_the_stored_ids(conn: Connection) -> None:
    """What a second `vedic lib passages` would write equals what is stored: same IDs, same
    numbering, same positions. Checked on one work of each Veda and on the anthologies."""
    works = conn.execute(
        text(
            "select distinct on (veda) work_id, veda, searched from lib.works"
            " where lang in ('hi', 'sa', 'en') and status <> 'excluded'"
            " order by veda, data_rows desc"
        )
    ).all()
    assert len(works) == 5
    for work in works:
        records = conn.execute(
            select(lib.records.c.record_id, lib.records.c.mantra_id, lib.records.c.text).where(
                lib.records.c.work_id == work.work_id,
                lib.records.c.mantra_id.is_not(None),
                lib.records.c.text != "",
            )
        ).all()
        sections: dict[str, list[Section]] = defaultdict(list)
        for row in conn.execute(
            select(lib.sections).join(lib.records).where(lib.records.c.work_id == work.work_id)
        ).all():
            sections[row.record_id].append(
                Section(row.column_name, row.lang, row.start_pos, row.end_pos)
            )
        again = sorted(
            (row["passage_id"], row["record_id"], row["ordinal"], row["start_pos"], row["end_pos"])
            for record in records
            for row in passage_rows(
                record.record_id,
                record.mantra_id,
                work.work_id,
                record.text,
                sections[record.record_id],
                work.searched,
                LANGS,
            )
        )
        p = lib.passages
        stored = sorted(
            tuple(row)
            for row in conn.execute(
                select(
                    p.c.passage_id, p.c.record_id, p.c.ordinal, p.c.start_pos, p.c.end_pos
                ).where(p.c.work_id == work.work_id)
            ).all()
        )
        assert again == stored, work.work_id


def test_passages_can_be_read_by_id(conn: Connection) -> None:
    ids = [r[0] for r in conn.execute(select(lib.passages.c.passage_id).limit(5)).all()]
    found = lib_read.passages_by_ids([*ids, "0" * 20])
    assert set(found) == set(ids)
    assert all(row.text and row.mantra_id and row.work_id for row in found.values())
