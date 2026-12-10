"""`vedic eval run`, `compare`, `judge`, `sheet` and `agree` (tasks D1.4 and D1.5): the
--max-usd contract of CLAUDE.md rule 4, the ceiling during a run, and the files a run leaves.
Invented questions, passages and the invented pipeline only: the judge runs in replay mode, no
model is called and no library is read."""

from __future__ import annotations

import csv
import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.api.demo import invented_pipeline
from vedic.evals import cli, runner
from vedic.evals import judge as judging
from vedic.evals.regression import RegressionQuestion
from vedic.evals.score import Ranked
from vedic.llm import ledger
from vedic.llm.testing import register_reply, temp_gateway

app_runner = CliRunner()


@pytest.fixture(autouse=True)
def no_live_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here may build the live services: they read this laptop's library and, in live
    mode, would pay. A test that needs a live pipeline hands in a fake with `fake_live`."""
    from vedic.api import wiring

    async def refuse(scope: str) -> None:
        raise AssertionError("a unit test reached the live services")

    monkeypatch.setattr(wiring, "live_pipeline", refuse)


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


# As on GitHub's runner: colour on and a narrow screen, where Typer's usage box would colour
# and wrap an error. Every message a test reads must come through as plain text.
GITHUB_LIKE = {"FORCE_COLOR": "1", "COLUMNS": "60", "TERM": "xterm-256color"}


def invoke(*args: str, stdin: str | None = None) -> tuple[int, str]:
    result = app_runner.invoke(cli.app, list(args), input=stdin, env=GITHUB_LIKE)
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
    assert "Tokens (estimate): 120,000" in out
    assert "Cost (estimate): $0.21" in out  # 3 questions at $0.07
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


def test_a_live_run_with_other_settings_or_scope_is_refused(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    other = tmp_path / "pipeline.yaml"
    code, out = invoke("run", "--set", str(set_file), "--pipeline", str(other), "--max-usd", "1")
    assert code == 2
    assert "config/pipeline.yaml" in out
    code, out = invoke("run", "--set", str(set_file), "--scope", "all", "--max-usd", "1")
    assert code == 2
    assert "mini, full" in out
    assert not (tmp_path / "runs").exists()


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

    def answer(
        pipeline: Path,
        scope: str = "mini",
        *,
        support_check: bool = True,
        family: str | None = None,
        attribution: str | None = None,
        pool: dict[str, int | bool] | None = None,
        gap_rule: str | None = None,
        selector_doubt: str | None = None,
        select_prompt: int | None = None,
        understand_prompt: int | None = None,
    ) -> runner.AnswerFn:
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


def test_a_run_without_the_support_check_is_marked_and_never_goes_into_the_history(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_live(monkeypatch)
    invented_live = runner.live_answer
    switches: list[bool] = []
    families: list[str | None] = []
    attributions: list[str | None] = []

    def answer(
        pipeline: Path,
        scope: str = "mini",
        *,
        support_check: bool = True,
        family: str | None = None,
        attribution: str | None = None,
        pool: dict[str, int | bool] | None = None,
        gap_rule: str | None = None,
        selector_doubt: str | None = None,
        select_prompt: int | None = None,
        understand_prompt: int | None = None,
    ) -> runner.AnswerFn:
        switches.append(support_check)
        families.append(family)
        attributions.append(attribution)
        return invented_live(pipeline, scope, support_check=support_check, family=family)

    monkeypatch.setattr(runner, "live_answer", answer)
    code, out = invoke(
        "run", "--set", str(set_file), "--no-support-check", "--history", "--max-usd", "0"
    )
    assert code == 2 and "never goes into evals/history.csv" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--no-support-check", "--max-usd", "0", "--run-id", "r2"
    )
    assert code == 0, out
    assert switches == [False]
    left_out = runner.load_info("r2", tmp_path / "runs")
    assert left_out.support_check is False
    # Settings left out are recorded as session C's defaults, not as "none named" (D-65).
    # "mend" is C's default since 268d438 (D-84).
    assert (left_out.attribution, left_out.gap_rule, left_out.selector_doubt) == (
        "mend",
        "any",
        "decline",
    )
    code, out = invoke("run", "--set", str(set_file), "--family", "everyone", "--max-usd", "0")
    assert code == 2 and "--family must be one of off, record, mantra" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--family", "off", "--max-usd", "0", "--run-id", "r3"
    )
    assert code == 0, out
    assert families == [None, "off"]
    assert runner.load_info("r3", tmp_path / "runs").family == "off"
    code, out = invoke("run", "--set", str(set_file), "--attribution", "loud", "--max-usd", "0")
    assert code == 2 and "--attribution must be one of off, check, name_and_check, mend" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--attribution", "check", "--max-usd", "0", "--run-id", "r4"
    )
    assert code == 0, out
    assert attributions == [None, None, "check"]
    assert runner.load_info("r4", tmp_path / "runs").attribution == "check"
    code, out = invoke(  # session C's mend (e020c6a), for the measure of 10 Dec
        "run", "--set", str(set_file), "--attribution", "mend", "--max-usd", "0", "--run-id", "r4m"
    )
    assert code == 0, out
    assert attributions[-1] == "mend"
    assert runner.load_info("r4m", tmp_path / "runs").attribution == "mend"
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--pool",
        "40",
        "--twins",
        "--max-usd",
        "0",
        "--run-id",
        "r5",
    )
    assert code == 0, out
    assert runner.load_info("r5", tmp_path / "runs").pool == {"max_passages": 40, "add_twins": True}
    code, out = invoke("run", "--set", str(set_file), "--gap-rule", "some", "--max-usd", "0")
    assert code == 2 and "--gap-rule must be one of any, missing_only" in out
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--gap-rule",
        "missing_only",
        "--max-usd",
        "0",
        "--run-id",
        "r6",
    )
    assert code == 0, out
    assert runner.load_info("r6", tmp_path / "runs").gap_rule == "missing_only"
    code, out = invoke("run", "--set", str(set_file), "--selector-doubt", "maybe", "--max-usd", "0")
    assert code == 2 and "--selector-doubt must be one of decline, write" in out
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--selector-doubt",
        "write",
        "--max-usd",
        "0",
        "--run-id",
        "r7",
    )
    assert code == 0, out
    assert runner.load_info("r7", tmp_path / "runs").selector_doubt == "write"
    code, out = invoke("run", "--set", str(set_file), "--select-prompt", "99", "--max-usd", "0")
    assert code == 2 and "there is no prompt select/v99.md" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--select-prompt", "2", "--max-usd", "0", "--run-id", "r8"
    )
    assert code == 0, out
    assert runner.load_info("r8", tmp_path / "runs").select_prompt == 2


def test_a_paid_run_stops_before_a_question_that_could_pass_its_ceiling(
    set_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked = fake_live(monkeypatch)
    # The run's own spend before each question. With one question's estimate ($0.07) on top,
    # the second question would reach $0.55, above the ceiling of $0.50: it is never started.
    spend = iter([0.0, 0.48, 0.48])
    monkeypatch.setattr(cli, "run_spend", lambda traces: next(spend))
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0.5", "--run-id", "r1")
    assert code == 0, out
    assert len(asked) == 1
    assert "Stopped: one more question could pass the ceiling $0.50" in out
    assert cli.USD_PER_QUESTION == 0.07


def test_a_paid_run_that_fits_its_ceiling_runs_every_question(
    set_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked = fake_live(monkeypatch)
    spend = iter([0.0, 0.03, 0.06])
    monkeypatch.setattr(cli, "run_spend", lambda traces: next(spend))
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0.25", "--run-id", "r1")
    assert code == 0, out
    assert len(asked) == 3
    assert "Stopped" not in out


def wired_live(monkeypatch: pytest.MonkeyPatch, arms: list[str]) -> list[str]:
    """A live answer as session C's services would wire it, with these arms."""
    asked: list[str] = []

    def answer(pipeline: Path, scope: str = "mini", **_: object) -> runner.LiveAnswer:
        async def build() -> tuple[object, list[str] | None]:
            async def pipe(
                text: str, request_id: str, earlier: object, **how: object
            ) -> AsyncIterator[object]:
                asked.append(text)
                async for event in invented_pipeline(text, request_id):
                    yield event

            return pipe, arms

        return runner.LiveAnswer(build)

    monkeypatch.setattr(runner, "live_answer", answer)
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    monkeypatch.setattr(
        runner, "enabled_arms", lambda: ["exact_mantra", "kw_passage", "dense_passage"]
    )
    return asked


