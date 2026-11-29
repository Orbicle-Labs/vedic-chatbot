"""D-59: the rule that finds mantras whose seer, deity and metre cells look shifted. Invented
names only."""

from __future__ import annotations

from vedic.db.lib_tables import ISSUE_KINDS
from vedic.library.shifted import (
    MIN_SEEN,
    SHIFTED_KIND,
    DetailCells,
    home_columns,
    shifted_mantras,
)

SEER, DEITY, METRE = "सुकविः", "कलशः", "वेणुका"


def normal(n: int) -> list[DetailCells]:
    return [DetailCells(f"rig/1/1/{i}", SEER, DEITY, METRE) for i in range(1, n + 1)]


def test_a_value_belongs_to_the_column_it_is_most_often_in() -> None:
    homes = home_columns(normal(3))
    assert homes == {SEER: "seer", DEITY: "deity", METRE: "metre"}


def test_a_value_seen_fewer_than_min_seen_times_has_no_column() -> None:
    assert home_columns(normal(MIN_SEEN - 1)) == {}


def test_a_mantra_whose_cells_moved_one_column_is_found() -> None:
    moved = DetailCells("atharva/15/1/1", seer=DEITY, deity=METRE, metre=SEER)
    found = shifted_mantras([*normal(5), moved])
    assert list(found) == ["atharva/15/1/1"]
    assert found["atharva/15/1/1"].startswith(
        "the deity cell holds a metre; the metre cell holds a seer"
    )


def test_either_sign_alone_is_enough() -> None:
    deity_holds_metre = DetailCells("atharva/14/1/1", SEER, METRE, None)
    metre_holds_seer = DetailCells("atharva/16/1/1", None, None, SEER)
    found = shifted_mantras([*normal(5), deity_holds_metre, metre_holds_seer])
    assert set(found) == {"atharva/14/1/1", "atharva/16/1/1"}


def test_a_seer_who_is_also_a_deity_is_not_a_shift() -> None:
    # A deity can be the seer of a hymn, so a seer cell holding a deity is not counted.
    seer_is_deity = DetailCells("rig/10/1/1", DEITY, DEITY, METRE)
    assert shifted_mantras([*normal(5), seer_is_deity]) == {}


def test_empty_cells_are_never_a_shift() -> None:
    assert shifted_mantras([*normal(5), DetailCells("sama/1", None, None, None)]) == {}


def test_the_issue_table_allows_the_kind() -> None:
    # The ingest failed once on the database's check of the kinds; migration 0004 adds it.
    assert SHIFTED_KIND in ISSUE_KINDS
