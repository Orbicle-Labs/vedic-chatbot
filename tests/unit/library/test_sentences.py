"""Sentence ends. Tests use invented text only."""

from __future__ import annotations

import pytest

from vedic.library.sentences import sentence_spans


def _sentences(text: str) -> list[str]:
    return [text[a:b] for a, b in sentence_spans(text)]


def test_a_danda_ends_a_sentence() -> None:
    assert _sentences("नदी बहती है। पर्वत ऊँचा है।") == ["नदी बहती है।", "पर्वत ऊँचा है।"]


@pytest.mark.parametrize("end", ["॥१॥", "॥ 12 ॥", "। ३ ।", "॥"])
def test_a_verse_number_between_dandas_stays_with_its_sentence(end: str) -> None:
    assert _sentences(f"पहला भाग {end} दूसरा भाग") == [f"पहला भाग {end}", "दूसरा भाग"]


def test_question_and_exclamation_marks_end_a_sentence() -> None:
    assert _sentences("Why the rain? It falls! Then") == ["Why the rain?", "It falls!", "Then"]


def test_a_full_stop_followed_by_a_space_ends_a_sentence() -> None:
    assert _sentences("The hill is high. The river is wide.") == [
        "The hill is high.",
        "The river is wide.",
    ]


@pytest.mark.parametrize("text", ["Step 3. Walk on", "क्रम ७. आगे चलो", "see v3.2 here"])
def test_a_list_number_or_decimal_point_does_not_end_a_sentence(text: str) -> None:
    assert _sentences(text) == [text]


def test_a_line_break_ends_a_sentence() -> None:
    assert _sentences("first line\nsecond line\n\nthird") == ["first line", "second line", "third"]


def test_spans_hold_no_outer_spaces_and_cover_every_other_character() -> None:
    text = "  एक। दो ॥१॥  तीन?  four. five\n six  "
    spans = sentence_spans(text)
    for a, b in spans:
        assert not text[a].isspace() and not text[b - 1].isspace()
    covered = "".join(text[a:b] for a, b in spans)
    assert [c for c in covered if not c.isspace()] == [c for c in text if not c.isspace()]


def test_empty_or_blank_text_has_no_sentences() -> None:
    assert sentence_spans("") == []
    assert sentence_spans("  \n ") == []
