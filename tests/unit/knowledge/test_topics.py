"""The topic list draft (task A2.3): the sample of subject lines and the checks on a draft.
Invented lines and labels only."""

from __future__ import annotations

import json

from vedic.core.config import REPO_ROOT
from vedic.knowledge import topics
from vedic.knowledge.topics import Topic, TopicListOutput, problems, sample_lines, user_message


def test_the_sample_takes_the_most_frequent_lines_first_with_their_counts() -> None:
    lines = ["दान की महिमा"] * 5 + ["दान  की महिमा"] + ["सूर्य की स्तुति"] * 2 + ["Rain"]
    sample = sample_lines(lines)
    assert sample[0] == ("दान की महिमा", 6)  # spacing does not make another line
    assert sample[1] == ("सूर्य की स्तुति", 2)
    assert ("Rain", 1) in sample


def test_the_rest_comes_in_a_fixed_random_order() -> None:
    lines = [f"line {n}" for n in range(50)]
    first = sample_lines(lines)
    again = sample_lines(reversed(lines))
    assert first == again


def test_a_long_line_is_cut_and_an_empty_one_dropped() -> None:
    sample = sample_lines(["क" * 500, "   ", ""])
    assert sample == [("क" * topics.MAX_LINE_CHARS, 1)]


def test_the_message_gives_a_count_and_a_line_per_row() -> None:
    message = user_message([("दान की महिमा", 6), ("Rain", 1)], 7)
    assert message.endswith("6\tदान की महिमा\n1\tRain")
    assert "from 7 records" in message


def _topic(n: int, parent: int | None = None) -> Topic:
    return Topic(
        id=f"t{n:03d}",
        parent=None if parent is None else f"t{parent:03d}",
        label_hi=f"विषय {n}",
        label_en=f"Topic {n}",
        label_roman=f"vishay {n}",
    )


def _draft(size: int) -> TopicListOutput:
    areas = [_topic(n) for n in range(1, 21)]
    rest = [_topic(n, 1 + n % 20) for n in range(21, size + 1)]
    return TopicListOutput(topics=areas + rest)


def test_a_good_draft_has_no_problems() -> None:
    assert problems(_draft(400)) == []


def test_too_few_or_too_many_topics_are_named() -> None:
    assert problems(_draft(100)) == ["100 topics, not 300 to 500"]
    assert problems(_draft(600)) == ["600 topics, not 300 to 500"]


def test_a_missing_parent_and_a_fourth_level_are_named() -> None:
    draft = _draft(300)
    deep = [_topic(301, 21), _topic(302, 301), _topic(303, 999)]
    found = problems(TopicListOutput(topics=draft.topics[:-3] + deep))
    assert "t302: deeper than 3 levels, or a loop" in found
    assert "t303: its parent t999 is not in the list" in found


def test_the_schema_file_beside_the_prompt_matches_the_model_and_has_no_description() -> None:
    path = REPO_ROOT / "prompts" / "topic_list" / "schema.json"
    schema = TopicListOutput.model_json_schema()
    assert json.loads(path.read_text(encoding="utf-8")) == schema
    assert '"description"' not in json.dumps(schema)
    assert (REPO_ROOT / "prompts" / "topic_list" / "v1.md").is_file()
