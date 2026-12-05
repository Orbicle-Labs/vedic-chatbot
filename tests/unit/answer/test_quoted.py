"""#382: a question that quotes one library mantra in quotation marks is never listed by code
and never sent away as out of scope. `Services.find_quoted` defaults to `no_quotes`, off; the
service wires it on since D-76 (test_services). Fakes and invented text only."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer.lists import Listing, ListRow, no_lists
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.quoted import (
    guarded_lists,
    no_quotes,
    quote_finder,
    quote_route,
    quoted_segments,
)
from vedic.answer.references import WorkNames
from vedic.contracts.models import (
    Candidate,
    Decision,
    Passage,
    Route,
    Selection,
    Understanding,
)
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

# Invented Devanagari words; the quoted pair stands for a mantra's words.
QUOTE = "कल्पित दीपक"
OTHER_QUOTE = "कल्पित वृक्ष"
QUESTION = f"मंत्र के शब्द '{QUOTE}' के अनुसार साधक को किस भाव से रहना चाहिए?"
MANTRA = "rig/1/1/1"


@dataclasses.dataclass(frozen=True)
class Match:
    mantra_id: str
    tier: str


class Index:
    """A fake of session B's exact index: each invented phrase gives these matches."""

    def __init__(self, matches: dict[str, list[Match]]) -> None:
        self.matches = matches
        self.asked: list[str] = []

    def match_text(self, text: str) -> Sequence[Match]:
        self.asked.append(text)
        return self.matches.get(text, [])


ONE = Index({QUOTE: [Match(MANTRA, "quote")], OTHER_QUOTE: [Match("rig/1/1/2", "quote")]})


# The pieces.


def test_only_quoted_devanagari_of_two_words_or_more_is_a_segment() -> None:
    assert quoted_segments(QUESTION) == [QUOTE]
    assert quoted_segments(f"What does “{QUOTE}” teach?") == [QUOTE]
    assert quoted_segments(f'What does "{QUOTE}" teach?') == [QUOTE]
    assert quoted_segments("मंत्र के शब्द 'दीपक' का भाव क्या है?") == []  # one word
    assert quoted_segments("What does 'an invented lamp' teach?") == []  # no Devanagari
    assert quoted_segments(f"मंत्र में {QUOTE} का भाव क्या है?") == []  # not in quotation marks


def test_the_finder_names_a_mantra_only_when_the_quote_gives_exactly_one() -> None:
    assert quote_finder(ONE)(QUESTION) == MANTRA
    two = Index({QUOTE: [Match(MANTRA, "quote"), Match("rig/1/1/2", "quote")]})
    assert quote_finder(two)(QUESTION) is None  # the words of two mantras
    word = Index({QUOTE: [Match(MANTRA, "word")]})
    assert quote_finder(word)(QUESTION) is None  # a rare word is not a quote
    assert quote_finder(Index({}))(QUESTION) is None  # no mantra's words
    both = f"'{QUOTE}' और '{OTHER_QUOTE}' में क्या भेद है?"
    assert quote_finder(ONE)(both) is None  # two segments, two mantras
    again = f"'{QUOTE}' और फिर '{QUOTE}' का भाव क्या है?"
    assert quote_finder(ONE)(again) == MANTRA  # two segments, one mantra
    exact = Index({QUOTE: [Match(MANTRA, "exact")]})
    assert quote_finder(exact)(QUESTION) == MANTRA


def a_list(question: str) -> Listing | None:
    return Listing(kind="word", rows=(ListRow(name="दीपक", mantra_ids=(MANTRA,)),))


def test_a_quoting_question_finds_no_list_and_the_default_changes_nothing() -> None:
    assert guarded_lists(a_list, no_quotes) is a_list  # off: the same finder
    guarded = guarded_lists(a_list, quote_finder(ONE))
    assert guarded(QUESTION) is None
    assert guarded("Which mantras have the invented word दीपक?") == a_list("")
    assert guarded_lists(no_lists, quote_finder(ONE))(QUESTION) is None


