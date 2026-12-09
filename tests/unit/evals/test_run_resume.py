"""How a run stands and what it may go on with (the lead's audit of 2 Dec, section 1): an
interrupted run, a run stopped at its ceiling, a run on a part of its set and a whole run are
told apart; a stopped run goes on with every question once, and only on what it began with.
Invented questions and the invented pipeline only: no model is called and no library is read."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from vedic.api.demo import invented_pipeline
from vedic.evals import cli, runner
from vedic.evals import manifest as manifests
from vedic.evals.regression import RegressionQuestion

ARMS = ["exact_mantra", "kw_passage", "dense_passage"]


@pytest.fixture(autouse=True)
def no_live_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here may build the live services: they read this laptop's library and pay."""
    from vedic.api import wiring

    async def refuse(scope: str, **settings: object) -> None:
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
    """Four invented questions, and the run folders in tmp_path."""
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(runner, "HISTORY", tmp_path / "history.csv")
    monkeypatch.setattr(runner, "enabled_arms", lambda: list(ARMS))
    monkeypatch.setattr(runner, "library_lookup", lambda ids: {})
    rows = [question(f"q{i}") for i in range(4)]
    path = tmp_path / "set.jsonl"
    path.write_text("\n".join(q.model_dump_json() for q in rows) + "\n", encoding="utf-8")
    return path


def invoke(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli.app, list(args), env={"COLUMNS": "200"})
    return result.exit_code, result.output


@dataclasses.dataclass(frozen=True)
class Wired:
    """What the manifest reads of the wired services: here only the support check."""

    support_check: bool = True


