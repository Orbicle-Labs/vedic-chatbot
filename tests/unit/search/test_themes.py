"""Theme retrieval (B3.1) on invented tags: invented topic and mantra IDs, no library text."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
import structlog

from vedic.knowledge.for_search import TopicTag
from vedic.search import themes
from vedic.search.themes import TagsByTopic, TopicFinder, rank_mantras, topic_finder


@dataclass(frozen=True)
class Tag:
    mantra_id: str
    rank: int
    evidence_works: tuple[str, ...] = ()


TAGS: TagsByTopic = {
    "t001": [Tag("rig/1/1/1", 1, ("w1", "w2")), Tag("rig/1/1/2", 2, ("w1",))],
    "t002": [Tag("rig/1/1/2", 1, ("w1",)), Tag("rig/2/1/1", 5, ("w1",))],
    "t003": [],
}


def test_one_topic_gives_its_mantras_strongest_tag_first() -> None:
    assert rank_mantras(TAGS, ["t001"]) == ["rig/1/1/1", "rig/1/1/2"]


def test_a_mantra_strong_on_two_asked_topics_comes_first() -> None:
    # rig/1/1/2: 1/2 + 1 = 1.5; rig/1/1/1: 1; rig/2/1/1: 1/5
    assert rank_mantras(TAGS, ["t001", "t002"]) == ["rig/1/1/2", "rig/1/1/1", "rig/2/1/1"]


def test_strong_on_one_topic_comes_before_weak_on_two() -> None:
    tags: TagsByTopic = {
        "t001": [Tag("rig/1/1/1", 1), Tag("rig/3/1/1", 5)],
        "t002": [Tag("rig/3/1/1", 5)],
    }
    assert rank_mantras(tags, ["t001", "t002"]) == ["rig/1/1/1", "rig/3/1/1"]


def test_equal_strength_goes_to_the_mantra_more_works_agree_on() -> None:
    tags: TagsByTopic = {
        "t001": [Tag("rig/1/1/1", 1, ("w1",)), Tag("rig/1/1/2", 1, ("w1", "w2", "w2"))]
    }
    assert rank_mantras(tags, ["t001"]) == ["rig/1/1/2", "rig/1/1/1"]


def test_a_full_tie_keeps_the_order_session_a_gives() -> None:
    tags: TagsByTopic = {"t001": [Tag("sama/9", 2, ("w1",)), Tag("rig/1/1/1", 2, ("w2",))]}
    assert rank_mantras(tags, ["t001"]) == ["sama/9", "rig/1/1/1"]


def test_equal_sums_of_different_ranks_tie_exactly() -> None:
    # 1/2 + 1/6 and 1/3 + 1/3 are both 2/3: the tie goes to the works, not to rounding.
    tags: TagsByTopic = {
        "t001": [Tag("rig/1/1/1", 2), Tag("rig/1/1/2", 3, ("w1", "w2"))],
        "t002": [Tag("rig/1/1/1", 6), Tag("rig/1/1/2", 3, ("w1", "w2"))],
    }
    assert rank_mantras(tags, ["t001", "t002"]) == ["rig/1/1/2", "rig/1/1/1"]


def test_a_topic_asked_twice_counts_once() -> None:
    assert rank_mantras(TAGS, ["t002", "t002", "t001"]) == rank_mantras(TAGS, ["t002", "t001"])


@pytest.mark.parametrize("topic_ids", [[], ["t003"], ["t999"]])
def test_no_topics_an_empty_topic_or_an_unknown_one_give_nothing(topic_ids: list[str]) -> None:
    assert rank_mantras(TAGS, topic_ids) == []


def test_the_finder_answers_from_the_tags_it_was_given() -> None:
    finder = TopicFinder(TAGS)
    assert finder(["t001"]) == ["rig/1/1/1", "rig/1/1/2"]
    assert finder.tagged == 3
    assert finder.topics == ("t001", "t002", "t003")


def test_the_finder_reads_the_tags_once_for_its_scope() -> None:
    scopes: list[str] = []

    def read(scope: str) -> TagsByTopic:
        scopes.append(scope)
        return TAGS

    finder = topic_finder("mini", read_tags=read)
    finder(["t001"])
    finder(["t002"])
    assert scopes == ["mini"]


def test_a_store_that_cannot_be_read_gives_no_tags_and_is_logged() -> None:
    def read(scope: str) -> TagsByTopic:
        raise FileNotFoundError("no cards.jsonl")

    with structlog.testing.capture_logs() as logs:
        finder = topic_finder("full", read_tags=read)
    assert finder(["t001"]) == [] and finder.tagged == 0 and finder.topics == ()
    assert logs == [
        {
            "event": "theme_tags_unavailable",
            "scope": "full",
            "error": "FileNotFoundError",
            "log_level": "warning",
        }
    ]


def test_a_broken_store_still_fails_the_build() -> None:
    def read(scope: str) -> TagsByTopic:
        raise ValueError("a line that is not JSON")

    with pytest.raises(ValueError, match="not JSON"):
        topic_finder("mini", read_tags=read)


def test_session_a_s_tags_rank_as_they_are() -> None:
    def tag(topic: str, mantra: str, rank: int, works: tuple[str, ...]) -> TopicTag:
        return TopicTag(
            topic_id=topic,
            mantra_id=mantra,
            rank=rank,
            card_id=f"card-{mantra}",
            topics_version="v-test",
            evidence=tuple(f"p{i}" for i in range(len(works))),
            evidence_works=works,
        )

    tags: dict[str, list[TopicTag]] = {
        "t001": [tag("t001", "rig/1/1/1", 2, ("w1",)), tag("t001", "rig/1/1/2", 2, ("w1", "w2"))]
    }
    assert TopicFinder(tags)(["t001"]) == ["rig/1/1/2", "rig/1/1/1"]


def test_by_default_the_finder_asks_session_a_for_every_topic_of_the_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[object, str]] = []

    def every(topic_ids: object, scope: str) -> TagsByTopic:
        asked.append((topic_ids, scope))
        return TAGS

    monkeypatch.setattr(themes, "mantras_for_topics", every)
    assert topic_finder("mini")(["t001"]) == ["rig/1/1/1", "rig/1/1/2"]
    assert asked == [(None, "mini")]
