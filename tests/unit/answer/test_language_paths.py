"""Audit item 2.4: a reply keeps the user's language and script on every path.

Language and script travel apart: Hindi may be typed in Devanagari or in Roman letters. A
Roman Hindi reader once got a deep answer's part headings in English (the heading was chosen
by script alone), the error text in English when the understand step failed, and could be
served an approved answer written in Devanagari. English, Devanagari Hindi, Roman Hindi and
mixed-script questions go through the normal, deep, approved and fallback paths here.
Fakes and invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import approved as approved_step
from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.approved import ApprovedAnswer, MatchOut, find_approved
from vedic.answer.collect import Collected, DeepSettings
from vedic.answer.deep import Written
from vedic.answer.pipeline import Event, Services, _headings, answer_question
from vedic.answer.planner import Plan, Planned
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.answer.script import detect_script, roman_hindi
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import (
    Candidate,
    Citation,
    Passage,
    QuestionForms,
    Route,
    Selection,
    Sentence,
    Understanding,
)
from vedic.llm.gateway import Embeddings, Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

# (question, the language the model reads, the script code reads, the reply's script)
ENGLISH = ("What do the invented commentators teach about the lamp?", "en", "Latn")
DEVANAGARI = ("कल्पित टीकाकार दीपक के बारे में क्या सिखाते हैं?", "hi", "Deva")
ROMAN = ("Kalpit tikakar deepak ke baare mein kya sikhate hain?", "hi", "Latn")
# Roman Hindi with a Sanskrit word in Devanagari: most letters are Roman, so the reply is too.
MIXED = ("Kalpit tikakar दीपः ke baare mein kya sikhate hain?", "hi", "Latn")
QUESTIONS = {"english": ENGLISH, "devanagari": DEVANAGARI, "roman": ROMAN, "mixed": MIXED}

SUB_ENGLISH = ("Why is the invented lamp kept burning?", "What does the invented lamp show?")
SUB_DEVANAGARI = ("कल्पित दीपक क्यों जलता रहता है?", "कल्पित दीपक क्या दिखाता है?")
# The same headings in Roman Hindi, as code writes them from the Devanagari ones.
SUB_ROMAN = ("kalpit dipak kyon jalta rahta hai?", "kalpit dipak kya dikhata hai?")

REPLY = Reply(
    call_id="c-invented",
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
PASSAGE = Passage(
    passage_id="p1",
    record_id="r1",
    mantra_id="rig/1/1/1",
    work_id="wa",
    lang="hi",
    text="कल्पित अंश।",
)


def understanding(kind: str, route: Route = Route.THEME) -> Understanding:
    question, language, script = QUESTIONS[kind]
    return Understanding(
        route=route,
        user_language=language,
        user_script=script,
        standalone_question=question,
        forms=QuestionForms(original=question),
    )


def planned_parts(asked: Understanding) -> list[Understanding]:
    return [
        asked.model_copy(
            update={
                "route": Route.SPECIFIC,
                "standalone_question": english,
                "forms": QuestionForms(original=english, devanagari=devanagari),
            }
        )
        for english, devanagari in zip(SUB_ENGLISH, SUB_DEVANAGARI, strict=True)
    ]


def test_code_reads_the_script_each_question_is_typed_in() -> None:
    assert [detect_script(q) for q, _, _ in QUESTIONS.values()] == ["Latn", "Deva", "Latn", "Latn"]


@pytest.mark.parametrize(
    ("kind", "headings"),
    [
        ("english", list(SUB_ENGLISH)),
        ("devanagari", list(SUB_DEVANAGARI)),
        ("roman", list(SUB_ROMAN)),
        ("mixed", list(SUB_ROMAN)),
    ],
)
def test_a_deep_answer_s_part_headings_are_in_the_reply_s_language_and_script(
    kind: str, headings: list[str]
) -> None:
    asked = understanding(kind)
    assert _headings(planned_parts(asked), asked) == headings


def test_roman_hindi_from_devanagari_drops_the_vowels_hindi_does_not_say() -> None:
    assert roman_hindi("कल्पित दीपक क्यों जलता रहता है?") == "kalpit dipak kyon jalta rahta hai?"
    assert roman_hindi("टीकाकार इसे समझना चाहते हैं।") == "tikakar ise samajhna chahte hain."
    # A word ending in a cluster keeps its last vowel; ज्ञ is written gy; में is mein.
    assert roman_hindi("सत्य और यज्ञ में भगवान") == "satya aur yagya mein bhagvan"
    assert roman_hindi("ऋषि १०") == "rishi 10"


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=PASSAGE, fused_score=1.0)]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=[], can_answer=False)


class Library:
    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [PASSAGE]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}


def model_reads(kind: str, monkeypatch: pytest.MonkeyPatch, route: str = "theme") -> None:
    question, language, _ = QUESTIONS[kind]

    async def call(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        out = UnderstandOut(
            route=route,
            user_language=language,
            standalone_question=question,
            devanagari="",
            english="",
            sanskrit_terms=[],
            commentators=[],
            word_asked=None,
            clarify_question=None,
            clarify_options=[],
        )
        return Structured(value=out, reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", call)


def services() -> Services:
    return Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works,
        library=Library(),
        deep=DeepSettings(),
    )


async def ask(kind: str) -> list[Event]:
    question = QUESTIONS[kind][0]
    return [e async for e in answer_question(question, request_id="t", services=services())]


@pytest.mark.parametrize("kind", list(QUESTIONS))
async def test_the_deep_path_writes_and_heads_its_parts_in_the_reply_s_language_and_script(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_reads(kind, monkeypatch)
    _, language, script = QUESTIONS[kind]
    seen: dict[str, Any] = {}

    async def plan(u: Understanding, **_: Any) -> Planned:
        return Planned(plan=Plan(sub_questions=tuple(planned_parts(u))), reply=REPLY)

    async def collect(subs: Any, topics: Any, retriever: Any, **_: Any) -> Collected:
        return Collected(rankings=(("rig/1/1/1",),), works={"rig/1/1/1": frozenset({"wa"})})

    async def read_chosen(library: Any, chosen: Any, **_: Any) -> list[Passage]:
        return [PASSAGE]

    async def write_parts(question: str, parts: list[str], read: Any, **kw: Any) -> Written:
        seen.update(parts=parts, language=kw["language"], script=kw["script"])
        return Written()

    async def check_parts(sentences: Any, titles: Any, rules: Any) -> Any:
        return [], (), ()

    for name, fake in {
        "plan": plan,
        "collect": collect,
        "read_chosen": read_chosen,
        "write_parts": write_parts,
        "check_parts": check_parts,
    }.items():
        monkeypatch.setattr(pipeline, name, fake)
    events = await ask(kind)
    headings = {"english": SUB_ENGLISH, "devanagari": SUB_DEVANAGARI}.get(kind, SUB_ROMAN)
    assert seen == {"parts": list(headings), "language": language, "script": script}
    # Nothing survived the (empty) check: the decline is in the reply's language and script.
    assert events[-1].fixed_text == fixed_reply("not_found_related", language, script)


@pytest.mark.parametrize("kind", list(QUESTIONS))
async def test_the_normal_path_declines_in_the_reply_s_language_and_script(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_reads(kind, monkeypatch, route="specific")
    _, language, script = QUESTIONS[kind]
    events = await ask(kind)
    assert events[-1].fixed_text == fixed_reply("not_found_related", language, script)


@pytest.mark.parametrize("kind", list(QUESTIONS))
async def test_a_failure_before_the_question_is_read_still_replies_in_its_language(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)

    async def fails(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("an invented failure")

    monkeypatch.setattr(understand_step, "complete_structured", fails)
    _, language, script = QUESTIONS[kind]
    events = await ask(kind)
    assert events[-1].kind == "error"
    assert events[-1].fixed_text == fixed_reply("error", language, script)


def approved_in(text: str) -> ApprovedAnswer:
    sentence = Sentence(
        text=text,
        citations=[Citation(passage_id="p1", cited_text="अंश", start_block=0, end_block=1)],
    )
    return ApprovedAnswer(
        approved_answer_id="aa",
        question="An invented approved question?",
        language="hi",
        sentences=(sentence,),
    )


class Store:
    def __init__(self, answer: ApprovedAnswer) -> None:
        self.answer = answer

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        return [(self.answer, 0.99)]

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        return None


@pytest.mark.parametrize(
    ("written", "script", "served"),
    [
        ("कल्पित टीकाकार दीपक को सेवा मानते हैं।", "Deva", True),
        ("कल्पित टीकाकार दीपक को सेवा मानते हैं।", "Latn", False),
        ("Kalpit tikakar deepak ko seva maante hain, दीपः.", "Latn", True),
        ("Kalpit tikakar deepak ko seva maante hain.", "Deva", False),
    ],
)
async def test_an_approved_answer_is_matched_only_in_the_reply_s_script(
    written: str, script: str, served: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    checks: list[str] = []

    async def embed(texts: Sequence[str], *, dim: int, **_: Any) -> Embeddings:
        return Embeddings(
            call_id="e",
            model="invented",
            dim=dim,
            vectors=[[1.0]],
            input_tokens=None,
            cost_usd=0.0,
            cost_complete=True,
            duration_ms=0,
            attempts=1,
            mode="replay",
        )

    async def match(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        checks.append(user)
        return Structured(value=MatchOut(verdict="same"), reply=REPLY)

    monkeypatch.setattr(approved_step, "embed", embed)
    monkeypatch.setattr(approved_step, "complete_structured", match)
    found, _, _ = await find_approved(
        "An invented question?", Store(approved_in(written)), language="hi", script=script
    )
    assert (found is not None) is served
    assert bool(checks) is served  # no paid check for an answer in another script
