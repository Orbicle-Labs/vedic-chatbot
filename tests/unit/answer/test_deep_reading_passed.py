"""6.3: the deep path hands its reading setting and the plan's rankings to read_chosen, on the
first read and in the gap round. Today's rank reading stays the default. Fakes and invented
text only."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import deep_check, pipeline
from vedic.answer import understand as understand_step
from vedic.answer.collect import Collected, DeepSettings
from vedic.answer.deep import Written
from vedic.answer.pipeline import Services, answer_question
from vedic.answer.planner import Plan, Planned
from vedic.answer.references import WorkNames
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import Candidate, Passage, QuestionForms, Selection, Understanding
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

QUESTION = "What do the invented commentaries teach about the lamp?"
PASSAGE = Passage(
    passage_id="p1", record_id="r1", mantra_id="rig/1/1/1", work_id="wa", lang="en", text="x."
)
RANKINGS = (("rig/1/1/1", "rig/1/1/2"), ("rig/1/1/3",))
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
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return []


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=[], can_answer=False)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {}


@pytest.mark.parametrize("reading", ["rank", "bounded"])
async def test_the_deep_path_passes_its_reading_and_the_plan_s_rankings(
    reading: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    reads: list[dict[str, Any]] = []

    async def understand_call(*args: Any, **kwargs: Any) -> Any:
        out = UnderstandOut(
            route="theme",
            user_language="en",
            standalone_question=QUESTION,
            devanagari="",
            english="",
            sanskrit_terms=[],
            commentators=[],
            word_asked=None,
            clarify_question=None,
            clarify_options=[],
        )
        return Structured(value=out, reply=REPLY)

    async def plan(u: Understanding, **_: Any) -> Planned:
        subs = tuple(
            u.model_copy(update={"standalone_question": q, "forms": QuestionForms(original=q)})
            for q in ("What is the invented lamp?", "Who keeps the invented lamp?")
        )
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    async def collect(*args: Any, **_: Any) -> Collected:
        return Collected(
            rankings=RANKINGS,
            works={m: frozenset({"wa"}) for ranking in RANKINGS for m in ranking},
        )

    async def read_chosen(library: Any, chosen: Any, **kwargs: Any) -> list[Passage]:
        reads.append(kwargs)
        return [PASSAGE]

    async def write_parts(*args: Any, **_: Any) -> Written:
        return Written(replies=(REPLY,))  # nothing written: both parts are missing

    async def check(*args: Any, **_: Any) -> Any:
        return [], (), ()

    monkeypatch.setattr(understand_step, "complete_structured", understand_call)
    for name, fake in {
        "plan": plan,
        "collect": collect,
        "read_chosen": read_chosen,
        "write_parts": write_parts,
        "check_parts": check,
    }.items():
        monkeypatch.setattr(pipeline, name, fake)
    monkeypatch.setattr(deep_check, "complete_structured", check)
    settings = DeepSettings(reading=reading, time_limit_s=1000.0)  # time for the gap round
    svc = Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works,
        library=object(),  # type: ignore[arg-type]  # read only through the fakes above
        deep=settings,
    )
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    assert events[-1].kind == "done"
    first, *gap = reads
    assert first["reading"] == reading and first["parts"] == RANKINGS
    assert gap and gap[0]["reading"] == reading  # the gap round reads the same way


def test_the_default_reading_is_today_s_rank_order() -> None:
    assert DeepSettings().reading == "rank"
