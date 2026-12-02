"""Audit item 3.3: a selector that failed is told apart from a selector that doubts.

A reply that does not fit the schema, a refusal or a cut-off reply once came back as an
ordinary selection of the pool's first eight, marked answerable, so nothing downstream could
tell it from the model's own choice. It now comes back as a `SelectorFailure`: the same
passages as before, with what failed and the paid call that ended. A valid reply that keeps
passages but says they cannot answer is the selector's doubt, an ordinary selection.
Invented passages and replies, in replay mode."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from vedic.contracts.models import Candidate, Passage, QuestionForms, Route, Understanding
from vedic.llm.errors import Refused, Truncated
from vedic.llm.testing import register_reply, temp_gateway
from vedic.search.select import PROMPT, HaikuSelector, SelectorFailure, SelectOut, user_message

PASSAGES = [
    Passage(
        passage_id=f"p{n:02d}",
        record_id=f"WorkA|rig/1/1/{n}|1",
        mantra_id=f"rig/1/1/{n}",
        work_id="WorkA",
        lang="en",
        text=f"invented passage {n}",
    )
    for n in range(1, 11)
]
CANDIDATES = [Candidate(passage=p, fused_score=0.1) for p in PASSAGES]
QUESTION = Understanding(
    route=Route.SPECIFIC,
    user_language="en",
    user_script="Latn",
    standalone_question="who is the invented guest?",
    forms=QuestionForms(original="who is the invented guest?"),
)
FIRST_EIGHT = [f"p{n:02d}" for n in range(1, 9)]


def select(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str, stop: str = "end_turn"):  # type: ignore[no-untyped-def]
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role="select",
        prompt=PROMPT,
        user=user_message(QUESTION.standalone_question, PASSAGES),
        text=text,
        schema=SelectOut,
        stop_reason=stop,
    )
    return asyncio.run(HaikuSelector().select(QUESTION, CANDIDATES))


@pytest.mark.parametrize(
    ("text", "stop", "failure", "ended"),
    [
        ('{"best": [1, 2]}', "end_turn", "BadOutput", None),
        ('{"picks": [{"n": 1', "max_tokens", "Truncated", Truncated),
        ("", "refusal", "Refused", Refused),
    ],
)
def test_a_failed_selector_says_so_and_keeps_today_s_fallback_passages(
    text: str,
    stop: str,
    failure: str,
    ended: type[Exception] | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selection = select(tmp_path, monkeypatch, text, stop)
    assert isinstance(selection, SelectorFailure)
    assert selection.failure == failure
    assert (selection.passage_ids, selection.can_answer) == (FIRST_EIGHT, True)
    if ended is None:
        assert selection.ended is None
    else:
        assert isinstance(selection.ended, ended) and selection.ended.call_id


def test_a_selector_that_keeps_passages_but_doubts_them_is_no_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = {"picks": [{"n": 2, "label": "answers"}], "can_answer": False, "missing": "the guest"}
    selection = select(tmp_path, monkeypatch, json.dumps(out))
    assert not isinstance(selection, SelectorFailure)
    assert (selection.passage_ids, selection.can_answer) == (["p02"], False)


def test_a_failure_can_be_dumped_without_the_exception_it_carries() -> None:
    failure = SelectorFailure(
        passage_ids=["p01"],
        can_answer=True,
        failure="Truncated",
        ended=Truncated("cut off", call_id="c-select", cost_usd=0.001),
    )
    dumped = json.loads(failure.model_dump_json())
    assert dumped == {
        "passage_ids": ["p01"],
        "can_answer": True,
        "missing": None,
        "failure": "Truncated",
    }
    assert failure.ended is not None  # still there for the record
