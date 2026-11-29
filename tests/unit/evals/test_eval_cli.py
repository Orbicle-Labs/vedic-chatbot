"""`vedic eval run` and `vedic eval compare` (task D1.4): the --max-usd contract of CLAUDE.md
rule 4, the ceiling during a run, and the files a run leaves. Invented questions and the
invented pipeline only: no model is called and no library is read."""

from __future__ import annotations

import csv
import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.api.demo import invented_pipeline
from vedic.evals import cli, runner
from vedic.evals.regression import RegressionQuestion
from vedic.evals.score import Ranked

app_runner = CliRunner()


def question(qid: str) -> RegressionQuestion:
    return RegressionQuestion(
        qid=qid,
        group="en",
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


@pytest.fixture
def set_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Three invented questions, and the run folder and history file in tmp_path."""
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(runner, "HISTORY", tmp_path / "history.csv")
    rows: list[RegressionQuestion] = [question(f"q{i}") for i in range(3)]
    path = tmp_path / "set.jsonl"
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    return path


def invoke(*args: str, stdin: str | None = None) -> tuple[int, str]:
    result = app_runner.invoke(cli.app, list(args), input=stdin)
    return result.exit_code, result.output


def test_an_invented_run_cannot_spend_and_runs_at_max_usd_0(set_file: Path, tmp_path: Path) -> None:
    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "r1"
    )
    assert code == 0, out
    assert "Items: 3 questions" in out
    assert "Cost (estimate): $0.00" in out
    folder = tmp_path / "runs" / "r1"
    assert len(runner.load_traces("r1", tmp_path / "runs")) == 3
    assert runner.load_info("r1", tmp_path / "runs").invented is True
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert summary["summary"]["n_questions"] == 3
    assert summary["summary"]["wrong_references"] == 0
    assert "route" in summary["split"]
    assert not (tmp_path / "history.csv").exists()


def test_a_paid_run_at_max_usd_0_prints_its_estimate_only(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0")
    assert code == 0, out
    assert "Items: 3 questions" in out
    assert "Tokens (estimate): 90,000" in out
    assert "Cost (estimate): $0.09" in out
    assert "estimate only" in out
    assert not (tmp_path / "runs").exists()


def test_a_paid_run_above_its_ceiling_is_refused(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0.05")
    assert code == 2
    assert "above --max-usd" in out
    assert not (tmp_path / "runs").exists()


def test_a_live_run_within_its_ceiling_waits_for_the_mini_library(
    set_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "1")
    assert code == 2
    assert "D1.8" in out


def test_without_max_usd_and_nobody_to_type_it_is_refused(set_file: Path) -> None:
    code, out = invoke("run", "--set", str(set_file), "--invented")
    assert code == 2
    assert "nobody can type" in out


def test_only_a_typed_yes_starts_a_run(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "_can_type", lambda: True)
    code, out = invoke("run", "--set", str(set_file), "--invented", "--run-id", "a", stdin="\n")
    assert code == 1
    assert "Not started" in out
    code, out = invoke("run", "--set", str(set_file), "--invented", "--run-id", "b", stdin="no\n")
    assert code == 1
    code, out = invoke("run", "--set", str(set_file), "--invented", "--run-id", "c", stdin="yes\n")
    assert code == 0, out
    assert [p.name for p in (tmp_path / "runs").iterdir()] == ["c"]


def test_an_invented_run_never_goes_into_the_history(set_file: Path, tmp_path: Path) -> None:
    code, _ = invoke("run", "--set", str(set_file), "--invented", "--history", "--max-usd", "0")
    assert code == 2
    assert not (tmp_path / "history.csv").exists()


def test_an_unknown_set_is_refused(set_file: Path) -> None:
    code, out = invoke("run", "--set", "no-such-set", "--invented", "--max-usd", "0")
    assert code == 2
    assert "no question set" in out


def fake_live(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stands in for the live pipeline and the library: invented events, invented passages."""
    asked: list[str] = []

    def answer(pipeline: Path) -> runner.AnswerFn:
        async def run(text: str, request_id: str) -> AsyncIterator[object]:
            asked.append(text)
            async for event in invented_pipeline(text, request_id):
                yield event

        return run

    def lookup(ids: Sequence[str]) -> dict[str, Ranked]:
        return {}

    monkeypatch.setattr(runner, "live_answer", answer)
    monkeypatch.setattr(runner, "library_lookup", lookup)
    return asked


def test_a_replay_run_cannot_spend_and_session_d_adds_its_row(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = fake_live(monkeypatch)  # the test's mode is replay
    code, out = invoke(
        "run", "--set", str(set_file), "--history", "--max-usd", "0", "--run-id", "r1"
    )
    assert code == 0, out
    assert len(asked) == 3
    with (tmp_path / "history.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["run_id"] for row in rows] == ["r1"]
    assert rows[0]["n_questions"] == "3"
    assert rows[0]["judge"] == "none"


def test_a_paid_run_stops_after_the_question_that_passes_its_ceiling(
    set_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked = fake_live(monkeypatch)
    monkeypatch.setattr(cli, "spent_since", lambda start: 0.6)
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0.5", "--run-id", "r1")
    assert code == 0, out
    assert len(asked) == 1
    assert "Stopped" in out


def test_compare_two_runs_of_the_same_set(set_file: Path) -> None:
    for name in ("base", "new"):
        code, out = invoke(
            "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", name
        )
        assert code == 0, out
    code, out = invoke("compare", "--base", "base", "--new", "new", "--max-usd", "0")
    assert code == 0, out
    for measure in (*runner.SEARCH_MEASURES, *runner.ANSWER_MEASURES):
        assert measure in out
    assert "noise" in out
