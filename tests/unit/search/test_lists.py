"""Noticing a list question (D-54), with a fake of session A's mantras_listed. Invented names
and questions only."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from vedic.search.lists import ListRequest, parse_list_request


@dataclass(frozen=True)
class Row:
    kind: str
    name: str
    typed: str
    mantra_ids: tuple[str, ...] = ("rig/1/1/1",)


# What the fake "tables" hold: kind -> {a form that may be typed: stored name}.
TABLES = {
    "deity": {"Kalpa": "कल्प", "कल्प": "कल्प", "Vayuna": "वयुन", "वयुन": "वयुन"},
    "seer": {"Sudhanva": "सुधन्वा", "सुधन्वा": "सुधन्वा"},
    "metre": {"trinava": "त्रिणव", "त्रिणव": "त्रिणव"},
    "word": {"रथम्": "रथम्"},
}


def fake_lookup(kind: str, text: str, scope: str = "full") -> list[Row]:
    """As session A's mantras_listed after D-58: a list of rows, empty when no name is found.
    A metre gives its family: the main name first, then a variant, with the same `typed`."""
    for typed, name in TABLES.get(kind, {}).items():
        if typed in text:
            rows = [Row(kind=kind, name=name, typed=typed)]
            if kind == "metre":
                rows.append(Row(kind=kind, name=f"नि{name}", typed=typed))
            return rows
    return []


def parse(text: str) -> ListRequest | None:
    return parse_list_request(text, lookup=fake_lookup)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Which mantras are addressed to Kalpa?", ("deity", "Kalpa", "कल्प")),
        ("List of mantras whose deity is Vayuna", ("deity", "Vayuna", "वयुन")),
        ("कल्प देवता के कौन से मंत्र हैं?", ("deity", "कल्प", "कल्प")),
        ("kaun se mantra Sudhanva rishi ke hain", ("seer", "Sudhanva", "सुधन्वा")),
        ("How many mantras are in the trinava metre?", ("metre", "trinava", "त्रिणव")),
        ("त्रिणव छन्द में कितने मंत्र हैं", ("metre", "त्रिणव", "त्रिणव")),
        ("Where does the word रथम् occur?", ("word", "रथम्", "रथम्")),
        ("शब्द रथम् किन मंत्रों में आता है?", ("word", "रथम्", "रथम्")),
        ("Mantras of the seer Sudhanva", ("seer", "Sudhanva", "सुधन्वा")),
        ("Mantras addressed to Kalpa", ("deity", "Kalpa", "कल्प")),
        ("कल्प देवता के मंत्र कौन से हैं?", ("deity", "कल्प", "कल्प")),  # Hindi: the cue after
        ("Kalpa devta ke mantra kaun se hain", ("deity", "Kalpa", "कल्प")),
        ("शब्द रथम् कहाँ आता है?", ("word", "रथम्", "रथम्")),
        ("Which of the mantras are addressed to Kalpa?", ("deity", "Kalpa", "कल्प")),  # A on #385
        ("How many of the hymns are in the trinava metre?", ("metre", "trinava", "त्रिणव")),
        ("Which Rig Veda mantras are addressed to Kalpa?", ("deity", "Kalpa", "कल्प")),
        ("शब्द रथम् किस मंत्र में आता है?", ("word", "रथम्", "रथम्")),
        ("shabd रथम् kis mantra mein aata hai", ("word", "रथम्", "रथम्")),
        ("Which mantras does the seer Sudhanva have?", ("seer", "Sudhanva", "सुधन्वा")),
        # A on #403: a lead-in sentence's "what did" does not reach the next sentence
        ("What did the seer Sudhanva see? Which mantras are his?", ("seer", "Sudhanva", "सुधन्वा")),
    ],
)
def test_a_list_question_is_noticed(question: str, expected: tuple[str, str, str]) -> None:
    request = parse(question)
    assert request is not None
    assert (request.kind, request.typed, request.name) == expected


@pytest.mark.parametrize(
    "question",
    [
        "What does Kalpa mean?",  # no list cue
        "Which mantras talk about rain?",  # a list cue but no kind
        "Which mantras are addressed to Zorvan?",  # a kind, but no such name in the tables
        "Tell me about the deity Kalpa",  # a kind and a name, but no list asked
        "What does the word रथम् mean in these mantras?",  # a meaning, not a list (A on #64)
        "मंत्रों में शब्द रथम् का अर्थ क्या है?",
        "Explain the deity Kalpa in which mantras",
        "",
    ],
)
def test_anything_else_goes_the_normal_way(question: str) -> None:
    assert parse(question) is None


@pytest.mark.parametrize(
    "question",
    [
        "What does the hymn addressed to Kalpa ask for?",  # one hymn, "what" not next to it
        "Why is the deity Kalpa praised by all the seers in this hymn?",
        "In the Kalpa deity hymn, what does the word रथम् stand for?",  # English "what" after
        "कल्प देवता वाले इस मंत्र में साधक किन दो चीज़ों को माँगता है?",  # "किन" far from it
        "The mantra by the seer Sudhanva: which gift does it ask for?",  # "by" after a singular
        "Which two spellings of the word रथम् appear in the old copies?",  # no "where"
        "इस मंत्र में कल्प देवता की किस गुण से स्तुति है?",  # "किस" after the mantra word
        "What is the mantra of the seer Sudhanva about?",  # "the" alone is still counted
        "Which part of the hymn addressed to the god Kalpa asks for rain?",  # A on #388
        "Which line of the mantra by the seer Sudhanva names a chariot?",  # "of the" + singular
        "What kind of the hymn to the deity Kalpa is this?",
        "What do Rig Veda mantras say about the god Kalpa?",  # C on #382: what they say
        "What do mantras say about the deity Vayuna?",
        "What do the mantras of the seer Sudhanva say about rain?",  # "mantras of" after "what do"
    ],
)
def test_a_question_about_one_hymn_is_not_a_list(question: str) -> None:
    """Each has a kind and a stored name. A loose cue, a mantra word and a "what", "all" or
    "किन" anywhere, or "the word ... appear" with no "where", sent such questions to a list
    (C on #382)."""
    assert parse(question) is None


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("Which mantras are addressed to Zorvan?", "deity"),
        ("kaun se mantra Sudhanva rishi ke hain", "seer"),
        ("How many mantras are in the trinava metre?", "metre"),
        ("शब्द रथम् किन मंत्रों में आता है?", "word"),
    ],
)
def test_without_a_lookup_only_the_kind_is_read(question: str, kind: str) -> None:
    request = parse_list_request(question)  # C's flow: A's mantras_listed finds the name
    assert request is not None
    assert (request.kind, request.typed, request.name) == (kind, None, None)


def test_without_a_lookup_no_list_cue_still_means_no_list() -> None:
    assert parse_list_request("Tell me about the deity Kalpa") is None
    assert parse_list_request("Which mantras talk about rain?") is None


def test_with_two_kinds_the_first_named_is_tried_first() -> None:
    request = parse("Which mantras of the seer Sudhanva are addressed to Kalpa?")
    assert request is not None and request.kind == "seer"


def test_a_kind_without_a_stored_name_falls_to_the_next_kind() -> None:
    request = parse("Which mantras of the seer Zorvan are addressed to Kalpa?")
    assert request is not None and (request.kind, request.name) == ("deity", "कल्प")


def test_the_scope_reaches_the_lookup() -> None:
    seen: list[str] = []

    def spy(kind: str, text: str, scope: str = "full") -> list[Row]:
        seen.append(scope)
        return []

    parse_list_request("Which mantras are addressed to Kalpa?", lookup=spy, scope="mini")
    assert seen == ["mini"]


def test_a_request_is_a_frozen_value() -> None:
    request = parse("Which mantras are addressed to Kalpa?")
    assert request is not None
    with pytest.raises(ValueError, match="frozen"):
        request.kind = "seer"  # type: ignore[misc]