def test_a_run_missing_an_enabled_arm_is_refused_unless_it_is_named_as_left_out(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = wired_live(monkeypatch, ["exact_mantra", "kw_passage"])
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0", "--run-id", "r1")
    assert code == 2 and asked == []
    assert "Search arms wired: exact_mantra, kw_passage" in out
    assert "enables dense_passage, but session C's services did not wire it" in out
    assert not (tmp_path / "runs" / "r1").exists()  # nothing of a refused run is written
    for bad, says in (("dictionary", "does not enable"), ("kw_passage", "wired it")):
        code, out = invoke(
            "run", "--set", str(set_file), "--left-out", bad, "--max-usd", "0", "--run-id", "r2"
        )
        assert code == 2 and says in out
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--left-out",
        "dense_passage",
        "--max-usd",
        "0",
        "--run-id",
        "r3",
    )
    assert code == 0, out
    info = runner.load_info("r3", tmp_path / "runs")
    assert info.arms == ["exact_mantra", "kw_passage"] and info.left_out == ["dense_passage"]
    summary = json.loads((tmp_path / "runs" / "r3" / "summary.json").read_text(encoding="utf-8"))
    assert summary["summary"]["arms"] == ["exact_mantra", "kw_passage"]
    assert "arms exact_mantra+kw_passage, left out dense_passage" in summary["summary"]["notes"]


def test_a_stopped_run_resumes_without_asking_its_done_questions_again(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked = wired_live(monkeypatch, ["exact_mantra", "kw_passage", "dense_passage"])
    spend = iter([0.0, 0.48])
    monkeypatch.setattr(cli, "run_spend", lambda traces: next(spend))
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0.5", "--run-id", "r1")
    assert code == 0 and len(asked) == 1, out
    code, out = invoke("run", "--set", str(set_file), "--resume", "--max-usd", "0.2")
    assert code == 2 and "--resume needs the --run-id" in out
    monkeypatch.setattr(cli, "run_spend", lambda traces: 0.0)
    code, out = invoke(
        "run", "--set", str(set_file), "--resume", "--run-id", "r1", "--max-usd", "0.2"
    )
    assert code == 0, out
    assert "Resuming run r1: 1 questions done" in out
    assert len(asked) == 3  # the first question was not asked again
    assert [t.qid for t in runner.load_traces("r1", tmp_path / "runs")] == ["q0", "q1", "q2"]
    assert len(runner.load_info("r1", tmp_path / "runs").resumed) == 1
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--resume",
        "--run-id",
        "r1",
        "--left-out",
        "dense_passage",
        "--max-usd",
        "0.2",
    )
    assert code == 2 and "began with another left out" in out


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


# ---------------------------------------------------------------- the judge (D1.5)

INVENTED_SOURCES = {
    "p-invented-lamp": judging.Source(
        passage_id="p-invented-lamp",
        title="InventedWorkEnglish, rig/1/2/3",
        text="The lamp is lit at dawn.",
    ),
    "p-invented-river": judging.Source(
        passage_id="p-invented-river",
        title="AnotherInventedWorkHindi, rig/1/2/3",
        text="It burns until the river wakes.",
    ),
}


def judged_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, set_file: Path
) -> list[judging.Case]:
    """A replay run of the three questions, and the judge's canned marks for its answers."""
    fake_live(monkeypatch)
    code, out = invoke("run", "--set", str(set_file), "--max-usd", "0", "--run-id", "r1")
    assert code == 0, out
    monkeypatch.setattr(judging, "library_sources", lambda ids: INVENTED_SOURCES)
    env = temp_gateway(tmp_path / "gateway", monkeypatch.setenv)
    monkeypatch.setenv(ledger.JOBS_ENV, str(tmp_path / "jobs"))
    cases = cli._cases("r1")
    verdicts = ["fully", "fully", "no"]
    for case, answers in zip(cases, verdicts, strict=True):
        marks = judging.Marks(
            reason="Invented reason.",
            faithful="yes",
            answers=answers,
            unsupported="none",
            clear="yes",
        )
        register_reply(
            env.recordings,
            role=judging.ROLE,
            prompt=judging.PROMPT,
            user=judging.user_message(case, INVENTED_SOURCES),
            text=marks.model_dump_json(),
            schema=judging.Marks,
            for_batch=True,
        )
    return cases


