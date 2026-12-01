"""Approved answers: matched by vector, confirmed by one strict check, served with the mark.
Replay mode only: no Gemini or Claude call is paid. Invented text only."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import approved as approved_module
from vedic.answer.approved import (
    EMBED_DIM,
    PROMPT,
    ROLE,
    ApprovedAnswer,
    MatchOut,
    exact_key,
    find_approved,
    find_exact,
    question_text,
    user_message,
)
from vedic.contracts.models import Citation, Reference, Sentence
from vedic.llm.errors import Truncated
from vedic.llm.gateway import claude_call
from vedic.llm.testing import register_reply, register_vectors, temp_gateway

ROOT = Path(__file__).resolve().parents[3]
QUESTION = "Why is the lamp kept burning?"
APPROVED = ApprovedAnswer(
    approved_answer_id="aa1",
    question="Why is the lamp always kept lit?",
    language="en",
    sentences=(
        Sentence(
            text="The commentator says the lamp always burns.",
            citations=[Citation(passage_id="p1", cited_text="x", start_block=0, end_block=1)],
        ),
    ),
    references=(Reference(mantra_id="rig/1/1/1", work_id="work_a", display="Rigveda 1.1.1 · W"),),
)


class FakeStore:
    def __init__(self, found: list[tuple[ApprovedAnswer, float]]) -> None:
        self.found = found

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        assert len(vector) == EMBED_DIM
        return self.found[:k]

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        for approved, _ in self.found:
            if exact_key(approved.question) == key and approved.language == language:
                return approved
        return None


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_titles(v) for k, v in value.items() if k != "title"}
    if isinstance(value, list):
        return [_drop_titles(v) for v in value]
    return value


def test_the_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    request = claude_call(ROLE, PROMPT, "an invented check", MatchOut).request
    sent = _drop_titles(request["output_config"]["format"]["schema"])
    expected = json.loads(
        (ROOT / "prompts" / "approved_match" / "schema.json").read_text(encoding="utf-8")
    )
    assert sent == expected


def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verdict: str | None) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    # The question goes out in the symmetric format, as the store's approved questions do.
    texts = [question_text(QUESTION)]
    register_vectors(env.recordings, texts=texts, dim=EMBED_DIM, vectors=[[0.01] * EMBED_DIM])
    if verdict is not None:
        register_reply(
            env.recordings,
            role=ROLE,
            prompt=PROMPT,
            user=user_message(QUESTION, APPROVED.question),
            text=json.dumps({"verdict": verdict}),
            schema=MatchOut,
        )


async def test_a_close_question_confirmed_as_the_same_is_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, "same")
    matched, replies, ended = await find_approved(
        QUESTION, FakeStore([(APPROVED, 0.93)]), language="en"
    )
    assert matched is not None and matched.answer.approved_answer_id == "aa1"
    assert len(replies) == 1 and ended == ()


async def test_the_strict_check_can_refuse_a_close_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch, "different")
    matched, replies, ended = await find_approved(
        QUESTION, FakeStore([(APPROVED, 0.93)]), language="en"
    )
    assert matched is None
    assert len(replies) == 1 and ended == ()


@pytest.mark.parametrize(("score", "language"), [(0.5, "en"), (0.95, "hi")])
async def test_a_far_question_or_another_language_is_not_even_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, score: float, language: str
) -> None:
    replay(tmp_path, monkeypatch, None)  # no check registered: a call would fail
    matched, replies, ended = await find_approved(
        QUESTION, FakeStore([(APPROVED, score)]), language=language
    )
    assert matched is None and replies == () and ended == ()


async def test_without_an_embedding_the_normal_path_is_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # no vectors registered
    matched, replies, ended = await find_approved(
        QUESTION, FakeStore([(APPROVED, 0.99)]), language="en"
    )
    assert matched is None and replies == () and ended == ()


async def test_a_failing_store_gives_no_match_and_the_normal_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # With the database down, D's mode reader falls to approved_only with may_pay True
    # (#171), so the usual match runs against a store that cannot answer.
    replay(tmp_path, monkeypatch, None)

    class Down(FakeStore):
        async def nearest(
            self, vector: Sequence[float], k: int
        ) -> list[tuple[ApprovedAnswer, float]]:
            raise ConnectionError("the store is down")

    matched, replies, ended = await find_approved(QUESTION, Down([]), language="en")
    assert matched is None and replies == () and ended == ()


async def test_a_match_check_cut_off_is_returned_so_the_record_counts_its_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A cut-off or refused call is paid for: it used to be caught as a plain GatewayError and
    # lost from the record's cost. It now comes back, and the normal path is still taken.
    replay(tmp_path, monkeypatch, None)
    cut = Truncated("max_tokens", call_id="c-cut", cost_usd=0.002)

    async def cut_off(*args: Any, **kwargs: Any) -> Any:
        raise cut

    monkeypatch.setattr(approved_module, "complete_structured", cut_off)
    matched, replies, ended = await find_approved(
        QUESTION, FakeStore([(APPROVED, 0.93)]), language="en"
    )
    assert matched is None and replies == () and ended == (cut,)


def test_a_question_is_embedded_in_the_symmetric_format_of_session_b() -> None:
    assert question_text("Why is it lit?") == "task: sentence similarity | query: Why is it lit?"


# D-62: past the daily cap, only the exact question is served, with no call at all.


async def test_the_exact_question_is_matched_with_no_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing recorded: any call would fail
    store = FakeStore([(APPROVED, 0.99)])
    typed = "  why is the LAMP   always kept lit? "  # case and spaces differ, the words do not
    matched = await find_exact(typed, store, language="en")
    assert matched is not None and matched.answer.approved_answer_id == APPROVED.approved_answer_id
    assert matched.replies == ()


@pytest.mark.parametrize(
    "question",
    [
        "Why is the lamp always kept lit",  # no question mark: another question
        "Why is the lamp kept lit?",  # a word less
        "Why is the lamp always kept burning?",  # a similar question is not the same
    ],
)
async def test_anything_but_the_exact_question_is_no_match(question: str) -> None:
    assert await find_exact(question, FakeStore([(APPROVED, 0.99)]), language="en") is None


async def test_the_exact_match_keeps_to_the_reply_language_and_survives_a_failing_store() -> None:
    assert await find_exact(APPROVED.question, FakeStore([(APPROVED, 0.99)]), language="hi") is None

    class Down:
        async def nearest(self, vector: Sequence[float], k: int) -> list[Any]:
            return []

        async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
            raise ConnectionError("the store is down")

    assert await find_exact(APPROVED.question, Down(), language="en") is None
