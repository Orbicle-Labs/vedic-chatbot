"""4.1 on the real library: a list question that names a Veda lists that Veda's mantras only.
Reads the local database.

    uv run pytest -m data tests/integration/search/test_list_vedas_data.py -s

The expected IDs come from the `veda` column of `lib.mantras`, not from the mantra ID that the
list route reads. Names are read from the database and handed back as the question, so no
library text is written here, and only counts are printed.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.exc import OperationalError

from vedic.answer.lists import FIRST_ROW_SHOWN, ListFinder, Listing, shown_list
from vedic.answer.services import db_list_finder
from vedic.core.database import get_engine
from vedic.db import lib_tables as lib
from vedic.library.lists import name_key, split_names
from vedic.library.shifted import DetailCells, shifted_mantras

pytestmark = pytest.mark.data

VEDAS = ("rig", "sama", "yajur", "atharva")
EN = {"rig": "Rigveda", "sama": "Samaveda", "yajur": "Yajurveda", "atharva": "Atharvaveda"}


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


class Library:
    """What the expectations are read from: each mantra's Veda by its own column, and, by the
    lists' loose key, the deity and seer names of the mantras that D-66 leaves in the lists."""

    def __init__(self, engine: Engine, scope: str) -> None:
        m = lib.mantras
        with engine.connect() as conn:
            rows = conn.execute(
                select(m.c.mantra_id, m.c.veda, m.c.deity, m.c.seer, m.c.metre, m.c.in_mini)
            ).all()
        shifted = shifted_mantras(
            [DetailCells(r.mantra_id, r.seer, r.deity, r.metre) for r in rows]
        )
        self.veda_of = {r.mantra_id: r.veda for r in rows}
        self.mini = {r.mantra_id for r in rows if r.in_mini}
        # kind -> key -> Veda -> mantras, and kind -> key -> spelling -> mantras.
        self.by_key: dict[str, dict[str, Counter[str]]] = {
            "deity": defaultdict(Counter),
            "seer": defaultdict(Counter),
        }
        self._spellings: dict[str, dict[str, Counter[str]]] = {
            "deity": defaultdict(Counter),
            "seer": defaultdict(Counter),
        }
        for r in rows:
            if r.mantra_id in shifted or (scope == "mini" and not r.in_mini):
                continue
            for kind in ("deity", "seer"):
                for name in split_names(getattr(r, kind)):
                    self.by_key[kind][name_key(name)][r.veda] += 1
                    self._spellings[kind][name_key(name)][name] += 1

    def spelling(self, kind: str, key: str) -> str:
        """The spelling of a key that most mantras carry."""
        spellings = self._spellings[kind][key]
        return min(spellings, key=lambda name: (-spellings[name], name))

    def busiest(self, kind: str) -> str:
        """The name of this kind on the most mantras, among names found in every Veda."""
        keys = self.by_key[kind]
        found = [key for key, vedas in keys.items() if len(vedas) == len(VEDAS)]
        return self.spelling(kind, max(found, key=lambda key: (sum(keys[key].values()), key)))


@pytest.fixture(scope="module", params=["full", "mini"])
def scope(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(scope="module")
def library(engine: Engine, scope: str) -> Library:
    return Library(engine, scope)


@pytest.fixture(scope="module")
def find(engine: Engine, scope: str) -> ListFinder:
    return db_list_finder("full" if scope == "full" else "mini")


def deity_question(name: str, veda: str | None) -> str:
    where = f" of the {EN[veda]}" if veda else ""
    return f"Which mantras{where} have {name} as their deity?"


def test_a_deity_list_for_one_veda_is_that_vedas_share_of_the_whole(
    library: Library, find: ListFinder, scope: str
) -> None:
    name = library.busiest("deity")
    every = find(deity_question(name, None))
    assert every is not None
    expected = {veda: [m for m in every.ids() if library.veda_of[m] == veda] for veda in VEDAS}
    counts = {}
    for veda in VEDAS:
        listing = find(deity_question(name, veda))
        if not expected[veda]:  # no mantra of this name in the Veda: no list (4.1)
            assert listing is None, veda
            counts[veda] = 0
            continue
        assert listing is not None, veda
        assert listing.ids() == expected[veda], veda
        assert listing.vedas == (veda,)
        counts[veda] = listing.total
    print(f"\n{scope}: all Vedas {every.total}, by Veda {counts}")
    assert sum(counts.values()) == every.total
    assert counts["rig"] < every.total and counts["sama"] < every.total  # the defect of 4.1
    if scope == "mini":
        assert set(every.ids()) <= library.mini


def test_both_hindi_scripts_and_a_veda_alias_give_the_same_list(
    library: Library, find: ListFinder
) -> None:
    name = library.busiest("deity")
    english = find(deity_question(name, "rig"))
    assert english is not None
    for question in (
        f"ऋग्वेद के कौन से मंत्र {name} देवता के हैं?",
        f"Rigved ke kaun se mantra {name} devata ke hain?",
        f"Which mantras of the Rig Veda have {name} as their deity?",
    ):
        listing = find(question)
        assert listing is not None
        assert listing.ids() == english.ids()


def test_the_first_page_and_the_count_shown_are_of_the_veda_asked(
    library: Library, find: ListFinder
) -> None:
    listing = find(deity_question(library.busiest("deity"), "rig"))
    assert listing is not None
    shown = shown_list(listing, script="Latn")
    assert shown.total == listing.total and shown.rows[0].count == listing.total
    references = shown.rows[0].references
    assert len(references) == min(listing.total, FIRST_ROW_SHOWN)
    assert {library.veda_of[r.mantra_id] for r in references} == {"rig"}
    assert shown.complete  # no Atharvaveda mantra can be left out of a Rigveda list


def test_the_atharva_veda_named_in_a_question_is_never_read_as_a_seer(
    library: Library, find: ListFinder
) -> None:
    keys = library.by_key["seer"]
    in_atharva = [key for key, vedas in keys.items() if vedas["atharva"]]
    seer = library.spelling("seer", max(in_atharva, key=lambda key: (keys[key]["atharva"], key)))
    listing: Listing | None = find(f"Which mantras of the Atharva Veda have {seer} as their seer?")
    assert listing is not None
    assert name_key(listing.name) == name_key(seer)
    assert {library.veda_of[m] for m in listing.ids()} == {"atharva"}


def test_a_name_with_no_mantra_in_the_veda_asked_gives_no_list(
    library: Library, find: ListFinder, scope: str
) -> None:
    keys = library.by_key["deity"]
    only_rig = sorted(
        (key for key, vedas in keys.items() if set(vedas) == {"rig"} and vedas["rig"] >= 5),
        key=lambda key: (-keys[key]["rig"], key),
    )
    for key in only_rig:
        name = library.spelling("deity", key)
        every = find(deity_question(name, None))
        if every is not None and {library.veda_of[m] for m in every.ids()} == {"rig"}:
            assert find(deity_question(name, "sama")) is None
            return
    pytest.skip(f"no deity of the Rigveda alone in the {scope} scope")
