"""D-59 and D-66: the left-out Atharvaveda block, and the name check that first found it.
Invented names only."""

from __future__ import annotations

from vedic.db.lib_tables import ISSUE_KINDS
from vedic.library.shifted import (
    MIN_SEEN,
    SHIFTED_KIND,
    DetailCells,
    home_columns,
    in_block,
    name_signs,
    shifted_mantras,
)

SEER, DEITY, METRE = "सुकविः", "कलशः", "वेणुका"


def normal(n: int) -> list[DetailCells]:
    return [DetailCells(f"rig/1/1/{i}", SEER, DEITY, METRE) for i in range(1, n + 1)]


# The left-out block (D-66)


def test_every_mantra_of_atharvaveda_kands_14_to_18_is_left_out_whatever_its_cells() -> None:
    as_headed = [DetailCells(f"atharva/{k}/1/1", SEER, DEITY, METRE) for k in range(14, 19)]
    paryay_zero = DetailCells("atharva/16/4/0/2", SEER, DEITY, METRE)
    found = shifted_mantras([*as_headed, paryay_zero])
    assert set(found) == {m.mantra_id for m in [*as_headed, paryay_zero]}
    assert all("D-66" in why for why in found.values())


def test_19_71_1_stays_left_out_and_the_rest_of_kand_19_does_not() -> None:
    kept = DetailCells("atharva/19/71/1", SEER, METRE, None)
    neighbour = DetailCells("atharva/19/71/2", SEER, METRE, None)
    assert list(shifted_mantras([kept, neighbour])) == ["atharva/19/71/1"]


def test_the_list_is_by_reference_so_shifted_looking_cells_elsewhere_are_not_left_out() -> None:
    # D-66 gives a fixed list. A shift found elsewhere goes to the lead; it is not left out
    # by itself.
    moved = [
        DetailCells("atharva/13/1/1", DEITY, METRE, SEER),
        DetailCells("atharva/19/1/1", DEITY, METRE, SEER),
        DetailCells("rig/14/1/1", DEITY, METRE, SEER),
    ]
    assert shifted_mantras([*normal(5), *moved]) == {}


def test_the_block_is_known_by_veda_and_kand_only() -> None:
    assert in_block("atharva/14/1/1") and in_block("atharva/18/4/89")
    assert not in_block("atharva/13/9/9") and not in_block("atharva/19/1/1")
    assert not in_block("yajur/15/1") and not in_block("atharva") and not in_block("atharva/x/1")


# The name check of D-59, kept as a check of the export


def test_a_value_belongs_to_the_column_it_is_most_often_in() -> None:
    homes = home_columns(normal(3))
    assert homes == {SEER: "seer", DEITY: "deity", METRE: "metre"}


def test_a_value_seen_fewer_than_min_seen_times_has_no_column() -> None:
    assert home_columns(normal(MIN_SEEN - 1)) == {}


def test_a_mantra_whose_cells_moved_one_column_shows_both_signs() -> None:
    moved = DetailCells("atharva/15/1/1", seer=DEITY, deity=METRE, metre=SEER)
    found = name_signs([*normal(5), moved])
    assert found == {"atharva/15/1/1": "the deity cell holds a metre; the metre cell holds a seer"}


def test_either_sign_alone_is_enough() -> None:
    deity_holds_metre = DetailCells("atharva/14/1/1", SEER, METRE, None)
    metre_holds_seer = DetailCells("atharva/16/1/1", None, None, SEER)
    found = name_signs([*normal(5), deity_holds_metre, metre_holds_seer])
    assert set(found) == {"atharva/14/1/1", "atharva/16/1/1"}


def test_a_seer_who_is_also_a_deity_is_not_a_sign() -> None:
    # A deity can be the seer of a hymn, so a seer cell holding a deity is not counted.
    seer_is_deity = DetailCells("rig/10/1/1", DEITY, DEITY, METRE)
    assert name_signs([*normal(5), seer_is_deity]) == {}


def test_empty_cells_are_never_a_sign() -> None:
    assert name_signs([*normal(5), DetailCells("sama/1", None, None, None)]) == {}


def test_the_issue_table_allows_the_kind() -> None:
    # The ingest failed once on the database's check of the kinds; migration 0004 adds it.
    assert SHIFTED_KIND in ISSUE_KINDS
