"""The test runner (task D1.4): traces, measures, the history row, comparisons and the smoke
set. Invented questions, passages and events only, except where a test reads the committed
question files, which hold IDs and AI-written questions."""

from __future__ import annotations

import csv
import random
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer.pipeline import AskRecord, Event
from vedic.contracts.models import Citation, Decision, Route, Sentence, SentenceChecks, Support
from vedic.evals import runner
from vedic.evals.regression import (
    MAPPED_FILE,
    SMOKE_FILE,
    RegressionQuestion,
    load_questions,
    pick_smoke,
)
from vedic.evals.score import Ranked

WORK = "InventedWorkEnglish"


def question(
    qid: str,
    *,
    group: str = "en",
    mantra: str = "rig/1/2/3",
    collection: str = "rig",
    style: str = "direct",
) -> RegressionQuestion:
    return RegressionQuestion(
        qid=qid,
        group=group,
        question=f"Invented question {qid}?",
        q_lang="en",
        style=style,
        collection=collection,
        mantra_id=mantra,
        twin_group=mantra,
        work_id=WORK,
        record_id=f"{WORK}|{mantra}|1",
        char_start=0,
        char_end=10,
        chunk_lang="en",
        c2_record_id=f"{collection}.{WORK}#1",
        c2_chunk_id="c1",
        gen_model="model-h",
    )


def sentence(
    *, id_ok: bool = True, span_ok: bool = True, support: Support = Support.SUPPORTED
) -> Sentence:
    citation = Citation(passage_id="p-a", cited_text="Invented.", start_block=0, end_block=1)
    checks = SentenceChecks(id_ok=id_ok, span_ok=span_ok, support=support)
    return Sentence(text="An invented sentence.", citations=[citation], checks=checks)


Plan = Mapping[str, tuple[Sequence[Sentence], Mapping[str, Any]]]


def fake_answer(plan: Plan) -> runner.AnswerFn:
    """Answers each question text as `plan` says: its shown sentences, then `done` with a
    record built from the given fields."""

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        sentences, fields = plan[text]
        for shown in sentences:
            yield Event(kind="sentence", sentence=shown)
        record = AskRecord(request_id=request_id, question=text, **fields)
        yield Event(kind="done", decision=record.decision, record=record)

    return answer


