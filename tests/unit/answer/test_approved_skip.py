"""Audit item 6.2 (b): no embedding for an approved match that cannot happen.

The approved match embedded every question before it asked the store, so a question paid for
an embedding, and waited for it, even when the store held no answer that could be served in
its language and script. A store that can say so (`has_servable`) now lets the match end before
any call. A store that cannot say (a test's fake) is asked as before. Fakes and invented text."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import approved as approved_step
from vedic.answer import understand as understand_step
from vedic.answer.approved import ApprovedAnswer, find_approved
from vedic.answer.pipeline import Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import Candidate, Selection, Understanding
from vedic.llm.gateway import Embeddings, Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

QUESTION = "Why is the invented lamp kept burning?"
REPLY = Reply(
    call_id="c-understand",
    role="understand",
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


class Store:
    """No approved answer to serve; it may or may not be able to say so."""

    def __init__(self, can_say: bool, holds: bool = False) -> None:
        self.asked: list[tuple[str, str | None]] = []
        self.holds = holds
        if can_say:
            self.has_servable = self._has_servable

    async def _has_servable(self, language: str, script: str | None) -> bool:
        self.asked.append((language, script))
        return self.holds

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        return []

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        return None


def embeddings(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    made: list[str] = []

    async def embed(texts: Sequence[str], *, dim: int, **_: Any) -> Embeddings:
        made.extend(texts)
        return Embeddings(
            call_id="e-approved",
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

    monkeypatch.setattr(approved_step, "embed", embed)
    return made


@pytest.mark.parametrize(
    ("can_say", "holds", "embedded"),
    [
        (True, False, False),  # the store says nothing can match: no embedding
        (True, True, True),  # it holds a servable answer in the language: as today
        (False, False, True),  # it cannot say: as today
    ],
)
async def test_the_match_embeds_only_when_an_answer_could_be_served(
    can_say: bool, holds: bool, embedded: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = embeddings(monkeypatch)
    store = Store(can_say, holds)
    found, replies, ended = await find_approved(QUESTION, store, language="hi", script="Latn")
    assert (found, replies, ended) == (None, (), ())
    assert bool(made) is embedded
    assert store.asked == ([("hi", "Latn")] if can_say else [])


async def test_a_store_that_fails_to_say_is_asked_the_usual_way(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = embeddings(monkeypatch)
    store = Store(can_say=False)

    async def broken(language: str, script: str | None) -> bool:
        raise OSError("the invented database is down")

    store.has_servable = broken
    await find_approved(QUESTION, store, language="en")
    assert made  # the match goes on as today, and finds nothing


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return []


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=[], can_answer=False)


async def test_a_question_with_an_empty_store_makes_no_approved_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    made = embeddings(monkeypatch)

    async def understand_call(*args: Any, **kwargs: Any) -> Any:
        out = UnderstandOut(
            route="specific",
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

    monkeypatch.setattr(understand_step, "complete_structured", understand_call)
    svc = Services(
        retriever=Retriever(),
        selector=Selector(),
        works=lambda ids: dict[str, WorkNames](),
        approved=Store(can_say=True),
    )
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    record = events[-1].record
    assert record is not None and record.call_ids == ("c-understand",)  # no approved call
    assert made == []
    assert not env.ledger.exists() or env.ledger.read_text(encoding="utf-8") == ""
