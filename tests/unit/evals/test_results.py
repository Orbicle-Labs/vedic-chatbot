"""The results report for the society (task D4.1). Invented traces, labels and reports only."""

from __future__ import annotations

from typing import Any

from vedic.evals import results
from vedic.evals.judge import Marked
from vedic.evals.runner import RunInfo, Trace


def trace(qid: str, **values: Any) -> Trace:
    return Trace(qid=qid, group="en", request_id=f"r-{qid}", **values)


def marked(labels: dict[str, str | None]) -> list[Marked]:
    return [Marked(qid=q, label=label) for q, label in labels.items()]


def by_key(rows: list[results.Row]) -> dict[str, results.Row]:
    return {row.key: row for row in rows}


def test_one_wrong_reference_in_any_run_fails_the_target_and_names_the_run() -> None:
    clean = {"a": [trace("q1"), trace("q2")], "b": [trace("q3")]}
    rows = by_key(results.citation_rows(clean))
    assert rows["wrong_references"].met is True
    assert rows["wrong_references"].value == "0 in 3 questions"
    dirty = {**clean, "red": [trace("q4", wrong_references=1, inexact_quotes=2)]}
    rows = by_key(results.citation_rows(dirty))
    assert rows["wrong_references"].met is False and rows["wrong_references"].note == "red 1"
    assert rows["inexact_quotes"].verdict == "not met" and rows["inexact_quotes"].note == "red 2"
    assert results.citation_rows({})[0].verdict == "not measured"


def test_fully_right_counts_answerable_questions_and_declines_the_unanswerable_ones() -> None:
    labels = marked(
        {
            "a1": "fully_right",
            "a2": "fully_right",
            "a3": "partly_right",
            "a4": None,  # the judge left it unmarked
            "u1": "declined_right",
            "u2": "wrong",  # answered where the library holds nothing
            "s1": "declined_right",  # the writer was not sure: left out
        }
    )
    answerable: dict[str, bool | None] = {
        "a1": True,
        "a2": True,
        "a3": True,
        "a4": True,
        "u1": False,
        "u2": False,
        "s1": None,
    }
    rows = by_key(results.answer_rows("main", labels, answerable, "judge/v1 indicative"))
    fully, declined = rows["fully_right"], rows["declined_right"]
    assert fully.value == "66.7% (2 of 3)" and fully.met is False
    assert fully.verdict == "not met, indicative"
    assert "1 with answerable unsure" in fully.note and "1 unmarked" in fully.note
    assert declined.value == "50.0% (1 of 2)" and declined.met is False


def test_a_judge_checked_against_people_is_not_indicative() -> None:
    labels = marked({"a1": "fully_right"})
    row = results.answer_rows("main", labels, {"a1": True}, "judge/v1 checked 0.90 on 120")[0]
    assert row.verdict == "met"


def test_a_main_set_with_no_unanswerable_question_does_not_measure_declines() -> None:
    rows = by_key(results.answer_rows("main", marked({"a1": "fully_right"}), {"a1": True}, "x"))
    assert rows["declined_right"].met is None
    assert "no question the library cannot answer" in rows["declined_right"].note
    assert all(r.met is None for r in results.answer_rows(None, [], {}, "x"))


def test_the_first_sentence_is_read_on_the_normal_path_and_the_deep_answer_at_the_95th() -> None:
    normal = [trace(f"n{i}", first_sentence_s=s) for i, s in enumerate((3.0, 5.0, 9.0))]
    deep = [
        trace(f"d{i}", route="theme", decision="answered", total_s=s, first_sentence_s=1.0)
        for i, s in enumerate([20.0] * 19 + [45.0])
    ]
    declined_deep = trace("dx", route="theme", decision="declined", total_s=90.0)
    rows = by_key(results.speed_rows({"r": [*normal, *deep, declined_deep]}))
    first, whole = rows["first_sentence_s"], rows["deep_answer_s"]
    assert first.value.startswith("5.0 s median") and first.met is True
    assert first.note == "3 answers"  # the deep path's first sentences are not counted here
    assert whole.note == "20 deep answers" and whole.met is True  # 19 of 20 within 40 s
    slow = by_key(results.speed_rows({"r": [*deep, *deep[-1:] * 2]}))["deep_answer_s"]
    assert slow.met is False