async def test_a_question_costs_every_call_it_made_the_selector_s_included(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm import ledger

    monkeypatch.setenv(ledger.LEDGER_ENV, str(tmp_path / "calls.jsonl"))
    q = question("q1")
    inner = fake_answer({q.question: ([sentence()], {"cost_usd": 0.01})})

    def logged(call_id: str, cost: float) -> None:
        ledger.append(
            ledger.CallRecord(
                ts="2026-11-30T00:00:00+00:00",
                day="2026-11-30",
                call_id=call_id,
                attempt=1,
                provider="anthropic",
                model="invented",
                status="ok",
                cost_usd=cost,
            )
        )

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        logged("select", 0.0025)  # session B's selector: not in session C's record
        logged("write", 0.01)  # session C's writer: in its record too
        async for event in inner(text, request_id):
            yield event

    logged("other-tab", 0.5)  # another tab's call, outside the question
    outcome = await runner.run_question(q, answer, "run1")
    assert outcome.trace.cost_usd == pytest.approx(0.0125)
    records, _ = ledger.read()
    assert {r.call_id: r.tag for r in records} == {
        "other-tab": None,
        "select": "run1-q1",
        "write": "run1-q1",
    }


def trace(qid: str, **fields: Any) -> runner.Trace:
    return runner.Trace(qid=qid, group=fields.pop("group", "en"), request_id=f"r-{qid}", **fields)


# Invented passages: p-a is the question's record, p-b the same mantra in another work,
# p-c another mantra.
FOUND = {
    "p-a": Ranked(mantra_id="rig/1/2/3", record_id=f"{WORK}|rig/1/2/3|1"),
    "p-b": Ranked(mantra_id="rig/1/2/3", record_id="AnotherInventedWork|rig/1/2/3|1"),
    "p-c": Ranked(mantra_id="rig/9/9/9", record_id=f"{WORK}|rig/9/9/9|1"),
}


# ---------------------------------------------------------------- traces


async def test_a_trace_counts_the_checks_of_the_shown_sentences() -> None:
    q = question("q1")
    shown = [
        sentence(),
        sentence(id_ok=False, support=Support.NOT_CHECKED),
        sentence(span_ok=False, support=Support.NOT_SUPPORTED),
    ]
    fields = {
        "route": Route.SPECIFIC,
        "language": "en",
        "decision": Decision.ANSWERED,
        "candidate_ids": ("p-c", "p-a"),
        "selected_ids": ("p-a",),
        "cost_usd": 0.0123,
        "stage_ms": {"understand": 400, "write": 900},
        "dropped": {"attribution": 2, "support": 1},
        "gap_reported": True,
    }
    outcome = await runner.run_question(q, fake_answer({q.question: (shown, fields)}), "run1")
    result = outcome.trace
    assert outcome.answered.sentences == tuple(shown)  # the text stays out of the trace
    assert outcome.answered.decision == "answered"
    assert "sentences" not in runner.Trace.model_fields
    assert (result.shown, result.wrong_references, result.inexact_quotes) == (3, 1, 1)
    assert result.supported == 1
    assert (result.decision, result.route, result.language) == ("answered", "specific", "en")
    assert result.candidate_ids == ("p-c", "p-a")
    assert result.selected_ids == ("p-a",)
    assert result.cost_usd == pytest.approx(0.0123)
    assert result.stage_ms == {"understand": 400, "write": 900}
    assert result.dropped == {"attribution": 2, "support": 1}  # what each check dropped
    assert result.gap_reported is True
    assert result.request_id == "run1-q1"
    assert result.first_sentence_s is not None
    assert result.error is None


async def test_a_trace_keeps_where_the_request_s_time_and_money_went() -> None:
    """The audit of 2 Dec, 6.1: session C's record measures the request itself. The trace
    takes those numbers as they are, and an older record leaves them empty."""
    q = question("q1")
    fields = {
        "decision": Decision.ANSWERED,
        "ms_to_first_sentence": 5200,
        "ms_to_end": 9100,
        "stage_docs": {"select": 80, "write": 11},
        "stage_chars": {"select": 41_000, "write": 9_300},
        "paid_calls": 5,
        "retries": 1,
        "cache_read_tokens": 3000,
        "prefetch_discarded": True,
    }
    measured = (await runner.run_question(q, fake_answer({q.question: ((), fields)}), "r")).trace
    assert (measured.ms_to_first_sentence, measured.ms_to_end) == (5200, 9100)
    assert measured.stage_docs == {"select": 80, "write": 11}
    assert measured.stage_chars == {"select": 41_000, "write": 9_300}
    assert (measured.paid_calls, measured.retries, measured.cache_read_tokens) == (5, 1, 3000)
    assert measured.prefetch_discarded is True
    plain = {"decision": Decision.DECLINED}
    older = (await runner.run_question(q, fake_answer({q.question: ((), plain)}), "r")).trace
    assert (older.ms_to_first_sentence, older.stage_docs, older.paid_calls) == (None, {}, 0)
    # A trace line written before these fields loads as it is.
    kept = runner.Trace.model_validate_json('{"qid": "q0", "group": "en", "request_id": "r0"}')
    assert kept.ms_to_end is None and kept.prefetch_discarded is False


async def test_a_stream_without_its_record_is_marked() -> None:
    async def silent(text: str, request_id: str) -> AsyncIterator[Event]:
        return
        yield  # an async generator that yields nothing

    result = (await runner.run_question(question("q1"), silent, "run1")).trace
    assert result.error == "no_record"
    assert result.first_sentence_s is None


async def test_a_run_writes_each_trace_and_stops_when_asked(tmp_path: Path) -> None:
    questions = [question(f"q{i}") for i in range(3)]
    plan = {q.question: ((), {"decision": Decision.DECLINED}) for q in questions}
    asked: list[int] = []

    def stop(
        made: object, in_flight: int = 0
    ) -> bool:  # asked before each question: the third never starts
        asked.append(1)
        return len(asked) == 3

    traces = await runner.run_set(
        questions, fake_answer(plan), run_id="run1", folder=tmp_path / "run1", should_stop=stop
    )
    assert [t.qid for t in traces] == ["q0", "q1"]
    assert runner.load_traces("run1", tmp_path) == traces
    assert [a.qid for a in runner.load_answers("run1", tmp_path)] == ["q0", "q1"]
    # a stop cut q2 off after its answer line: on going on, that line goes, and q2 runs once
    with (tmp_path / "run1" / "answers.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"qid": "q2", "request_id": "r", "decision": "declined"}\n')
    more = await runner.run_set(
        questions, fake_answer(plan), run_id="run1", folder=tmp_path / "run1", done=traces
    )
    assert [t.qid for t in more] == ["q0", "q1", "q2"]
    assert [t.qid for t in runner.load_traces("run1", tmp_path)] == ["q0", "q1", "q2"]
    assert [a.qid for a in runner.load_answers("run1", tmp_path)] == ["q0", "q1", "q2"]


def test_the_arms_config_enables_are_missing_when_not_wired() -> None:
    config = {"arms": {"a": {"enabled": True}, "b": {"enabled": True}, "c": {"enabled": False}}}
    assert runner.enabled_arms(config) == ["a", "b"]
    assert runner.arms_missing(["a", "b"], ["a"]) == ["b"]
    assert runner.arms_missing(["a", "b"], ["a", "b", "x"]) == []
    assert runner.arms_missing(["a", "b"], None) == ["a", "b"]  # services that report none


def test_the_live_pipeline_takes_only_the_settings_session_b_reads(tmp_path: Path) -> None:
    with pytest.raises(runner.NotReady, match=r"config/pipeline\.yaml"):
        runner.live_answer(tmp_path / "pipeline.yaml")
    with pytest.raises(ValueError, match="mini, full"):
        runner.live_answer(runner.PIPELINE_SETTINGS, "everything")


async def test_the_live_pipeline_is_built_once_for_a_whole_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vedic.api import wiring

    built: list[str] = []
    plan = {q: ((), {"decision": Decision.DECLINED}) for q in ("first?", "second?")}

    async def fake_pipeline(
        scope: str,
        *,
        support_check: bool = True,
        family: str | None = None,
        attribution: str | None = None,
        pool: dict[str, int | bool] | None = None,
        gap_rule: str | None = None,
        selector_doubt: str | None = None,
        select_prompt: int | None = None,
        understand_prompt: int | None = None,
        on_services: Any = None,
        approved: Any = None,
        summary: bool = True,
    ) -> Any:
        built.append(scope)
        stores.append(approved)
        summaries.append(summary)
        fake = fake_answer(plan)

        async def pipeline(
            question: str,
            request_id: str,
            earlier: Any = (),
            *,
            mode: str = "normal",
            may_pay: bool = True,
        ) -> Any:
            asked.append((mode, may_pay))
            async for event in fake(question, request_id):
                yield event

        return pipeline

    stores: list[Any] = []
    summaries: list[bool] = []
    asked: list[tuple[str, bool]] = []
    monkeypatch.setattr(wiring, "live_pipeline", fake_pipeline)
    answer = runner.live_answer(runner.PIPELINE_SETTINGS, "full")
    for text in ("first?", "second?"):
        events = [event async for event in answer(text, "r1")]
        assert events[-1].kind == "done"
    assert built == ["full"]
    # A measured run serves no approved answer and asks in normal mode, as before.
    assert stores == [None] and asked == [("normal", True)] * 2
    assert summaries == [False]  # D-78: a measured run asks with no summary on top


async def test_a_run_asks_as_the_api_does_when_told_the_store_and_the_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The runner builds its pipeline with the function /v1/ask builds it with, hands in the
    same approved-answer store, and asks with the mode and `may_pay` by name, as the API does."""
    from vedic.api import wiring

    seen: dict[str, Any] = {}
    plan = {"first?": ((), {"decision": Decision.DECLINED})}

    async def fake_pipeline(scope: str, **settings: Any) -> Any:
        seen["approved"] = settings["approved"]
        settings["on_services"]("the wired services")
        fake = fake_answer(plan)

        async def pipeline(question: str, request_id: str, earlier: Any = (), **how: Any) -> Any:
            seen["how"] = how
            async for event in fake(question, request_id):
                yield event

        return pipeline

    monkeypatch.setattr(wiring, "live_pipeline", fake_pipeline)
    store = object()
    answer = runner.live_answer(
        runner.PIPELINE_SETTINGS, "mini", approved=store, mode="approved_only", may_pay=False
    )
    events = [event async for event in answer("first?", "r1")]
    assert events[-1].kind == "done"
    assert seen["approved"] is store and answer.approved is store
    assert seen["how"] == {"mode": "approved_only", "may_pay": False}
    assert answer.services == "the wired services"  # what the run's manifest reads


def test_resolve_asks_the_lookup_once_for_every_passage() -> None:
    calls: list[Sequence[str]] = []

    def lookup(ids: Sequence[str]) -> Mapping[str, Ranked]:
        calls.append(ids)
        return {i: FOUND[i] for i in ids if i in FOUND}

    traces = [
        trace("q1", candidate_ids=("p-c", "p-a"), selected_ids=("p-a",)),
        trace("q2", candidate_ids=("p-b", "p-x")),
    ]
    assert set(runner.resolve(traces, lookup)) == {"p-a", "p-b", "p-c"}
    assert calls == [["p-a", "p-b", "p-c", "p-x"]]
    assert runner.resolve([trace("q3")], lookup) == {}
    assert len(calls) == 1


# ---------------------------------------------------------------- measures


def test_search_measures_count_the_generated_groups_only() -> None:
    questions = [
        question("q1"),
        question("q2", mantra="rig/1/2/4"),
        question("q3", group="real"),
    ]
    traces = [
        trace("q1", candidate_ids=("p-c", "p-a"), selected_ids=("p-a",)),
        trace("q2", candidate_ids=("p-c",), selected_ids=("p-c",)),
        trace("q3", group="real", candidate_ids=("p-a",), selected_ids=("p-a",)),
    ]
    values = runner.measures(questions, traces, FOUND)
    assert values["n_questions"] == 3
    assert values["mantra_recall_10"] == 0.5
    assert values["record_in_pool"] == 0.5
    assert values["record_in_selected"] == 0.5


def test_the_twin_counts_for_mantra_recall_but_not_for_the_record() -> None:
    hits = runner.question_hits(
        question("q1"), trace("q1", candidate_ids=("p-b",)), FOUND, {"rig/1/2/3": "rig/1/2/3"}
    )
    assert hits["mantra_recall_10"] is True
    assert hits["record_in_pool"] is False


def test_mantra_recall_looks_at_the_first_ten_mantras_not_passages() -> None:
    others = {
        f"p{i}": Ranked(mantra_id=f"rig/2/2/{i}", record_id=f"{WORK}|rig/2/2/{i}|1")
        for i in range(1, 11)
    }
    found = {**FOUND, **others}
    q = question("q1")
    ten_first = ("p1", "p1", "p2", "p3", "p4", "p5", "p6", "p7", "p8", "p9", "p-a")
    eleventh = ("p1", "p2", "p3", "p4", "p5", "p6", "p7", "p8", "p9", "p10", "p-a")
    twins = {"rig/1/2/3": "rig/1/2/3"}
    assert runner.question_hits(q, trace("q1", candidate_ids=ten_first), found, twins)[
        "mantra_recall_10"
    ]
    assert not runner.question_hits(q, trace("q1", candidate_ids=eleventh), found, twins)[
        "mantra_recall_10"
    ]


def test_citation_speed_and_cost_measures() -> None:
    traces = [
        trace(
            "q1",
            shown=3,
            wrong_references=1,
            inexact_quotes=0,
            supported=2,
            cost_usd=0.02,
            first_sentence_s=2.0,
        ),
        trace("q2", shown=1, supported=1, cost_usd=0.04, first_sentence_s=4.0),
        trace("q3", decision="declined", error="Timeout"),
    ]
    values = runner.measures([question("q1"), question("q2"), question("q3")], traces, FOUND)
    assert values["wrong_references"] == 1
    assert values["inexact_quotes"] == 0
    assert values["supported_sentences"] == 0.75
    assert values["p50_first_sentence_s"] == 3.0
    assert values["p95_first_sentence_s"] == 3.9
    assert values["usd_per_question"] == 0.02
    assert values["errors"] == 1


def test_no_shown_sentence_and_no_trace_leave_the_measures_empty() -> None:
    values = runner.measures([question("q1")], [], FOUND)
    assert values["n_questions"] == 0
    assert values["mantra_recall_10"] is None
    assert values["supported_sentences"] is None
    assert values["usd_per_question"] is None


def test_the_summary_row_names_the_run_and_its_errors() -> None:
    traces = [trace("q1", candidate_ids=("p-a",)), trace("q2", error="Timeout")]
    row = runner.summarize(
        [question("q1"), question("q2")],
        traces,
        FOUND,
        run_id="run1",
        set_name="smoke",
        library="lib-x",
        notes="first",
    )
    assert (row["run_id"], row["question_set"], row["library"]) == ("run1", "smoke", "lib-x")
    assert row["judge"] == "none"
    assert row["notes"] == "first; errors=1"
    assert row["git_commit"] and row["pipeline_version"]


def test_the_split_by_route_and_group() -> None:
    questions = [question("q1"), question("q2", group="hi")]
    traces = [
        trace("q1", route="specific", candidate_ids=("p-a",)),
        trace("q2", group="hi", route="theme"),
    ]
    split = runner.breakdown(questions, traces, FOUND)
    assert split["route"]["specific"]["record_in_pool"] == 1.0
    assert split["route"]["theme"]["record_in_pool"] == 0.0
    assert set(split["question_group"]) == {"en", "hi"}
    assert set(split["answer_language"]) == {"none"}


# ---------------------------------------------------------------- history


def test_history_rows_match_the_committed_header(tmp_path: Path) -> None:
    path = tmp_path / "history.csv"
    runner.append_history({"run_id": "run1", "mantra_recall_10": 0.5, "errors": 2}, path)
    runner.append_history({"run_id": "run2", "mantra_recall_10": None}, path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    committed = runner.HISTORY.read_text(encoding="utf-8").splitlines()[0]
    assert ",".join(rows[0]) == committed
    assert len(rows) == 3
    assert rows[1][runner.COLUMNS.index("mantra_recall_10")] == "0.5"
    assert rows[2][runner.COLUMNS.index("mantra_recall_10")] == ""
    assert "errors" not in rows[0]


# ---------------------------------------------------------------- compare


def test_the_sign_test_tells_a_real_gap_from_noise() -> None:
    assert runner.sign_test(41, 3) < runner.REAL_P  # EVALUATION.md: real
    assert runner.sign_test(12, 9) > runner.REAL_P  # EVALUATION.md: not real
    assert runner.sign_test(0, 0) == 1.0
    assert runner.sign_test(5, 5) == 1.0


def test_compare_counts_wins_and_losses_on_shared_questions() -> None:
    base = {"q1": True, "q2": True, "q3": False, "q4": False, "q5": True}
    new = {"q1": True, "q2": False, "q3": True, "q4": False, "q6": True}
    result = runner.compare(base, new, "answered")
    assert (result.n, result.both, result.neither) == (4, 1, 1)
    assert (result.new_wins, result.new_loses) == (1, 1)
    assert (result.base_share, result.new_share) == (0.5, 0.5)
    assert result.real is False


def test_compare_runs_covers_each_measure() -> None:
    questions = [question("q1"), question("q2", group="real")]
    base = [trace("q1", decision="declined"), trace("q2", group="real", decision="declined")]
    new = [
        trace("q1", decision="answered", candidate_ids=("p-a",), selected_ids=("p-a",)),
        trace("q2", group="real", decision="answered"),
    ]
    rows = {c.measure: c for c in runner.compare_runs(questions, base, new, FOUND)}
    assert set(rows) == {*runner.SEARCH_MEASURES, *runner.ANSWER_MEASURES}
    assert rows["record_in_selected"].n == 1  # the group "real" does not count for search
    assert rows["record_in_selected"].new_wins == 1
    assert rows["answered"].n == 2
    assert rows["answered"].new_wins == 2


# ---------------------------------------------------------------- smoke set


def invented_set() -> list[RegressionQuestion]:
    vedas = {
        "rig": "rig/1/{}/1",
        "sama": "sama/{}",
        "yajur": "yajur/1/{}",
        "atharva": "atharva/1/{}/1",
    }
    rows: list[RegressionQuestion] = []
    n = 0
    for group in ("hi", "en", "hi_roman", "sa_quote"):
        for veda, form in vedas.items():
            for style in ("direct", "reworded", "broad"):
                for _ in range(2):
                    n += 1
                    rows.append(
                        question(
                            f"{group}-{n}",
                            group=group,
                            mantra=form.format(n),
                            collection=veda,
                            style=style,
                        )
                    )
    return rows


def test_the_smoke_pick_spreads_over_groups_vedas_and_styles() -> None:
    rows = invented_set()
    picked = pick_smoke(rows)
    assert len(picked) == 30
    assert len({q.qid for q in picked}) == 30
    by_group = {
        g: [q for q in picked if q.group == g] for g in ("hi", "en", "hi_roman", "sa_quote")
    }
    assert [len(v) for v in by_group.values()] == [8, 8, 7, 7]
    for members in by_group.values():
        assert {q.collection for q in members} == {"rig", "sama", "yajur", "atharva"}
        assert len({q.style for q in members}) == 3
    shuffled = rows[:]
    random.Random(7).shuffle(shuffled)
    assert [q.qid for q in pick_smoke(shuffled)] == [q.qid for q in picked]


def test_a_group_too_small_for_its_share_is_refused() -> None:
    with pytest.raises(ValueError, match="fewer than"):
        pick_smoke([question("q1"), question("q2", group="hi")], size=6)


def test_the_committed_smoke_set_is_the_pick_from_regression360() -> None:
    committed = load_questions(SMOKE_FILE)
    assert [q.qid for q in committed] == [q.qid for q in pick_smoke(load_questions(MAPPED_FILE))]


def test_a_run_records_the_arms_session_c_s_services_report() -> None:
    from types import SimpleNamespace

    wired = SimpleNamespace(arms=("exact_mantra", "kw_passage", "dense_passage"))
    assert runner.arms_of(wired) == ["exact_mantra", "kw_passage", "dense_passage"]
    assert runner.arms_of(SimpleNamespace()) is None  # services that report no arms
    assert runner.arms_of(SimpleNamespace(arms=())) is None


def test_an_arm_that_gave_a_searched_question_nothing_is_counted() -> None:
    def made(qid: str, pool: dict[str, int], ids: tuple[str, ...] = ("p1",)) -> runner.Trace:
        return runner.Trace(
            qid=qid,
            group="g",
            request_id=f"r-{qid}",
            decision="answered",
            candidate_ids=ids,
            pool_arms=pool,
        )

    traces = [
        made("q1", {"kw_passage": 3, "dense_passage": 5}),
        made("q2", {"kw_passage": 8}),  # the dense arm failed for this question
        made("q3", {}, ()),  # no search at all: not counted
        made("q4", {}),  # a trace from before the record had arms: not counted
    ]
    gaps = runner.arm_gaps(traces, ["kw_passage", "dense_passage"])
    assert gaps == {"kw_passage": 0, "dense_passage": 1}


def test_a_resumed_run_keeps_an_answer_whose_text_holds_a_line_separator(tmp_path: Path) -> None:
    # C's point on #191: str.splitlines() also splits at U+2028, which model_dump_json leaves
    # raw, so the answer was cut in two and the resumed run stopped on it.
    kept = runner.Answered(qid="q1", request_id="r1", fixed_text="An invented\u2028reply.")
    cut = runner.Answered(qid="q2", request_id="r2", fixed_text="Asked again.")
    lines = [a.model_dump_json() for a in (kept, cut)]
    assert "\u2028" in lines[0]  # raw, as the run's own file holds it
    (tmp_path / "answers.jsonl").write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")
    done = [runner.Trace(qid="q1", group="en", request_id="r1")]
    runner._keep_only(tmp_path, done)
    assert runner.load_answers("", tmp_path) == [kept]


async def test_the_trace_keeps_the_paid_calls_that_ended_without_their_answer() -> None:
    # C on #201: a writer cut off before its first sentence reads like a plain decline.
    q = question("q1")
    fields = {"decision": "declined", "calls_ended": {"write.Truncated": 1}}
    outcome = await runner.run_question(q, fake_answer({q.question: ([], fields)}), "run1")
    assert outcome.trace.calls_ended == {"write.Truncated": 1}
    assert runner.Trace(qid="old", group="en", request_id="r").calls_ended == {}


async def test_the_trace_keeps_a_deep_answers_parts_planned_and_shown() -> None:
    # C on #210: since 37bc0b9 an empty part makes a deep answer partial with gap_reported,
    # whether or not the writer named the gap; the two counts tell C4.2 which it was.
    from vedic.answer.pipeline import Part

    q = question("q1")
    fields = {"decision": "partial", "gap_reported": True, "deep_parts": 3}

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        for number in (1, 3):  # part 2 shows nothing
            yield Event(kind="part", part=Part(number=number, question="An invented part"))
            yield Event(kind="sentence", sentence=sentence())
        record = AskRecord(request_id=request_id, question=text, **fields)
        yield Event(kind="done", decision=record.decision, record=record)

    outcome = await runner.run_question(q, answer, "run1")
    assert (outcome.trace.deep_parts, outcome.trace.parts_shown) == (3, 2)
    plain = await runner.run_question(q, fake_answer({q.question: ([sentence()], {})}), "run1")
    assert (plain.trace.deep_parts, plain.trace.parts_shown) == (None, 0)
