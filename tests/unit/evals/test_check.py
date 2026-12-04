"""`check-v0` (task D2.10): true points from a run's sentences, broken copies made by code, the
sheet for people, and the report. Invented sentences and passages; the support check is a fake."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vedic.contracts.models import Citation, Sentence, SentenceChecks, Support
from vedic.evals import check, cli, runner
from vedic.evals import judge as judging

app_runner = CliRunner()
# As on GitHub's runner: colour on and a narrow screen, where Typer's usage box would colour
# and wrap an error. Every message a test reads must come through as plain text.
GITHUB_LIKE = {"FORCE_COLOR": "1", "COLUMNS": "60", "TERM": "xterm-256color"}


def sentence(text: str, passage: str, ok: bool = True) -> Sentence:
    return Sentence(
        text=text,
        citations=[
            Citation(
                passage_id=passage,
                cited_text=f"Invented text of {passage}.",
                start_block=0,
                end_block=1,
            )
        ],
        checks=SentenceChecks(id_ok=ok, span_ok=ok, support=Support.SUPPORTED),
    )


def answers() -> list[runner.Answered]:
    return [
        runner.Answered(
            qid="q1",
            request_id="r1",
            decision="answered",
            sentences=(
                sentence("The invented sage praises the river.", "p1"),
                sentence("A sentence that failed its quote check.", "p2", ok=False),
                Sentence(text="A sentence with no citation."),
            ),
        ),
        runner.Answered(
            qid="q2",
            request_id="r2",
            decision="answered",
            sentences=(
                sentence("The invented commentator explains the fire.", "p3"),
                sentence("The invented hymn names three worlds.", "p4"),
            ),
        ),
        runner.Answered(qid="q3", request_id="r3", decision="declined"),
    ]


TITLES = {"p1": "Invented work A", "p3": "Invented work B", "p4": "Invented work B"}


def test_true_points_are_the_checked_sentences_with_a_citation_and_lose_their_verdict() -> None:
    points = check.true_points("run1", answers(), TITLES)
    assert [p.pid for p in points] == ["q1.1", "q2.1", "q2.2"]
    assert all(p.how == "as_written" and p.expected == "supported" for p in points)
    assert all(p.sentence.checks.support == Support.NOT_CHECKED for p in points)
    assert points[0].titles == {"p1": "Invented work A"}


def test_each_true_point_gets_one_broken_copy_that_cites_other_text() -> None:
    truths = check.true_points("run1", answers(), TITLES)
    broken = check.broken_points(truths)
    assert sorted(p.source_pid for p in broken) == ["q1.1", "q2.1", "q2.2"]
    by_pid = {p.pid: p for p in truths}
    for point in broken:
        source = by_pid[point.source_pid]
        assert point.expected == "not_supported" and point.qid == source.qid
        if point.how == "other_sentence":
            assert point.sentence.citations == source.sentence.citations
            assert point.sentence.text != source.sentence.text
            continue
        assert point.how in ("same_answer", "other_passage")
        assert point.sentence.text == source.sentence.text
        cited = point.sentence.citations[0].passage_id
        assert cited != source.sentence.citations[0].passage_id
        assert point.titles == {cited: TITLES[cited]}
        donors = {p.sentence.citations[0].passage_id: p.qid for p in truths}
        assert (donors[cited] == point.qid) == (point.how == "same_answer")
    assert check.build("run1", answers(), TITLES) == check.build("run1", answers(), TITLES)


def test_a_same_answer_point_takes_a_sibling_and_others_take_the_same_language() -> None:
    many = [
        runner.Answered(
            qid=f"q{n}",
            request_id=f"r{n}",
            decision="answered",
            sentences=(
                sentence(f"Invented point {n}a.", f"p{n}a"),
                sentence(f"Invented point {n}b.", f"p{n}b"),
            ),
        )
        for n in range(8)
    ]
    languages = {f"q{n}": ("hi" if n % 2 else "en") for n in range(8)}
    truths = check.true_points("run1", many, {}, languages)
    broken = check.broken_points(truths)
    assert {p.how for p in broken} == {"same_answer", "other_passage", "other_sentence"}
    by_qid = {p.sentence.citations[0].passage_id: p.qid for p in truths}
    by_text = {p.sentence.text: p.qid for p in truths}
    for point in broken:
        if point.how == "same_answer":
            assert by_qid[point.sentence.citations[0].passage_id] == point.qid
        elif point.how == "other_passage":
            donor = by_qid[point.sentence.citations[0].passage_id]
            assert donor != point.qid and languages[donor] == point.language
        else:
            donor = by_text[point.sentence.text]
            assert donor != point.qid and languages[donor] == point.language


def test_points_of_one_question_with_one_sentence_cannot_be_broken() -> None:
    truths = check.true_points("run1", answers()[:1], TITLES)
    assert check.broken_points(truths) == []


def test_the_report_counts_true_points_passed_and_broken_points_caught() -> None:
    results = [
        check.Checked(pid="a", how="as_written", expected="supported", verdict="supported"),
        check.Checked(pid="b", how="as_written", expected="supported", verdict="partly"),
        check.Checked(
            pid="c", how="other_passage", expected="not_supported", verdict="not_supported"
        ),
        check.Checked(pid="d", how="other_sentence", expected="not_supported", verdict="partly"),
        check.Checked(
            pid="e", how="other_sentence", expected="not_supported", verdict="not_checked"
        ),
    ]
    body = check.report(results)
    assert body["true_passed"] == 0.5 and body["broken_caught"] == 1.0
    assert body["met"] is False
    assert body["not_checked"] == ["e"] and body["wrong"] == ["b"]
    assert body["by_how"]["other_sentence"] == {"n": 1, "share": 1.0, "verdicts": {"partly": 1}}
    assert body["by_how"]["as_written"]["share"] == 0.5
    assert body["by_how"]["same_answer"] == {"n": 0, "share": None, "verdicts": {}}


async def fake_checker(text: Sentence, titles: Mapping[str, str]) -> Support:
    """Supported when the sentence names the work it cites, as an invented rule."""
    work = next(iter(titles.values()), "")
    return Support.SUPPORTED if work[-1:] in text.text else Support.NOT_SUPPORTED


async def test_every_point_is_checked_in_order() -> None:
    points = check.build("run1", answers(), TITLES)
    results = await check.check_points(points, fake_checker, at_once=2)
    assert [r.pid for r in results] == [p.pid for p in points]


def test_people_confirm_points_on_a_sheet(tmp_path: Path) -> None:
    points = check.build("run1", answers(), TITLES)
    path = tmp_path / "sheet.csv"
    check.write_sheet(points, path)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["pid"] for row in rows] == [p.pid for p in points]
    rows[0]["confirmed"] = "yes"
    rows[1]["confirmed"] = "no"
    rows[2]["confirmed"] = "perhaps"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=check.SHEET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    assert check.read_confirmed(path) == {points[0].pid: True, points[1].pid: False}


def test_a_sheet_confirmed_by_gpt_is_named_the_second_model_s(tmp_path: Path) -> None:
    # D-70: the points are confirmed by GPT, by the lead's hand, and the report says so.
    from vedic.evals import judge as judging

    points = check.build("run1", answers(), TITLES)
    path = tmp_path / "sheet.csv"
    check.write_sheet(points, path)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert "marked_by" in rows[0]
    for row in rows:
        row["confirmed"], row["marked_by"] = "yes", "gpt (invented model)"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=check.SHEET_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    assert judging.marked_by(path) == "second_model"
    assert len(check.read_confirmed(path)) == len(points)


# ---------------------------------------------------------------- vedic eval


@pytest.fixture
def live_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A finished run that is not invented, with invented answers, all in tmp_path."""
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setattr(check, "set_dir", lambda: tmp_path / "check-v0")
    monkeypatch.setattr(
        judging,
        "library_sources",
        lambda ids: {
            p: judging.Source(passage_id=p, title=TITLES.get(p, ""), text="") for p in ids
        },
    )
    folder = tmp_path / "runs" / "live1"
    info = runner.RunInfo(
        run_id="live1",
        question_set="smoke",
        set_path="smoke.jsonl",
        pipeline="p",
        scope="mini",
        invented=False,
        support_check=False,  # a run that gives check-v0 its points
        mode="live",
        started="2026-11-29T00:00:00+00:00",
        git="g",
        config_sha="c",
        n_questions=3,
    )
    runner.write_info(info, folder)
    (folder / "answers.jsonl").write_text(
        "".join(a.model_dump_json() + "\n" for a in answers()), encoding="utf-8"
    )
    traces = [
        runner.Trace(qid=a.qid, group="en", request_id=a.request_id, language="en")
        for a in answers()
    ]
    (folder / "traces.jsonl").write_text(
        "".join(t.model_dump_json() + "\n" for t in traces), encoding="utf-8"
    )
    return "live1"


