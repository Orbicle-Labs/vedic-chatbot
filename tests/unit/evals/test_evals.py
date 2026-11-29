"""Grading helpers. No model, no database."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.answer.pipeline import DraftTrace, Trace
from vedic.contracts import Decision
from vedic.evals import history
from vedic.evals.answer_eval import AnswerOutcome, label_from_decision, summarise
from vedic.evals.search_eval import SearchOutcome, recall_table, wins_and_losses
from vedic.evals.sets import Question, load_set, select_part


def test_recall_is_reported_by_group() -> None:
    outcomes = [
        SearchOutcome("q1", "hi", 1),
        SearchOutcome("q2", "hi", 12),
        SearchOutcome("q3", "en", None),
    ]
    table = recall_table(outcomes)
    assert table["hi"]["R@1"] == 0.5 and table["hi"]["R@30"] == 1.0
    assert table["all"]["R@10"] == round(1 / 3, 3)
    assert table["en"]["n"] == 1


def test_wins_and_losses_at_ten() -> None:
    before = [SearchOutcome("a", "", 3), SearchOutcome("b", "", None)]
    after = [SearchOutcome("a", "", 20), SearchOutcome("b", "", 2)]
    assert wins_and_losses(before, after) == (1, 1)


def test_declines_are_labelled_without_a_judge() -> None:
    answerable = Question("q", "?", answerable=True)
    unanswerable = Question("q", "?", answerable=False)
    declined = Trace("r", "?", decision=Decision.DECLINED)
    answered = Trace("r", "?", decision=Decision.ANSWERED)
    assert label_from_decision(answerable, declined) == "declined_wrongly"
    assert label_from_decision(unanswerable, declined) == "declined_correctly"
    assert label_from_decision(unanswerable, answered) == "wrong"
    assert label_from_decision(answerable, answered) is None


def test_the_summary_counts_labels_and_dropped_points() -> None:
    trace = Trace("r", "?", decision=Decision.ANSWERED)
    trace.drafts = [
        DraftTrace("a", ("P1.1",), True, True, None),
        DraftTrace("b", ("P9.9",), False, None, "unknown id"),
        DraftTrace("c", ("P1.2",), True, False, "adds a fact"),
    ]
    trace.timings_ms = {"end": 900}
    outcome = AnswerOutcome(Question("q", "?"), trace, 400, label="fully_right")
    summary = summarise([outcome])
    assert summary["labels"]["fully_right"] == 1
    assert summary["points_dropped_by_code"] == 1 and summary["points_dropped_by_check"] == 1
    assert summary["median_first_point_ms"] == 400


def test_the_regression_set_loads_with_gold_groups() -> None:
    questions = load_set("regression360")
    assert len(questions) == 360
    assert {q.group for q in questions} == {"hi", "en", "hi_roman", "sa_quote"}
    assert all(q.mantra_ids and q.gold_group for q in questions)
    assert select_part(questions, "all") == questions


def test_history_rows_hold_numbers_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "history.csv"
    monkeypatch.setattr(history, "HISTORY", path)
    history.append_history(
        run_id="r1", kind="search", question_set="s", n=3, models={"write": "sonnet"}, metrics={}
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("run_id,date,git_commit")
    assert lines[1].startswith("r1,")
