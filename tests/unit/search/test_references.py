"""The reference parser, on invented reference strings."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.search.references import ParsedReference, parse_references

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
