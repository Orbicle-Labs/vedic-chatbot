"""4.3: the pool of a named mantra's commentaries. Today's allocation takes the first passages in
the library's order (work, record, passage), so a work late in that order can be left out
whole. The balanced allocation, behind a switch that stays off, gives every named mantra and
every work its turn, and an explicitly named commentator first. Invented rows only."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from vedic.answer.paths import MAX_PASSAGES, NAMED_ALLOCATION, named_pool
from vedic.answer.references import WorkNames
from vedic.contracts.models import Passage

MANTRAS = ("rig/1/1/1", "rig/1/1/2")
WORKS = tuple(f"Work{n:02d}" for n in range(1, 13))  # Work12 is last in storage order
PER_GROUP = 10  # passages of each work on each mantra: 2 x 12 x 10 = 240, three pools' worth


def passage(mantra_id: str, work_id: str, n: int) -> Passage:
    return Passage(
        passage_id=f"{work_id}-{mantra_id.replace('/', '.')}-{n:02d}",
        record_id=f"{work_id}|{mantra_id}|1",
        mantra_id=mantra_id,
        work_id=work_id,
        lang="hi",
        text=f"invented passage {n}",
    )


class Library:
    """The library's order: by work, then record, then passage, across the mantras asked."""

    def __init__(self, passages: Sequence[Passage]) -> None:
        self.rows = sorted(passages, key=lambda p: (p.work_id, p.record_id, p.passage_id))
        self.asked: list[list[str]] = []

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        self.asked.append(list(mantra_ids))
        return [p for p in self.rows if p.mantra_id in mantra_ids]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


LIBRARY = Library(
    [passage(m, w, n) for m in MANTRAS for w in WORKS for n in range(1, PER_GROUP + 1)]
)


def works(pool: Sequence[object]) -> set[tuple[str, str]]:
    return {(c.passage.mantra_id, c.passage.work_id) for c in pool}  # type: ignore[attr-defined]


def test_today_s_allocation_stays_the_default_and_leaves_late_works_out() -> None:
    assert NAMED_ALLOCATION == "storage"
    pool = named_pool(LIBRARY, MANTRAS)
    assert [c.passage for c in pool] == LIBRARY.rows[:MAX_PASSAGES]  # exactly as before 4.3
    assert {w for _, w in works(pool)} == set(WORKS[:4])  # 80 passages reach 4 of 12 works
    assert all(c.arms == ["named"] and c.reason == "same_mantra" for c in pool)


def test_the_balanced_allocation_gives_every_mantra_and_every_work_its_turn() -> None:
    pool = named_pool(LIBRARY, MANTRAS, allocation="balanced")
    assert len(pool) == MAX_PASSAGES
    assert works(pool) == {(m, w) for m in MANTRAS for w in WORKS}  # all 24 groups
    per_group = {
        g: sum(1 for c in pool if (c.passage.mantra_id, c.passage.work_id) == g)
        for g in works(pool)
    }
    assert max(per_group.values()) - min(per_group.values()) <= 1  # 80 over 24: 3 or 4 each
    # Each work's passages are its first ones, and the pool keeps the library's order.
    order = {p.passage_id: i for i, p in enumerate(LIBRARY.rows)}
    assert [order[c.passage.passage_id] for c in pool] == sorted(
        order[c.passage.passage_id] for c in pool
    )
    assert all(int(c.passage.passage_id[-2:]) <= 4 for c in pool)


def test_a_named_commentator_late_in_storage_order_comes_first_whole() -> None:
    today = named_pool(LIBRARY, MANTRAS, work_ids=["Work12"])
    assert not any(c.passage.work_id == "Work12" for c in today)  # today it is left out
    pool = named_pool(LIBRARY, MANTRAS, allocation="balanced", work_ids=["Work12"])
    named = [c for c in pool if c.passage.work_id == "Work12"]
    assert len(named) == 2 * PER_GROUP  # every passage of it on both mantras
    assert works(pool) == {(m, w) for m in MANTRAS for w in WORKS}  # the others still come


def test_two_named_commentators_share_the_pool_before_the_others() -> None:
    small = Library([passage(m, w, n) for m in MANTRAS for w in WORKS for n in range(1, 31)])
    pool = named_pool(small, MANTRAS, allocation="balanced", work_ids=["Work11", "Work12"])
    assert len(pool) == MAX_PASSAGES
    assert {c.passage.work_id for c in pool} == {"Work11", "Work12"}  # 120 named, 80 fit
    counts = {
        g: sum(1 for c in pool if (c.passage.mantra_id, c.passage.work_id) == g)
        for g in works(pool)
    }
    assert set(counts.values()) == {20}  # each of the 4 named groups in turn


def test_a_small_library_is_taken_whole_either_way() -> None:
    small = Library([passage(m, w, 1) for m in MANTRAS for w in WORKS[:3]])
    for allocation in ("storage", "balanced"):
        pool = named_pool(small, MANTRAS, allocation=allocation)  # type: ignore[arg-type]
        assert [c.passage for c in pool] == small.rows


def test_the_mantras_read_are_the_first_three_named_either_way() -> None:
    library = Library([])
    named = ["rig/1/1/1", "rig/1/1/1", "rig/1/1/2", "rig/1/1/3", "rig/1/1/4"]
    for allocation in ("storage", "balanced"):
        named_pool(library, named, allocation=allocation)  # type: ignore[arg-type]
    assert library.asked == [["rig/1/1/1", "rig/1/1/2", "rig/1/1/3"]] * 2


def test_an_unknown_allocation_is_refused() -> None:
    with pytest.raises(ValueError, match="allocation"):
        named_pool(LIBRARY, MANTRAS, allocation="random")  # type: ignore[arg-type]
