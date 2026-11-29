"""The list route (D-54, D-58, D-59): session B's real parser, a fake of session A's lookup,
and code for the reply. Invented names only, and no model call."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from vedic.answer import understand as understand_step
from vedic.answer.lists import (
    FIRST_ROW_SHOWN,
    OTHER_ROW_SHOWN,
    Listing,
    ListRow,
    list_finder,
    list_text,
    listed_ids,
    mantra_order,
    shown_list,
    with_devanagari,
)
from vedic.answer.pipeline import Services, answer_question
from vedic.answer.understand import References, UnderstandOut, understand
from vedic.contracts.models import Candidate, Decision, Route, Selection, Understanding
from vedic.llm.testing import register_reply, temp_gateway
from vedic.search.lists import ListKind, parse_list_request


@dataclass(frozen=True)
class Row:
    """What session A's `mantras_listed` gives: a stored name and its mantra IDs."""

    name: str
    mantra_ids: tuple[str, ...]


TABLES: dict[ListKind, list[Row]] = {
    "deity": [Row("Testadeva", ("atharva/2/1/1", "rig/1/2/3", "rig/1/10/1", "rig/1/2/3"))],
    "seer": [Row("Inventarishi", ("yajur/1/1",))],
    # A main metre and two stored variants (D-58).
    "metre": [
        Row("Fakachhanda", ("rig/1/1/1", "rig/1/1/2")),
        Row("Nichrit Fakachhanda", ("rig/2/1/1",)),
        Row("Virat Fakachhanda", ("sama/5", "rig/1/1/2")),
    ],
    "word": [Row("कल्पितम्", ("rig/3/1/1",))],
}
LOOKUPS: list[tuple[ListKind, str]] = []


def lookup(kind: ListKind, text: str) -> Sequence[Row]:
    """A fake of session A's reader: the rows of a kind when one of its names is in the text."""
    LOOKUPS.append((kind, text))
    rows = TABLES.get(kind, [])
    plain = text.casefold()
    if kind == "word":
        return [row for row in rows if row.name in text]
    return [row for row in rows if row.name.split()[-1].casefold() in plain]


FIND = list_finder(parse_list_request, lookup)


def test_a_deity_list_is_found_by_code_with_ids_in_veda_then_reference_order() -> None:
    listing = FIND("Which mantras have the deity Testadeva?")
    assert listing is not None
    assert listing.kind == "deity"
    assert listing.ids() == ["rig/1/2/3", "rig/1/10/1", "atharva/2/1/1"]


def test_mantra_order_is_veda_then_the_numbers_of_the_reference() -> None:
    ids = ["atharva/1/1/1", "sama/2", "rig/1/10/1", "yajur/1/1", "rig/1/9/1"]
    assert sorted(ids, key=mantra_order) == [
        "rig/1/9/1",
        "rig/1/10/1",
        "sama/2",
        "yajur/1/1",
        "atharva/1/1/1",
    ]


@pytest.mark.parametrize(
    "question",
    [
        "What does Testadeva teach about the dawn?",  # no list cue
        "Which mantras have the deity Nobodyknown?",  # a name not in the tables
        "What does the word Testadeva mean in these mantras?",  # a meaning question (#66)
        "शब्द कल्पितम् का अर्थ क्या है, किन मंत्रों में?",  # a meaning question in Hindi
    ],
)
def test_anything_not_a_list_for_sure_goes_the_normal_way(question: str) -> None:
    assert FIND(question) is None


def test_roman_sanskrit_words_reach_the_lookup_in_devanagari_too() -> None:
    text = with_devanagari("Where does the word kalpitam occur, as in āgatam?")
    assert text.startswith("Where does the word kalpitam occur")
    assert "आगतम्" in text


def test_a_main_metre_gives_its_family_row_by_row_each_at_its_first_appearance() -> None:
    listing = FIND("Which mantras are in the Fakachhanda metre?")
    assert listing is not None
    assert [row.name for row in listing.rows] == [
        "Fakachhanda",
        "Nichrit Fakachhanda",
        "Virat Fakachhanda",
    ]
    assert listing.ids() == ["rig/1/1/1", "rig/1/1/2", "rig/2/1/1", "sama/5"]
    assert listing.total == 4
    assert listed_ids("Which mantras are in the Fakachhanda metre?", FIND) == listing.ids()
    assert listed_ids("What is a metre?", FIND) is None


