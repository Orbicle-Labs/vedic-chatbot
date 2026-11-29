"""Passage rows of a stored record. Invented text only."""

from __future__ import annotations

import pytest

from vedic.library.build import fingerprint_line, passage_rows
from vedic.library.records import Section, join_sections

LANGS = frozenset({"hi", "sa", "en"})
RID = "RiverNotesHindi|atharva/1/16/0/3|1"


def _stored(*parts: tuple[str, str, str]) -> tuple[str, list[Section]]:
    record = join_sections(list(parts))
    return record.text, list(record.sections)


def test_passages_are_numbered_and_carry_their_record_work_mantra_and_veda() -> None:
    text, sections = _stored(("Meaning", "hi", "छोटा अर्थ।"), ("Purport", "en", "A short purport."))
    rows = passage_rows(RID, "atharva/1/16/0/3", "RiverNotesHindi", text, sections, True, LANGS)
    assert [(r["ordinal"], r["lang"], r["sections"]) for r in rows] == [
        (1, "hi", ["Meaning"]),
        (2, "en", ["Purport"]),
    ]
    assert {(r["record_id"], r["work_id"], r["mantra_id"], r["veda"]) for r in rows} == {
        (RID, "RiverNotesHindi", "atharva/1/16/0/3", "atharva")
    }
    for row in rows:
        assert text[row["start_pos"] : row["end_pos"]] == row["text"]


def test_sections_in_any_order_give_the_same_passages() -> None:
    text, sections = _stored(("A", "hi", "पहला।"), ("B", "en", "Second."))
    forward = passage_rows(RID, "rig/1/1/1", "W", text, sections, True, LANGS)
    backward = passage_rows(RID, "rig/1/1/1", "W", text, list(reversed(sections)), True, LANGS)
    assert forward == backward


def test_a_passage_is_searched_only_when_its_work_and_its_language_are() -> None:
    text, sections = _stored(("A", "hi", "हिन्दी।"), ("B", "gu", "ગુજરાતી."))
    rows = passage_rows(RID, "rig/1/1/1", "W", text, sections, True, LANGS)
    assert [(r["lang"], r["searched"]) for r in rows] == [("hi", True), ("gu", False)]
    unsearched = passage_rows(RID, "rig/1/1/1", "W", text, sections, False, LANGS)
    assert not any(r["searched"] for r in unsearched)


def test_a_section_outside_the_text_stops_the_build() -> None:
    text, sections = _stored(("A", "hi", "छोटा।"))
    broken = [Section("A", "hi", 0, len(text) + 5)]
    with pytest.raises(ValueError, match="outside the text"):
        passage_rows(RID, "rig/1/1/1", "W", text, broken, True, LANGS)
    assert passage_rows(RID, "rig/1/1/1", "W", text, sections, True, LANGS)


def test_a_fingerprint_depends_only_on_the_set_of_passage_ids() -> None:
    ids = ["b" * 20, "a" * 20, "c" * 20]
    line = fingerprint_line("mini", ids)
    assert line == fingerprint_line("mini", list(reversed(ids)))
    assert line.startswith("mini library: 3 passages, fingerprint ")
    assert line != fingerprint_line("mini", ids[:2])
    assert len(line.rsplit(" ", 1)[1]) == 20
