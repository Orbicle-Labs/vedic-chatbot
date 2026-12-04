"""The attribution check replayed over a run's shown sentences (C4.2). Invented text only."""

from __future__ import annotations

from vedic.contracts.models import Citation, Passage, Sentence
from vedic.evals import replay
from vedic.evals.runner import Answered, Trace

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


def answer(*sentences: Sentence, decision: str = "answered") -> Answered:
    return Answered(qid="q1", request_id="r1", decision=decision, sentences=sentences)


def trace(**dropped: int) -> Trace:
    return Trace(qid="q1", group="en", request_id="r1", dropped=dropped, gap_reported=False)


FIRST = said("The first invented work lights the lamp at dawn.", "pA")
ELSEWHERE = said("He adds that the lamp burns all night.", "pB")  # points back, cites B
SAME = said("He also says the river wakes later.", "pA")  # points back, cites A


def test_a_sentence_pointing_at_another_work_is_dropped_and_the_next_reads_the_last_kept() -> None:
    done = replay.replay(answer(FIRST, ELSEWHERE, SAME), trace(), PASSAGES)
    assert done is not None
    assert done.dropped == (2,)
    assert done.sentences == (FIRST, SAME)  # SAME is read against FIRST, the last kept
    assert done.decision == "answered"  # 1 of 3 written dropped


def test_more_than_half_dropped_with_the_run_s_own_drops_makes_the_answer_partial() -> None:
    done = replay.replay(answer(FIRST, ELSEWHERE, SAME), trace(support=2), PASSAGES)
    assert done is not None and done.decision == "partial"  # 3 of 5 written dropped
    still = replay.replay(answer(FIRST, SAME, decision="partial"), trace(), PASSAGES)
    assert still is not None and still.dropped == () and still.decision == "partial"


def test_without_its_first_sentence_a_pointing_sentence_points_at_nothing_shown() -> None:
    # As the pipeline's _before: a sentence was dropped and none is shown yet, so "He adds"
    # points at nothing and goes too; a plain sentence is shown, and the next reads it.
    plain_b = said("The second invented work names the river.", "pB")
    same_b = said("He also says the river wakes later.", "pB")
    done = replay.replay(
        answer(FIRST, ELSEWHERE, plain_b, same_b), trace(), PASSAGES, without_first=True
    )
    assert done is not None
    assert done.dropped == (1, 2)
    assert done.sentences == (plain_b, same_b)
    assert done.decision == "answered"  # 2 of 4 written dropped is not more than half


def test_an_answer_left_with_no_sentence_is_a_decline_and_a_decline_is_not_replayed() -> None:
    emptied = replay.replay(answer(FIRST), trace(), PASSAGES, without_first=True)
    assert emptied is not None and emptied.decision == "declined" and emptied.sentences == ()
    assert replay.replay(answer(decision="declined"), trace(), PASSAGES) is None
    assert replay.replay(answer(decision="answered"), trace(), PASSAGES) is None  # by code


def test_a_control_counts_the_answers_the_judge_marked_alike_and_each_move() -> None:
    run = {"q1": "wrong", "q2": "wrong", "q3": "fully_right", "q4": None}
    again = {"q1": "wrong", "q2": "fully_right", "q3": "fully_right", "q4": "wrong"}
    assert replay.flips(run, again) == {
        "same": 2,
        "wrong -> fully_right": 1,
        "no_label -> wrong": 1,
    }


def test_positions_are_written_as_c_writes_them() -> None:
    assert replay.positions((3, 4, 5, 8)) == "3-5,8"
    assert replay.positions((2, 3)) == "2,3"
    assert replay.positions((5,)) == "5"


def test_the_two_ends_keep_the_run_s_marks_for_every_answer_that_did_not_change() -> None:
    run = {"q1": "wrong", "q2": "fully_right", "q3": "wrong"}
    ends = replay.readings(run, {"q1": "partly_right"}, {"q3": "fully_right"})
    assert ends["with_first"] == {"q1": "partly_right", "q2": "fully_right", "q3": "wrong"}
    assert ends["without_first"]["q3"] == "fully_right"
    groups = {"q1": "hi", "q2": "en", "q3": "en"}
    tally = replay.counts(ends["with_first"], groups)
    assert tally["all"] == {"fully_right": 1, "partly_right": 1, "wrong": 1}
    assert tally["hi"] == {"partly_right": 1}
    named = replay.counts({"q4": None}, {}, ("wrong",))
    assert named["unknown"] == {"wrong": 0, "no_label": 1}  # every name, at 0 when absent
    labels = replay.labels_of(["q3", "q1", "q3"], run, ends)
    assert list(labels) == ["q1", "q3"]
    assert labels["q3"] == {"run": "wrong", "with_first": "wrong", "without_first": "fully_right"}
