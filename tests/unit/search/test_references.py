"""The reference parser, on invented reference strings."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.search.references import (
    InvalidReference,
    ParsedReference,
    invalid_references,
    parse_references,
)

CASES_FILE = Path(__file__).with_name("reference_cases.txt")


def load_cases() -> list[tuple[str, list[str]]]:
    cases = []
    for line in CASES_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        text, expected = line.split(" => ")
        cases.append((text, [] if expected == "-" else expected.split(",")))
    return cases


CASES = load_cases()


def test_there_are_at_least_200_invented_cases() -> None:
    assert len(CASES) >= 200


@pytest.mark.parametrize(("text", "expected"), CASES, ids=[text for text, _ in CASES])
def test_every_invented_case_parses_as_expected(text: str, expected: list[str]) -> None:
    assert [ref.key for ref in parse_references(text)] == expected


def test_a_reference_knows_whether_it_names_one_mantra() -> None:
    [mantra, hymn] = parse_references("Rigveda 1.1.1 and Rigveda 10.129")
    assert mantra.full and mantra.parts == (1, 1, 1)
    assert not hymn.full and hymn.parts == (10, 129)


def test_three_and_four_part_atharvaveda_references_are_both_mantras() -> None:
    assert all(ref.full for ref in parse_references("AV 3.20.8 and AV 8.10.4.15"))


def test_the_span_covers_the_whole_expression() -> None:
    text = "Please explain Rigveda 10.129.1 today"
    [ref] = parse_references(text)
    assert text[ref.start : ref.end] == "Rigveda 10.129.1"


def test_the_span_of_a_reference_before_its_veda_starts_at_the_numbers() -> None:
    text = "What does 10.129.1 of the Rigveda say?"
    [ref] = parse_references(text)
    assert text[ref.start : ref.end] == "10.129.1 of the Rigveda"


def test_devanagari_digits_keep_the_span_in_place() -> None:
    text = "ऋग्वेद १०.१२९.१ का अर्थ"
    [ref] = parse_references(text)
    assert text[ref.start : ref.end] == "ऋग्वेद १०.१२९.१"


def test_the_same_reference_twice_is_returned_once() -> None:
    assert [ref.key for ref in parse_references("RV 1.1.1, again RV 1.1.1")] == ["rig/1/1/1"]


def test_a_reference_is_a_frozen_value() -> None:
    [ref] = parse_references("Rigveda 1.1.1")
    assert isinstance(ref, ParsedReference)
    with pytest.raises(ValueError, match="frozen"):
        ref.parts = (2, 2, 2)  # type: ignore[misc]


# #353: a Veda named with numbers no mantra can have. Invented reference strings only.

INVALID = [
    ("Rigveda 11.1.5", [("rig", (11, 1, 5))]),
    ("RV XI.1.1", [("rig", (11, 1, 1))]),
    ("ऋग्वेद मंडल ११ सूक्त १ मंत्र ५", [("rig", (11, 1, 5))]),
    ("Rigveda mandala 11", [("rig", (11,))]),
    ("Rigveda 0.1.1", [("rig", (0, 1, 1))]),
    ("Rigveda 1.1000.1", [("rig", (1, 1000, 1))]),
    ("Rigveda 10.129.1.5", [("rig", (10, 129, 1, 5))]),
    ("Yajurveda 41.1", [("yajur", (41, 1))]),
    ("Atharvaveda 21.1.1", [("atharva", (21, 1, 1))]),
    ("Samaveda mantra 1876", [("sama", (1876,))]),
    ("what does 11.1.5 of the Rigveda say", [("rig", (11, 1, 5))]),
]

NOT_INVALID = [
    "Rigveda 2024",  # one bare number may be a year
    "In 2024 the Rigveda was studied",
    "Samaveda has 1875 mantras",
    "Rigveda 11",
    "Samaveda 1876",
    "11.1.5",  # no Veda named
    "Version 1.2.3 of the app",
    "Atharvaveda mandala 3 sukta 20 mantra 8",  # a label the Veda does not have
    "Rigveda IIII.1.1",
]


@pytest.mark.parametrize(("text", "expected"), INVALID, ids=[text for text, _ in INVALID])
def test_a_named_reference_no_mantra_can_have_is_reported_and_not_parsed(
    text: str, expected: list[tuple[str, tuple[int, ...]]]
) -> None:
    assert [(ref.veda, ref.parts) for ref in invalid_references(text)] == expected
    assert parse_references(text) == []


@pytest.mark.parametrize("text", NOT_INVALID)
def test_a_bare_number_a_year_or_a_label_the_veda_lacks_is_not_reported(text: str) -> None:
    assert invalid_references(text) == []


def test_no_valid_case_reports_an_invalid_reference() -> None:
    for text, expected in CASES:
        if expected:
            assert invalid_references(text) == [], text


def test_a_valid_and_an_invalid_reference_are_each_reported_on_their_own_side() -> None:
    text = "Compare Rigveda 1.1.1 with Rigveda 11.1.1"
    assert [ref.key for ref in parse_references(text)] == ["rig/1/1/1"]
    [bad] = invalid_references(text)
    assert (bad.veda, bad.parts) == ("rig", (11, 1, 1))
    assert text[bad.start : bad.end] == "Rigveda 11.1.1"


def test_an_invalid_reference_named_twice_is_reported_once() -> None:
    assert len(invalid_references("Rigveda 11.1.5, again Rigveda 11.1.5")) == 1


def test_an_invalid_reference_is_a_frozen_value_with_no_key() -> None:
    [bad] = invalid_references("Rigveda 11.1.5")
    assert isinstance(bad, InvalidReference) and not hasattr(bad, "key")
    with pytest.raises(ValueError, match="frozen"):
        bad.parts = (1, 1, 1)  # type: ignore[misc]
