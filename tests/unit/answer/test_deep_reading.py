"""6.3: the deep path's bounded reading, behind a switch. Today's reading (mantra by mantra in
rank order until the token limit) stays the default. The bounded reading shares the limit across
the plan's parts and, within a part, across every mantra's works, a whole record at a time, so
one part or one work cannot take it all. Records are never cut, passage IDs are unchanged, and
the order read is today's. Invented rows only."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from vedic.answer.collect import (
    DOCUMENT_OVERHEAD_TOKENS,
    DeepSettings,
    estimate_tokens,
    read_bounded,
    read_chosen,
    read_whole,
)
from vedic.answer.references import WorkNames
from vedic.contracts.models import Passage

TEXT = "x" * 27  # 11 tokens by the estimate
COST = estimate_tokens(TEXT) + DOCUMENT_OVERHEAD_TOKENS  # one passage: 161 tokens


def record(mantra: str, work: str, number: int, size: int = 1) -> list[Passage]:
    """A record of `size` passages of one work on one mantra."""
    return [
        Passage(
            passage_id=f"{mantra}|{work}|{number}#{n}",
            record_id=f"{work}|{mantra}|{number}",
            mantra_id=mantra,
            work_id=work,
            lang="en",
            text=TEXT,
        )
        for n in range(1, size + 1)
    ]


def library_order(passages: Sequence[Passage]) -> list[Passage]:
    """As session A gives them: by work, then record, then passage."""
    return sorted(passages, key=lambda p: (p.work_id, p.record_id, p.passage_id))


def works(read: Sequence[Passage], mantra: str | None = None) -> set[str]:
    return {p.work_id for p in read if mantra is None or p.mantra_id == mantra}


class Library:
    def __init__(self, passages: Sequence[Passage]) -> None:
        self.rows = library_order(passages)

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [p for p in self.rows if p.mantra_id in mantra_ids]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


# One mantra: work "a" has five records, the works "b" to "d" one each.
ONE_MANTRA = library_order(
    [p for n in range(1, 6) for p in record("m/1", "a", n)]
    + [p for w in "bcd" for p in record("m/1", w, 1)]
)


def test_today_s_reading_stays_the_default() -> None:
    assert DeepSettings().reading == "rank"
    assert DeepSettings.from_pipeline().reading == "rank"  # no config key: the lead's default
    library = Library(ONE_MANTRA)
    budget = 4 * COST
    today = asyncio.run(read_chosen(library, ["m/1"], max_tokens=budget))
    assert today == read_whole(ONE_MANTRA, ["m/1"], max_tokens=budget)
    assert works(today) == {"a"}  # today one work takes the whole limit


def test_one_work_cannot_take_the_whole_limit() -> None:
    read = read_bounded(ONE_MANTRA, ["m/1"], max_tokens=4 * COST)
    assert works(read) == {"a", "b", "c", "d"}  # every work once before any twice
    assert len(read) == 4


# Two parts: part 1's best mantra has many works; part 2's mantra comes later in rank order.
TWO_PARTS = library_order(
    [p for w in "abcdefgh" for p in record("m/1", w, 1)]
    + [p for w in "pq" for p in record("m/2", w, 1)]
)
PARTS = (("m/1",), ("m/2",))


def test_one_part_cannot_take_the_whole_limit() -> None:
    budget = 6 * COST
    today = read_whole(TWO_PARTS, ["m/1", "m/2"], max_tokens=budget)
    assert {p.mantra_id for p in today} == {"m/1"}  # part 2 reads nothing today
    read = read_bounded(TWO_PARTS, ["m/1", "m/2"], max_tokens=budget, parts=PARTS)
    assert works(read, "m/2") == {"p", "q"} and len(works(read, "m/1")) == 4
    assert len(read) == 6


def test_what_a_small_part_leaves_goes_to_the_others() -> None:
    read = read_bounded(TWO_PARTS, ["m/1", "m/2"], max_tokens=9 * COST, parts=PARTS)
    assert len(works(read, "m/2")) == 2 and len(works(read, "m/1")) == 7  # 9 records in all


def test_records_are_whole_never_cut_and_the_next_ones_are_still_tried() -> None:
    rows = library_order(
        record("m/1", "a", 1, size=3)  # 483 tokens: never fits below
        + record("m/1", "b", 1)
        + record("m/1", "c", 1)
    )
    read = read_bounded(rows, ["m/1"], max_tokens=2 * COST + 10)
    assert [p.work_id for p in read] == ["b", "c"]
    whole = read_bounded(rows, ["m/1"], max_tokens=5 * COST)
    assert sum(p.work_id == "a" for p in whole) == 3  # a record comes whole or not at all


def test_the_order_read_is_today_s_and_the_ids_are_unchanged() -> None:
    read = read_bounded(TWO_PARTS, ["m/2", "m/1"], max_tokens=6 * COST, parts=PARTS[::-1])
    mantras = [p.mantra_id for p in read]
    assert mantras == sorted(mantras, key=["m/2", "m/1"].index)  # rank order of the mantras
    for mantra in ("m/1", "m/2"):
        mine = [p for p in read if p.mantra_id == mantra]
        assert mine == [p for p in TWO_PARTS if p in mine]  # library order within a mantra
    assert {p.passage_id for p in read} <= {p.passage_id for p in TWO_PARTS}


def test_a_mantra_in_two_parts_counts_in_the_part_where_it_ranks_best() -> None:
    rows = library_order([p for w in "abcd" for p in record("m/1", w, 1)] + record("m/2", "p", 1))
    parts = (("m/2", "m/1"), ("m/1",))  # m/1 ranks first in part 2
    read = read_bounded(rows, ["m/1", "m/2"], max_tokens=2 * COST, parts=parts)
    assert {p.mantra_id for p in read} == {"m/1", "m/2"}  # one record each: two parts


def test_without_parts_every_mantra_is_one_part_s() -> None:
    read = read_bounded(TWO_PARTS, ["m/1", "m/2"], max_tokens=4 * COST)
    assert len(read) == 4 and works(read, "m/2") == {"p", "q"}  # works in turn, both mantras


def test_the_bounded_reading_is_chosen_by_the_switch() -> None:
    library = Library(TWO_PARTS)
    settings = DeepSettings(reading="bounded")
    read = asyncio.run(
        read_chosen(
            library,
            ["m/1", "m/2"],
            max_tokens=6 * COST,
            reading=settings.reading,
            parts=PARTS,
        )
    )
    assert read == read_bounded(TWO_PARTS, ["m/1", "m/2"], max_tokens=6 * COST, parts=PARTS)
