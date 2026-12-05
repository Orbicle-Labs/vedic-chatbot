"""The deep check replayed over a run's deep answers (C4.2, C's line c033bd4). Invented text
only; the check's call is a fake, so nothing here reaches a provider."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from vedic.answer.deep_check import CheckOut, VerdictOut
from vedic.contracts.models import Citation, Passage, Sentence
from vedic.evals import deep_replay
from vedic.evals.deep_replay import Checked
from vedic.evals.runner import Answered, Trace
from vedic.llm import GatewayError, SpendCapReached

PASSAGES = {
    pid: Passage(
        passage_id=pid,
        record_id=f"{work}|rig/1/2/3|1",
        mantra_id="rig/1/2/3",
        work_id=work,
        lang="en",
        text="Invented passage text.",
    )
    for pid, work in (("pA", "InventedWorkA"), ("pB", "InventedWorkB"))
}


def said(text: str, passage_id: str) -> Sentence:
    cite = Citation(passage_id=passage_id, cited_text="Invented", start_block=0, end_block=0)
    return Sentence(text=text, citations=[cite])


def answer(*sentences: Sentence, qid: str = "q1", decision: str = "answered") -> Answered:
    return Answered(qid=qid, request_id="r1", decision=decision, sentences=sentences)


def trace(qid: str = "q1", deep: bool = True, **dropped: int) -> Trace:
    return Trace(
        qid=qid,
        group="en",
        request_id="r1",
        dropped=dropped,
        gap_reported=False,
        deep_mantras=("rig/1/2/3",) if deep else (),
    )


FIRST = said("The first invented work lights the lamp at dawn.", "pA")
SECOND = said("The second invented work names the river.", "pB")
ELSEWHERE = said("He adds that the lamp burns all night.", "pB")  # points back, cites B
SAME = said("He also says the river wakes later.", "pA")  # points back, cites A


def checked(**verdicts: str) -> Checked:
    """Verdicts by sentence number, written s1="supported" and so on."""
    return Checked(qid="q1", verdicts={int(k[1:]): v for k, v in verdicts.items()})  # type: ignore[misc]


def test_partly_not_supported_and_no_verdict_each_drop_and_are_counted_apart() -> None:
    done = deep_replay.replay(
        answer(FIRST, SECOND, FIRST, SECOND, FIRST),
        trace(),
        checked(s1="supported", s2="partly", s3="not_supported", s5="supported"),
        PASSAGES,
    )
    assert done is not None
    assert done.dropped == (2, 3, 4)
    assert done.why == {"support": 2, "unchecked": 1}
    assert done.sentences == (FIRST, FIRST)
    assert done.decision == "partial"  # 3 of 5 written dropped


def test_after_a_drop_the_next_sentence_is_read_against_the_last_one_kept() -> None:
    # SAME points back and cites A. Beside FIRST (A) it stays; FIRST is dropped here, so it
    # is read against nothing shown, and a pointing word there points elsewhere.
    kept = deep_replay.replay(
        answer(FIRST, SAME), trace(), checked(s1="supported", s2="supported"), PASSAGES
    )
    assert kept is not None and kept.dropped == ()
    moved = deep_replay.replay(
        answer(FIRST, SAME), trace(), checked(s1="not_supported", s2="supported"), PASSAGES
    )
    assert moved is not None and moved.dropped == (1, 2)
    assert moved.why == {"support": 1, "attribution": 1}
    assert moved.decision == "declined"  # nothing kept


def test_the_decision_counts_the_run_s_own_drops_and_a_partial_answer_stays_partial() -> None:
    supported = checked(s1="supported", s2="supported", s3="partly")
    one_of_three = deep_replay.replay(answer(FIRST, SECOND, FIRST), trace(), supported, PASSAGES)
    assert one_of_three is not None and one_of_three.decision == "answered"
    with_run_drops = deep_replay.replay(
        answer(FIRST, SECOND, FIRST), trace(support=2), supported, PASSAGES
    )
    assert with_run_drops is not None and with_run_drops.decision == "partial"  # 3 of 5
    partial = deep_replay.replay(
        answer(FIRST, SECOND, decision="partial"),
        trace(),
        checked(s1="supported", s2="supported"),
        PASSAGES,
    )
    assert partial is not None and partial.dropped == () and partial.decision == "partial"


def test_a_failed_call_leaves_the_answer_as_the_run_showed_it() -> None:
    failed = Checked(qid="q1", failed="ProviderError")
    assert deep_replay.replay(answer(FIRST), trace(), failed, PASSAGES) is None


def test_only_shown_answers_of_the_deep_path_are_replayed() -> None:
    answers = [
        answer(FIRST, qid="q1"),
        answer(FIRST, qid="q2"),  # the normal path
        answer(qid="q3", decision="declined"),
        answer(FIRST, qid="q4", decision="partial"),
    ]
    traces = {
        "q1": trace("q1"),
        "q2": trace("q2", deep=False),
        "q3": trace("q3"),
        "q4": trace("q4"),
    }
    assert [a.qid for a in deep_replay.deep_answers(answers, traces)] == ["q1", "q4"]


async def test_one_call_per_answer_at_the_named_version_with_no_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple[str, tuple[str, int], str]] = []

    async def fake(role: str, prompt: tuple[str, int], user: str, schema: Any) -> Any:
        asked.append((role, prompt, user))
        if "q-fails" in user:
            raise GatewayError("invented failure")
        out = CheckOut(verdicts=[VerdictOut(n=1, verdict="partly")])
        return SimpleNamespace(value=out, reply=None)

    monkeypatch.setattr(deep_replay, "complete_structured", fake)
    fails = answer(said("An invented q-fails sentence.", "pA"), qid="q2")
    done = await deep_replay.check_all(
        [answer(FIRST, SECOND), fails], {"pA": "Invented title"}, ("check_deep", 2)
    )
    assert done == [
        Checked(qid="q1", verdicts={1: "partly"}),
        Checked(qid="q2", failed="GatewayError"),
    ]
    assert [(role, prompt) for role, prompt, _ in asked] == [("check_deep", ("check_deep", 2))] * 2
    assert 'title="Invented title"' in asked[0][2]  # the live path's titles


async def test_a_full_daily_cap_stops_the_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    async def capped(*args: Any, **kwargs: Any) -> Any:
        raise SpendCapReached("invented: the cap is reached")

    monkeypatch.setattr(deep_replay, "complete_structured", capped)
    with pytest.raises(SpendCapReached):
        await deep_replay.check_all([answer(FIRST)], {}, ("check_deep", 1))


def test_the_verdicts_are_counted_by_sentence_and_failed_calls_apart() -> None:
    answers = {"q1": answer(FIRST, SECOND, FIRST), "q2": answer(FIRST, qid="q2")}
    counts = deep_replay.verdict_counts(
        [checked(s1="supported", s2="partly"), Checked(qid="q2", failed="Refused")], answers
    )
    assert counts == {"failed_calls": 1, "none": 1, "partly": 1, "supported": 1}