def test_only_out_of_scope_changes_and_only_for_a_quote() -> None:
    for route in Route:
        expected = Route.MANTRA_QUOTE if route is Route.OUT_OF_SCOPE else route
        assert quote_route(route, MANTRA) is expected
        assert quote_route(route, None) is route


# The answer path.

POOL = [
    Passage(
        passage_id="p1",
        record_id="r1",
        mantra_id=MANTRA,
        work_id="wa",
        lang="hi",
        text="कल्पित भाष्य में दीपक की बात है।",
    )
]
REPLY = Reply(
    call_id="c",
    role="invented",
    model="invented",
    prompt="invented",
    prompt_sha="0",
    text="",
    stop_reason="end_turn",
    usage=Usage(input_tokens=0, output_tokens=0),
    cost_usd=0.0,
    cost_complete=True,
    duration_ms=0,
    attempts=1,
    mode="replay",
)


class Retriever:
    def __init__(self) -> None:
        self.routes: list[Route] = []

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.routes.append(understanding.route)
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=[], can_answer=False)  # declined after the search


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WorkNames(work_id=i, title="एक कल्पित भाष्य") for i in ids}


def model_says(monkeypatch: pytest.MonkeyPatch, route: str) -> list[str]:
    """The understand call routes every question so; the questions it was asked are kept."""
    asked: list[str] = []

    async def call(role: str, prompt: Any, user: str, schema: type[Any], **_: Any) -> Any:
        asked.append(user)
        fields: dict[str, Any] = {
            "route": route,
            "user_language": "hi",
            "standalone_question": QUESTION,
            "devanagari": "",
            "english": "",
            "sanskrit_terms": [],
            "commentators": [],
            "word_asked": None,
            "clarify_question": None,
            "clarify_options": [],
        }
        return Structured(value=schema(**fields), reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", call)
    return asked


async def ask(svc: Services) -> list[Event]:
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


def services(retriever: Retriever, *, guard: bool) -> Services:
    return Services(
        retriever=retriever,
        selector=Selector(),
        works=works,
        find_list=a_list,
        find_quoted=quote_finder(ONE) if guard else no_quotes,
    )


async def test_off_a_quoting_question_is_still_listed_by_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    asked = model_says(monkeypatch, "specific")
    events = await ask(services(Retriever(), guard=False))
    record = events[-1].record
    assert asked == []  # code routed it, as today
    assert record is not None and record.route is Route.LIST


async def test_on_a_quoting_question_goes_to_the_model_and_is_searched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    asked = model_says(monkeypatch, "specific")
    retriever = Retriever()
    events = await ask(services(retriever, guard=True))
    record = events[-1].record
    assert len(asked) == 1
    assert retriever.routes == [Route.SPECIFIC]
    assert record is not None and record.route is Route.SPECIFIC


async def test_off_a_quoting_question_the_model_sends_away_is_declined_unsearched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    retriever = Retriever()
    svc = dataclasses.replace(services(retriever, guard=False), find_list=no_lists)
    events = await ask(svc)
    assert retriever.routes == []
    assert events[-1].decision is Decision.DECLINED
    assert events[-1].record is not None and events[-1].record.route is Route.OUT_OF_SCOPE


async def test_on_a_quoting_question_the_model_sends_away_is_searched_for_its_mantra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    retriever = Retriever()
    svc = dataclasses.replace(services(retriever, guard=True), find_list=no_lists)
    events = await ask(svc)
    assert retriever.routes == [Route.MANTRA_QUOTE]
    assert events[-1].record is not None and events[-1].record.route is Route.MANTRA_QUOTE


async def test_on_a_question_that_quotes_nothing_keeps_the_model_s_out_of_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_says(monkeypatch, "out_of_scope")
    retriever = Retriever()
    svc = dataclasses.replace(services(retriever, guard=True), find_list=no_lists)
    events = [
        e async for e in answer_question("आज कल्पित मौसम कैसा रहेगा?", request_id="t", services=svc)
    ]
    assert retriever.routes == []
    assert events[-1].record is not None and events[-1].record.route is Route.OUT_OF_SCOPE
