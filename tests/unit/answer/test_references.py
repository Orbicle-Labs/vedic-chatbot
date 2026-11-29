"""References built by code from IDs. Invented works and passages only."""

from __future__ import annotations

import pytest

from vedic.answer.references import (
    WorkNames,
    build_references,
    document_titles,
    mantra_label,
    mantra_references,
)
from vedic.contracts.models import Citation, Passage, Sentence

WORKS = {
    "work_a": WorkNames(work_id="work_a", title="An Invented Commentary", author="A. Writer"),
    "work_b": WorkNames(work_id="work_b", title="Another Invented Work"),
}


def passage(passage_id: str, mantra_id: str, work_id: str) -> Passage:
    return Passage(
        passage_id=passage_id,
        record_id="r",
        mantra_id=mantra_id,
        work_id=work_id,
        lang="en",
        text="An invented sentence.",
    )


PASSAGES = {
    "p1": passage("p1", "rig/1/1/1", "work_a"),
    "p2": passage("p2", "rig/1/1/1", "work_a"),  # same mantra and work as p1
    "p3": passage("p3", "yajur/40/1", "work_b"),
}


def sentence(*passage_ids: str) -> Sentence:
    citations = [
        Citation(passage_id=pid, cited_text="x", start_block=0, end_block=1) for pid in passage_ids
    ]
    return Sentence(text="An invented point.", citations=citations)


@pytest.mark.parametrize(
    ("mantra_id", "script", "label"),
    [
        ("rig/1/1/1", "Latn", "Rigveda 1.1.1"),
        ("sama/1245", "Latn", "Samaveda 1245"),
        ("yajur/40/1", "Deva", "यजुर्वेद 40.1"),
        ("atharva/8/10/4/15", "Latn", "Atharvaveda 8.10.4.15"),
        ("atharva/1/16/0/3", "Latn", "Atharvaveda 1.16.3"),  # a paryaya of 0 is not shown
    ],
)
def test_a_mantra_label_is_made_from_its_id(mantra_id: str, script: str, label: str) -> None:
    assert mantra_label(mantra_id, script) == label


def test_references_are_numbered_in_order_of_first_use_one_per_mantra_and_work() -> None:
    built = build_references([sentence("p3"), sentence("p1", "p2")], PASSAGES, WORKS, script="Latn")
    assert [ref.display for ref in built.references] == [
        "Yajurveda 40.1 · Another Invented Work",
        "Rigveda 1.1.1 · An Invented Commentary, A. Writer",
    ]
    assert built.numbers == {"p3": 1, "p1": 2, "p2": 2}
    assert [ref.work_id for ref in built.references] == ["work_b", "work_a"]


def test_a_citation_of_a_passage_outside_the_selection_makes_no_reference() -> None:
    built = build_references([sentence("p9")], PASSAGES, WORKS, script="Latn")
    assert built.references == ()


def test_a_work_missing_from_the_table_shows_its_id() -> None:
    lone = {"p4": passage("p4", "rig/1/1/2", "work_z")}
    built = build_references([sentence("p4")], lone, WORKS, script="Latn")
    assert built.references[0].display == "Rigveda 1.1.2 · work_z"


def test_document_titles_name_the_work_and_never_a_mantra_number() -> None:
    titles = document_titles(list(PASSAGES.values()), WORKS)
    assert titles["p1"] == "An Invented Commentary, A. Writer"
    assert all(not any(char.isdigit() for char in title) for title in titles.values())


def test_related_mantras_are_listed_once_in_order() -> None:
    refs = mantra_references(["rig/1/1/2", "rig/1/1/1", "rig/1/1/2"], script="Latn")
    assert [ref.display for ref in refs] == ["Rigveda 1.1.2", "Rigveda 1.1.1"]
    assert all(ref.work_id is None for ref in refs)
