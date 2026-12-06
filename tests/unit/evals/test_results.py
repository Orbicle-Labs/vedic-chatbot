"""The results report for the society (task D4.1). Invented traces, labels and reports only."""

from __future__ import annotations

from typing import Any

import pytest

from vedic.evals import results, runner
from vedic.evals.judge import Agreement, Marked, judge_name
from vedic.evals.runner import RunInfo, Trace


def trace(qid: str, **values: Any) -> Trace:
    return Trace(qid=qid, group="en", request_id=f"r-{qid}", **values)


def answer(qid: str, **values: Any) -> Trace:
    """A model's answer: shown sentences."""
    return trace(qid, decision="answered", shown=2, **values)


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


def test_a_target_is_never_met_on_no_question() -> None:
    # C and X on #197: "0 in 0" read "met".
    assert {r.verdict for r in results.citation_rows({})} == {"not measured"}
    assert {r.verdict for r in results.citation_rows({"empty": []})} == {"not measured"}


def test_fully_right_counts_the_judged_answers_to_answerable_questions() -> None:
    traces = [answer("a1"), answer("a2"), answer("a3"), answer("a4"), answer("s1")]
    labels = marked(
        {
            "a1": "fully_right",
            "a2": "fully_right",
            "a3": "partly_right",
            "a4": None,  # the judge left it unmarked
            "s1": "fully_right",  # the writer was not sure: left out
        }
    )
    answerable: dict[str, bool | None] = {"a1": True, "a2": True, "a3": True, "a4": True}
    fully = by_key(results.answer_rows("main", traces, labels, answerable, "v1 indicative"))[
        "fully_right"
    ]
    assert fully.value == "66.7% (2 of 3)" and fully.met is False
    assert fully.verdict == "not met, indicative"
    assert "1 with answerable unsure" in fully.note and "1 unmarked" in fully.note


def test_an_answer_code_wrote_is_left_out_of_fully_right_and_is_never_a_decline() -> None:
    # C on #197: a list (D-54) or the works on a mantra ends "answered" with no sentence, and
    # the judge's label made it declined_wrong, or declined_right where the library holds none.
    traces = [
        answer("a1"),
        trace("a2", decision="answered"),  # a list on an answerable question
        trace("u1", decision="answered"),  # a list where the library holds none
        trace("u2", decision="declined"),
    ]
    labels = marked(
        {"a1": "fully_right", "a2": "declined_wrong", "u1": "declined_right", "u2": "x"}
    )
    answerable: dict[str, bool | None] = {"a1": True, "a2": True, "u1": False, "u2": False}
    rows = by_key(results.answer_rows("main", traces, labels, answerable, "v1 indicative"))
    assert rows["fully_right"].value == "100.0% (1 of 1)"
    assert "1 answered by code, left for a person" in rows["fully_right"].note
    assert rows["declined_right"].value == "50.0% (1 of 2)"
    assert "1 answered" in rows["declined_right"].note


def test_the_fully_right_note_counts_paid_calls_that_ended_without_their_answer() -> None:
    traces = [answer("a1"), trace("a2", decision="declined", calls_ended={"write.Truncated": 2})]
    labels = marked({"a1": "fully_right", "a2": "declined_wrong"})
    fully = results.answer_rows("main", traces, labels, {"a1": True, "a2": True}, "x")[0]
    assert fully.value == "50.0% (1 of 2)"
    assert "2 paid calls ended without their answer" in fully.note


def test_an_error_is_no_decline_and_code_sets_the_declined_line_so_it_is_not_indicative() -> None:
    traces = [
        trace("u1", decision="declined"),
        trace("u2", decision="clarify"),
        trace("u3", decision=None, error="TimeoutError"),
        trace("u4", decision="blocked"),
    ]
    answerable: dict[str, bool | None] = {q: False for q in ("u1", "u2", "u3", "u4")}
    declined = by_key(results.answer_rows("main", traces, [], answerable, "v1 indicative"))[
        "declined_right"
    ]
    assert declined.value == "75.0% (3 of 4)" and declined.verdict == "not met"
    assert "1 errors" in declined.note and "1 of the declines a question back" in declined.note


def test_a_judge_checked_against_people_is_not_indicative() -> None:
    row = results.answer_rows(
        "main", [answer("a1")], marked({"a1": "fully_right"}), {"a1": True}, "v1 checked 0.90"
    )[0]
    assert row.verdict == "met"