def test_the_reply_follows_language_and_script_and_never_promises_a_complete_list() -> None:
    one = Listing(kind="seer", rows=(ListRow(name="Inventarishi", mantra_ids=("yajur/1/1",)),))
    assert list_text(one, language="en", script="Latn") == (
        "The library has one mantra whose seer is Inventarishi. They are listed below. "
        "Some Atharvaveda mantras are not in this list until their source is checked."
    )
    hindi = list_text(one, language="hi", script="Deva")
    assert "Inventarishi" in hindi and "अथर्ववेद" in hindi
    roman = list_text(one, language="hi", script="Latn")
    assert roman.isascii() and roman.startswith("Pustakalaya mein ek mantra")
    word = Listing(kind="word", rows=(ListRow(name="कल्पितम्", mantra_ids=("rig/3/1/1",)),))
    assert "Atharvaveda" not in list_text(word, language="en", script="Latn")  # D-59: names only


def test_a_long_list_says_how_many_are_shown_and_a_family_says_how_many_names() -> None:
    ids = tuple(f"rig/1/1/{n}" for n in range(1, 61))
    long = Listing(kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=ids),))
    assert "60 mantras" in list_text(long, language="en", script="Latn")
    assert f"The first {FIRST_ROW_SHOWN} are listed below." in list_text(
        long, language="en", script="Latn"
    )
    family = FIND("Which mantras are in the Fakachhanda metre?")
    assert family is not None
    text = list_text(family, language="en", script="Latn")
    assert text.startswith(
        "The library has 4 mantras under 3 metre names that contain Fakachhanda."
    )
    assert "same metre" not in text  # D-58: shows what the library stores, nothing more


def test_the_page_gets_each_stored_name_with_its_count_and_its_first_mantras() -> None:
    rows = (
        ListRow(name="Fakachhanda", mantra_ids=tuple(f"rig/1/1/{n}" for n in range(1, 80))),
        ListRow(name="Virat Fakachhanda", mantra_ids=tuple(f"rig/2/1/{n}" for n in range(1, 30))),
    )
    shown = shown_list(Listing(kind="metre", rows=rows), script="Latn")
    assert [(r.name, r.count, len(r.references)) for r in shown.rows] == [
        ("Fakachhanda", 79, FIRST_ROW_SHOWN),
        ("Virat Fakachhanda", 29, OTHER_ROW_SHOWN),
    ]
    assert shown.rows[0].references[0].display == "Rigveda 1.1.1"
    assert shown.total == 108 and not shown.complete


# The pipeline: a list question is answered by code, with no model call at all.


class NoSearch:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        raise AssertionError("a list question never searches")


class NoSelect:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        raise AssertionError("a list question never selects")


def list_services() -> Services:
    return Services(retriever=NoSearch(), selector=NoSelect(), works=dict, find_list=FIND)


async def test_a_list_question_is_answered_by_code_with_no_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: any model call would fail
    question = "Testadeva devata ke mantra kaun se hain?"
    events = [e async for e in answer_question(question, request_id="l1", services=list_services())]
    assert [e.kind for e in events if e.kind != "stage"] == ["list", "done"]
    listed = events[-2].listed
    assert listed is not None and listed.kind == "deity" and listed.total == 3
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.fixed_text is not None and done.fixed_text.startswith("Pustakalaya mein 3 mantra")
    assert done.answer is not None
    assert [r.mantra_id for r in done.answer.references] == [
        "rig/1/2/3",
        "rig/1/10/1",
        "atharva/2/1/1",
    ]
    record = done.record
    assert record is not None
    assert record.route is Route.LIST
    assert (record.list_kind, record.list_name, record.list_count) == ("deity", "Testadeva", 3)
    assert record.list_rows == {"Testadeva": 3}
    assert record.list_sha is not None and len(record.list_sha) == 20
    assert record.call_ids == () and record.cost_usd == 0


async def test_a_question_that_names_a_mantra_never_takes_the_list_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "Which mantras of Rigveda 1.1.1 have the deity Testadeva?"

    def names_one(text: str) -> References:
        start = text.find("Rigveda")
        return References(
            mantra_ids=("rig/1/1/1",), spans=((start, start + 13),), groups=(("rig/1/1/1",),)
        )

    def must_not_list(text: str) -> Listing | None:
        raise AssertionError("the list finder must not run when a mantra is named")

    env = temp_gateway(tmp_path, monkeypatch.setenv)
    out = UnderstandOut(
        route="specific",
        user_language="en",
        standalone_question=question,
        devanagari="",
        english=question,
        sanskrit_terms=[],
        commentators=[],
        word_asked=None,
        clarify_question=None,
        clarify_options=[],
    )
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(question),
        text=out.model_dump_json(),
        schema=UnderstandOut,
    )
    understood = await understand(question, find_references=names_one, find_list=must_not_list)
    assert understood.understanding.route is Route.REFERENCE
    assert understood.listed is None
