"""D-64: an approved answer for exactly the typed question is served before the understand
step's model call, after code's own routes. Fakes and invented text only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import approved as approved_step
from vedic.answer import understand as understand_step
from vedic.answer.approved import ApprovedAnswer, exact_key
from vedic.answer.lists import Listing, ListRow
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.answer.understand import References, Turn, UnderstandOut
from vedic.contracts.models import (
    Candidate,
    Decision,
    Passage,
    Route,
    Selection,
    Sentence,
    Understanding,
)
from vedic.llm.testing import register_reply, register_vectors, temp_gateway

QUESTION = "Why is the invented lamp kept burning?"
STORED = ApprovedAnswer(
    approved_answer_id="aa-early",
    question=QUESTION,
    language="en",
    sentences=(Sentence(text="An invented approved sentence."),),
)
POOL = [
    Passage(
        passage_id="p1",
        record_id="r1",
        mantra_id="rig/1/1/1",
        work_id="wa",
        lang="en",
        text="An invented passage.",
    )
]


class Store:
    """Holds STORED for its exact question, in one language."""

    def __init__(self, language: str = "en", holds: bool = True) -> None:
        self.language = language
        self.holds = holds
        self.exact_calls: list[str] = []

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        return []

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        self.exact_calls.append(language)
        if self.holds and key == exact_key(QUESTION) and language == self.language:
            return STORED.model_copy(update={"language": self.language})
        return None


class Retriever:
    def __init__(self) -> None:
        self.calls = 0
        self.prepared: list[str] = []

    def prepare(self, question: str) -> None:
        self.prepared.append(question)

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.calls += 1
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        return Selection(passage_ids=[], can_answer=False)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}


def services(store: Store, retriever: Retriever | None = None, **changes: Any) -> Services:
    return Services(
        retriever=retriever or Retriever(),
        selector=Selector(),
        works=works,
        approved=store,
        **changes,
    )


def model_out(**changes: Any) -> str:
    fields: dict[str, Any] = {
        "route": "specific",
        "user_language": "en",
        "standalone_question": QUESTION,
        "devanagari": "दीपक को सदा क्यों जलाया जाता है?",
        "english": QUESTION,
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    fields.update(changes)
    return UnderstandOut(**fields).model_dump_json()


def understood_as(recordings: Path, text: str, earlier: Sequence[Turn] = ()) -> None:
    register_reply(
        recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION, earlier),
        text=text,
        schema=UnderstandOut,
    )
    out_of_scope = str(UnderstandOut.model_validate_json(text).route) == "out_of_scope"
    if out_of_scope and understand_step.AGAIN_OUT is not None:
        # D-81: an out_of_scope is read again; here the second reading keeps it out too.
        register_reply(
            recordings,
            role=understand_step.ROLE,
            prompt=understand_step.AGAIN_OUT,
            user=understand_step.user_message(QUESTION, earlier),
            text=text,
            schema=UnderstandOut,
        )


async def ask(svc: Services, earlier: Sequence[Turn] = ()) -> list[Event]:
    return [
        e async for e in answer_question(QUESTION, request_id="e", services=svc, earlier=earlier)
    ]


async def test_the_exact_question_is_served_before_any_model_call_or_embedding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: any call would fail
    store, retriever = Store(), Retriever()
    events = await ask(services(store, retriever))
    done = events[-1]
    assert done.decision is Decision.APPROVED
    assert done.answer is not None and done.answer.approved_answer_id == "aa-early"
    assert [e.sentence.text for e in events if e.sentence is not None] == [
        "An invented approved sentence."
    ]
    assert retriever.prepared == [] and retriever.calls == 0  # no embedding, no search
    record = done.record
    assert record is not None
    assert record.approved_by == "exact_before_understand"
    assert record.route is None  # no route was chosen
    assert record.language == "en" and record.call_ids == () and record.cost_usd == 0
    assert "understand" not in record.stage_ms and "approved_exact" in record.stage_ms


@pytest.mark.parametrize(
    ("route", "changes", "without"),
    [
        ("out_of_scope", {}, Decision.DECLINED),
        (
            "clarify",
            {"clarify_question": "Which lamp?", "clarify_options": ["One", "Two"]},
            Decision.CLARIFY,
        ),
    ],
)
async def test_the_approved_answer_is_served_where_the_model_would_have_routed_it_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    route: str,
    changes: dict[str, Any],
    without: Decision,
) -> None:
    # D-64's first difference, written down: the early match comes before the model's route.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    understood_as(env.recordings, model_out(route=route, **changes))
    if route == "clarify" and understand_step.AGAIN is not None:
        # D-79: a clarify is read again; here the second reading asks back too, so it stands.
        register_reply(
            env.recordings,
            role=understand_step.ROLE,
            prompt=understand_step.AGAIN,
            user=understand_step.user_message(QUESTION),
            text=model_out(route=route, **changes),
            schema=UnderstandOut,
        )
    served = await ask(services(Store()))
    assert served[-1].decision is Decision.APPROVED
    assert served[-1].record is not None and served[-1].record.call_ids == ()
    # With no approved answer, the same question takes the model's route.
    routed = await ask(services(Store(holds=False)))
    assert routed[-1].decision is without
    assert routed[-1].record is not None and routed[-1].record.route == Route(route)


async def test_a_language_miss_falls_through_and_the_model_s_language_is_looked_up_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-64's second difference, written down: code reads English from the words, the stored
    # answer is in Hindi, so the early match misses. Nothing is lost: once the model reads
    # Hindi, the exact match after understand serves it.
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    understood_as(env.recordings, model_out(user_language="hi"))
    store, retriever = Store(language="hi"), Retriever()
    events = await ask(services(store, retriever))
    done = events[-1]
    assert store.exact_calls == ["en", "hi"]
    assert done.decision is Decision.APPROVED
    assert done.record is not None
    assert done.record.approved_by == "exact" and done.record.route is Route.SPECIFIC
    assert len(done.record.call_ids) == 1  # the understand call
    assert retriever.prepared == [QUESTION]  # the normal path starts the embedding as before


async def test_a_miss_in_the_same_language_is_not_looked_up_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    understood_as(env.recordings, model_out())
    register_vectors(
        env.recordings,
        texts=[approved_step.question_text(QUESTION)],
        dim=approved_step.EMBED_DIM,
        vectors=[[0.01] * approved_step.EMBED_DIM],
    )
    store = Store(holds=False)
    events = await ask(services(store))
    assert store.exact_calls == ["en"]
    assert events[-1].record is not None and events[-1].record.approved_by is None


async def test_a_follow_up_is_never_matched_before_it_is_understood(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    earlier = (Turn(question="An earlier invented question?", answer="An earlier answer."),)
    understood_as(env.recordings, model_out(route="out_of_scope"), earlier)
    store = Store()
    events = await ask(services(store), earlier)
    assert store.exact_calls == []
    assert events[-1].fixed_text == fixed_reply("out_of_scope", "en", "Latn")


async def test_a_list_question_keeps_code_s_route_and_is_looked_up_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    looked_up: list[str] = []

    def lists(text: str) -> Listing | None:
        looked_up.append(text)
        return Listing(kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=("rig/1/1/1",)),))

    store = Store()
    events = await ask(services(store, find_list=lists))
    assert [e.kind for e in events if e.kind != "stage"] == ["list", "done"]
    assert store.exact_calls == []
    assert len(looked_up) == 1


async def test_a_bare_reference_keeps_code_s_route(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)

    def whole_question(text: str) -> References:  # the question is one reference to nothing
        return References(spans=((0, len(text)),))

    store = Store()
    events = await ask(services(store, find_references=whole_question))
    assert store.exact_calls == []
    assert events[-1].fixed_text == fixed_reply("not_found", "en", "Latn")
