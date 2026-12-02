"""4.3: the pipeline hands the named-mantra pool its allocation switch and the commentators the
question named, on the reference path and in passages_only. Today's storage order stays the
default. Fakes and invented text only."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer.paths import named_pool
from vedic.answer.pipeline import Mode, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.understand import References
from vedic.contracts.models import Candidate, Passage, Selection, Understanding
from vedic.llm.testing import temp_gateway

REFERENCE = "Rigveda 1.1.1"
PASSAGE = Passage(
    passage_id="p1", record_id="r1", mantra_id="rig/1/1/1", work_id="wa", lang="en", text="x."
)


class Library:
    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [PASSAGE]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=[], can_answer=False)


class NoSearch:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        raise AssertionError("a named mantra is read from the library, not searched")


def find(question: str) -> References:
    return References(mantra_ids=("rig/1/1/1",), spans=((0, len(REFERENCE)),))


def services(**changes: Any) -> Services:
    base = Services(
        retriever=NoSearch(),
        selector=Selector(),
        works=lambda ids: {},
        find_references=find,
        library=Library(),
    )
    return dataclasses.replace(base, **changes)


@pytest.mark.parametrize("mode", ["normal", "passages_only"])
@pytest.mark.parametrize("allocation", ["storage", "balanced"])
async def test_the_named_pool_gets_the_service_s_allocation(
    mode: Mode, allocation: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    seen: list[dict[str, Any]] = []

    def spy(library: Any, mantra_ids: Sequence[str], **kwargs: Any) -> list[Candidate]:
        seen.append(kwargs)
        return named_pool(library, mantra_ids, **kwargs)

    monkeypatch.setattr(pipeline, "named_pool", spy)
    svc = services(named_allocation=allocation)
    events = [e async for e in answer_question(REFERENCE, request_id="t", services=svc, mode=mode)]
    assert events[-1].kind == "done"
    assert seen == [{"allocation": allocation, "work_ids": []}]


def test_the_default_is_today_s_storage_order() -> None:
    assert services().named_allocation == "storage"
