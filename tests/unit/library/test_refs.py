"""Reading the mantra reference cell."""

from __future__ import annotations

import pytest

from vedic.core.ids import mantra_id
from vedic.library.refs import parse_ref, ref_text, vedas_for


@pytest.mark.parametrize(
    ("cell", "parts"),
    [
        ("1/2/3", (1, 2, 3)),
        (" 01 / 2 /\t3 ", (1, 2, 3)),
        ("1/2/3 ॥ 3 ॥", (1, 2, 3)),
        ("1/2/3॥॥", (1, 2, 3)),
        ("१/२", (1, 2)),
        ("1245", (1245,)),
        ("8/10/4/15", (8, 10, 4, 15)),
    ],
)
def test_a_reference_cell_gives_its_numbers(cell: str, parts: tuple[int, ...]) -> None:
    assert parse_ref(cell) == parts


@pytest.mark.parametrize("cell", ["", "  ", "1.2.3", "1/2/3/4/5", "1//2", "/1/2", "abc", "1/2a"])
def test_a_cell_that_is_not_a_reference_gives_none(cell: str) -> None:
    assert parse_ref(cell) is None


def test_a_reference_has_one_canonical_form() -> None:
    assert ref_text((1, 2, 3)) == "1/2/3"
    assert ref_text(parse_ref(" 001/02 ") or ()) == "1/2"


@pytest.mark.parametrize(
    ("parts", "vedas"),
    [
        ((5,), ("sama",)),
        ((5, 6), ("yajur",)),
        ((5, 6, 7), ("rig", "atharva")),
        ((5, 6, 7, 8), ("atharva",)),
        ((), ()),
        ((1, 2, 3, 4, 5), ()),
    ],
)
def test_the_shape_of_a_reference_names_its_possible_vedas(
    parts: tuple[int, ...], vedas: tuple[str, ...]
) -> None:
    assert vedas_for(parts) == vedas


@pytest.mark.parametrize("parts", [(4,), (4, 5), (4, 5, 6), (4, 5, 6, 7)])
def test_every_possible_veda_accepts_the_reference_as_a_mantra_id(parts: tuple[int, ...]) -> None:
    for veda in vedas_for(parts):
        assert mantra_id(veda, parts).startswith(f"{veda}/")
