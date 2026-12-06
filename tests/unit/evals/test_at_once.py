"""B3.3 and B3.4 on the server (#409): a run of the first N questions of each group, and a run
of several questions in flight at once in one process. Invented questions and answers only: no
model is called and no library is read."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.answer.pipeline import AskRecord, Event
from vedic.api.demo import invented_pipeline
from vedic.contracts.models import Decision
from vedic.evals import cli, runner
from vedic.evals.regression import RegressionQuestion

ARMS = ["exact_mantra", "kw_passage", "dense_passage"]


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


def declined(text: str, request_id: str) -> Event:
    record = AskRecord(request_id=request_id, question=text, decision=Decision.DECLINED)
    return Event(kind="done", decision=record.decision, record=record)


# ---------------------------------------------------------------- the runner


async def test_at_once_keeps_that_many_questions_in_flight_and_writes_each_once(
    tmp_path: Path,
) -> None:
    questions = [question(f"q{i}") for i in range(7)]
    flying = most = 0

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        nonlocal flying, most
        flying += 1
        most = max(most, flying)
        await asyncio.sleep(0.01)
        flying -= 1
        yield declined(text, request_id)

    traces = await runner.run_set(
        questions, answer, run_id="run1", folder=tmp_path / "run1", at_once=3
    )
    every = [f"q{i}" for i in range(7)]
    assert most == 3
    assert sorted(t.qid for t in traces) == every
    assert sorted(t.qid for t in runner.load_traces("run1", tmp_path)) == every
    assert sorted(a.qid for a in runner.load_answers("run1", tmp_path)) == every


async def test_each_question_in_flight_keeps_its_own_tag_in_the_call_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm import ledger

    monkeypatch.setenv(ledger.LEDGER_ENV, str(tmp_path / "calls.jsonl"))

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        await asyncio.sleep(0.01)  # the others start meanwhile
        ledger.append(
            ledger.CallRecord(
                ts="2026-12-06T00:00:00+00:00",
                day="2026-12-06",
                call_id=f"call-{text}",
                attempt=1,
                provider="anthropic",
                model="invented",
                status="ok",
                cost_usd=0.01,
            )
        )
        yield declined(text, request_id)

    questions = [question(f"q{i}") for i in range(4)]
    traces = await runner.run_set(
        questions, answer, run_id="run1", folder=tmp_path / "run1", at_once=4
    )
    records, _ = ledger.read()
    assert {r.call_id: r.tag for r in records} == {
        f"call-Invented question q{i}?": f"run1-q{i}" for i in range(4)
    }
    assert all(t.cost_usd == pytest.approx(0.01) for t in traces)  # each its own call only


async def test_the_stop_is_told_how_many_are_in_flight_and_starts_nothing_after_it(
    tmp_path: Path,
) -> None:
    asked: list[tuple[int, int]] = []

    def stop(made: object, in_flight: int) -> bool:
        asked.append((len(made), in_flight))  # type: ignore[arg-type]
        return in_flight >= 2  # room for two at once, no more

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        await asyncio.sleep(0.01)
        yield declined(text, request_id)

    questions = [question(f"q{i}") for i in range(5)]
    traces = await runner.run_set(
        questions, answer, run_id="run1", folder=tmp_path / "run1", should_stop=stop, at_once=4
    )
    assert asked == [(0, 0), (0, 1), (0, 2)]
    assert sorted(t.qid for t in traces) == ["q0", "q1"]


async def test_one_at_a_time_is_as_before_with_nothing_in_flight(tmp_path: Path) -> None:
    seen: list[int] = []

    def stop(made: object, in_flight: int) -> bool:
        seen.append(in_flight)
        return False

    async def answer(text: str, request_id: str) -> AsyncIterator[Event]:
        yield declined(text, request_id)

    questions = [question(f"q{i}") for i in range(3)]
    traces = await runner.run_set(
        questions, answer, run_id="run1", folder=tmp_path / "run1", should_stop=stop
    )
    assert seen == [0, 0, 0]
    assert [t.qid for t in traces] == ["q0", "q1", "q2"]  # in order


def test_the_first_of_each_group_are_taken_in_file_order() -> None:
    rows = [question("a1", "en"), question("b1", "hi"), question("a2", "en")]
    rows += [question("a3", "en"), question("b2", "hi")]
    assert [q.qid for q in cli.first_of_each_group(rows, 2)] == ["a1", "b1", "a2", "b2"]


# ---------------------------------------------------------------- the command


@pytest.fixture
def set_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Three invented questions in each of two groups, and the run folders in tmp_path."""
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(runner, "HISTORY", tmp_path / "history.csv")
    monkeypatch.setattr(runner, "enabled_arms", lambda: list(ARMS))
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    rows = [question(f"e{i}", "en") for i in range(3)] + [question(f"h{i}", "hi") for i in range(3)]
    path = tmp_path / "set.jsonl"
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    return path