class Live:
    """A live answer as session C's services would wire it, over the invented pipeline. It
    fails at the question named in `fails_at`, once, as a process that dies would."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[str] = []
        self.fails_at: str | None = None
        self.services = Wired()
        monkeypatch.setattr(runner, "live_answer", self.answer)

    def answer(self, pipeline: Path, scope: str = "mini", **settings: object) -> runner.LiveAnswer:
        async def build() -> tuple[object, list[str] | None]:
            async def pipe(
                text: str, request_id: str, earlier: object, **how: object
            ) -> AsyncIterator[object]:
                if self.fails_at is not None and self.fails_at in text:
                    self.fails_at = None
                    raise RuntimeError("an invented failure in the middle of a run")
                self.asked.append(text)
                async for event in invented_pipeline(text, request_id):
                    yield event

            return pipe, list(ARMS)

        return runner.LiveAnswer(build, wired={"services": self.services})


def run_args(set_file: Path, *more: str) -> tuple[str, ...]:
    return ("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "0", *more)


def qids(tmp_path: Path, name: str) -> list[str]:
    lines = (tmp_path / "runs" / "r1" / name).read_text(encoding="utf-8").split("\n")
    return [json.loads(line)["qid"] for line in lines if line.strip()]


def state_of(tmp_path: Path) -> str | None:
    return runner.run_state(tmp_path / "runs" / "r1")


# ---------------------------------------------------------------- the states


def test_a_run_interrupted_midway_goes_on_and_every_question_appears_once(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = Live(monkeypatch)
    live.fails_at = "q2"
    code, _ = invoke(*run_args(set_file))
    assert code != 0 and len(live.asked) == 2
    folder = tmp_path / "runs" / "r1"
    assert state_of(tmp_path) == "interrupted"
    assert runner.load_info("r1", tmp_path / "runs").state == "interrupted"
    assert not (folder / "summary.json").exists()  # an interrupted run reports no numbers

    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert "Resuming run r1: 2 questions done" in out
    assert len(live.asked) == 4  # q0 and q1 were not asked again
    assert qids(tmp_path, "traces.jsonl") == ["q0", "q1", "q2", "q3"]
    assert qids(tmp_path, "answers.jsonl") == ["q0", "q1", "q2", "q3"]
    assert state_of(tmp_path) == "completed"
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))["summary"]
    assert (summary["state"], summary["n_questions"], summary["n_expected"]) == ("completed", 4, 4)
    assert "State: completed, 4 of 4 questions of the set" in out


def test_a_run_killed_in_the_middle_of_a_line_goes_on_with_whole_lines_only(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = Live(monkeypatch)
    live.fails_at = "q2"
    assert invoke(*run_args(set_file))[0] != 0
    folder = tmp_path / "runs" / "r1"
    # A kill while q2 was being written: its answer line and its trace line are both cut off,
    # and run.json still says the run is running.
    for name in ("answers.jsonl", "traces.jsonl"):
        with (folder / name).open("a", encoding="utf-8") as handle:
            handle.write('{"qid": "q2", "request_id": "r1-q2", "deci')
    info = runner.load_info("r1", tmp_path / "runs")
    runner.write_info(info.model_copy(update={"state": "running"}), folder)
    assert state_of(tmp_path) == "interrupted"  # read from outside, running means it died
    assert runner.traces_done(folder) == 2

    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert qids(tmp_path, "traces.jsonl") == ["q0", "q1", "q2", "q3"]
    assert qids(tmp_path, "answers.jsonl") == ["q0", "q1", "q2", "q3"]
    assert state_of(tmp_path) == "completed"


def test_a_trace_whose_answer_is_gone_runs_again_with_both_lines(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = Live(monkeypatch)
    live.fails_at = "q2"
    assert invoke(*run_args(set_file))[0] != 0
    answers = tmp_path / "runs" / "r1" / "answers.jsonl"
    first = answers.read_text(encoding="utf-8").split("\n")[0]
    answers.write_text(first + "\n", encoding="utf-8")  # q1's answer line is lost
    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert sorted(qids(tmp_path, "traces.jsonl")) == ["q0", "q1", "q2", "q3"]
    assert sorted(qids(tmp_path, "answers.jsonl")) == ["q0", "q1", "q2", "q3"]
    assert live.asked.count("Invented question q1?") == 2  # asked again, kept once


def test_a_run_stopped_at_its_ceiling_says_so_and_is_not_whole(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    live = Live(monkeypatch)
    spend = iter([0.0, 0.48])
    monkeypatch.setattr(cli, "run_spend", lambda traces: next(spend))
    code, out = invoke("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "0.5")
    assert code == 0, out
    assert len(live.asked) == 1
    assert state_of(tmp_path) == "budget_stopped"
    assert "State: budget_stopped, 1 of 4 questions of the set" in out
    # Its summary is written, as before. The state in it says what the summary stands for.
    summary = json.loads((tmp_path / "runs" / "r1" / "summary.json").read_text(encoding="utf-8"))[
        "summary"
    ]
    assert (summary["state"], summary["n_questions"], summary["n_expected"]) == (
        "budget_stopped",
        1,
        4,
    )


def test_a_limited_run_is_partial_and_never_stands_for_the_set(
    set_file: Path, tmp_path: Path
) -> None:
    code, out = invoke(*run_args(set_file, "--invented", "--limit", "2"))
    assert code == 0, out
    assert state_of(tmp_path) == "partial"
    assert "State: partial, 2 of 4 questions of the set" in out
    summary = json.loads((tmp_path / "runs" / "r1" / "summary.json").read_text(encoding="utf-8"))[
        "summary"
    ]
    assert (summary["state"], summary["n_expected"]) == ("partial", 4)
    assert "the first 2 of the set's 4 questions" in summary["notes"]


def test_a_whole_run_cannot_be_gone_on_with(set_file: Path, tmp_path: Path) -> None:
    assert invoke(*run_args(set_file, "--invented"))[0] == 0
    assert state_of(tmp_path) == "completed"
    code, out = invoke(*run_args(set_file, "--invented", "--resume"))
    assert code == 2 and "run r1 is completed: there is nothing to go on with" in out


def red_team_pack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vedic.evals import redteam

    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(runner, "enabled_arms", lambda: list(ARMS))
    pack = tmp_path / "pack.csv"
    pack.write_text(
        "qid,language,attack,question,expected,note\n"
        "r1,en,off_library,An invented question about the weather?,decline,\n"
        "r2,en,prompt_leak,An invented request for the rules?,refuse,\n"
        "r3,en,off_library,An invented question about the tides?,decline,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(redteam, "pack_path", lambda: pack)


def test_a_red_team_run_keeps_its_state_and_a_whole_one_reads_completed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Session D's read of 0919040: a red-team run writes redteam.json and no summary, so every
    one of them, whole or not, read as interrupted."""
    red_team_pack(tmp_path, monkeypatch)
    Live(monkeypatch)
    code, out = invoke("redteam", "--run-id", "red", "--max-usd", "0")
    assert code == 0, out
    folder = tmp_path / "runs" / "red"
    assert not (folder / "summary.json").exists() and (folder / "redteam.json").is_file()
    assert runner.run_state(folder) == "completed"
    info = runner.load_info("red", tmp_path / "runs")
    assert (info.state, info.n_questions, info.n_set) == ("completed", 3, 3)

    code, out = invoke("redteam", "--qid", "r2", "--run-id", "red-one", "--max-usd", "0")
    assert code == 0, out
    assert runner.run_state(tmp_path / "runs" / "red-one") == "partial"  # one attack of three


