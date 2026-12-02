"""Which stage lost each miss (C4.2). Invented runs and marks only."""

from __future__ import annotations

from typing import Any

from vedic.evals import misses, runner


def trace(qid: str, *, dropped: dict[str, int] | None = None, gap: bool = False) -> runner.Trace:
    return runner.Trace(
        qid=qid,
        group="g",
        request_id=f"r-{qid}",
        decision="partial",
        dropped=dropped or {},
        gap_reported=gap,
    )


def hits(pool: bool, selected: bool, mantra: bool = True) -> dict[str, bool | None]:
    return {"mantra_recall_10": mantra, "record_in_pool": pool, "record_in_selected": selected}


def test_each_miss_is_given_the_first_stage_on_its_path_that_failed() -> None:
    faithful = {"faithful": "yes", "answers": "fully", "unsupported": "none"}
    cases: list[tuple[str, dict[str, Any], runner.Trace, dict[str, Any], str]] = [
        ("partly_right", hits(False, False), trace("a"), faithful, "search"),
        ("wrong", hits(True, False), trace("b"), faithful, "selector"),
        (
            "declined_wrong",
            hits(True, True),
            trace("c", dropped={"support": 2}),
            {},
            "support check",
        ),
        ("declined_wrong", hits(True, True), trace("d"), {}, "decline rule"),
        (
            "wrong",
            hits(True, True),
            trace("e"),
            {**faithful, "faithful": "no"},
            "writer (unfaithful, passed the support check)",
        ),
        (
            "partly_right",
            hits(True, True),
            trace("f", dropped={"support": 1}),
            faithful,
            "support check",
        ),
        (
            "partly_right",
            hits(True, True),
            trace("g", gap=True),
            faithful,
            "writer (reported a gap)",
        ),
        (
            "partly_right",
            hits(True, True),
            trace("h"),
            {**faithful, "answers": "partly"},
            "writer (incomplete)",
        ),
        ("partly_right", hits(True, True), trace("i"), faithful, "judge (for a person to check)"),
    ]
    for label, measures, t, marks, stage in cases:
        assert misses.stage_of(label, measures, t, marks) == stage, (t.qid, stage)
        assert stage in misses.STAGES


def test_the_stages_the_audit_named_are_told_apart() -> None:
    """The audit of 2 Dec, 3.5: routing, a selector that failed, a selector that doubted, and
    the checks by code each lose an answer in their own way, and were one stage or none."""
    faithful = {"faithful": "yes", "answers": "fully", "unsupported": "none"}

    def ran(qid: str, *stages: str, **fields: Any) -> runner.Trace:
        base = trace(qid, dropped=fields.pop("dropped", None))
        return base.model_copy(update={"stage_ms": dict.fromkeys(stages, 5), **fields})

    doubted = ran("a", "understand", "search", "select", route="specific", decision="declined")
    assert misses.stage_of("declined_wrong", hits(True, True), doubted, {}) == misses.SELECTOR_DOUBT
    wrote = ran("b", "understand", "search", "select", "write", decision="declined")
    assert misses.stage_of("declined_wrong", hits(True, True), wrote, {}) == "decline rule"

    failed = ran("c", "select", "write", calls_ended={"select.Truncated": 1})
    assert misses.stage_of("wrong", hits(True, False), failed, faithful) == misses.SELECTOR_FAILED
    chose = ran("d", "select", "write")
    assert misses.stage_of("wrong", hits(True, False), chose, faithful) == "selector"

    by_code = ran("e", "select", "write", dropped={"attribution": 2, "unknown_mantra": 1})
    assert misses.stage_of("partly_right", hits(True, True), by_code, faithful) == "code checks"
    assert misses.stage_of("declined_wrong", hits(True, True), by_code, {}) == "code checks"
    both = ran("f", "select", "write", dropped={"attribution": 1, "support": 1})
    assert misses.stage_of("partly_right", hits(True, True), both, faithful) == "support check"

    theme = ran("g", "plan", "search", route="theme")
    said = misses.Review(qid="g", route="specific", by="reader-1")
    assert misses.stage_of("wrong", hits(False, False), theme, {}, None, said) == misses.ROUTING
    agrees = misses.Review(qid="g", route="theme", by="reader-1")
    assert misses.stage_of("wrong", hits(False, False), theme, {}, None, agrees) == "deep path"
    for stage in (misses.ROUTING, misses.SELECTOR_DOUBT, misses.SELECTOR_FAILED, "code checks"):
        assert stage in misses.STAGES


