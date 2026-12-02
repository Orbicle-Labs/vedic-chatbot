"""4.1: a list question that names a Veda is answered for that Veda only: the count, the pages,
the reply's text and the references. Session B's real parser, a fake of session A's lookup,
invented names only, and no model call."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from vedic.answer.lists import (
    FIRST_ROW_SHOWN,
    ListFinder,
    list_finder,
    list_text,
    shown_list,
)
from vedic.answer.pipeline import Services, answer_question
from vedic.contracts.models import Candidate, Decision, Route, Selection, Understanding
from vedic.core.ids import parse_mantra_id
from vedic.llm.testing import temp_gateway
from vedic.search.lists import ListKind, parse_list_request


@dataclass(frozen=True)
class Row:
    """What session A's `mantras_listed` gives: a stored name and its mantra IDs."""

    name: str
    mantra_ids: tuple[str, ...]


# Testadeva has mantras in three Vedas and none in the Yajurveda.
TABLES: dict[ListKind, list[Row]] = {
    "deity": [
        Row("Testadeva", ("atharva/2/1/1", "rig/1/2/3", "sama/7", "rig/1/10/1", "rig/1/2/3")),
    ],
    "seer": [Row("Inventarishi", (*(f"rig/1/1/{n}" for n in range(1, 61)), "sama/1"))],
    # A main metre with no mantra in the Samaveda, and two variants that have one each (D-58).
    "metre": [
        Row("Fakachhanda", ("rig/1/1/1",)),
        Row("Nichrit Fakachhanda", ("sama/4", "rig/2/1/1")),
        Row("Virat Fakachhanda", ("sama/5",)),
    ],
    "word": [Row("कल्पितम्", ("sama/9", "rig/3/1/1"))],
}
LOOKUPS: list[str] = []


def lookup(kind: ListKind, text: str) -> Sequence[Row]:
    """A fake of session A's reader: the rows of a kind when one of its names is in the text."""
    LOOKUPS.append(text)
    rows = TABLES.get(kind, [])
    if kind == "word":
        return [row for row in rows if row.name in text]
    plain = text.casefold()
    return [row for row in rows if row.name.split()[-1].casefold() in plain]


FIND: ListFinder = list_finder(parse_list_request, lookup)


def vedas_of(ids: Sequence[str]) -> set[str]:
    return {parse_mantra_id(mantra_id)[0] for mantra_id in ids}


def test_a_list_for_one_veda_holds_that_vedas_mantras_only() -> None:
    rig = FIND("Which mantras of the Rigveda have Testadeva as their deity?")
    assert rig is not None
    assert rig.ids() == ["rig/1/2/3", "rig/1/10/1"]
    assert rig.total == 2
    assert rig.vedas == ("rig",)
    sama = FIND("Which mantras of the Samaveda have Testadeva as their deity?")
    assert sama is not None
    assert sama.ids() == ["sama/7"]


def test_without_a_veda_the_list_is_the_whole_library_as_before() -> None:
    listing = FIND("Which mantras have Testadeva as their deity?")
    assert listing is not None
    assert listing.ids() == ["rig/1/2/3", "rig/1/10/1", "sama/7", "atharva/2/1/1"]
    assert listing.vedas == ()


def test_two_vedas_named_give_the_mantras_of_both() -> None:
    listing = FIND("Which mantras of the Samaveda and the Atharvaveda have Testadeva as deity?")
    assert listing is not None
    assert listing.ids() == ["sama/7", "atharva/2/1/1"]
    assert listing.vedas == ("sama", "atharva")


@pytest.mark.parametrize(
    "question",
    [
        "Which mantras in the Rig Veda have Testadeva as their deity?",
        "Which mantras of RV have Testadeva as their deity?",
        "ऋग्वेद के कौन से मंत्र Testadeva देवता के हैं?",
        "Rigved ke kaun se mantra Testadeva devata ke hain?",
    ],
)
def test_every_spelling_of_a_veda_in_both_hindi_scripts_gives_the_same_list(
    question: str,
) -> None:
    listing = FIND(question)
    assert listing is not None
    assert listing.ids() == ["rig/1/2/3", "rig/1/10/1"]


def test_a_name_with_no_mantra_in_the_veda_asked_goes_the_normal_way() -> None:
    assert FIND("Which mantras of the Yajurveda have Testadeva as their deity?") is None


def test_the_veda_name_never_reaches_the_name_lookup() -> None:
    LOOKUPS.clear()
    FIND("Which mantras of the Rig Veda have Testadeva as their deity?")
    FIND("ऋग्वेद के कौन से मंत्र Testadeva देवता के हैं?")
    assert LOOKUPS
    assert not any("Rig" in text or "Veda" in text or "ऋग्वेद" in text for text in LOOKUPS)


