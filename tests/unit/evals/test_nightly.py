"""The nightly run and its morning report (D3.1). Invented questions and passages only."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.api.demo import invented_pipeline
from vedic.evals import cli, gate, nightly, runner
from vedic.evals.regression import RegressionQuestion
from vedic.evals.runner import Comparison
from vedic.evals.score import Ranked


@pytest.fixture(autouse=True)
def no_live_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here may build the live services: they read this laptop's library and pay."""
    from vedic.api import wiring

    async def refuse(scope: str) -> None:
        raise AssertionError("a unit test reached the live services")

    monkeypatch.setattr(wiring, "live_pipeline", refuse)


def invoke(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli.app, list(args), env={"COLUMNS": "100"})
    return result.exit_code, result.output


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


def fake_live(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The invented pipeline in place of the live one, and no library to look passages up in."""
    asked: list[str] = []

    def answer(pipeline: Path, scope: str = "mini", **settings: object) -> runner.AnswerFn:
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


def comparison(measure: str, wins: int, loses: int, real: bool) -> Comparison:
    return Comparison(
        measure=measure,
        n=30,
        both=20,
        neither=10 - wins - loses,
        new_wins=wins,
        new_loses=loses,
        base_share=0.8,
        new_share=0.6 if loses > wins else 0.9,
        p_value=0.01 if real else 0.5,
        real=real,
    )


QUIET_SMOKE = {"n_questions": 30, "wrong_references": 0, "inexact_quotes": 0, "errors": 0}
MET = {"reference": {"n": 10, "checked": 10, "share": 1.0, "target": 0.99, "met": True}}


def test_a_quiet_night_says_so_and_still_shows_its_numbers() -> None:
    body = nightly.morning_report(
        "2026-12-01",
        smoke={**QUIET_SMOKE, "arms": ["bm25", "dense_passage"]},
        compared=[comparison("record_in_pool", 2, 1, real=False)],
        previous="nightly-2026-11-30",
        exact_kinds=MET,
        gate_lines=[],
    )
    assert "Nothing: a quiet night." in body
    assert "Search arms wired: bm25, dense_passage" in body
    assert "Against nightly-2026-11-30" in body and "| record_in_pool | 0.8 | 0.9 | 2 | 1 |" in body
    assert "| reference | 10 of 10 | 1.0 | 0.99 | True |" in body
    assert "Passed: every outcome as kept." in body


def test_what_needs_a_look_comes_first() -> None:
    look = nightly.needs_a_look(
        smoke={**QUIET_SMOKE, "wrong_references": 1},
        compared=[
            comparison("record_in_selected", 1, 6, real=True),  # a real drop
            comparison("record_in_pool", 6, 1, real=True),  # a real gain: no look
            comparison("mantra_recall_10", 1, 3, real=False),  # noise: no look
        ],
        exact_kinds={"reference": {**MET["reference"], "share": 0.9, "met": False}},
        gate_lines=["g07: decision declined, kept answered"],
        failed=["exact-v0: OperationalError"],
    )
    assert look[0] == "exact-v0: OperationalError"
    assert "the gate: 1 outcomes changed or broke" in look
    assert "exact-v0 reference: 0.9 is below its target" in look
    assert "smoke wrong_references: 1" in look
    assert [line for line in look if "record_in_selected" in line]
    assert not [line for line in look if "record_in_pool" in line or "mantra_recall" in line]


def test_the_last_night_is_the_newest_earlier_finished_run(tmp_path: Path) -> None:
    for name, finished in (
        ("nightly-2026-11-28", True),
        ("nightly-2026-11-29", False),  # stopped: no summary
        ("nightly-2026-11-30", True),
        ("nightly-2026-12-02", True),  # a later night
        ("pool80", True),  # not a nightly run
    ):
        (tmp_path / name).mkdir()
        if finished:
            (tmp_path / name / "summary.json").write_text("{}", encoding="utf-8")
    assert nightly.previous_run(tmp_path, "nightly-2026-12-01") == "nightly-2026-11-30"
    assert nightly.previous_run(tmp_path, "nightly-2026-11-28") is None


def test_the_gate_replay_mode_does_not_outlive_its_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.delenv("VEDIC_LLM_RECORDINGS", raising=False)
    with nightly.env({"VEDIC_LLM_MODE": "replay", "VEDIC_LLM_RECORDINGS": "x"}):
        assert os.environ["VEDIC_LLM_MODE"] == "replay"
    assert os.environ["VEDIC_LLM_MODE"] == "live"
    assert "VEDIC_LLM_RECORDINGS" not in os.environ


@pytest.fixture
def night(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Three invented smoke questions, a live mode that pays nothing, and exact-v0 and the gate
    standing in. The run folders and the reports go to tmp_path."""
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(nightly, "report_dir", lambda: tmp_path / "nightly")
    path = tmp_path / "smoke.jsonl"
    rows = [question(f"q{i}") for i in range(3)]
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    monkeypatch.setitem(cli.SETS, "smoke", path)
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    seen: dict[str, Any] = {"asked": fake_live(monkeypatch), "gate_modes": []}
    monkeypatch.setattr(cli, "_exact_items", lambda: [])
    monkeypatch.setattr(cli, "_exact", lambda items, scope: (MET, tmp_path / "exact.json"))

    async def run_gate() -> list[object]:
        seen["gate_modes"].append(os.environ.get("VEDIC_LLM_MODE"))
        return []

    monkeypatch.setattr(gate, "run_gate", run_gate)
    monkeypatch.setattr(gate, "load_expected", lambda: [])
    monkeypatch.setattr(gate, "problems", lambda outcomes: [])
    monkeypatch.setattr(gate, "differences", lambda kept, outcomes: [])
    return seen


def test_the_nightly_run_at_max_usd_0_prints_its_estimate_only(
    night: dict[str, Any], tmp_path: Path
) -> None:
    code, out = invoke("nightly", "--day", "2026-12-01", "--max-usd", "0")
    assert code == 0, out
    assert "Items: 3 questions" in out and "Cost (estimate): $0.21" in out
    assert "the estimate only" in out and not night["asked"]
    assert not (tmp_path / "nightly").exists()


def test_two_nights_make_two_reports_and_the_second_compares_with_the_first(
    night: dict[str, Any], tmp_path: Path
) -> None:
    code, out = invoke("nightly", "--day", "2026-11-30", "--max-usd", "0.3")
    assert code == 0, out
    first = (tmp_path / "nightly" / "2026-11-30.md").read_text(encoding="utf-8")
    assert "The first nightly run: nothing to compare with yet." in first
    assert "| n_questions | 3 |" in first and len(night["asked"]) == 3

    code, out = invoke("nightly", "--day", "2026-12-01", "--max-usd", "0.3")
    assert code == 0, out
    second = (tmp_path / "nightly" / "2026-12-01.md").read_text(encoding="utf-8")
    assert "Against nightly-2026-11-30, question by question:" in second
    assert "Passed: every outcome as kept." in second
    assert night["gate_modes"] == ["replay", "replay"]
    assert os.environ["VEDIC_LLM_MODE"] == "live"  # the gate's mode stayed in its step


def test_the_same_night_again_reuses_its_finished_run_and_spends_nothing(
    night: dict[str, Any], tmp_path: Path
) -> None:
    assert invoke("nightly", "--day", "2026-12-01", "--max-usd", "0.3")[0] == 0
    code, out = invoke("nightly", "--day", "2026-12-01", "--max-usd", "0")
    assert code == 0, out
    assert "Items: 0 questions" in out and len(night["asked"]) == 3
    report = (tmp_path / "nightly" / "2026-12-01.md").read_text(encoding="utf-8")
    assert "had finished tonight already; reused, nothing spent" in report


def test_a_failed_step_is_named_in_the_report_and_the_night_ends_with_code_1(
    night: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(items: object, scope: str) -> None:
        raise RuntimeError("an invented failure that must not be quoted")

    monkeypatch.setattr(cli, "_exact", broken)
    code, out = invoke("nightly", "--day", "2026-12-01", "--max-usd", "0.3")
    assert code == 1, out
    report = (tmp_path / "nightly" / "2026-12-01.md").read_text(encoding="utf-8")
    assert "- exact-v0: RuntimeError" in report
    assert "must not be quoted" not in report