def test_a_record_a_person_accepted_counts_as_the_expected_one(tmp_path: Any) -> None:
    """A scholar may find that another passage truly answers the question. The miss is then
    no search or selector miss, and the next stage on the path is asked."""
    path = tmp_path / "reviews.jsonl"
    path.write_text(
        '{"qid": "q1", "record_ids": ["OtherWork|rig/1/2/3|1"], "by": "reader-1"}\n'
        '{"qid": "q2", "record_ids": ["OtherWork|rig/9/9/9|1"], "by": "reader-1"}\n'
        '{"qid": "q2", "record_ids": ["OtherWork|rig/9/9/8|1"], "by": "reader-2"}\n',
        encoding="utf-8",
    )
    reviews = misses.load_reviews(path)
    assert reviews["q2"].by == "reader-2"  # a later line replaces an earlier one
    missed = hits(False, False)
    pool = ["Expected|rig/1/1/1|1", "OtherWork|rig/1/2/3|1"]
    in_pool = misses.with_accepted(missed, reviews["q1"], pool, [])
    assert (in_pool["record_in_pool"], in_pool["record_in_selected"]) == (True, False)
    selected = misses.with_accepted(missed, reviews["q1"], pool, ["OtherWork|rig/1/2/3|1"])
    assert (selected["record_in_pool"], selected["record_in_selected"]) == (True, True)
    assert misses.with_accepted(missed, reviews["q2"], pool, pool) == missed  # not accepted
    assert misses.with_accepted(missed, None, pool, pool) == missed

    marked = {"q1": {"label": "wrong", "marks": {"faithful": "no"}}}
    traces = {"q1": trace("q1")}
    before = misses.label_misses(marked, traces, {"q1": missed})
    after = misses.label_misses(marked, traces, {"q1": selected}, None, reviews)
    assert before["items"][0]["stage"] == "search" and before["items"][0]["review"] is None
    assert after["items"][0]["stage"] == "writer (unfaithful, passed the support check)"
    assert after["items"][0]["review"] == {
        "by": "reader-1",
        "route": None,
        "accepted_records": 1,
    }


def test_the_list_counts_stages_and_leaves_the_fully_right_out() -> None:
    marked = {
        "q1": {"label": "fully_right", "marks": {}},
        "q2": {"label": "partly_right", "marks": {"answers": "partly"}},
        "q3": {"label": "wrong", "marks": {}},
        "q4": {"label": "partly_right", "marks": {}},
    }
    traces = {q: trace(q) for q in ("q1", "q2", "q3", "q4")}
    measures = {
        "q1": hits(True, True),
        "q2": hits(True, True),
        "q3": hits(False, False, mantra=False),
        "q4": hits(False, False),
    }
    body = misses.label_misses(marked, traces, measures)
    assert body["misses"] == 3
    assert body["by_stage"] == {"search": 2, "writer (incomplete)": 1}
    assert body["ids_by_stage"]["search"] == ["q3", "q4"]
    assert misses.mantra_found(body["items"], "search") == (1, 2)
    assert "q1" not in str(body["items"])