def invoke(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli.app, list(args), env={"COLUMNS": "200"})
    return result.exit_code, result.output


def run_args(set_file: Path, *more: str) -> tuple[str, ...]:
    return ("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "0", *more)


def info(tmp_path: Path) -> dict[str, object]:
    data: dict[str, object] = json.loads(
        (tmp_path / "runs" / "r1" / "run.json").read_text(encoding="utf-8")
    )
    return data


def notes(tmp_path: Path) -> str:
    summary = json.loads((tmp_path / "runs" / "r1" / "summary.json").read_text(encoding="utf-8"))
    return str(summary["summary"]["notes"])


def test_a_run_of_the_first_of_each_group_is_partial_and_says_so(
    set_file: Path, tmp_path: Path
) -> None:
    code, out = invoke(*run_args(set_file, "--invented", "--per-group", "2"))
    assert code == 0, out
    traces = (tmp_path / "runs" / "r1" / "traces.jsonl").read_text(encoding="utf-8").split("\n")
    assert [json.loads(line)["qid"] for line in traces if line.strip()] == ["e0", "e1", "h0", "h1"]
    assert info(tmp_path)["per_group"] == 2 and info(tmp_path)["state"] == "partial"
    assert "the first 2 of each group, 4 of 6 (--per-group)" in notes(tmp_path)


def test_a_run_at_once_is_recorded_as_a_load_measure(set_file: Path, tmp_path: Path) -> None:
    code, out = invoke(*run_args(set_file, "--invented", "--at-once", "3"))
    assert code == 0, out
    assert "At once: 3 questions in flight" in out
    assert info(tmp_path)["at_once"] == 3 and info(tmp_path)["state"] == "completed"
    assert "3 at once (a load measure)" in notes(tmp_path)


@pytest.mark.parametrize(
    ("more", "said"),
    [
        (("--per-group", "2", "--limit", "3"), "give --per-group or --limit, not both"),
        (("--at-once", "2", "--history"), "a load measure: never in history.csv"),
    ],
)
def test_a_run_refuses_what_cannot_go_together(
    set_file: Path, more: tuple[str, ...], said: str
) -> None:
    code, out = invoke(*run_args(set_file, "--invented", *more))
    assert code == 2 and said in out


@dataclasses.dataclass(frozen=True)
class Wired:
    support_check: bool = True


def test_the_ceiling_keeps_room_for_every_question_in_flight(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked: list[str] = []

    def live(pipeline: Path, scope: str = "mini", **settings: object) -> runner.LiveAnswer:
        async def build() -> tuple[object, list[str] | None]:
            async def pipe(
                text: str, request_id: str, earlier: object, **how: object
            ) -> AsyncIterator[object]:
                asked.append(text)
                async for event in invented_pipeline(text, request_id):
                    yield event

            return pipe, list(ARMS)

        return runner.LiveAnswer(build, wired={"services": Wired()})

    monkeypatch.setattr(runner, "live_answer", live)
    monkeypatch.setattr(cli, "run_spend", lambda traces: 0.1)
    # 6 questions print 6 x 0.07 = 0.42, under 0.5. The k-th start reserves 0.07 for itself and
    # for each of the k - 1 in flight, on top of the 0.1 spent: 0.17, 0.24, 0.31, 0.38 and 0.45
    # fit under 0.5, and the sixth, 0.1 + 6 x 0.07 = 0.52, does not.
    code, out = invoke("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "0.5",
                       "--at-once", "6")  # fmt: skip
    assert code == 0, out
    assert len(asked) == 5  # without the reserve all 6 would start
    assert info(tmp_path)["state"] == "budget_stopped"