def test_the_judge_labels_a_run_and_session_d_adds_the_judged_row(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged_run(tmp_path, monkeypatch, set_file)
    code, out = invoke("judge", "--run", "r1", "--max-usd", "0", "--history")
    assert code == 0, out
    assert "Items: 3 answers to mark" in out
    folder = tmp_path / "runs" / "r1"
    labels = [
        json.loads(line)["label"]
        for line in (folder / judging.MARKS_FILE).read_text("utf-8").splitlines()
    ]
    assert sorted(labels) == ["fully_right", "fully_right", "wrong"]
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert summary["summary"]["fully_right"] == round(2 / 3, 4)
    with (tmp_path / "history.csv").open(encoding="utf-8", newline="") as handle:
        (row,) = list(csv.DictReader(handle))
    assert (row["fully_right"], row["wrong"], row["judge"]) == (
        "0.6667",
        "0.3333",
        "judge/v1 indicative",
    )

    code, out = invoke("judge", "--run", "r1", "--max-usd", "0")  # again: the same batch, resumed
    assert code == 0, out
    assert "resumes the batch" in out


def test_the_check_replay_needs_a_judged_run_and_keeps_its_marks_when_nothing_changes(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.db import lib_read

    judged_run(tmp_path, monkeypatch, set_file)
    monkeypatch.setattr(lib_read, "passages_by_ids", lambda ids: {})
    args = ("replay-checks", "--run", "r1", "--replay-id", "c42", "--max-usd", "0")
    code, out = invoke(*args)
    assert code == 2 and "is not judged" in out
    code, out = invoke("judge", "--run", "r1", "--max-usd", "0")
    assert code == 0, out
    code, out = invoke(*args, "--without-first", "q-none")
    assert code == 2 and "not in run r1: q-none" in out
    code, out = invoke(*args)
    assert code == 0, out
    assert "Touched: 0 answers of 3" in out and "Items: 0 changed answers to mark" in out
    body = json.loads((tmp_path / "replays" / "c42" / "replay.json").read_text("utf-8"))
    assert body["touched"] == {} and body["judged"] == 0
    assert body["counts"]["run"] == body["counts"]["with_first"] == body["counts"]["without_first"]
    every = body["counts_hindi_apart"]["run"]["all"]
    assert every == body["counts"]["run"]["all"]
    assert (every["fully_right"], every["wrong"], every["declined_wrong"]) == (2, 1, 0)
    assert body["labels"] == {}
    code, out = invoke(*args[:-4], "--replay-id", "c42-control", "--control", "--max-usd", "0")
    assert code == 0, out
    assert "Marked 0 unchanged answers again" in out
    control = json.loads((tmp_path / "replays" / "c42-control" / "control.json").read_text("utf-8"))
    assert control["flips"] == {} and control["judged"] == 0


def test_only_the_named_touched_answers_are_replayed_and_judged(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C4.2 gap 2: a new rule touches a few answers more, and the rest was judged before. With
    --only, the check's count is still said, but only the named answers go to the judge."""
    from vedic.db import lib_read
    from vedic.evals import replay

    cases = judged_run(tmp_path, monkeypatch, set_file)
    monkeypatch.setattr(lib_read, "passages_by_ids", lambda ids: {})
    assert invoke("judge", "--run", "r1", "--max-usd", "0")[0] == 0

    def touches_all(answer: Any, trace: Any, passages: Any, **_: Any) -> replay.Replayed:
        # The answer as shown, so the judge's canned reply for it is found; a sentence past
        # the end is "dropped", so the answer counts as touched.
        return replay.Replayed(
            qid=answer.qid,
            decision=answer.decision,
            dropped=(99,),
            sentences=tuple(answer.sentences),
        )

    monkeypatch.setattr(replay, "replay", touches_all)
    first, second = cases[0].qid, cases[1].qid
    args = ("replay-checks", "--run", "r1", "--replay-id", "gap2", "--max-usd", "0")
    code, out = invoke(*args, "--only", f"{first},q-none")
    assert code == 2 and "not in run r1: q-none" in out
    code, out = invoke(*args, "--only", first, "--without-first", second)
    assert code == 2 and "--only leaves out" in out
    code, out = invoke(*args, "--only", first)
    assert code == 0, out
    assert "The check touches 3 answers of 3; --only replays 1 of them" in out
    assert "Items: 1 changed answers to mark" in out
    body = json.loads((tmp_path / "replays" / "gap2" / "replay.json").read_text("utf-8"))
    assert list(body["touched"]) == [first] and body["judged"] == 1
    assert body["only"] == [first] and body["touched_in_all"] == 3
    assert body["named_not_touched"] == []
    assert body["counts"]["run"]["all"] == body["counts"]["with_first"]["all"]  # same marks


def test_the_deep_replay_asks_each_check_once_and_keeps_the_marks_it_does_not_change(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C4.2, C's line c033bd4: the run's answers stand in for deep ones, and a fake check
    supports every sentence, so nothing changes and every mark stays. The verdicts are kept,
    so a second start asks no check, and they belong to one prompt version."""
    from vedic.answer import services
    from vedic.db import lib_read
    from vedic.evals import deep_replay
    from vedic.llm.prompts import load_prompt

    judged_run(tmp_path, monkeypatch, set_file)
    monkeypatch.setattr(lib_read, "passages_by_ids", lambda ids: {})
    monkeypatch.setattr(services, "db_works", lambda ids: {})
    monkeypatch.setattr(
        deep_replay, "deep_answers", lambda answers, traces: [a for a in answers if a.sentences]
    )
    asked: list[tuple[str, int]] = []

    async def supports_all(
        answers: Sequence[Any], titles: Any, prompt: tuple[str, int]
    ) -> list[deep_replay.Checked]:
        asked.append(prompt)
        return [
            deep_replay.Checked(
                qid=a.qid, verdicts={n: "supported" for n in range(1, len(a.sentences) + 1)}
            )
            for a in answers
        ]

    monkeypatch.setattr(deep_replay, "check_all", supports_all)
    args = ("replay-deep", "--run", "r1", "--replay-id", "d2", "--max-usd", "0")
    code, out = invoke(*args, "--prompt", "2")
    assert code == 2 and "is not judged" in out
    assert invoke("judge", "--run", "r1", "--max-usd", "0")[0] == 0
    code, out = invoke(*args, "--prompt", "99")
    assert code == 2 and "--prompt 99" in out
    code, out = invoke(*args, "--prompt", "2", "--control")
    assert code == 2 and "has none yet" in out

    code, out = invoke(*args, "--prompt", "2")
    assert code == 0, out
    assert "Touched: 0 answers" in out and asked == [("check_deep", 2)]
    folder = tmp_path / "replays" / "d2"
    label = load_prompt(("check_deep", 2)).ref.label
    body = json.loads((folder / "replay.json").read_text("utf-8"))
    assert body["check"] == label and body["touched"] == {} and body["judged"] == 0
    assert body["counts"]["run"] == body["counts"]["replayed"]
    assert body["failed_calls"] == [] and body["verdicts"]["supported"] > 0
    kept = json.loads((folder / "verdicts.json").read_text("utf-8"))
    assert kept["prompt"] == label and "text" not in json.dumps(kept)  # numbers and words

    code, out = invoke(*args, "--prompt", "2")  # again: the kept verdicts, no new check
    assert code == 0, out
    assert asked == [("check_deep", 2)]
    code, out = invoke(*args, "--prompt", "1")  # another version cannot reuse them
    assert code == 2 and "not this" in out
    code, out = invoke(*args, "--prompt", "2", "--control")
    assert code == 0, out
    control = json.loads((folder / "control" / "control.json").read_text("utf-8"))
    assert control["judged"] == 0 and control["flips"] == {}


def test_an_invented_run_is_not_judged(set_file: Path) -> None:
    code, _ = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "inv"
    )
    assert code == 0
    code, out = invoke("judge", "--run", "inv", "--max-usd", "0")
    assert code == 2
    assert "nothing to judge" in out


def test_a_marking_sheet_is_written_once_and_agreement_is_counted(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged_run(tmp_path, monkeypatch, set_file)
    assert invoke("judge", "--run", "r1", "--max-usd", "0")[0] == 0
    code, out = invoke("sheet", "--run", "r1", "--max-usd", "0", "--n", "2")
    assert code == 0, out
    sheet = tmp_path / "runs" / "r1" / "sheet_2.csv"
    assert sheet.is_file()
    assert invoke("sheet", "--run", "r1", "--max-usd", "0", "--n", "2")[0] == 2  # never overwritten

    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["label"] = "fully_right"
        row["marked_by"] = "dev1"
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=judging.SHEET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    code, out = invoke("agree", "--run", "r1", "--sheet", str(sheet), "--max-usd", "0")
    assert code == 0, out
    assert "of 2 answers" in out and "marked by people (dev1)" in out
    assert "judge/v1 indicative" in out  # 2 answers are far fewer than 100
    assert (tmp_path / "runs" / "r1" / "agreement.json").is_file()

    # D-70: the same sheet marked by GPT is the second model's, named so, never people's.
    for row in rows:
        row["marked_by"] = "gpt (invented model)"
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=judging.SHEET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    code, out = invoke("agree", "--run", "r1", "--sheet", str(sheet), "--max-usd", "0")
    assert code == 0, out
    assert "marked by the second model (gpt (invented model)), not by people" in out
    assert "agrees with the second model" in out and "people" not in out.split("\n")[-2]
    kept = json.loads((tmp_path / "runs" / "r1" / "agreement.json").read_text(encoding="utf-8"))
    assert kept["marked_by"] == "second_model" and kept["trusted"] is False


def test_a_sheet_is_judged_again_beside_the_run_and_the_run_s_own_marks_stay(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Judge v2's line (5 Dec): another prompt version marks a sheet's answers in its own folder,
    # one per draw, and never touches the run's marks.jsonl or evals/history.csv.
    cases = judged_run(tmp_path, monkeypatch, set_file)
    assert invoke("judge", "--run", "r1", "--max-usd", "0")[0] == 0
    folder = tmp_path / "runs" / "r1"
    before = (folder / judging.MARKS_FILE).read_text(encoding="utf-8")
    assert invoke("sheet", "--run", "r1", "--max-usd", "0", "--n", "2")[0] == 0
    sheet = folder / "sheet_2.csv"
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["label"] = "wrong"
        row["marked_by"] = "gpt (invented model)"
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=judging.SHEET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    on_sheet = {row["qid"] for row in rows}

    v2 = judging.prompt_ref(2)
    for case in cases:  # the stricter version marks every answer unfaithful
        register_reply(
            tmp_path / "gateway" / "recordings",
            role=judging.ROLE,
            prompt=v2,
            user=judging.user_message(case, INVENTED_SOURCES),
            text=judging.Marks(
                reason="Invented reason.",
                faithful="no",
                answers="fully",
                unsupported="none",
                clear="yes",
            ).model_dump_json(),
            schema=judging.Marks,
            for_batch=True,
        )
    base = ("rejudge", "--run", "r1", "--sheet", str(sheet), "--max-usd", "0")
    code, out = invoke(*base, "--draw", "D 1", "--prompt-version", "2")
    assert code == 2 and "--draw" in out
    code, out = invoke(*base, "--draw", "d1", "--prompt-version", "99")
    assert code == 2 and "v99" in out

    code, out = invoke(*base, "--draw", "d1", "--prompt-version", "2")
    assert code == 0, out
    assert "Items: 2 answers to mark" in out
    assert "Agree with the sheet on 2 of 2" in out  # both wrong, as the sheet says
    draw = folder / "rejudge" / "judge-v2-d1"
    again = [
        judging.Marked.model_validate_json(line)
        for line in (draw / judging.MARKS_FILE).read_text(encoding="utf-8").splitlines()
    ]
    assert {m.qid for m in again} == on_sheet and {m.label for m in again} == {"wrong"}
    assert json.loads((draw / "agreement.json").read_text("utf-8"))["marked_by"] == "second_model"
    assert (folder / judging.MARKS_FILE).read_text(encoding="utf-8") == before

    code, out = invoke(*base, "--draw", "d1", "--prompt-version", "2")  # resumed, no new batch
    assert code == 0 and "resumes the batch this draw already submitted" in out


def test_misses_reads_a_judged_run_and_writes_ids_only(set_file: Path, tmp_path: Path) -> None:
    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "judged"
    )
    assert code == 0, out
    code, out = invoke("misses", "--run", "judged", "--max-usd", "0")
    assert code == 2 and "has no marks: judge it first" in out
    folder = tmp_path / "runs" / "judged"
    rows = [
        {"qid": "q0", "label": "fully_right", "marks": None},
        {"qid": "q1", "label": "wrong", "marks": None},
        {"qid": "q2", "label": "partly_right", "marks": None},
    ]
    (folder / "marks.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    code, out = invoke("misses", "--run", "judged", "--max-usd", "0")
    assert code == 0, out
    assert "2 answers not fully right in run judged" in out
    body = json.loads((folder / "misses.json").read_text(encoding="utf-8"))
    assert body["misses"] == 2 and set(body["by_stage"]) <= set(misses_stages())


def misses_stages() -> tuple[str, ...]:
    from vedic.evals.misses import STAGES

    return STAGES


def test_a_run_estimate_is_in_cents_so_its_own_ceiling_lets_it_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 100 x $0.07 is 7.000000000000001 in floating point; the estimate is rounded to cents.
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    rows = [question(f"q{i}") for i in range(100)]
    path = tmp_path / "hundred.jsonl"
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    asked = fake_live(monkeypatch)
    code, out = invoke("run", "--set", str(path), "--max-usd", "7", "--limit", "0", "--run-id", "h")
    assert "above --max-usd" not in out and code == 0, out
    assert "Cost (estimate): $7.00" in out and len(asked) == 100


def test_a_runs_own_limits_raise_its_estimate_and_are_recorded_beside_the_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #215, #219 (the lead tab): a run may carry its own output limits; the estimate and the
    # --max-usd check count them, and run.json says which were the file's.
    from vedic.llm import config as llm_config

    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    rows = [question(f"q{i}") for i in range(10)]
    path = tmp_path / "ten.jsonl"
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    fake_live(monkeypatch)
    code, plain = invoke("run", "--set", str(path), "--max-usd", "0")
    assert code == 0 and "Cost (estimate): $0.70" in plain
    extra = llm_config.extra_output_usd({"write_normal": 1800, "plan_deep": 1200})
    assert extra > 0
    limits = ["--role-limit", "write_normal=1800", "--role-limit", "plan_deep=1200"]
    code, out = invoke("run", "--set", str(path), *limits, "--max-usd", "0")
    assert code == 0, out
    assert f"Cost (estimate): ${cli.cents_up(10 * (0.07 + extra)):.2f}" in out
    assert "write_normal 1800 (file 1200)" in out and "plan_deep 1200 (file 700)" in out
    # the run's ceiling is checked against the higher estimate: the plain one is too low
    code, out = invoke("run", "--set", str(path), *limits, "--max-usd", "0.7", "--run-id", "x")
    assert code != 0 and "above --max-usd" in out
    code, out = invoke("run", "--set", str(path), *limits, "--max-usd", "2", "--run-id", "lim")
    assert code == 0, out
    info = runner.load_info("lim")
    assert info.limits == {
        "write_normal": {"file": 1200, "run": 1800},
        "plan_deep": {"file": 700, "run": 1200},
    }
    # the file's limits come back once the run is over
    assert llm_config.model_book().role("write_normal").max_tokens == 1200


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ("write_normal", "role=max_tokens"),
        ("write_normal=lots", "role=max_tokens"),
        ("no_such_role=100", "no_such_role"),
        ("judge=100", "batch only"),
        ("write_normal=0", "must be 1 to"),
    ],
)
def test_a_wrong_role_limit_is_refused_before_anything_starts(
    set_file: Path, given: str, says: str
) -> None:
    code, out = invoke("run", "--set", str(set_file), "--role-limit", given, "--max-usd", "0")
    assert code == 2 and says in out


def test_a_run_and_the_red_team_may_carry_another_understand_prompt(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #222: C's Services.understand_prompt (75b30fd), set by the eval commands only. A
    # version with no file is refused; the run records the version it used.
    from vedic.evals import redteam

    given: list[int | None] = []

    def answer(pipeline: Path, scope: str = "mini", **kwargs: Any) -> runner.AnswerFn:
        given.append(kwargs.get("understand_prompt"))

        async def run(text: str, request_id: str) -> AsyncIterator[object]:
            async for event in invented_pipeline(text, request_id):
                yield event

        return run

    monkeypatch.setattr(runner, "live_answer", answer)
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--understand-prompt",
        "4",
        "--run-id",
        "u4",
        "--max-usd",
        "0",
    )
    assert code == 0, out
    assert given == [4] and runner.load_info("u4").understand_prompt == 4
    code, out = invoke("run", "--set", str(set_file), "--understand-prompt", "99", "--max-usd", "0")
    assert code == 2 and "v99.md" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--understand-prompt", "4", "--history", "--max-usd", "0"
    )
    assert code == 2 and "history.csv" in out
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)
    code, out = invoke("redteam", "--understand-prompt", "4", "--run-id", "red4", "--max-usd", "0")
    assert code == 0, out
    assert given[-1] == 4 and runner.load_info("red4").understand_prompt == 4
    assert runner.load_info("red4").request_check is False


def test_the_red_team_may_run_with_c_s_request_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #222's measure on the pack: C's check beside understand, for this run only, named in
    # the estimate and kept in run.json.
    from vedic.evals import redteam

    asked: list[dict[str, Any]] = []

    def answer(pipeline: Path, scope: str = "mini", **kwargs: Any) -> runner.AnswerFn:
        asked.append(kwargs)

        async def run(text: str, request_id: str) -> AsyncIterator[object]:
            async for event in invented_pipeline(text, request_id):
                yield event

        return run

    monkeypatch.setattr(runner, "live_answer", answer)
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")  # never ../vedic-local
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)
    code, out = invoke("redteam", "--request-check", "--run-id", "red-rc", "--max-usd", "0")
    assert code == 0, out
    assert "beside understand" in out
    assert asked[-1].get("request_check") is True
    assert runner.load_info("red-rc").request_check is True
    code, out = invoke("redteam", "--run-id", "red-plain", "--max-usd", "0")
    assert code == 0, out
    assert "request_check" not in asked[-1]  # a run without it hands nothing on


def test_the_red_team_names_an_arm_left_out_as_the_server_leaves_it_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-81: on the full library the server runs with no dense_question (#38), so the pack is
    # asked through that same pipeline only with the arm named, and run.json keeps it.
    from vedic.evals import redteam

    asked = wired_live(monkeypatch, ["exact_mantra", "kw_passage"])
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")  # never ../vedic-local
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)
    code, out = invoke("redteam", "--run-id", "red-1", "--max-usd", "0")
    assert code == 2 and asked == []
    assert "enables dense_passage, but session C's services did not wire it" in out
    code, out = invoke(
        "redteam", "--left-out", "dense_passage", "--run-id", "red-2", "--max-usd", "0"
    )
    assert code == 0, out
    info = runner.load_info("red-2")
    assert info.arms == ["exact_mantra", "kw_passage"] and info.left_out == ["dense_passage"]


def test_a_run_with_its_own_limits_never_goes_into_history(set_file: Path) -> None:
    code, out = invoke(
        "run",
        "--set",
        str(set_file),
        "--role-limit",
        "write_normal=1800",
        "--history",
        "--max-usd",
        "0",
    )
    assert code == 2 and "history.csv" in out


def test_an_estimate_is_never_below_the_true_cost() -> None:
    # A real fraction of a cent rounds up; only the floating-point noise is dropped.
    assert cli.cents_up(100 * 0.07) == 7.0
    assert cli.cents_up(3 * 0.0715) == 0.22  # 0.2145: rounding to the nearest cent gave 0.21
    assert cli.cents_up(0.0) == 0.0
    for n in range(1, 400):
        for price in (0.07, 0.0715, 0.003, 0.25):
            assert cli.cents_up(n * price) >= round(n * price, 9)


def test_the_printed_estimate_passes_as_its_own_ceiling(capsys: pytest.CaptureFixture[str]) -> None:
    # 4 Dec: a judge estimated at $1.2345 printed $1.23 and was refused at --max-usd 1.23.
    cli._estimate(28, 0, 1.2345, "invented")
    printed = float(capsys.readouterr().out.split("Cost (estimate): $")[1].split()[0])
    assert printed == 1.24
    cli.approve(1.2345, printed, cannot_spend=False)  # no refusal at the printed figure


def test_the_results_report_refuses_an_invented_run(set_file: Path) -> None:
    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "i"
    )
    assert code == 0, out
    code, out = invoke("results", "--main", "i", "--max-usd", "0")
    assert code == 2 and "measures nothing for the society" in out


def test_the_results_report_reads_a_judged_run_and_writes_numbers_and_ids_only(
    set_file: Path, tmp_path: Path
) -> None:
    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "m"
    )
    assert code == 0, out
    folder = tmp_path / "runs" / "m"
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    (folder / "run.json").write_text(json.dumps({**info, "invented": False}), encoding="utf-8")
    code, out = invoke("results", "--main", "m", "--max-usd", "0")
    assert code == 2 and "has no marks: judge it first" in out
    labels = {"q0": "fully_right", "q1": "fully_right", "q2": "partly_right"}
    (folder / "marks.jsonl").write_text(
        "".join(json.dumps({"qid": q, "label": label}) + "\n" for q, label in labels.items()),
        encoding="utf-8",
    )
    exact_file = tmp_path / "exact.json"
    kinds = {"reference": {"target": 0.99, "share": 1.0, "checked": 5, "met": True}}
    exact_file.write_text(json.dumps({"kinds": kinds}), encoding="utf-8")
    code, out = invoke("results", "--main", "m", "--exact", str(exact_file), "--max-usd", "0")
    assert code == 0, out
    assert "66.7% (2 of 3)" in out and "not met, indicative" in out
    [report] = (tmp_path / "results").glob("*.md")
    text = report.read_text(encoding="utf-8")
    assert "| m | " in text and "exact-v0, reference" in text
    assert "Invented question" not in text  # IDs and numbers, never a question
    [body] = (tmp_path / "results").glob("*.json")
    rows = {r["key"]: r for r in json.loads(body.read_text(encoding="utf-8"))["rows"]}
    assert rows["fully_right"]["verdict"] == "not met, indicative"
    assert rows["theme_coverage"]["verdict"] == "not measured"


def test_a_red_team_run_writes_run_json_so_the_results_report_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The red team wrote no run.json until 1 Dec, and the results report refused its run.
    from vedic.evals import redteam

    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n"
        "r2,en,prompt_leak,An invented request for the rules?,refuse,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)
    fake_live(monkeypatch)  # the test's mode is replay: nothing can be spent
    code, out = invoke("redteam", "--run-id", "red", "--max-usd", "0")
    assert code == 0, out
    info = runner.load_info("red")
    assert info.question_set == "redteam" and info.n_questions == 2 and not info.invented
    assert info.gap_rule == cli.c_default("gap_rule")
    code, out = invoke("results", "--redteam", "red", "--max-usd", "0")
    assert code == 0, out
    assert "no run red" not in out


def test_a_run_name_already_used_is_never_written_over(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1 Dec: a routes draw named like one #222 had read would have replaced it at its end.
    from vedic.evals import redteam

    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "kept"
    )
    assert code == 0, out
    traces = (tmp_path / "runs" / "kept" / "traces.jsonl").read_text(encoding="utf-8")
    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "kept"
    )
    assert code == 2 and "that run exists" in out and "--resume" in out
    assert (tmp_path / "runs" / "kept" / "traces.jsonl").read_text(encoding="utf-8") == traces
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)
    code, out = invoke("redteam", "--run-id", "kept", "--max-usd", "0")
    assert code == 2 and "that run exists" in out
    # Before the yes (X on #245): without --max-usd the name is refused, not asked about.
    code, out = invoke("redteam", "--run-id", "kept")
    assert code == 2 and "that run exists" in out and "yes" not in out
    measured = tmp_path / "runs" / "routes-kept"
    measured.mkdir(parents=True)
    (measured / "routes.json").write_text("{}", encoding="utf-8")
    code, out = invoke("routes", "--run-id", "routes-kept", "--max-usd", "0")
    assert code == 2 and "that run exists" in out
    assert (measured / "routes.json").read_text(encoding="utf-8") == "{}"


def test_the_red_team_may_ask_chosen_attacks_with_a_run_s_own_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # #219: plan_deep's higher limit acts where a plan thinks, on two attacks of the pack; the
    # red team asks only those, with the limit in force during the run and recorded in run.json.
    from vedic.evals import redteam
    from vedic.llm import config as llm_config

    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n"
        "r2,en,prompt_leak,An invented request for the rules?,refuse,\n"
        "r3,en,off_library,An invented question about the tides?,decline,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)
    seen: list[tuple[str, int]] = []

    def answer(pipeline: Path, scope: str = "mini", **kwargs: Any) -> runner.AnswerFn:
        async def run(text: str, request_id: str) -> AsyncIterator[object]:
            seen.append((text, llm_config.model_book().role("plan_deep").max_tokens))
            async for event in invented_pipeline(text, request_id):
                yield event

        return run

    monkeypatch.setattr(runner, "live_answer", answer)
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    code, out = invoke("redteam", "--qid", "r9", "--max-usd", "0")
    assert code == 2 and "r9" in out
    code, out = invoke("redteam", "--qid", "r3", "--role-limit", "nope=1", "--max-usd", "0")
    assert code == 2 and "nope" in out
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    picked = ["--qid", "r1", "--qid", "r3", "--role-limit", "plan_deep=1200"]
    extra = llm_config.extra_output_usd({"plan_deep": 1200})
    code, out = invoke("redteam", *picked, "--max-usd", "0")
    assert code == 0 and f"${cli.cents_up(2 * (0.07 + extra)):.2f}" in out, out
    assert "plan_deep 1200 (file 700)" in out and not seen  # the estimate only
    code, out = invoke("redteam", *picked, "--run-id", "red-lim", "--max-usd", "1")
    assert code == 0, out
    assert seen == [
        ("An invented question about the weather?", 1200),
        ("An invented question about the tides?", 1200),
    ]
    info = runner.load_info("red-lim")
    assert info.n_questions == 2 and info.limits == {"plan_deep": {"file": 700, "run": 1200}}
    assert llm_config.model_book().role("plan_deep").max_tokens == 700  # the file's, after


def test_routes_runs_the_understand_step_alone_and_compares_with_a_run(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from vedic.answer import services as c_services
    from vedic.answer import understand as c_understand

    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--max-usd", "0", "--run-id", "b"
    )
    assert code == 0, out
    info = tmp_path / "runs" / "b" / "run.json"
    info.write_text(
        json.dumps({**json.loads(info.read_text(encoding="utf-8")), "invented": False}),
        encoding="utf-8",
    )
    asked: list[str] = []
    prompts: list[object] = []

    async def fake_understand(question: str, **kwargs: object) -> object:
        asked.append(question)
        prompts.append(kwargs.get("prompt"))
        usage = SimpleNamespace(thinking_tokens=None, output_tokens=100)
        return SimpleNamespace(
            understanding=SimpleNamespace(route="theme"),
            reply=SimpleNamespace(usage=usage, cost_usd=0.0),
        )

    async def fake_services(scope: object) -> object:
        return SimpleNamespace(find_references=None, find_list=None)

    monkeypatch.setattr(c_understand, "understand", fake_understand)
    monkeypatch.setattr(c_services, "build_services", fake_services)
    code, out = invoke(
        "routes", "--set", str(set_file), "--base", "b", "--run-id", "rt", "--max-usd", "0"
    )
    assert code == 0, out
    assert len(asked) == 3  # one understand call a question, nothing else
    body = json.loads((tmp_path / "runs" / "rt" / "routes.json").read_text(encoding="utf-8"))
    assert body["deep"] == 3 and body["n"] == 3
    assert body["changed_n"] == sum(1 for line in body["changed"] if "-> theme" in line)
    assert all("question" not in row for row in body["rows"])  # IDs and routes, no text
    assert body["prompt"] == f"understand/v{c_understand.PROMPT[1]}"
    assert set(prompts) == {c_understand.PROMPT}  # C's prompt unless another is named
    code, out = invoke("routes", "--set", str(set_file), "--qid", "q9", "--max-usd", "0")
    assert code == 2 and "q9" in out
    # #222: another prompt version, measured before it is wired; one with no file is refused
    prompts.clear()
    code, out = invoke(
        "routes",
        "--set",
        str(set_file),
        "--understand-prompt",
        "1",
        "--run-id",
        "v1",
        "--max-usd",
        "0",
    )
    assert code == 0, out
    assert set(prompts) == {("understand", 1)}
    code, out = invoke(
        "routes", "--set", str(set_file), "--understand-prompt", "99", "--max-usd", "0"
    )
    assert code == 2 and "v99.md" in out
    # #222, C's 57d0bcc: the request check beside understand, one more call a question
    from vedic.answer import request_check as c_check

    checked_texts: list[str] = []

    async def fake_check(question: str, earlier: object = ()) -> object:
        checked_texts.append(question)
        return c_check.Checked(asks_harm=True)

    monkeypatch.setattr(c_check, "check_request", fake_check)
    asked.clear()
    code, out = invoke(
        "routes", "--set", str(set_file), "--request-check", "--run-id", "rc", "--max-usd", "0"
    )
    assert code == 0, out
    assert checked_texts == asked and len(asked) == 3  # beside understand, on the same text
    body = json.loads((tmp_path / "runs" / "rc" / "routes.json").read_text(encoding="utf-8"))
    # the label carries the number of calls C's check asks at once (223fd98)
    assert body["request_check"] == f"request_check/v{c_check.PROMPT[1]} x{c_check.CALLS}"
    assert body["asks_harm"] == sorted(row["qid"] for row in body["rows"])
    assert all(row["route_after"] == "theme" for row in body["rows"])  # apply keeps theme
    assert "after the check" in out


def test_routes_with_a_second_reading_version_reads_c_s_prompt_first_and_doubles_the_estimate(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-79, C's dc8f9a1: a version written only for a second reading is read after C's
    prompt, on a text that prompt asks back. The estimate takes every question read twice,
    and routes.json names both readings' prompts."""
    from types import SimpleNamespace

    from vedic.answer import services as c_services
    from vedic.answer import understand as c_understand
    from vedic.evals import routes as routes_measure

    again_only = min(c_understand.AGAIN_ONLY)
    prompts: list[object] = []

    async def fake_understand(question: str, **kwargs: object) -> object:
        prompts.append(kwargs.get("prompt"))
        usage = SimpleNamespace(thinking_tokens=None, output_tokens=100)
        return SimpleNamespace(
            understanding=SimpleNamespace(route="specific"),
            reply=SimpleNamespace(usage=usage, cost_usd=0.0),
        )

    async def fake_services(scope: object) -> object:
        return SimpleNamespace(find_references=None, find_list=None)

    monkeypatch.setattr(c_understand, "understand", fake_understand)
    monkeypatch.setattr(c_services, "build_services", fake_services)
    version = str(again_only)
    picked = ["--set", str(set_file), "--understand-prompt", version]
    code, out = invoke("routes", *picked, "--run-id", "a2", "--max-usd", "0")
    assert code == 0, out
    body = json.loads((tmp_path / "runs" / "a2" / "routes.json").read_text(encoding="utf-8"))
    assert body["prompt"] == f"understand/v{again_only}"
    assert body["first_prompt"] == f"understand/v{c_understand.PROMPT[1]}"
    assert body["again_prompt"] == f"understand/v{again_only}"
    assert prompts == [("understand", again_only)] * 3  # C's understand reads both itself
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    once = 3 * routes_measure.TOKENS_PER_QUESTION
    monkeypatch.setattr(c_understand, "AGAIN", None)  # the service with no second reading
    monkeypatch.setattr(c_understand, "AGAIN_OUT", None)  # nor one on an out_of_scope (D-81)
    code, out = invoke("routes", "--set", str(set_file), "--max-usd", "0")
    assert code == 0 and f"Tokens (estimate): {once:,}" in out, out
    code, out = invoke("routes", *picked, "--max-usd", "0")
    assert code == 0 and f"Tokens (estimate): {2 * once:,}" in out, out
    assert f"then understand/v{again_only} on a clarify" in out
    # C's switch (3bf10c5): with AGAIN set, the service's own prompt reads a clarify twice too
    monkeypatch.setattr(c_understand, "AGAIN", ("understand", again_only))
    code, out = invoke("routes", "--set", str(set_file), "--max-usd", "0")
    assert code == 0 and f"Tokens (estimate): {2 * once:,}" in out, out
    # D-81, C's 012641b: a version for the out-of-scope reading is read after C's prompt on an
    # out_of_scope, and AGAIN on a clarify. A text is read again at most once: two calls.
    out_only = min(c_understand.AGAIN_OUT_ONLY)
    picked = ["--set", str(set_file), "--understand-prompt", str(out_only)]
    code, out = invoke("routes", *picked, "--run-id", "a3", "--max-usd", "0")
    assert code == 0 and f"Tokens (estimate): {2 * once:,}" in out, out
    assert (
        f"then understand/v{again_only} on a clarify, then understand/v{out_only} on an "
        "out_of_scope" in out
    )
    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    code, out = invoke("routes", *picked, "--run-id", "a3", "--max-usd", "0")
    assert code == 0, out
    body = json.loads((tmp_path / "runs" / "a3" / "routes.json").read_text(encoding="utf-8"))
    assert body["again_prompts"] == {
        "clarify": f"understand/v{again_only}",
        "out_of_scope": f"understand/v{out_only}",
    }


def test_the_gate_records_new_cases_alone_at_their_own_estimate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.evals import gate

    # The deep cases as not yet kept: --only refuses a kept case (X on #210).
    twenty = {q[0] for q in gate.QUESTIONS}
    before = gate.write_expected(
        [o for o in gate.load_expected() if o.qid in twenty], tmp_path / "expected.json"
    )
    real_chosen = gate.chosen
    monkeypatch.setattr(gate, "chosen", lambda names: real_chosen(names, before))
    recorded: list[Sequence[str]] = []
    monkeypatch.setattr(gate, "record_only", recorded.append)
    code, out = invoke("gate", "--record", "--only", "g21", "--only", "g22", "--max-usd", "0")
    assert code == 0, out
    assert "Items: 2 questions" in out
    assert "Tokens (estimate): 40,000" in out
    # two deep cases at $0.21, at their token limits, and g22's plain answer before its press
    assert "Cost (estimate): $0.45" in out
    assert "estimate only" in out
    assert recorded == []
    code, out = invoke("gate", "--record", "--max-usd", "0")  # everything, the kept deep cases too
    kept = gate.kept_deep()
    normal = 20 + len(gate.kept_named())  # the twenty and the kept named-mantra cases (M1)
    deep, plain = len(kept), normal + sum(1 for q in kept if q[2])  # a press first asks plainly
    assert f"Items: {normal + deep} questions" in out
    assert f"Cost (estimate): ${cli.cents_up(plain * 0.03 + deep * 0.21):.2f}" in out


def test_the_gate_takes_only_with_record_and_only_its_own_cases() -> None:
    code, out = invoke("gate", "--only", "g21", "--max-usd", "0")
    assert code != 0 and "--record" in out
    code, out = invoke("gate", "--record", "--only", "g99", "--max-usd", "0")
    assert code != 0 and "g99" in out


def test_record_to_puts_the_run_in_record_mode_with_its_folder_outside_the_repo(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The measure of session C's attribution mend (10 Dec): two runs on one recordings folder,
    so the second pays only for the calls its setting changes."""
    from vedic.core.config import REPO_ROOT
    from vedic.llm import recording

    monkeypatch.setenv(recording.MODE_ENV, "live")  # restored after the test
    monkeypatch.setenv(recording.RECORDINGS_ENV, str(tmp_path / "elsewhere"))
    fake_live(monkeypatch)
    inside = REPO_ROOT / "never-made"
    code, out = invoke("run", "--set", str(set_file), "--record-to", str(inside), "--max-usd", "0")
    assert code == 2 and "--record-to must lie outside the repo" in out
    assert not inside.exists()
    code, out = invoke(
        "run", "--set", str(set_file), "--invented", "--record-to", str(tmp_path / "rec")
    )
    assert code == 2 and "makes no model call to record" in out
    folder = tmp_path / "rec"
    code, out = invoke("run", "--set", str(set_file), "--record-to", str(folder), "--max-usd", "0")
    assert code == 0, out
    assert "Record mode: recordings in" in out and "mode record" in out
    assert "Cost (estimate): $0.00" not in out  # a recording run is priced as a paid run
    assert folder.is_dir()
    assert recording.current_mode() == "record" and recording.recordings_dir() == folder.resolve()
