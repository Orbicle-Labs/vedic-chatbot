"""A2.0 on the real library: the lists of D-54 through `vedic.db.lib_read.mantras_listed`.
Reads the local database.

    uv run pytest -m data tests/integration/library/test_lists_data.py -s

Compares IDs and counts only, never text: a name or a pada form is read from the database
and handed back as the question, so no library text is written here.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, case, func, inspect, select
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib
from vedic.db.lib_read import list_index, mantras_listed
from vedic.library.lists import (
    NAME_KINDS,
    ListKind,
    is_question_word,
    pada_forms,
    split_names,
    word_key,
)

pytestmark = pytest.mark.data

MANTRAS = 20_380
MINI = 1_012
BUILD_SECONDS = 30  # the full index, read once per process; it took 4 s on the Data laptop

# Questions that name no deity, seer or metre, in English, Roman Hindi and Hindi.
NO_NAME = (
    "Which mantras are in the list?",
    "How many mantras are there in all?",
    "Give me the list of all the mantras",
    "kaun se mantra hain, sabhi ki suchi batao",
    "सभी मंत्रों की सूची बताइए",
    "कितने मन्त्र हैं और कौन से हैं?",
)


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    engine = get_engine()
    try:
        with engine.connect() as conn:
            if not inspect(conn).has_table("mantras", schema="lib"):
                pytest.skip("migration 0002 is not applied to this database")
            if not conn.execute(select(func.count()).select_from(lib.mantras)).scalar_one():
                pytest.skip("nothing ingested yet")
    except OperationalError:
        pytest.skip("no database")
    yield engine


@pytest.fixture(scope="module")
def ordered(engine: Engine) -> list[tuple[str, str | None, str | None, str | None, str, bool]]:
    m = lib.mantras
    veda = case({"rig": 0, "sama": 1, "yajur": 2, "atharva": 3}, value=m.c.veda)
    stmt = select(m.c.mantra_id, m.c.deity, m.c.seer, m.c.metre, m.c.pada, m.c.in_mini).order_by(
        veda, m.c.seq
    )
    with engine.connect() as conn:
        return [tuple(row) for row in conn.execute(stmt)]  # type: ignore[misc]


def test_the_index_reads_every_mantra_of_a_scope_once(engine: Engine) -> None:
    list_index.cache_clear()
    start = time.perf_counter()
    counts = list_index(engine, "full").counts()
    seconds = time.perf_counter() - start
    print(f"\nfull index in {seconds:.1f} s: {counts}")
    assert counts["mantras"] == MANTRAS
    assert seconds < BUILD_SECONDS
    assert list_index(engine, "mini").counts()["mantras"] == MINI


@pytest.mark.parametrize("kind", NAME_KINDS)
def test_every_stored_name_finds_every_mantra_that_carries_it(
    engine: Engine,
    ordered: list[tuple[str, str | None, str | None, str | None, str, bool]],
    kind: ListKind,
) -> None:
    column = {"deity": 1, "seer": 2, "metre": 3}[kind]
    expected: dict[str, set[str]] = defaultdict(set)
    for row in ordered:
        for name in split_names(row[column]):
            expected[name].add(row[0])
    missed, skipped = [], 0
    for name, mantra_ids in expected.items():
        if is_question_word(name):  # a name that is also a word of every question
            skipped += 1
            continue
        found = mantras_listed(kind, name, engine=engine)
        if found is None or not mantra_ids <= set(found.mantra_ids):
            missed.append(len(mantra_ids))
    print(
        f"\n{kind}: {len(expected):,} names, {skipped} skipped as question words,"
        f" {len(missed)} missed ({sum(missed)} mantras)"
    )
    assert missed == []
    assert skipped <= 2


def test_every_pada_form_finds_every_mantra_that_holds_it(
    engine: Engine, ordered: list[tuple[str, str | None, str | None, str | None, str, bool]]
) -> None:
    expected: dict[str, set[str]] = defaultdict(set)
    for row in ordered:
        for form in pada_forms(row[4]):
            expected[form].add(row[0])
    missed = 0
    for form, mantra_ids in expected.items():
        found = mantras_listed("word", form, engine=engine)
        right = found is not None and word_key(found.name) == word_key(form)
        if not right or not mantra_ids <= set(found.mantra_ids):  # type: ignore[union-attr]
            missed += 1
    print(f"\nword: {len(expected):,} forms, {missed} missed")
    assert missed == 0


def test_a_list_is_in_veda_and_reference_order(
    engine: Engine, ordered: list[tuple[str, str | None, str | None, str | None, str, bool]]
) -> None:
    position = {row[0]: i for i, row in enumerate(ordered)}
    deities = Counter(name for row in ordered for name in split_names(row[1]))
    biggest = deities.most_common(1)[0][0]
    found = mantras_listed("deity", biggest, engine=engine)
    assert found is not None and len(found.mantra_ids) > 100
    places = [position[mantra_id] for mantra_id in found.mantra_ids]
    assert places == sorted(places)


def test_the_mini_scope_lists_only_mini_mantras(
    engine: Engine, ordered: list[tuple[str, str | None, str | None, str | None, str, bool]]
) -> None:
    mini = {row[0] for row in ordered if row[5]}
    names = {name for row in ordered if row[5] for name in split_names(row[1])}
    for name in sorted(names)[:200]:
        small = mantras_listed("deity", name, scope="mini", engine=engine)
        full = mantras_listed("deity", name, scope="full", engine=engine)
        assert small is not None and full is not None
        assert set(small.mantra_ids) <= mini
        assert set(small.mantra_ids) <= set(full.mantra_ids)


@pytest.mark.parametrize("question", NO_NAME)
def test_a_question_that_names_nobody_finds_no_name(engine: Engine, question: str) -> None:
    for kind in NAME_KINDS:
        found = mantras_listed(kind, question, engine=engine)
        assert found is None, f"{kind}: {found.typed!r} matched" if found else ""
