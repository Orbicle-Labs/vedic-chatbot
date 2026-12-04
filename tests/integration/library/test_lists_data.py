"""A2.0 on the real library: the lists of D-54 through `vedic.db.lib_read.mantras_listed`, with
the metre families of D-58 and the left-out Atharvaveda mantras of D-59 and D-66. Reads the local
database.

    uv run pytest -m data tests/integration/library/test_lists_data.py -s

Compares IDs and counts only, never text: a name or a pada form is read from the database
and handed back as the question, so no library text is written here.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import NamedTuple

import pytest
from sqlalchemy import Engine, case, func, inspect, select
from sqlalchemy.exc import OperationalError

from vedic.core.database import get_engine
from vedic.db import lib_tables as lib
from vedic.db.lib_read import detail_corrections, list_index, mantras_listed
from vedic.library.corrections import known_words
from vedic.library.lists import (
    NAME_KINDS,
    ListKind,
    exact_form,
    is_question_word,
    name_key,
    pada_forms,
    split_names,
    word_key,
)
from vedic.library.shifted import DetailCells, name_signs, shifted_mantras

pytestmark = pytest.mark.data

MANTRAS = 20_380
MINI = 1_012
SHIFTED = 776  # D-66 (#224): Atharvaveda kands 14 to 18, and 19/71/1
BY_KAND = {14: 139, 15: 220, 16: 103, 17: 30, 18: 283, 19: 1}
NAME_SIGNS = 663  # D-59's name check on the export of 17 November (#62)
BUILD_SECONDS = 30  # the full index, read once per process; it took 4 to 8 s on the Data laptop

# Questions that name no deity, seer or metre, in English, Roman Hindi and Hindi.
NO_NAME = (
    "Which mantras are in the list?",
    "How many mantras are there in all?",
    "Give me the list of all the mantras",
    "kaun se mantra hain, sabhi ki suchi batao",
    "सभी मंत्रों की सूची बताइए",
    "कितने मन्त्र हैं और कौन से हैं?",
)


class Row(NamedTuple):
    mantra_id: str
    ref_parts: list[int]
    deity: str | None
    seer: str | None
    metre: str | None
    pada: str
    in_mini: bool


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
def ordered(engine: Engine) -> list[Row]:
    m = lib.mantras
    veda = case({"rig": 0, "sama": 1, "yajur": 2, "atharva": 3}, value=m.c.veda)
    stmt = select(
        m.c.mantra_id, m.c.ref_parts, m.c.deity, m.c.seer, m.c.metre, m.c.pada, m.c.in_mini
    ).order_by(veda, m.c.seq)
    with engine.connect() as conn:
        return [Row(*row) for row in conn.execute(stmt)]


@pytest.fixture(scope="module")
def shifted(ordered: list[Row]) -> set[str]:
    return set(
        shifted_mantras([DetailCells(r.mantra_id, r.seer, r.deity, r.metre) for r in ordered])
    )


def test_the_index_reads_every_mantra_of_a_scope_once(engine: Engine) -> None:
    list_index.cache_clear()
    start = time.perf_counter()
    counts = list_index(engine, "full").counts()
    seconds = time.perf_counter() - start
    print(f"\nfull index in {seconds:.1f} s: {counts}")
    assert counts["mantras"] == MANTRAS
    assert seconds < BUILD_SECONDS
    assert list_index(engine, "mini").counts()["mantras"] == MINI


def test_the_left_out_mantras_are_the_776_of_d66(ordered: list[Row], shifted: set[str]) -> None:
    kands = Counter(r.ref_parts[0] for r in ordered if r.mantra_id in shifted)
    print(f"\nleft out by kand: {dict(sorted(kands.items()))}")
    assert len(shifted) == SHIFTED
    assert all(mantra_id.startswith("atharva/") for mantra_id in shifted)
    assert dict(kands) == BY_KAND


def test_the_name_check_finds_nothing_outside_the_left_out_mantras(
    ordered: list[Row], shifted: set[str]
) -> None:
    # A fresh export with shifted cells elsewhere fails here and goes to the lead (D-66).
    signs = name_signs([DetailCells(r.mantra_id, r.seer, r.deity, r.metre) for r in ordered])
    outside = sorted(set(signs) - shifted)
    print(f"\nname signs: {len(signs)}, outside the left-out mantras: {outside[:20]}")
    assert outside == []
    assert len(signs) == NAME_SIGNS


@pytest.mark.parametrize("kind", NAME_KINDS)
def test_every_stored_name_finds_every_mantra_that_carries_it_and_no_shifted_one(
    engine: Engine, ordered: list[Row], shifted: set[str], kind: ListKind
) -> None:
    # D-70 (#283): a left-out mantra is listed only under a field the source confirms.
    known = known_words(
        DetailCells(r.mantra_id, r.seer, r.deity, r.metre)
        for r in ordered
        if r.mantra_id not in shifted
    )
    fixed = detail_corrections(engine, [r for r in ordered if r.mantra_id in shifted], known)
    corrected = {(found.mantra_id, found.field) for found in fixed}
    expected: dict[str, set[str]] = defaultdict(set)
    by_form: dict[str, set[str]] = defaultdict(set)  # a deity's or seer's row (#265)
    for row in ordered:
        if row.mantra_id not in shifted:
            for name in split_names(getattr(row, kind)):
                expected[name].add(row.mantra_id)
                by_form[exact_form(name)].add(row.mantra_id)
    # A left-out mantra's confirmed field is listed under its corrected value (D-70, 373a9e9),
    # so its form's row holds it too.
    for found in fixed:
        if found.field == kind:
            for name in split_names(found.value):
                by_form[exact_form(name)].add(found.mantra_id)
    missed, widened, skipped, leaked = [], [], 0, 0
    for name, mantra_ids in expected.items():
        if is_question_word(name):  # a name that is also a word of every question
            skipped += 1
            continue
        rows = mantras_listed(kind, name, engine=engine)
        if not rows or not mantra_ids <= set(rows[0].mantra_ids):
            missed.append(len(mantra_ids))
        elif kind != "metre" and set(rows[0].mantra_ids) != by_form[exact_form(name)]:
            widened.append(len(rows[0].mantra_ids) - len(by_form[exact_form(name)]))
        leaked += sum(
            1
            for row in rows
            for mantra_id in shifted.intersection(row.mantra_ids)
            if (mantra_id, kind) not in corrected
        )
    print(
        f"\n{kind}: {len(expected):,} names, {skipped} skipped as question words,"
        f" {len(missed)} missed ({sum(missed)} mantras), {len(widened)} first rows wider"
        f" than their form, {leaked} shifted mantras listed"
    )
    unlisted = [
        found.mantra_id
        for found in fixed
        if found.field == kind
        and found.mantra_id
        not in {
            m for row in mantras_listed(kind, found.value, engine=engine) for m in row.mantra_ids
        }
    ]
    print(f"{kind}: {sum(f.field == kind for f in fixed)} corrected, {len(unlisted)} not listed")
    assert unlisted == []  # every corrected field is in its list
    assert missed == []
    assert widened == []  # the named form's row holds only its own mantras
    assert skipped <= 2
    assert leaked == 0


def test_a_main_metre_gives_its_family_and_a_variant_itself(
    engine: Engine, ordered: list[Row], shifted: set[str]
) -> None:
    metres = Counter(
        name for r in ordered if r.mantra_id not in shifted for name in split_names(r.metre)
    )
    main = metres.most_common(1)[0][0]  # the most common stored metre name is a main metre
    rows = mantras_listed("metre", main, engine=engine)
    family = [name_key(row.name) for row in rows]
    print(f"\nthe most common metre: {len(rows)} names, {[len(r.mantra_ids) for r in rows[:5]]}")
    assert len(rows) > 10
    assert all(name_key(main) in key for key in family)
    counts = [len(row.mantra_ids) for row in rows[1:]]
    assert counts == sorted(counts, reverse=True)
    variant = rows[1].name
    assert [row.name for row in mantras_listed("metre", variant, engine=engine)] == [variant]


def test_every_pada_form_finds_every_mantra_that_holds_it(
    engine: Engine, ordered: list[Row]
) -> None:
    expected: dict[str, set[str]] = defaultdict(set)
    for row in ordered:
        for form in pada_forms(row.pada):
            expected[form].add(row.mantra_id)
    missed = 0
    for form, mantra_ids in expected.items():
        rows = mantras_listed("word", form, engine=engine)
        right = len(rows) == 1 and word_key(rows[0].name) == word_key(form)
        if not right or not mantra_ids <= set(rows[0].mantra_ids):
            missed += 1
    print(f"\nword: {len(expected):,} forms, {missed} missed")
    assert missed == 0


def test_a_list_is_in_veda_and_reference_order(engine: Engine, ordered: list[Row]) -> None:
    position = {row.mantra_id: i for i, row in enumerate(ordered)}
    deities = Counter(name for row in ordered for name in split_names(row.deity))
    rows = mantras_listed("deity", deities.most_common(1)[0][0], engine=engine)
    assert rows and len(rows[0].mantra_ids) > 100
    places = [position[mantra_id] for mantra_id in rows[0].mantra_ids]
    assert places == sorted(places)


def test_the_mini_scope_lists_only_mini_mantras(
    engine: Engine, ordered: list[Row], shifted: set[str]
) -> None:
    mini = {row.mantra_id for row in ordered if row.in_mini}
    names = {
        name
        for row in ordered
        if row.in_mini and row.mantra_id not in shifted
        for name in split_names(row.deity)
    }
    for name in sorted(name for name in names if not is_question_word(name))[:200]:
        small = mantras_listed("deity", name, scope="mini", engine=engine)
        full = mantras_listed("deity", name, scope="full", engine=engine)
        assert small and full
        assert set(small[0].mantra_ids) <= mini
        assert set(small[0].mantra_ids) <= set(full[0].mantra_ids)


@pytest.mark.parametrize("question", NO_NAME)
def test_a_question_that_names_nobody_finds_no_name(engine: Engine, question: str) -> None:
    for kind in NAME_KINDS:
        rows = mantras_listed(kind, question, engine=engine)
        assert rows == [], f"{kind}: {rows[0].typed!r} matched" if rows else ""
