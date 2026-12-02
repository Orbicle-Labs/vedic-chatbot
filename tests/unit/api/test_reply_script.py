"""Audit item 2.4: the page learns an answer's script as well as its language.

A Roman Hindi answer is Hindi in Roman letters: its `done` says script Latn, so the page tags
it hi-Latn and not hi. A Roman Hindi sentence that carries an English proper name and a Sanskrit
word in Devanagari is still Roman Hindi, and is shown. The writer's reply is replayed, with
invented passages; no model is paid."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer import writer
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.understand import UnderstandOut
from vedic.api.stream import client_event
from vedic.contracts.models import Candidate, Decision, Passage, Selection, Understanding
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway

QUESTION = "Kalpit tikakar deepak ke baare mein kya kehte hain?"
PASSAGE = Passage(
    passage_id="p1",
    record_id="r1",
    mantra_id="rig/1/1/1",
    work_id="wa",
    lang="hi",
    text="दीपः सदा ज्वलति। सः मार्गं दर्शयति।",
)
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary", author="A. Writer")}
# Roman Hindi, with an English name and a Sanskrit word in Devanagari, citing the passage.
SEGMENTS: list[CannedSegment] = [
    ("Invented Writer ke anusaar ", []),
    ("दीपः hamesha jalta hai", [("p1", 0, 1)]),
    (".", []),
]


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=PASSAGE, fused_score=1.0)]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=["p1"], can_answer=True)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def understood(language: str) -> str:
    fields: dict[str, Any] = {
        "route": "specific",
        "user_language": language,
        "standalone_question": QUESTION,
        "devanagari": "कल्पित टीकाकार दीपक के बारे में क्या कहते हैं?",
        "english": "What do the invented commentators say about the lamp?",
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    return UnderstandOut(**fields).model_dump_json()


async def answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Event]:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood("hi"),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "hi", "Latn"),
        documents=writer.documents_for([PASSAGE], document_titles([PASSAGE], WORKS)),
        segments=SEGMENTS,
    )
    svc = Services(retriever=Retriever(), selector=Selector(), works=works, support_check=False)
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


async def test_a_roman_hindi_answer_with_a_name_and_a_sanskrit_word_is_shown_and_tagged_latn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await answer(tmp_path, monkeypatch)
    shown = [e.sentence.text for e in events if e.sentence is not None]
    assert shown == ["Invented Writer ke anusaar दीपः hamesha jalta hai."]
    done = client_event(events[-1], "t").data
    assert done["decision"] == str(Decision.ANSWERED)
    assert (done["language"], done["script"]) == ("hi", "Latn")


@pytest.mark.parametrize(("language", "script"), [("en", "Latn"), ("hi", "Deva")])
def test_a_reply_in_its_language_s_usual_script_needs_no_script_key(
    language: str, script: str
) -> None:
    from vedic.contracts.models import Answer

    done = Event(
        kind="done",
        decision=Decision.DECLINED,
        answer=Answer(request_id="t", decision=Decision.DECLINED, language=language),
        script=script,
    )
    assert "script" not in client_event(done, "t").data
