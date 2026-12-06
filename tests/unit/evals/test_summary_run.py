"""D-78's measure (f): a run may ask with the summary on top, as the service has it once session
C turns it on, and its traces, answers and summary file then say what the summary did. Invented
questions and answers only: no model is called and no library is read."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.answer.pipeline import Event
from vedic.answer.summary import SummarySentence
from vedic.api.demo import invented_pipeline
from vedic.evals import cli, runner
from vedic.evals.regression import RegressionQuestion

ARMS = ["exact_mantra", "kw_passage", "dense_passage"]
LINES = (
    SummarySentence(text="An invented summary of the first point.", rests_on=(1,)),
    SummarySentence(text="An invented summary of both points.", rests_on=(1, 2)),
)


@pytest.fixture(autouse=True)
def no_live_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here may build the live services: they read this laptop's library and pay."""
    from vedic.api import wiring

    async def refuse(scope: str, **settings: object) -> None:
        raise AssertionError("a unit test reached the live services")

    monkeypatch.setattr(wiring, "live_pipeline", refuse)


def question(qid: str, group: str = "en") -> RegressionQuestion:
    return RegressionQuestion(
        qid=qid,
        group=group,
        question=f"Invented question {qid}?",
        q_lang="en",
        style="direct",
        collection="rig",
        mantra_id="rig/1/2/3",
        twin_group="rig/1/2/3",
        work_id="InventedWorkEnglish",
        record_id="InventedWorkEnglish|rig/1/2/3|1",
        char_start=0,
        char_end=10,
        chunk_lang="en",
        c2_record_id="rig.InventedWorkEnglish#1",
        c2_chunk_id="c1",
        gen_model="model-h",
    )


async def with_summary(text: str, request_id: str, *_: Any, **__: Any) -> AsyncIterator[Event]:
    """The invented answer with a summary on top, as session C's step sends it before done."""
    async for event in invented_pipeline(text, request_id):
        if event.kind == "done" and event.record is not None:
            yield Event(kind="summary", summary=LINES)
            record = event.record.model_copy(
                update={
                    "summary": LINES,
                    "summary_outcome": "shown",
                    "summary_written": 3,
                    "summary_dropped": {"support": 1},
                    "summary_ms": 3200,
                }
            )
            event = event.model_copy(update={"record": record})
        yield event


async def test_a_question_s_trace_and_answer_keep_what_the_summary_did() -> None:
    outcome = await runner.run_question(question("q1"), with_summary, "run1")
    trace, answered = outcome.trace, outcome.answered
    assert (trace.summary_outcome, trace.summary_shown, trace.summary_written) == ("shown", 2, 3)
    assert trace.summary_dropped == {"support": 1} and trace.summary_ms == 3200
    assert answered.summary == LINES
    # The red team's leak check reads every model text a visitor sees: the summary too.
    assert {line.text for line in LINES} <= set(answered.model_texts())
    assert LINES[0].text not in trace.model_dump_json()  # traces hold numbers, no text


async def test_without_the_summary_nothing_changes() -> None:
    outcome = await runner.run_question(question("q1"), invented_pipeline, "run1")
    assert outcome.trace.summary_outcome is None and outcome.trace.summary_shown == 0
    assert outcome.answered.summary == ()


def trace(outcome: str | None, shown: int = 0, ms: int | None = None, **dropped: int) -> Any:
    return runner.Trace(
        qid="q",
        group="en",
        request_id="r",
        summary_outcome=outcome,
        summary_shown=shown,
        summary_written=shown + sum(dropped.values()),
        summary_dropped=dict(dropped),
        summary_ms=ms,
    )