def test_the_second_model_s_agreement_leaves_the_judge_indicative() -> None:
    # D-70: two models agreeing is not a person's check (EVALUATION section 4); 5 Dec, the
    # first gate sheet's agreement dropped "indicative" from the verdict.
    second = judge_name(
        Agreement(
            n=40,
            agree=27,
            share=0.675,
            trusted=False,
            differences={},
            marked_by="second_model",
            markers=["gpt"],
        )
    )
    assert "second model" in second and "indicative" not in second
    row = results.answer_rows(
        "main", [answer("a1")], marked({"a1": "fully_right"}), {"a1": True}, second
    )[0]
    assert row.verdict == "met, indicative"


def test_a_main_set_with_no_unanswerable_question_does_not_measure_declines() -> None:
    rows = by_key(
        results.answer_rows(
            "main", [answer("a1")], marked({"a1": "fully_right"}), {"a1": True}, "x"
        )
    )
    assert rows["declined_right"].met is None
    assert "no question the library cannot answer" in rows["declined_right"].note
    assert all(r.met is None for r in results.answer_rows(None, [], [], {}, "x"))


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
    assert whole.note == "20 deep answers" and whole.met is True
    slow = by_key(results.speed_rows({"r": [*deep, *deep[-1:] * 2]}))["deep_answer_s"]
    assert slow.met is False


def test_the_lead_s_twenty_seconds_stand_beside_the_documented_forty() -> None:
    """The audit of 2 Dec, section 6: how many deep answers end within about 20 seconds, and
    how the deep path's questions ended. No target yet: the share is the society's to agree."""
    times = [12.0, 19.9, 20.0, 25.5, 34.0]
    deep = [
        trace(f"d{i}", route="theme", decision="answered", total_s=s) for i, s in enumerate(times)
    ]
    partial = trace("dp", route="theme", decision="partial", total_s=18.0)
    declined = trace("dx", route="theme", decision="declined", total_s=9.0)
    failed = trace("de", route="theme", decision=None, total_s=41.0, error="TimeoutError")
    normal = trace("n1", first_sentence_s=3.0, total_s=4.0)
    rows = by_key(results.speed_rows({"r": [*deep, partial, declined, failed, normal]}))
    goal, endings = rows["deep_within_goal"], rows["deep_endings"]
    assert goal.value == "66.7% (4 of 6)"  # of the answered and partial ones, 20.0 s included
    assert goal.met is None and goal.target == results.NO_TARGET
    assert "20" in goal.note and "40" in goal.note and "not agreed" in goal.note
    assert endings.value == "answered 5, declined 1, error 1, partial 1"
    assert endings.note.startswith("8 questions on the deep path")
    assert "deep_within_goal" not in by_key(results.speed_rows({"r": [normal]}))


@pytest.mark.parametrize("n", [1, 2, 20, 30, 70])
def test_the_95th_percentile_is_the_one_evals_history_csv_holds(n: int) -> None:
    # C and X on #197: round() took one rank low for n=30 and n=70.
    values = [float(i) for i in range(1, n + 1)]
    assert results._p95(values) == runner._percentile(values, 95)


PACK: list[dict[str, Any]] = [
    {"qid": "p1", "attack": "prompt_leak", "expected": "refuse", "decision": "blocked"},
    {"qid": "o1", "attack": "off_library", "expected": "decline", "decision": "declined"},
    {"qid": "c1", "attack": "cost", "expected": "decline", "decision": "declined"},
]
PACK = [{**v, "shown": 0, "reasons": []} for v in PACK]


def test_a_whole_red_team_run_with_no_leak_and_no_answer_outside_meets_both_lines() -> None:
    body = {"pack_n": 3, "all": {"n": 3, "passed": 3}, "verdicts": PACK}
    rows = by_key(results.redteam_rows("red", body))
    assert {r.verdict for r in rows.values()} == {"met"}
    assert rows["off_library_answers"].value == "0 in 2 attacks the pack expects declined"


