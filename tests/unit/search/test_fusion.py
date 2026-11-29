"""Reciprocal rank fusion, on invented IDs."""

from __future__ import annotations

import pytest

from vedic.contracts.models import Hit
from vedic.search.fusion import RRF_K, fuse_mantras, rrf

WEIGHTS = {"exact_mantra": 2.0, "kw_passage": 1.0, "dense_passage": 1.0}


def hit(arm: str, mantra_id: str, rank: int) -> Hit:
    return Hit(
        arm=arm,
        unit="passage",
        unit_id=f"{mantra_id}-{arm}-{rank}",
        mantra_id=mantra_id,
        passage_id=f"{mantra_id}-{arm}-{rank}",
        rank=rank,
        score=0.0,
    )


# ---------------------------------------------------------------- rrf, the C2 port


def test_k_is_60() -> None:
    assert RRF_K == 60


def test_rrf_sums_over_lists() -> None:
    # a = 1/61, b = 2/62, c = 1/63 + 1/61, so c edges past b.
    assert rrf([["a", "b", "c"], ["c", "b"]]) == ["c", "b", "a"]


def test_rrf_weights_change_the_order() -> None:
    rankings = [["a", "b"], ["b", "a"]]
    assert rrf(rankings, weights=[2.0, 1.0]) == ["a", "b"]
    assert rrf(rankings, weights=[1.0, 2.0]) == ["b", "a"]


def test_rrf_breaks_ties_by_id() -> None:
    assert rrf([["b"], ["a"]]) == ["a", "b"]


def test_rrf_keeps_only_the_top() -> None:
    assert rrf([["a", "b", "c"]], top=2) == ["a", "b"]


def test_rrf_refuses_weights_that_do_not_match_the_rankings() -> None:
    with pytest.raises(ValueError, match="2 weights for 1 rankings"):
        rrf([["a"]], weights=[1.0, 2.0])


def test_rrf_of_nothing_is_empty() -> None:
    assert rrf([]) == []


# ---------------------------------------------------------------- fusion at mantra level


def test_an_arm_counts_once_per_mantra_with_its_best_rank_across_forms() -> None:
    # The same arm hit m1 in three forms, at ranks 4, 1 and 7.
    hits = [hit("kw_passage", "m1", 4), hit("kw_passage", "m1", 1), hit("kw_passage", "m1", 7)]
    [fused] = fuse_mantras(hits, WEIGHTS)
    assert fused.mantra_id == "m1"
    assert fused.best_ranks == {"kw_passage": 1}
    assert fused.score == pytest.approx(1 / 61)


def test_score_is_the_weighted_sum_over_arms() -> None:
    hits = [hit("exact_mantra", "m1", 3), hit("kw_passage", "m1", 1), hit("dense_passage", "m1", 2)]
    [fused] = fuse_mantras(hits, WEIGHTS)
    assert fused.best_ranks == {"dense_passage": 2, "exact_mantra": 3, "kw_passage": 1}
    assert fused.score == pytest.approx(2.0 / 63 + 1 / 61 + 1 / 62)


def test_a_mantra_two_arms_agree_on_beats_a_single_top_hit() -> None:
    hits = [hit("kw_passage", "m2", 1), hit("kw_passage", "m1", 2), hit("dense_passage", "m1", 2)]
    assert [m.mantra_id for m in fuse_mantras(hits, WEIGHTS)] == ["m1", "m2"]


def test_a_higher_weight_lifts_its_arm() -> None:
    hits = [hit("kw_passage", "m1", 1), hit("exact_mantra", "m2", 2)]
    assert [m.mantra_id for m in fuse_mantras(hits, WEIGHTS)] == ["m2", "m1"]
    even = dict.fromkeys(WEIGHTS, 1.0)
    assert [m.mantra_id for m in fuse_mantras(hits, even)] == ["m1", "m2"]


def test_only_the_top_mantras_go_forward() -> None:
    hits = [hit("dense_passage", f"m{rank:02d}", rank) for rank in range(1, 21)]
    fused = fuse_mantras(hits, WEIGHTS)
    assert [m.mantra_id for m in fused] == [f"m{rank:02d}" for rank in range(1, 13)]
    assert len(fuse_mantras(hits, WEIGHTS, top=5)) == 5


def test_ties_are_broken_by_mantra_id() -> None:
    hits = [hit("kw_passage", "m-b", 1), hit("dense_passage", "m-a", 1)]
    assert [m.mantra_id for m in fuse_mantras(hits, WEIGHTS)] == ["m-a", "m-b"]


def test_the_order_of_the_hits_does_not_matter() -> None:
    hits = [
        hit("kw_passage", "m1", 3),
        hit("dense_passage", "m2", 1),
        hit("exact_mantra", "m3", 5),
        hit("kw_passage", "m2", 2),
        hit("dense_passage", "m1", 4),
    ]
    assert fuse_mantras(hits, WEIGHTS) == fuse_mantras(list(reversed(hits)), WEIGHTS)


def test_a_hit_from_an_arm_with_no_weight_is_an_error() -> None:
    with pytest.raises(ValueError, match="no weight for arm 'kw_card'"):
        fuse_mantras([hit("kw_card", "m1", 1)], WEIGHTS)


def test_no_hits_gives_no_mantras() -> None:
    assert fuse_mantras([], WEIGHTS) == []