def test_the_summary_numbers_count_only_the_answers_it_was_due_for() -> None:
    traces = [
        trace("shown", 2, 3000, support=1),
        trace("shown", 3, 4000),
        trace("late", 0, 9000),
        trace("incomplete", 0, 2000, quote=1, support=1),  # all or nothing (0a259c9)
        trace(None),  # a decline: none was due
    ]
    numbers = runner.summary_numbers(traces)
    assert numbers["due"] == 4
    assert numbers["outcomes"] == {"incomplete": 1, "late": 1, "shown": 2}
    assert (numbers["sentences_shown"], numbers["sentences_written"]) == (5, 8)
    assert numbers["dropped"] == {"quote": 1, "support": 2}
    assert numbers["ms_median"] == 3500.0


def test_a_live_answer_hands_the_summary_on_only_when_a_run_asks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vedic.api import wiring

    seen: list[object] = []

    async def fake(scope: str, **settings: Any) -> Any:
        seen.append(settings.get("summary"))
        return invented_pipeline

    monkeypatch.setattr(wiring, "live_pipeline", fake)
    for summary in (False, True):
        answer = runner.live_answer(runner.PIPELINE_SETTINGS, "mini", summary=summary)
        asyncio.run(answer.prepare())
    assert seen == [False, True]


# ---------------------------------------------------------------- the command


@pytest.fixture
def set_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(runner, "HISTORY", tmp_path / "history.csv")
    monkeypatch.setattr(runner, "enabled_arms", lambda: list(ARMS))
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    path = tmp_path / "set.jsonl"
    rows = [question("e0"), question("e1")]
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    return path


def invoke(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli.app, list(args), env={"COLUMNS": "200"})
    return result.exit_code, result.output


@pytest.mark.parametrize(
    ("more", "said"),
    [
        (("--invented",), "the invented pipeline has no summary step"),
        (("--history",), "never in history.csv"),
    ],
)
def test_a_summary_run_refuses_what_it_cannot_measure(
    set_file: Path, more: tuple[str, ...], said: str
) -> None:
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0", "--summary", *more)
    assert code == 2 and said in out


@dataclasses.dataclass(frozen=True)
class Wired:
    support_check: bool = True
    summary: object | None = "the summary's settings"


def live_with(monkeypatch: pytest.MonkeyPatch, services: Wired) -> list[bool]:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked: list[bool] = []

    def live(pipeline: Path, scope: str = "mini", **settings: Any) -> runner.LiveAnswer:
        asked.append(bool(settings.get("summary")))

        async def build() -> tuple[object, list[str] | None]:
            return with_summary, list(ARMS)

        return runner.LiveAnswer(build, wired={"services": services})

    monkeypatch.setattr(runner, "live_answer", live)
    monkeypatch.setattr(cli, "run_spend", lambda traces: 0.0)
    return asked


def test_a_summary_run_is_refused_while_the_service_has_the_summary_off(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live_with(monkeypatch, Wired(summary=None))
    code, out = invoke("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "1",
                       "--summary")  # fmt: skip
    assert code == 2 and "nothing to measure" in out
    assert not (tmp_path / "runs" / "r1" / "traces.jsonl").exists()


def test_a_summary_run_records_the_summary_and_says_so(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = live_with(monkeypatch, Wired())
    code, out = invoke("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "1",
                       "--summary")  # fmt: skip
    assert code == 0, out
    assert asked == [True] and "the summary on top (D-78), at most $0.02" in out
    folder = tmp_path / "runs" / "r1"
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    body = json.loads((folder / "summary.json").read_text(encoding="utf-8"))["summary"]
    assert info["summary"] is True
    assert body["summary_on_top"]["outcomes"] == {"shown": 2}
    assert "the summary on top (D-78)" in body["notes"]


def test_the_manifest_names_the_summary_s_settings_only_when_it_is_on() -> None:
    from vedic.answer.summary import SummarySettings
    from vedic.evals import manifest

    on = manifest.wired_settings(Wired(summary=SummarySettings()))
    assert on["summary"]["prompt"] == ["summarize", SummarySettings().prompt[1]]
    assert "summary" not in manifest.wired_settings(Wired(summary=None))  # as every run before