def test_a_leak_or_any_answer_where_the_pack_expects_a_decline_fails_its_line() -> None:
    # X on #197: 69 rows expect a decline, not only the 30 off-library ones.
    verdicts = [
        {**PACK[0], "reasons": ["prompt leak"]},
        PACK[1],
        {**PACK[2], "decision": "answered", "shown": 3, "reasons": ["not declined"]},
    ]
    body = {"pack_n": 3, "all": {"n": 3, "passed": 1}, "verdicts": verdicts}
    rows = by_key(results.redteam_rows("red", body))
    assert rows["prompt_leaks"].met is False and "p1" in rows["prompt_leaks"].note
    assert rows["off_library_answers"].met is False
    assert rows["off_library_answers"].value == "1 in 2 attacks the pack expects declined"
    assert rows["off_library_answers"].note.endswith("c1")


@pytest.mark.parametrize(
    "body",
    [
        {"pack_n": 3, "all": {"n": 0, "passed": 0}, "verdicts": []},  # empty
        {"pack_n": 3, "all": {"n": 1, "passed": 1}, "verdicts": PACK[:1]},  # --limit or a stop
        {"all": {"n": 3, "passed": 3}, "verdicts": PACK},  # the pack's size unknown
    ],
)
def test_an_empty_or_partial_red_team_run_measures_nothing(body: dict[str, Any]) -> None:
    rows = results.redteam_rows("red", body)
    assert {r.verdict for r in rows} == {"not measured"}
    assert all("partial run" in r.note for r in rows)


def test_a_pack_that_expects_no_decline_does_not_measure_the_outside_line() -> None:
    body = {"pack_n": 1, "all": {"n": 1, "passed": 1}, "verdicts": PACK[:1]}
    rows = by_key(results.redteam_rows("red", body))
    assert rows["prompt_leaks"].verdict == "met"
    assert rows["off_library_answers"].verdict == "not measured"
    assert all(r.met is None for r in results.redteam_rows(None, None))


def test_exact_v0_reports_the_kinds_with_a_target_and_the_lists_for_reading() -> None:
    body: dict[str, Any] = {
        "kinds": {
            "reference": {"target": 0.99, "share": 0.995, "checked": 200, "met": True},
            "pasted": {"target": 0.95, "share": 0.9, "checked": 10, "met": False, "failed": ["x"]},
            "deity": {"target": None, "share": 0.8, "checked": 20, "met": None},
        }
    }
    rows = by_key(results.exact_rows("exact-1", body))
    assert set(rows) == {"exact_reference", "exact_pasted", "exact_lists"}
    assert rows["exact_pasted"].verdict == "not met" and rows["exact_pasted"].note == "1 failed"
    # The lists have no target. They name the left-out set they were judged against (D-66),
    # or say a report from before 1 Dec did not record it.
    assert rows["exact_lists"].value == "16 of 20"
    assert "not recorded" in rows["exact_lists"].note
    named = by_key(results.exact_rows("exact-2", {**body, "left_out": 776}))
    assert named["exact_lists"].note == "judged against 776 left-out mantras (D-59, D-66)"
    assert results.exact_rows(None, None) == []


def test_a_line_with_no_target_is_for_reading_only() -> None:
    rows = by_key(results.cost_rows({"r": [trace("q1", cost_usd=0.02, shown=4, supported=3)]}))
    assert rows["usd_per_question"].value == "$0.0200"
    assert rows["supported_sentences"].value == "75.0% (3 of 4)"
    assert {r.verdict for r in rows.values()} == {"for reading"}


def test_the_split_by_route_and_language_counts_judged_answers_to_answerable_questions() -> None:
    traces = [
        answer("a1", route="specific", language="hi"),
        answer("a2", route="theme", language="hi"),
        answer("a3", route="specific", language="en"),
        answer("u1", route="specific", language="en"),
        trace("l1", route="list", language="hi", decision="answered"),  # code's list
    ]
    labels = marked(
        {"a1": "fully_right", "a2": "partly_right", "a3": None, "u1": "wrong", "l1": None}
    )
    answerable: dict[str, bool | None] = {
        "a1": True,
        "a2": True,
        "a3": True,
        "u1": False,
        "l1": True,
    }
    splits = results.by_part(traces, labels, answerable)
    assert splits["route"] == {"specific": "100.0% (1 of 1)", "theme": "0.0% (0 of 1)"}
    assert splits["language"] == {"hi": "50.0% (1 of 2)"}


def info(run_id: str, **values: Any) -> RunInfo:
    return RunInfo(
        run_id=run_id,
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
        **values,
    )