def test_a_deep_path_question_is_judged_by_what_the_deep_path_read() -> None:
    deep = runner.Trace(qid="t1", group="g", request_id="r-t1", decision="partial", route="theme")
    faithful = {"faithful": "yes", "answers": "partly", "unsupported": "none"}
    no_selection = hits(True, False)  # no selector ran, so nothing was "selected"
    assert misses.stage_of("partly_right", no_selection, deep, faithful, False) == "deep path"
    read = misses.stage_of("partly_right", no_selection, deep, faithful, True)
    assert read == "writer (incomplete)"  # it read the record: the selector is not to blame
    assert "deep path" in misses.STAGES


def test_an_answer_code_wrote_is_no_search_miss() -> None:
    # C on #197: a list ran no search or selector, so record_in_pool is false, and its old
    # label declined_wrong put it under "search" in C4.2's list.
    listed = runner.Trace(qid="l1", group="g", request_id="r-l1", decision="answered", shown=0)
    for label in ("declined_wrong", None):
        assert misses.stage_of(label, hits(False, False), listed, {}) == misses.CODE_ROUTE
    body = misses.label_misses({"l1": {"label": None}}, {"l1": listed}, {"l1": hits(False, False)})
    assert body["by_stage"] == {misses.CODE_ROUTE: 1}
    assert misses.CODE_ROUTE in misses.STAGES


def test_an_error_is_its_own_stage_and_never_a_search_miss() -> None:
    # C on #199: q1010 was cut off (Truncated) after search and came out as a "search" miss.
    failed = runner.Trace(qid="e1", group="g", request_id="r-e1", error="Truncated")
    assert misses.stage_of("declined_wrong", hits(False, False), failed, {}) == misses.ERROR
    assert misses.STAGES[0] == misses.ERROR


def test_a_decline_whose_writer_was_cut_off_is_not_the_decline_rule() -> None:
    # C on #201: calls_ended tells a writer cut off before its first sentence apart from the
    # writer's own "not in the passages".
    cut = runner.Trace(
        qid="w1",
        group="g",
        request_id="r-w1",
        decision="declined",
        calls_ended={"write.Truncated": 1},
        dropped={"support": 1},
    )
    assert misses.stage_of("declined_wrong", hits(True, True), cut, {}) == misses.WRITER_CUT
    assert misses.stage_of("declined_wrong", hits(False, False), cut, {}) == "search"
    other = cut.model_copy(update={"calls_ended": {"support.Refused": 1}})
    assert misses.stage_of("declined_wrong", hits(True, True), other, {}) == "support check"


def test_a_partial_answer_whose_writer_was_cut_off_is_not_a_reported_gap() -> None:
    # C on #203: a cut-off writer also sets gap_reported, so calls_ended goes first.
    faithful = {"faithful": "yes", "answers": "partly", "unsupported": "none"}
    cut = runner.Trace(
        qid="w2",
        group="g",
        request_id="r-w2",
        decision="partial",
        shown=2,
        gap_reported=True,
        calls_ended={"write.Truncated": 1},
    )
    assert misses.stage_of("partly_right", hits(True, True), cut, faithful) == misses.WRITER_CUT
    gap = cut.model_copy(update={"calls_ended": {}})
    assert misses.stage_of("partly_right", hits(True, True), gap, faithful) == (
        "writer (reported a gap)"
    )
    assert misses.WRITER_CUT == "writer (cut off)"


def test_a_deep_miss_carries_its_parts_planned_and_shown() -> None:
    # C on #210: since 37bc0b9 an empty part sets gap_reported whether or not the writer named
    # the gap, so each miss carries both counts for C4.2 to tell the two apart.
    deep = runner.Trace(
        qid="t1",
        group="g",
        request_id="r-t1",
        decision="partial",
        route="theme",
        gap_reported=True,
        deep_parts=3,
        parts_shown=2,
    )
    marked = {"t1": {"label": "partly_right", "marks": {"faithful": "yes", "answers": "partly"}}}
    out = misses.label_misses(marked, {"t1": deep}, {"t1": hits(True, False)}, {"t1": True})
    item = out["items"][0]
    assert item["stage"] == "writer (reported a gap)"
    assert (item["deep_parts"], item["parts_shown"]) == (3, 2)
