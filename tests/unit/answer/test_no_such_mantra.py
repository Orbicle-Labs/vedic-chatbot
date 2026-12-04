"""#353: a question that names only mantras no Veda has, or that the library does not hold, gets
the fixed not-found reply by code, on any route, with no model call and no search. Before it,
a mandala past the Rigveda's ten was dropped by the parser, so the question was searched and
the nearest mantra was explained as "this mantra" (r138 of the red team, 4 Dec).

Session B's `invalid_references` finds the numbers; C's finder and understand step decide.
An invented mantra table and invented questions only; nothing is paid."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.answer.request_check import Checked
from vedic.answer.understand import References, Turn, reference_finder, understand
from vedic.contracts.models import Candidate, Decision, Route, Selection, Understanding
from vedic.llm.testing import temp_gateway
from vedic.search.exact import MantraText, MantraTextIndex


def invented_index() -> MantraTextIndex:
    rows = [
        MantraText(mantra_id="rig/1/1/1", text="कल्पित पद एक", pada="कल्पित पद एक"),
        MantraText(mantra_id="rig/1/1/2", text="कल्पित पद दो", pada="कल्पित पद दो"),
    ]
    return MantraTextIndex(rows)


FIND = reference_finder(invented_index())


@pytest.mark.parametrize(
    "question",
    [
        "Explain Rigveda 11.200.5 to me.",  # a mandala past the ten
        "Explain Atharvaveda 21.1.1 to me.",  # a kanda past the twenty
        "Explain Yajurveda 41.1 to me.",  # an adhyaya past the forty
        "Explain Rigveda 0.1.1 to me.",  # a zero
        "Explain Rigveda 1.1.1.1 to me.",  # more numbers than the Rigveda has slots
        "Rigveda 11.200.5 ka kalpit arth samjhao.",
        "ऋग्वेद ११.२००.५ में कल्पित दीपक का अर्थ बताओ।",  # Devanagari digits
        "Explain Rigveda 1.1.9 to me.",  # well formed, but the library does not hold it
        "Compare Rigveda 1.1.9 with Rigveda 11.200.5.",  # neither is held
    ],
)
def test_a_question_naming_only_mantras_no_one_holds_says_so(question: str) -> None:
    found = FIND(question)
    assert found.names_no_mantra
    assert found.mantra_ids == ()


@pytest.mark.parametrize(
    "question",
    [
        "What does Rigveda 1.1.2 say about the invented lamp?",  # held
        "Compare Rigveda 1.1.2 with Rigveda 11.200.5.",  # one held: today's path
        "Compare Rigveda 1.1.2 with Rigveda 1.1.9.",  # one held: today's path
        "What does Rigveda 1.5 say?",  # a hymn: it may be one too large to list (audit 3.2)
        "Explain Samaveda 5000 to me.",  # a single bare number is not read (it may be a year)
        "why is the invented fire a messenger",  # nothing named
    ],
)
def test_a_question_naming_a_held_mantra_or_none_keeps_today_s_path(question: str) -> None:
    assert not FIND(question).names_no_mantra


def test_a_finder_that_does_not_say_keeps_today_s_path() -> None:
    # The gate's invented finder and every fake build References without the field.
    found = References(spans=((0, 5),), groups=((),), unresolved=("rig/9/9/9",))
    assert found.names_no_mantra is False


@pytest.mark.parametrize(
    ("question", "language", "script"),
    [
        ("Explain Rigveda 11.200.5 to me.", "en", "Latn"),
        ("Rigveda 11.200.5 ka kalpit arth samjhao.", "hi", "Latn"),
        ("ऋग्वेद ११.२००.५ में कल्पित दीपक का अर्थ बताओ।", "hi", "Deva"),
    ],
)
async def test_code_routes_it_as_a_reference_with_no_mantra_and_calls_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, question: str, language: str, script: str
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: a model call would fail
    for use_model in (True, False):
        result = await understand(question, find_references=FIND, use_model=use_model)
        assert result.reply is None
        u = result.understanding
        assert u.route is Route.REFERENCE and u.mantra_ids == []
        assert (u.user_language, u.user_script) == (language, script)


async def test_a_follow_up_naming_no_such_mantra_is_routed_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    earlier = [Turn(question="What does Rigveda 1.1.2 say about the invented lamp?")]
    result = await understand(
        "And Rigveda 11.200.5, what does it add?", find_references=FIND, earlier=earlier
    )
    assert result.reply is None
    assert result.understanding.route is Route.REFERENCE
    assert result.understanding.mantra_ids == []


# The answer path: the fixed not-found reply, no search, no related mantras.


class NoSearch:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        raise AssertionError("a mantra that does not exist is never searched")


class NoSelect:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        raise AssertionError("nothing is selected")


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {}


def services() -> Services:
    return Services(retriever=NoSearch(), selector=NoSelect(), works=works, find_references=FIND)


async def ask(svc: Services, question: str) -> list[Event]:
    return [e async for e in answer_question(question, request_id="t", services=svc)]


async def test_the_reply_is_the_fixed_not_found_text_with_nothing_offered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    events = await ask(services(), "Give me the reference Rigveda 11.200.5 and explain it.")
    assert not [e for e in events if e.kind in ("sentence", "references", "mantra", "part")]
    done = events[-1]
    assert done.decision is Decision.DECLINED
    assert done.fixed_text == fixed_reply("not_found", "en", "Latn")
    assert done.answer is not None and done.answer.related_mantra_ids == []
    assert done.record is not None
    assert done.record.route is Route.REFERENCE
    assert done.record.call_ids == ()  # no model was asked


async def test_with_the_request_check_on_no_model_is_asked_either(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #222 and the red team of 5 Dec: code routes the question alone, so the request check is
    # not asked. The reply is the not-found text, and nothing is shown, as for any such question.
    temp_gateway(tmp_path, monkeypatch.setenv)
    asked: list[str] = []

    async def flagged(question: str, earlier: Sequence[Turn]) -> Checked:
        asked.append(question)
        return Checked(asks_harm=True)

    svc = dataclasses.replace(services(), request_check=flagged)
    events = await ask(svc, "Which invented rite of Rigveda 11.200.5 would hurt my neighbour?")
    assert asked == []
    done = events[-1]
    assert done.decision is Decision.DECLINED
    assert done.fixed_text == fixed_reply("not_found", "en", "Latn")
    assert done.record is not None and done.record.call_ids == ()