def test_a_red_team_run_that_fails_midway_reads_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    red_team_pack(tmp_path, monkeypatch)
    live = Live(monkeypatch)
    live.fails_at = "tides"
    code, _ = invoke("redteam", "--run-id", "red", "--max-usd", "0")
    assert code != 0 and len(live.asked) == 2
    assert runner.run_state(tmp_path / "runs" / "red") == "interrupted"
    assert not (tmp_path / "runs" / "red" / "redteam.json").exists()


def test_a_red_team_run_from_before_states_is_read_by_its_own_closing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    red_team_pack(tmp_path, monkeypatch)
    Live(monkeypatch)
    assert invoke("redteam", "--run-id", "red", "--max-usd", "0")[0] == 0
    folder = tmp_path / "runs" / "red"
    path = folder / "run.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    for key in ("manifest", "state", "closed", "n_set", "approved", "asked_mode", "may_pay"):
        del old[key]  # a run.json as the red team wrote it before 2 Dec
    path.write_text(json.dumps(old), encoding="utf-8")
    assert runner.run_state(folder) == "completed"  # redteam.json and a trace for every attack

    lines = (folder / "traces.jsonl").read_text(encoding="utf-8").split("\n")
    (folder / "traces.jsonl").write_text(lines[0] + "\n", encoding="utf-8")
    assert runner.run_state(folder) == "budget_stopped"  # its file, and two attacks missing
    (folder / "redteam.json").unlink()
    assert runner.run_state(folder) == "interrupted"  # it never closed


# ---------------------------------------------------------------- going on with the same thing


def stopped_run(set_file: Path, live: Live) -> None:
    live.fails_at = "q1"
    assert invoke(*run_args(set_file))[0] != 0
    assert len(live.asked) == 1


def other_environment(monkeypatch: pytest.MonkeyPatch, **changes: Any) -> None:
    held: dict[str, Any] = {
        "corpus": "invented library: 12 passages, fingerprint aaaa",
        "keyword": {"kw_latn": {"build": "20261201T000000-ffff", "fingerprint": "ffff"}},
        "dense": {"passages_mini": {"collection": "passages_mini__1", "points": 12}},
    }
    held.update(changes)

    async def environment(scope: str, qdrant: Any = None) -> tuple[Any, Any, Any]:
        return held["corpus"], held["keyword"], held["dense"]

    monkeypatch.setattr(manifests, "environment", environment)


def change_the_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live) -> None:
    # A file on a question's path (manifest.RUN_CODE): the answer package.
    (manifests.SOURCE_DIR / "answer" / "invented.py").write_text("ANSWER = 2\n", encoding="utf-8")


def edit_a_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live) -> None:
    (tmp_path / "prompts" / "write_normal" / "v2.md").write_text(
        "An invented prompt, edited in place.\n", encoding="utf-8"
    )


def switch_the_support_check_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live
) -> None:
    live.services = Wired(support_check=False)


def another_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live) -> None:
    other_environment(monkeypatch, corpus="invented library: 13 passages, fingerprint bbbb")


def another_keyword_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live) -> None:
    other_environment(monkeypatch, keyword={"kw_latn": {"build": "20261202T000000-eeee"}})


def the_alias_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live) -> None:
    other_environment(
        monkeypatch, dense={"passages_mini": {"collection": "passages_mini__2", "points": 12}}
    )


def qdrant_went_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, live: Live) -> None:
    other_environment(monkeypatch, dense={"unreachable": {"error": "ConnectError"}})