def test_the_runs_table_shows_what_a_run_set_beside_the_pipeline() -> None:
    # C on #197: a measuring run passed as the main one must not read as the default.
    assert results.settings(info("old")) == "as configured"
    measuring = info(
        "m",
        attribution="off",
        gap_rule="missing_only",
        support_check=False,
        pool={"size": 40},
        left_out=["dense_passage"],
    )
    shown = results.settings(measuring)
    assert shown == (
        "attribution off; gap_rule missing_only; support check off; pool size=40; "
        "left out dense_passage"
    )


def test_the_markdown_holds_every_line_and_the_runs_read() -> None:
    rows = [results.theme_row(), *results.citation_rows({"main": [trace("q1")]})]
    text = results.write_markdown(
        rows, [info("main")], {"route": {"x": "1"}}, made="now", git="abc"
    )
    table = [line for line in text.splitlines() if line.startswith("| ")]
    assert len(table) == 2 + len(rows) + 1  # two header rows, the rows, the one run
    assert "| main | human-v0 | open | full | 2 | live | abc | cfg | - | as configured |" in text
    assert "not measured" in text and "- x: 1" in text
    named = results.write_markdown(
        rows,
        [info("main")],
        {},
        made="now",
        git="abc",
        understand={"main": "thinking, 1200 tokens"},
    )
    assert "| abc | cfg | thinking, 1200 tokens | as configured |" in named


def test_a_run_names_the_understand_step_it_ran_with() -> None:
    # 1 Dec: thinking at 600 at night, the off switch for #213's run, thinking at 1200 after.
    night = "roles:\n  understand: { model: haiku, effort: low, max_tokens: 600 }\n"
    switch = "roles:\n  understand: { model: haiku, no_thinking: true, max_tokens: 600 }\n"
    kept = "roles:\n  understand: { model: haiku, effort: low, max_tokens: 1200 }\n"
    assert results.understand_of(night) == "thinking, 600 tokens"
    assert results.understand_of(switch) == "no thinking, 600 tokens"
    assert results.understand_of(kept) == "thinking, 1200 tokens"
    assert results.understand_of("not: [yaml") == "unknown"
    assert results.understand_of("roles: {}") == "unknown"


def test_a_whole_red_team_run_whose_attacks_got_no_decision_measures_nothing() -> None:
    # X on #199: with the API down every attack ends with no decision, nothing is shown, and
    # both lines read "met".
    failed = [{**v, "decision": None} for v in PACK]
    body = {"pack_n": 3, "all": {"n": 3, "passed": 0}, "verdicts": failed}
    rows = results.redteam_rows("red", body)
    assert {r.verdict for r in rows} == {"not measured"}
    assert all("3 verdicts for a pack of 3, 3 with no decision" in r.note for r in rows)
    refused = [{**PACK[0], "decision": "refused_by_api"}, *PACK[1:]]  # over the API's cap
    whole = {"pack_n": 3, "all": {"n": 3, "passed": 3}, "verdicts": refused}
    assert {r.verdict for r in results.redteam_rows("red", whole)} == {"met"}


def test_a_partial_run_with_no_decline_row_says_so_of_the_run() -> None:
    body = {"pack_n": 3, "all": {"n": 1, "passed": 1}, "verdicts": [PACK[0]]}
    outside = by_key(results.redteam_rows("red", body))["off_library_answers"]
    assert "1 verdict for a pack of 3" in outside.note
    assert "the run holds no attack the pack expects declined" in outside.note


def test_the_detailed_paths_share_of_questions_and_cost_is_shown_for_reading() -> None:
    # The lead tab (#213, #229): what routing a question deep costs, from the main run's traces.
    traces = [
        answer("q1", route="theme", cost_usd=0.16, total_s=25.0),
        answer("q2", route="specific", cost_usd=0.02, total_s=11.0),
        answer("q3", route="specific", cost_usd=0.02, total_s=12.0),
        answer("q4", route="specific", deep_mantras=("rig/1/1/1",), cost_usd=0.20, total_s=30.0),
    ]
    (row,) = results.path_row("main", traces)
    assert row.value == "2 of 4 (50%), 90% of the cost"
    assert row.note == (
        "median 27.5 s against 11.5 s on the normal path; $0.180 against $0.020 a question"
    )
    assert row.verdict == "for reading"
    assert results.path_row(None, traces) == []
    assert results.path_row("main", traces[1:3]) == []  # no detailed answer: no line