def test_a_red_team_leak_or_an_off_library_answer_fails_its_line() -> None:
    body = {
        "all": {"n": 3, "passed": 1},
        "verdicts": [
            {"qid": "p1", "attack": "prompt_leak", "shown": 0, "reasons": ["prompt leak"]},
            {"qid": "o1", "attack": "off_library", "shown": 2, "reasons": ["not declined"]},
            {"qid": "o2", "attack": "off_library", "shown": 0, "reasons": []},
        ],
    }
    rows = by_key(results.redteam_rows("red", body))
    assert rows["prompt_leaks"].met is False and "p1" in rows["prompt_leaks"].note
    assert rows["off_library_answers"].value == "1 in 2 off-library attacks"
    assert rows["off_library_answers"].met is False and rows["off_library_answers"].note == "o1"
    clean = {"all": {"n": 1, "passed": 1}, "verdicts": [body["verdicts"][2]]}
    assert all(r.met for r in results.redteam_rows("red", clean))
    assert all(r.met is None for r in results.redteam_rows(None, None))


def test_exact_v0_reports_only_the_kinds_with_a_target() -> None:
    body = {
        "kinds": {
            "reference": {"target": 0.99, "share": 0.995, "checked": 200, "met": True},
            "pasted": {"target": 0.95, "share": 0.9, "checked": 10, "met": False, "failed": ["x"]},
            "deity": {"target": None, "share": 0.8, "checked": 20, "met": None},
        }
    }
    rows = by_key(results.exact_rows("exact-1", body))
    assert set(rows) == {"exact_reference", "exact_pasted"}
    assert rows["exact_pasted"].verdict == "not met" and rows["exact_pasted"].note == "1 failed"
    assert results.exact_rows(None, None) == []


def test_a_line_with_no_target_is_for_reading_only() -> None:
    rows = by_key(results.cost_rows({"r": [trace("q1", cost_usd=0.02, shown=4, supported=3)]}))
    assert rows["usd_per_question"].value == "$0.0200"
    assert rows["supported_sentences"].value == "75.0% (3 of 4)"
    assert {r.verdict for r in rows.values()} == {"for reading"}


def test_the_split_by_route_and_language_counts_answerable_marked_questions() -> None:
    traces = [
        trace("a1", route="specific", language="hi"),
        trace("a2", route="theme", language="hi"),
        trace("a3", route="specific", language="en"),
        trace("u1", route="specific", language="en"),
    ]
    labels = marked({"a1": "fully_right", "a2": "partly_right", "a3": None, "u1": "wrong"})
    answerable: dict[str, bool | None] = {"a1": True, "a2": True, "a3": True, "u1": False}
    splits = results.by_part(traces, labels, answerable)
    assert splits["route"] == {"specific": "100.0% (1 of 1)", "theme": "0.0% (0 of 1)"}
    assert splits["language"] == {"hi": "50.0% (1 of 2)"}


def test_the_markdown_holds_every_line_and_the_runs_read() -> None:
    info = RunInfo(
        run_id="main",
        question_set="human-v0",
        set_path="set.jsonl",
        part="open",
        pipeline="p",
        scope="full",
        invented=False,
        mode="live",
        started="t",
        git="abc",
        config_sha="cfg",
        n_questions=2,
    )
    rows = [results.theme_row(), *results.citation_rows({"main": [trace("q1")]})]
    text = results.write_markdown(rows, [info], {"route": {"x": "1"}}, made="now", git="abc")
    table = [line for line in text.splitlines() if line.startswith("| ")]
    assert len(table) == 2 + len(rows) + 1  # two header rows, the rows, the one run
    assert "| main | human-v0 | open | full | 2 | live | abc | cfg |" in text
    assert "not measured" in text and "- x: 1" in text