def test_the_reply_names_the_veda_in_each_language_and_script() -> None:
    rig = FIND("Which mantras of the Rigveda have Testadeva as their deity?")
    assert rig is not None
    assert list_text(rig, language="en", script="Latn") == (
        "The library has 2 mantras of the Rigveda whose deity is Testadeva. They are listed below."
    )
    assert list_text(rig, language="hi", script="Deva").startswith(
        "पुस्तकालय में ऋग्वेद के 2 मन्त्र हैं जिनके देवता Testadeva हैं।"
    )
    roman = list_text(rig, language="hi", script="Latn")
    assert roman.isascii()
    assert roman.startswith("Pustakalaya mein Rigveda ke 2 mantra hain jinke devata Testadeva")
    one = FIND("Which mantras of the Samaveda have Testadeva as their deity?")
    assert one is not None
    assert list_text(one, language="en", script="Latn").startswith(
        "The library has one mantra of the Samaveda whose deity is Testadeva."
    )
    assert list_text(one, language="hi", script="Deva").startswith(
        "पुस्तकालय में सामवेद का एक मन्त्र है जिसके देवता Testadeva हैं।"
    )
    two = FIND("Which mantras of the Samaveda and the Atharvaveda have Testadeva as deity?")
    assert two is not None
    assert list_text(two, language="en", script="Latn").startswith(
        "The library has 2 mantras of the Samaveda and the Atharvaveda whose deity is Testadeva."
    )


def test_a_word_list_names_the_veda_too() -> None:
    listing = FIND("Where does the word कल्पितम् occur in the Samaveda?")
    assert listing is not None
    assert listing.ids() == ["sama/9"]
    assert list_text(listing, language="en", script="Latn") == (
        "The word कल्पितम् occurs in the pada text of one mantra of the Samaveda in the library. "
        "They are listed below."
    )


def test_the_left_out_notice_stays_only_where_atharvaveda_mantras_may_be_left_out() -> None:
    # D-59, D-66: every left-out mantra is of the Atharvaveda.
    notice = "Some Atharvaveda mantras are not in this list until their source is checked."
    rig = FIND("Which mantras of the Rigveda have Testadeva as their deity?")
    atharva = FIND("Which mantras of the Atharvaveda have Testadeva as their deity?")
    every = FIND("Which mantras have Testadeva as their deity?")
    assert rig is not None and atharva is not None and every is not None
    assert notice not in list_text(rig, language="en", script="Latn")
    assert shown_list(rig, script="Latn").complete
    for listing in (atharva, every):
        assert list_text(listing, language="en", script="Latn").endswith(notice)
        assert not shown_list(listing, script="Latn").complete


def test_the_count_and_the_first_page_follow_the_veda() -> None:
    every = FIND("Which mantras have Inventarishi as their seer?")
    rig = FIND("Which mantras of the Rigveda have Inventarishi as their seer?")
    sama = FIND("Which mantras of the Samaveda have Inventarishi as their seer?")
    assert every is not None and rig is not None and sama is not None
    assert (every.total, rig.total, sama.total) == (61, 60, 1)
    shown = shown_list(rig, script="Latn")
    assert shown.total == 60
    assert shown.rows[0].count == 60
    assert len(shown.rows[0].references) == FIRST_ROW_SHOWN
    assert vedas_of([r.mantra_id for r in shown.rows[0].references]) == {"rig"}
    assert f"The first {FIRST_ROW_SHOWN} are listed below." in list_text(
        rig, language="en", script="Latn"
    )
    assert "They are listed below." in list_text(sama, language="en", script="Latn")


def test_a_metre_family_keeps_the_names_with_mantras_in_the_veda_and_its_own_name() -> None:
    sama = FIND("Which mantras of the Samaveda are in the Fakachhanda metre?")
    assert sama is not None
    assert [row.name for row in sama.rows] == ["Nichrit Fakachhanda", "Virat Fakachhanda"]
    assert sama.ids() == ["sama/4", "sama/5"]
    assert sama.name == "Fakachhanda"  # the list is still of the metre asked for
    assert list_text(sama, language="en", script="Latn").startswith(
        "The library has 2 mantras of the Samaveda under 2 metre names that contain Fakachhanda."
    )
    rig = FIND("Which mantras of the Rigveda are in the Fakachhanda metre?")
    assert rig is not None
    assert [row.name for row in rig.rows] == ["Fakachhanda", "Nichrit Fakachhanda"]
    assert rig.ids() == ["rig/1/1/1", "rig/2/1/1"]
    every = FIND("Which mantras are in the Fakachhanda metre?")
    assert every is not None
    assert [row.name for row in every.rows] == [
        "Fakachhanda",
        "Nichrit Fakachhanda",
        "Virat Fakachhanda",
    ]