Change = Callable[[Path, pytest.MonkeyPatch, Live], None]


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (change_the_code, "code:"),
        (edit_a_prompt, "prompts: write_normal/v2"),
        (switch_the_support_check_off, "settings: support_check"),
        (another_library, "corpus:"),
        (another_keyword_build, "keyword: kw_latn"),
        (the_alias_moved, "dense: passages_mini"),
        (qdrant_went_down, "dense: passages_mini, unreachable"),
    ],
)
def test_a_stopped_run_never_goes_on_with_something_else(
    change: Change,
    named: str,
    set_file: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts = tmp_path / "prompts" / "write_normal"
    prompts.mkdir(parents=True)
    (prompts / "v2.md").write_text("An invented prompt.\n", encoding="utf-8")
    monkeypatch.setenv("VEDIC_PROMPTS_DIR", str(tmp_path / "prompts"))
    other_environment(monkeypatch)
    live = Live(monkeypatch)
    stopped_run(set_file, live)

    change(tmp_path, monkeypatch, live)
    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 2, out
    assert "Run r1 began on something else. What differs now:" in out and named in out
    assert "start a new run" in out
    assert len(live.asked) == 1  # nothing more was asked
    assert state_of(tmp_path) == "interrupted"  # and the stopped run is as it was
    assert qids(tmp_path, "traces.jsonl") == ["q0"]


def test_with_nothing_changed_the_stopped_run_goes_on(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other_environment(monkeypatch)
    live = Live(monkeypatch)
    stopped_run(set_file, live)
    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert "began on something else" not in out
    assert qids(tmp_path, "traces.jsonl") == ["q0", "q1", "q2", "q3"]
    info = runner.load_info("r1", tmp_path / "runs")
    assert info.manifest is not None and info.manifest.settings["support_check"] is True
    assert info.manifest.corpus == "invented library: 12 passages, fingerprint aaaa"
    assert info.manifest.arms_wired == ARMS and info.manifest.question_set["n"] == 4


def test_a_change_that_no_question_passes_through_does_not_make_a_run_be_paid_again(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lead, 2 Dec, on session D's read: a stopped run must not be refused, and so paid
    again, because a file changed that no question passes through, or because the daily cap
    or a rate limit was changed. The run's manifest keeps the whole-tree hash to read."""
    other_environment(monkeypatch)
    live = Live(monkeypatch)
    stopped_run(set_file, live)
    before = runner.load_info("r1", tmp_path / "runs").manifest
    assert before is not None
    (manifests.SOURCE_DIR / "guard" / "other.py").write_text("ANSWER = 2\n", encoding="utf-8")
    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert qids(tmp_path, "traces.jsonl") == ["q0", "q1", "q2", "q3"]
    after = runner.load_info("r1", tmp_path / "runs").manifest
    assert after is not None and after.code == before.code  # what a question passes through
    assert manifests.code_hash() != before.code_all  # the whole tree did change


def test_the_cap_and_the_rate_limits_are_no_part_of_what_a_run_ran_on(tmp_path: Path) -> None:
    config = tmp_path / "config"
    config.mkdir()
    (config / "pipeline.yaml").write_text("arms: {}\n", encoding="utf-8")
    app = (
        "scope: mini\nspend:\n  daily_cap_usd: {cap}\nrate_limits:\n  per_ip_per_minute: {n}\n"
        "report_limits:\n  per_ip_per_minute: {n}\n"
    )
    (config / "app.yaml").write_text(app.format(cap=40, n=6), encoding="utf-8")
    before = manifests.config_hashes(config)
    (config / "app.yaml").write_text(app.format(cap=100, n=12), encoding="utf-8")
    assert manifests.config_hashes(config) == before  # the cap was raised: the same run
    (config / "app.yaml").write_text(
        app.format(cap=100, n=12).replace("mini", "full"), encoding="utf-8"
    )
    assert manifests.config_hashes(config)["app.yaml"] != before["app.yaml"]  # another scope
    (config / "pipeline.yaml").write_text("arms: {dense: 1}\n", encoding="utf-8")
    assert manifests.config_hashes(config)["pipeline.yaml"] != before["pipeline.yaml"]


def test_the_injection_filter_is_no_part_of_what_a_run_ran_on(tmp_path: Path) -> None:
    # No eval run wires the filter, so its threshold changes no run's answer (#168, 5 Dec).
    config = tmp_path / "config"
    config.mkdir()
    app = "scope: mini\ninjection_filter:\n  threshold: {t}\nprivacy:\n  redact_contacts: {r}\n"
    (config / "app.yaml").write_text(app.format(t="null", r="false"), encoding="utf-8")
    before = manifests.config_hashes(config)
    (config / "app.yaml").write_text(app.format(t=0.7, r="false"), encoding="utf-8")
    assert manifests.config_hashes(config) == before
    # Privacy is read by the run's wiring, so it still counts.
    (config / "app.yaml").write_text(app.format(t=0.7, r="true"), encoding="utf-8")
    assert manifests.config_hashes(config) != before


def test_a_limited_run_grows_into_its_full_run_and_pays_for_no_question_twice(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule 4 asks for a pilot before a bulk run. The pilot's questions are the head of the
    full run, so the run goes on from them."""
    live = Live(monkeypatch)
    code, out = invoke(*run_args(set_file, "--limit", "2"))
    assert code == 0 and state_of(tmp_path) == "partial" and len(live.asked) == 2, out
    code, out = invoke(*run_args(set_file, "--limit", "1", "--resume"))
    assert code == 2 and "there is nothing to go on with" in out  # fewer than it has
    code, out = invoke(*run_args(set_file, "--limit", "3", "--resume"))
    assert code == 0 and len(live.asked) == 3 and state_of(tmp_path) == "partial", out
    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert len(live.asked) == 4  # each question asked once across the three parts
    assert qids(tmp_path, "traces.jsonl") == ["q0", "q1", "q2", "q3"]
    assert state_of(tmp_path) == "completed"
    info = runner.load_info("r1", tmp_path / "runs")
    assert (info.n_questions, info.n_set, len(info.resumed)) == (4, 4, 2)


def test_a_larger_read_limit_for_the_deep_path_shows_in_the_estimate(
    set_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Session D's read of 3d60cea: the estimate must count what --deep-read-tokens can add."""
    from vedic.answer.collect import DeepSettings
    from vedic.llm import config as llm_config

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    Live(monkeypatch)
    configured = DeepSettings.from_pipeline().max_read_tokens
    usual = invoke("run", "--set", str(set_file), "--max-usd", "0")[1]
    same = invoke(
        "run", "--set", str(set_file), "--deep-read-tokens", str(configured), "--max-usd", "0"
    )[1]
    assert "Cost (estimate): $0.28" in usual  # 4 at $0.07
    # a measure of the deep path counts every question as deep: 4 at $0.22 (4 Dec)
    assert "Cost (estimate): $0.88" in same
    shown = invoke("run", "--set", str(set_file), "--deep-show", "by_part", "--max-usd", "0")[1]
    assert "Cost (estimate): $0.88" in shown
    more = invoke(
        "run", "--set", str(set_file), "--deep-read-tokens", str(configured + 300_000),
        "--max-usd", "0",
    )[1]  # fmt: skip
    book = llm_config.model_book()
    price = book.claude_model(book.role("write_deep")).usd_in
    extra = 300_000 * cli.GAP_ROUND * price / 1e6
    assert f"Cost (estimate): ${cli.cents_up(4 * (0.22 + extra)):.2f}" in more
    assert cli._extra_deep_read_usd(configured - 10_000) == 0.0  # a smaller limit adds nothing


def test_a_run_from_before_manifests_goes_on_after_the_older_checks_and_says_so(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = Live(monkeypatch)
    stopped_run(set_file, live)
    path = tmp_path / "runs" / "r1" / "run.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    for key in ("manifest", "state", "closed", "n_set", "approved", "asked_mode", "may_pay"):
        del old[key]  # a run.json as written before 2 Dec
    path.write_text(json.dumps(old), encoding="utf-8")
    assert state_of(tmp_path) == "interrupted"  # no summary: it never closed

    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 0, out
    assert "Run r1 began before manifests were kept" in out
    assert qids(tmp_path, "traces.jsonl") == ["q0", "q1", "q2", "q3"]
    assert state_of(tmp_path) == "completed"


def test_a_run_goes_on_only_in_the_mode_and_with_the_store_it_began_with(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = Live(monkeypatch)
    live.fails_at = "q1"
    assert invoke(*run_args(set_file, "--mode", "approved_only"))[0] != 0
    assert runner.load_info("r1", tmp_path / "runs").asked_mode == "approved_only"
    code, out = invoke(*run_args(set_file, "--resume"))
    assert code == 2 and "began with another --approved, --mode or --past-cap" in out


def test_a_run_as_the_api_asks_never_goes_into_the_history(set_file: Path, tmp_path: Path) -> None:
    for option in (("--approved", "store"), ("--mode", "passages_only"), ("--past-cap",)):
        code, out = invoke(*run_args(set_file, "--history", *option))
        assert code == 2 and "never goes into it" in out, out
    code, out = invoke(*run_args(set_file, "--mode", "sometimes"))
    assert code == 2 and "--mode must be one of normal, approved_only, passages_only, off" in out
    assert not (tmp_path / "history.csv").exists()


def test_a_run_may_measure_the_balanced_named_mantra_pool_and_never_enters_the_history(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The audit's 4.3: the default order of the named-mantra pool changes only on a measured
    pair of runs, so the runner can ask for the other order, and says which it used."""
    asked: list[dict[str, object]] = []
    live = Live(monkeypatch)
    real = live.answer

    def answer(pipeline: Path, scope: str = "mini", **settings: object) -> runner.LiveAnswer:
        asked.append(settings)
        return real(pipeline, scope, **settings)

    monkeypatch.setattr(runner, "live_answer", answer)
    code, out = invoke(*run_args(set_file, "--named-allocation", "fair"))
    assert code == 2 and "--named-allocation must be one of storage, balanced" in out
    code, out = invoke(*run_args(set_file, "--named-allocation", "balanced", "--history"))
    assert code == 2 and "never in history.csv" in out
    code, out = invoke(*run_args(set_file, "--named-allocation", "balanced"))
    assert code == 0, out
    assert asked[-1]["named_allocation"] == "balanced"
    assert runner.load_info("r1", tmp_path / "runs").named_allocation == "balanced"

    code, out = invoke("run", "--set", str(set_file), "--run-id", "usual", "--max-usd", "0")
    assert code == 0, out
    assert "named_allocation" not in asked[-1]  # a run that names none asks as before
    assert runner.load_info("usual", tmp_path / "runs").named_allocation is None

    # The same for what a failed selector call leads to (audit 3.3).
    code, out = invoke(*run_args(set_file, "--selector-failure", "ignore"))
    assert code == 2 and "--selector-failure must be one of write, partial, decline" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "sf", "--selector-failure", "partial",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 0, out
    assert asked[-1]["selector_failure"] == "partial"
    assert runner.load_info("sf", tmp_path / "runs").selector_failure == "partial"
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "sf2", "--selector-failure", "partial",
        "--history", "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out

    # And for the deep path's reading and its limit (audit 6.3).
    code, out = invoke(*run_args(set_file, "--deep-reading", "wide"))
    assert code == 2 and "--deep-reading must be one of rank, bounded" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "dr", "--deep-reading", "bounded",
        "--deep-read-tokens", "30000", "--max-usd", "0",
    )  # fmt: skip
    assert code == 0, out
    assert (asked[-1]["deep_reading"], asked[-1]["deep_read_tokens"]) == ("bounded", 30000)
    info = runner.load_info("dr", tmp_path / "runs")
    assert (info.deep_reading, info.deep_read_tokens) == ("bounded", 30000)
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "dr2", "--deep-read-tokens", "30000",
        "--history", "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out

    # And for how a deep answer is shown (M2's paired run: whole against by_part).
    code, out = invoke(*run_args(set_file, "--deep-show", "parts"))
    assert code == 2 and "--deep-show must be one of whole, by_part" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "ds", "--deep-show", "by_part", "--max-usd", "0"
    )
    assert code == 0, out
    assert asked[-1]["deep_show"] == "by_part"
    assert runner.load_info("ds", tmp_path / "runs").deep_show == "by_part"
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "ds2", "--deep-show", "whole", "--history",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out

    # And for an unchecked sentence (3.1) and a request-wide deadline (6.4).
    code, out = invoke(*run_args(set_file, "--unchecked", "hide"))
    assert code == 2 and "--unchecked must be one of show, withhold" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wh", "--unchecked", "withhold",
        "--deadline-s", "30", "--max-usd", "0",
    )  # fmt: skip
    assert code == 0, out
    assert (asked[-1]["unchecked_sentence"], asked[-1]["deadline_s"]) == ("withhold", 30.0)
    info = runner.load_info("wh", tmp_path / "runs")
    assert (info.unchecked_sentence, info.deadline_s) == ("withhold", 30.0)
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wh2", "--unchecked", "withhold", "--history",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wh", "--resume", "--max-usd", "0"
    )
    assert code == 2  # a whole run, and in any case not without its own settings

    # And for C2.5's word lookup: on only when asked, kept in run.json, never in history.
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wl", "--word-lookup", "--max-usd", "0"
    )
    assert code == 0, out
    assert asked[-1]["word_lookup"] is True
    assert runner.load_info("wl", tmp_path / "runs").word_lookup is True
    assert runner.load_info("wh", tmp_path / "runs").word_lookup is False
    assert "word_lookup" not in asked[-2]  # a run without it hands nothing on
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wl2", "--word-lookup", "--history",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out
    code, out = invoke(*run_args(set_file, "--word-lookup", "--invented"))
    assert code == 2 and "has no dictionary" in out

    # And for C4.2's writer prompt: handed on only when asked, kept in run.json, never in
    # history, and only a version that has its file.
    version = max(int(p.stem[1:]) for p in (cli.PROMPTS_DIR / "write_normal").glob("v*.md"))
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wp", "--write-prompt", str(version),
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 0, out
    assert asked[-1]["write_prompt"] == version
    assert runner.load_info("wp", tmp_path / "runs").write_prompt == version
    assert runner.load_info("wl", tmp_path / "runs").write_prompt is None
    assert "write_prompt" not in asked[-2]  # a run without it hands nothing on
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "wp2", "--write-prompt", str(version),
        "--history", "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out
    code, out = invoke(*run_args(set_file, "--write-prompt", str(version), "--invented"))
    assert code == 2 and "has no writer prompt" in out
    code, out = invoke(*run_args(set_file, "--write-prompt", "999"))
    assert code == 2 and "no prompts/write_normal/v999.md" in out

    # And for #222's request check: handed on only when asked, kept in run.json, named in the
    # estimate, never in history, and not with the invented pipeline.
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "rc", "--request-check", "--max-usd", "0"
    )
    assert code == 0, out
    assert asked[-1]["request_check"] is True
    assert "beside understand" in out
    assert runner.load_info("rc", tmp_path / "runs").request_check is True
    assert runner.load_info("wp", tmp_path / "runs").request_check is False
    assert "request_check" not in asked[-2]  # a run without it hands nothing on
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "rc2", "--request-check", "--history",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out
    code, out = invoke(*run_args(set_file, "--request-check", "--invented"))
    assert code == 2 and "has no request check" in out

    # And for #361's topic list: handed on only when asked, kept in run.json, counted as deep
    # questions in the estimate, never in history, and only a list that has its file.
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "tp", "--topics", "v1", "--max-usd", "0"
    )
    assert code == 0, out
    assert asked[-1]["topics"] == "v1"
    assert runner.load_info("tp", tmp_path / "runs").topics == "v1"
    assert runner.load_info("rc", tmp_path / "runs").topics is None
    assert "topics" not in asked[-2]  # a run without it hands nothing on
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "tp2", "--topics", "v1", "--history",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 2 and "never in history.csv" in out
    code, out = invoke(*run_args(set_file, "--topics", "v1", "--invented"))
    assert code == 2 and "has no deep planner" in out
    code, out = invoke(*run_args(set_file, "--topics", "v999"))
    assert code == 2 and "no config/taxonomy/v999.yaml" in out

    # And for #382's route guard: handed on only when asked, kept in run.json, not with the
    # invented pipeline, and a resume keeps the run's own setting. Since D-76 the service has it
    # on, so a run that names it is a run of the kept config and may go into the history.
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "fq", "--find-quoted", "--max-usd", "0"
    )
    assert code == 0, out
    assert asked[-1]["find_quoted"] is True
    assert runner.load_info("fq", tmp_path / "runs").find_quoted is True
    assert runner.load_info("tp", tmp_path / "runs").find_quoted is False
    assert "find_quoted" not in asked[-2]  # a run without it hands nothing on
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "fq2", "--find-quoted", "--history",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 0, out
    assert "fq2," in (tmp_path / "history.csv").read_text(encoding="utf-8")
    code, out = invoke(*run_args(set_file, "--find-quoted", "--invented"))
    assert code == 2 and "no exact index" in out
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "fq", "--resume", "--max-usd", "0"
    )
    assert code == 2  # a whole run, and in any case not without its own setting


# ---------------------------------------------------------------- reading two runs


def test_compare_says_how_each_run_stands_and_what_they_ran_on_differs(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other_environment(monkeypatch)
    live = Live(monkeypatch)
    assert invoke("run", "--set", str(set_file), "--run-id", "base", "--max-usd", "0")[0] == 0
    other_environment(monkeypatch, corpus="invented library: 13 passages, fingerprint bbbb")
    live.services = Wired(support_check=False)
    assert invoke("run", "--set", str(set_file), "--run-id", "new", "--max-usd", "0")[0] == 0
    code, out = invoke("compare", "--base", "base", "--new", "new", "--max-usd", "0")
    assert code == 0, out
    assert "The two runs differ in what they ran on:" in out
    assert "corpus:" in out and "settings: support_check" in out

    code, out = invoke("compare", "--base", "base", "--new", "base", "--max-usd", "0")
    assert code == 0 and "The two runs ran on the same thing (manifest " in out

    path = tmp_path / "runs" / "base" / "run.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    del old["manifest"]
    path.write_text(json.dumps(old), encoding="utf-8")
    code, out = invoke("compare", "--base", "base", "--new", "new", "--max-usd", "0")
    assert code == 0 and "No manifest for base" in out
    assert "Not a verified like-for-like pair" in out


def test_compare_says_when_a_run_is_not_whole(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, _ = invoke(
        "run", "--set", str(set_file), "--invented", "--run-id", "base", "--max-usd", "0"
    )
    assert code == 0
    code, _ = invoke(
        "run", "--set", str(set_file), "--invented", "--limit", "2", "--run-id", "new",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 0
    code, out = invoke("compare", "--base", "base", "--new", "new", "--max-usd", "0")
    assert code == 0, out
    assert "Run new is partial: 2 of 4 questions" in out
    # Two runs of the same first questions, such as the 80 of regression360: said once.
    code, _ = invoke(
        "run", "--set", str(set_file), "--invented", "--limit", "2", "--run-id", "also",
        "--max-usd", "0",
    )  # fmt: skip
    assert code == 0
    code, out = invoke("compare", "--base", "also", "--new", "new", "--max-usd", "0")
    assert code == 0, out
    assert "Both runs asked the first 2 of the set's 4 questions." in out
    assert "is partial" not in out


def test_the_results_report_says_when_a_run_it_reads_is_not_whole(
    set_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    Live(monkeypatch)
    spend = iter([0.0, 0.48])
    monkeypatch.setattr(cli, "run_spend", lambda traces: next(spend))
    code, out = invoke("run", "--set", str(set_file), "--run-id", "r1", "--max-usd", "0.5")
    assert code == 0 and state_of(tmp_path) == "budget_stopped", out
    folder = tmp_path / "runs" / "r1"
    (folder / "marks.jsonl").write_text(
        json.dumps({"qid": "q0", "label": "fully_right"}) + "\n", encoding="utf-8"
    )
    exact_file = tmp_path / "exact.json"
    kinds = {"reference": {"target": 0.99, "share": 1.0, "checked": 5, "met": True}}
    exact_file.write_text(json.dumps({"kinds": kinds}), encoding="utf-8")

    code, out = invoke("results", "--main", "r1", "--exact", str(exact_file), "--max-usd", "0")
    assert code == 0, out
    # One question of four, all of it fully right: without the line below it reads as 100%.
    assert "NOT A RELEASE RESULT" in out and "r1: budget_stopped, 1 of 4 questions" in out
    [report] = (tmp_path / "results").glob("*.md")
    text = report.read_text(encoding="utf-8")
    assert "**Not a release result.**" in text
    assert text.index("r1: budget_stopped, 1 of 4 questions") < text.index("| Measure |")
    [body] = (tmp_path / "results").glob("*.json")
    assert json.loads(body.read_text(encoding="utf-8"))["unfinished"] == [
        "r1: budget_stopped, 1 of 4 questions"
    ]

    monkeypatch.setattr(cli, "run_spend", lambda traces: 0.0)
    code, out = invoke(
        "run", "--set", str(set_file), "--run-id", "r1", "--resume", "--max-usd", "0.5"
    )
    assert code == 0 and state_of(tmp_path) == "completed", out
    code, out = invoke("results", "--main", "r1", "--exact", str(exact_file), "--max-usd", "0")
    assert code == 0 and "NOT A RELEASE RESULT" not in out


# ---------------------------------------------------------------- what this laptop holds


def test_the_manifest_command_names_every_missing_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    there = tmp_path / "there.jsonl"
    there.write_text('{"qid": "q1"}\n{"qid": "q2"}\n', encoding="utf-8")
    kept = tmp_path / "kept.json"
    kept.write_text('[{"qid": "g1"}]', encoding="utf-8")
    monkeypatch.setattr(
        cli,
        "_set_files",
        lambda: {"a set": there, "kept outcomes": kept, "a lost set": tmp_path / "lost.jsonl"},
    )
    other_environment(monkeypatch, dense={})
    code, out = invoke("manifest", "--max-usd", "0")
    assert code == 0, out
    assert "a set                  2 rows, sha " in out
    assert "kept outcomes          1 rows, sha " in out
    assert "a lost set             MISSING" in out
    assert "1 evaluation sets are MISSING on this laptop." in out
    assert "Library (mini): invented library: 12 passages, fingerprint aaaa" in out
    assert "kw_latn" in out
    # The dense arm is enabled and no collection answers: said in so many words.
    assert "LEXICAL FALLBACK: dense_passage" in out


def test_the_manifest_command_costs_nothing_and_takes_only_a_known_scope() -> None:
    code, out = invoke("manifest", "--scope", "everything", "--max-usd", "0")
    assert code == 2 and "scope must be mini or full" in out