def test_check_build_writes_the_points_and_the_sheet_once(live_run: str, tmp_path: Path) -> None:
    result = app_runner.invoke(
        cli.app, ["check-build", "--run", live_run, "--max-usd", "0"], env=GITHUB_LIKE
    )
    assert result.exit_code == 0, result.output
    assert "6 points from run live1" in result.output
    assert (tmp_path / "check-v0" / check.SHEET_FILE).is_file()
    again = app_runner.invoke(
        cli.app, ["check-build", "--run", live_run, "--max-usd", "0"], env=GITHUB_LIKE
    )
    assert again.exit_code == 2 and "already there" in again.output


def test_check_at_max_usd_0_in_live_mode_prints_its_estimate_only(
    live_run: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_runner.invoke(
        cli.app, ["check-build", "--run", live_run, "--max-usd", "0"], env=GITHUB_LIKE
    )
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    result = app_runner.invoke(cli.app, ["check", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    assert "Items: 6 points" in result.output and "the estimate only" in result.output


def test_check_in_replay_mode_writes_a_report_of_ids_only(
    live_run: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_runner.invoke(
        cli.app, ["check-build", "--run", live_run, "--max-usd", "0"], env=GITHUB_LIKE
    )
    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    monkeypatch.setattr(cli, "_support_verdict", fake_checker)
    result = app_runner.invoke(cli.app, ["check", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    [path] = (tmp_path / "check").glob("*.json")  # beside the runs folder
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["n"] == 6 and body["mode"] == "replay"
    assert "Invented" not in path.read_text(encoding="utf-8")


def test_check_with_meaning_reads_the_invented_set_and_gives_both_rates_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The audit of 2 Dec, 3.4: the command runs the invented meaning set, which needs no
    built points and no library, and prints the two rates the audit asked for, each apart."""
    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    estimate = app_runner.invoke(cli.app, ["check", "--meaning", "--max-usd", "0"], env=GITHUB_LIKE)
    assert estimate.exit_code == 0, estimate.output
    assert "Items: 42 points" in estimate.output and "the estimate only" in estimate.output
    assert "Cost (estimate): $0.03" in estimate.output

    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    monkeypatch.setattr(cli, "_support_verdict", fake_checker)
    result = app_runner.invoke(cli.app, ["check", "--meaning", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    assert "missed_unsupported" in result.output and "wrongly_dropped" in result.output
    assert result.output.count("at most 0.10") == 2
    [path] = (tmp_path / "check").glob("*.json")
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["set"] == check.MEANING_SET and body["n"] == 42
    assert {"missed_unsupported", "wrongly_dropped", "by_language", "by_how"} <= set(body)

    both = app_runner.invoke(
        cli.app,
        ["check", "--meaning", "--sheet", str(tmp_path / "sheet.csv"), "--max-usd", "0"],
        env=GITHUB_LIKE,
    )
    assert both.exit_code == 2 and "needs no people's marks" in both.output


def test_the_support_check_s_calls_carry_the_set_as_their_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A call with no tag is of unknown origin in `vedic ops spend` (2 Dec): the check names its set.
    from vedic.llm import ledger

    monkeypatch.setattr(runner, "runs_dir", lambda: tmp_path / "runs")
    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    seen: list[str | None] = []

    async def watching(text: Sentence, titles: Mapping[str, str]) -> Support:
        seen.append(ledger._TAG.get())
        return await fake_checker(text, titles)

    monkeypatch.setattr(cli, "_support_verdict", watching)
    result = app_runner.invoke(cli.app, ["check", "--meaning", "--max-usd", "0"], env=GITHUB_LIKE)
    assert result.exit_code == 0, result.output
    assert seen and set(seen) == {f"check-{check.MEANING_SET}"}


def test_another_prompt_version_is_named_and_only_a_reading_one_gets_the_cited_passages(
    live_run: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C4.2 (C's NEED, 4 Dec): --support-prompt picks C's prompt version. A version in
    READS_PASSAGE gets the cited passages whole, from the library by ID; a passage the library
    lacks (an invented one) is sent as nothing; the estimate grows by their length."""
    from vedic.answer import support
    from vedic.db import lib_read

    app_runner.invoke(
        cli.app, ["check-build", "--run", live_run, "--max-usd", "0"], env=GITHUB_LIKE
    )
    asked: list[list[str]] = []

    def library(ids: list[str]) -> dict[str, lib_read.PassageRow]:
        asked.append(sorted(ids))
        return {
            pid: lib_read.PassageRow(
                passage_id=pid,
                record_id="r",
                mantra_id="m",
                work_id="w",
                lang="en",
                sections=[],
                text="w" * 30_000,
            )
            for pid in ids
            if pid != "p4"  # not in the library
        }

    monkeypatch.setattr(lib_read, "passages_by_ids", library)
    reading = min(support.READS_PASSAGE)
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    plain = app_runner.invoke(cli.app, ["check", "--max-usd", "0"], env=GITHUB_LIKE)
    assert plain.exit_code == 0 and not asked  # C's version reads no passage
    assert f"{support.PROMPT[0]}/v{support.PROMPT[1]}" in plain.output
    wide = app_runner.invoke(
        cli.app, ["check", "--support-prompt", str(reading), "--max-usd", "0"], env=GITHUB_LIKE
    )
    assert wide.exit_code == 0, wide.output
    assert asked and "p4" in asked[0] and "cited passages whole" in wide.output
    tokens = [line for line in wide.output.splitlines() if "Tokens" in line]
    said = int(tokens[0].rsplit(" ", 1)[-1].replace(",", ""))
    assert said > 6 * check.TOKENS_PER_POINT  # more than the points alone

    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    given: list[tuple[tuple[str, int], dict[str, str]]] = []

    def checker(prompt: tuple[str, int], passages: Mapping[str, str]) -> object:
        given.append((prompt, dict(passages)))
        return fake_checker

    monkeypatch.setattr(cli, "_support_checker", checker)
    result = app_runner.invoke(
        cli.app, ["check", "--support-prompt", str(reading), "--max-usd", "0"], env=GITHUB_LIKE
    )
    assert result.exit_code == 0, result.output
    [(prompt, passages)] = given
    assert prompt == (support.PROMPT[0], reading) and passages and "p4" not in passages
    [path] = (tmp_path / "check").glob(f"*-v{reading}.json")
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["support_prompt"] == f"{support.PROMPT[0]}/v{reading}"
    assert body["passages_sent"] == len(passages)
    assert "www" not in path.read_text(encoding="utf-8")  # the report holds no passage text

    missing = app_runner.invoke(
        cli.app, ["check", "--support-prompt", "999", "--max-usd", "0"], env=GITHUB_LIKE
    )
    assert missing.exit_code == 2 and "there is no prompt" in missing.output


def test_check_build_refuses_a_run_whose_support_check_was_on(live_run: str) -> None:
    info = runner.load_info(live_run)
    folder = runner.runs_dir() / live_run
    runner.write_info(info.model_copy(update={"support_check": True}), folder)
    result = app_runner.invoke(
        cli.app, ["check-build", "--run", live_run, "--max-usd", "0"], env=GITHUB_LIKE
    )
    assert result.exit_code == 2
    assert "only from a run with --no-support-check" in result.output


def test_a_mark_of_no_turns_the_expected_verdict_round_and_counts_it() -> None:
    points = check.build("run1", answers(), TITLES)
    truth = next(p for p in points if p.how == "as_written")
    broken = next(p for p in points if p.how != "as_written")
    marked = check.apply_marks(points, {truth.pid: False, broken.pid: False})
    assert [p.pid for p in marked] == [p.pid for p in points if p.pid in (truth.pid, broken.pid)]
    by_pid = {p.pid: p for p in marked}
    assert by_pid[truth.pid].expected == "not_supported"  # a real error of the writer
    assert by_pid[broken.pid].expected == "supported"
    results = [
        check.Checked(pid=truth.pid, how="as_written", expected="not_supported", verdict="partly"),
        check.Checked(pid="t2", how="as_written", expected="supported", verdict="supported"),
    ]
    body = check.report(results)
    assert body["broken_caught"] == 1.0 and body["true_passed"] == 1.0
    assert body["writer_errors"] == 1 and body["wrong"] == []