def test_a_single_variant_left_in_the_veda_is_shown_by_its_own_stored_name() -> None:
    # Only "Virat Fakachhanda" has a mantra in the Samaveda when the family is cut to it. The
    # reply shows what the library stores, never that the variant is the metre asked for.
    tables = {"metre": [Row("Fakachhanda", ("rig/1/1/1",)), Row("Virat Fakachhanda", ("sama/5",))]}

    def small(kind: ListKind, text: str) -> Sequence[Row]:
        return tables.get(kind, []) if "fakachhanda" in text.casefold() else []

    listing = list_finder(parse_list_request, small)(
        "Which mantras of the Samaveda are in the Fakachhanda metre?"
    )
    assert listing is not None
    assert listing.name == "Fakachhanda"
    assert list_text(listing, language="en", script="Latn").startswith(
        "The library has one mantra of the Samaveda whose metre is Virat Fakachhanda."
    )


def test_a_word_list_for_the_bare_word_that_also_names_the_rigveda_keeps_that_word() -> None:
    # ऋक् alone is also the word for a verse, so it does not narrow a list to the Rigveda and is
    # not taken out of the text before the lookup (4ca52f6): its word list is found whole.
    from vedic.library.lists import ListIndex, MantraNames

    index = ListIndex(
        [
            MantraNames("rig/1/1/1", None, None, None, "ऋक् । कलम् ॥"),
            MantraNames("sama/3", None, None, None, "ऋक् ॥"),
        ]
    )
    find = list_finder(parse_list_request, lambda kind, text: index.find(kind, text))
    for question in ("Where does the word ऋक् occur?", "ऋक् शब्द किन मंत्रों में आता है?"):
        listing = find(question)
        assert listing is not None, question
        assert (listing.kind, listing.name, listing.vedas) == ("word", "ऋक्", ())
        assert listing.ids() == ["rig/1/1/1", "sama/3"]


def test_the_left_out_notice_follows_the_veda_of_session_a_s_left_out_mantras() -> None:
    # LEFT_OUT_VEDA repeats what vedic.library.shifted decides: should D-66 ever reach another
    # Veda, this fails and the notice must follow.
    from vedic.answer.lists import LEFT_OUT_VEDA
    from vedic.library.shifted import ALSO_LEFT_OUT, BLOCK_KANDS, is_left_out

    left = [f"atharva/{kand}/1/1" for kand in BLOCK_KANDS] + sorted(ALSO_LEFT_OUT)
    assert all(is_left_out(m) for m in left)
    assert {parse_mantra_id(m)[0] for m in left} == {LEFT_OUT_VEDA}
    for other in ("rig/1/1/1", "rig/10/14/1", "sama/14", "yajur/14/1", "yajur/18/1"):
        assert not is_left_out(other)


# The pipeline: the list for one Veda is answered by code, with no model call at all.


class NoSearch:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        raise AssertionError("a list question never searches")


class NoSelect:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        raise AssertionError("a list question never selects")


@pytest.mark.parametrize(
    ("question", "starts"),
    [
        ("Rigved ke kaun se mantra Testadeva devata ke hain?", "Pustakalaya mein Rigveda ke 2"),
        ("ऋग्वेद के कौन से मंत्र Testadeva देवता के हैं?", "पुस्तकालय में ऋग्वेद के 2"),
        ("Which mantras of the Rigveda have Testadeva as their deity?", "The library has 2"),
    ],
)
async def test_a_list_for_one_veda_reaches_the_page_and_the_references(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str, starts: str
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: any model call would fail
    services = Services(retriever=NoSearch(), selector=NoSelect(), works=dict, find_list=FIND)
    events = [e async for e in answer_question(question, request_id="v1", services=services)]
    assert [e.kind for e in events if e.kind != "stage"] == ["list", "done"]
    listed = events[-2].listed
    assert listed is not None
    assert listed.total == 2 and listed.complete
    assert [r.mantra_id for r in listed.rows[0].references] == ["rig/1/2/3", "rig/1/10/1"]
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.fixed_text is not None and done.fixed_text.startswith(starts)
    assert done.answer is not None
    assert [r.mantra_id for r in done.answer.references] == ["rig/1/2/3", "rig/1/10/1"]
    record = done.record
    assert record is not None
    assert record.route is Route.LIST
    assert (record.list_kind, record.list_name, record.list_count) == ("deity", "Testadeva", 2)
    assert record.call_ids == () and record.cost_usd == 0
