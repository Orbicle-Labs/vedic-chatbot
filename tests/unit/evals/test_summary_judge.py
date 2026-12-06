"""D-78's measure (f): the judge of the summaries on top. Invented statements and summaries
only; no model is called and no library is read."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vedic.answer.summary import SummarySentence
from vedic.contracts.models import Citation, Sentence
from vedic.evals import summary_judge as sj


def statement(text: str, passage_id: str) -> Sentence:
    citation = Citation(passage_id=passage_id, cited_text="lamp", start_block=0, end_block=1)
    return Sentence(text=text, citations=[citation])


CASE = sj.SummaryCase(
    qid="q1",
    question="When is the invented lamp lit?",
    language="en",
    deep=False,
    statements=(
        statement("The first invented teacher lights the lamp at dawn.", "p1"),
        statement("The second invented teacher keeps it lit <all day>.", "p2"),
        statement("Both invented teachers tie it to the waking of the water.", "p1"),
    ),
    summary=(
        SummarySentence(text="Two invented teachers light the lamp at dawn.", rests_on=(1, 3)),
        SummarySentence(text="One of them keeps it <lit> all day.", rests_on=(2,)),
    ),
)
TITLES = {"p1": "The Zorvexian Gloss", "p2": "Another Invented Work"}


def marks(*sentences: tuple[int, bool, bool, bool], **whole: Any) -> sj.SummaryMarks:
    return sj.SummaryMarks(
        sentences=[
            sj.SentenceMarks(n=n, faithful=f, owners_kept=o, views_apart=v)
            for n, f, o, v in sentences
        ],
        coverage=whole.get("coverage", "all"),
        language_right=whole.get("language_right", True),
        reason="An invented reason.",
    )


GOOD = ((1, True, True, True), (2, True, True, True))


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (marks(*GOOD), "right"),
        (marks(*GOOD, coverage="most"), "right"),
        (marks((1, True, True, True), (2, False, True, True)), "wrong"),
        (marks((1, True, False, True), (2, True, True, True)), "wrong"),
        (marks(*GOOD, coverage="misses_main"), "wrong"),
        (marks(*GOOD, language_right=False), "wrong"),
        (marks((1, True, True, True)), "unjudged"),  # a sentence left unmarked
        (marks((1, True, True, True), (1, True, True, True)), "unjudged"),  # one marked twice
        (marks((1, True, True, True), (3, True, True, True)), "unjudged"),
        (None, "unjudged"),
    ],
)
def test_code_labels_a_summary_and_never_calls_an_incomplete_verdict_right(
    given: sj.SummaryMarks | None, expected: str
) -> None:
    assert sj.label(given, 2) == expected


def test_the_judge_reads_the_summary_step_s_message_and_then_the_summary() -> None:
    from vedic.answer import summary as summary_step

    message = sj.user_message(CASE, TITLES)
    sent = summary_step.user_message(
        CASE.question, CASE.statements, TITLES, language="en", script="Latn", deep=False
    )
    *seen, write_in = sent.split("\n")
    assert write_in.startswith(sj.WRITE_IN)  # the step's last line tells the writer only
    assert message.startswith("\n".join(seen) + "\n<summary>")  # what the step saw, but that
    assert sj.WRITE_IN not in message  # the judge reads the language from the answer tag
    assert '<sentence n="1" rests_on="1,3">' in message
    assert '<sentence n="2" rests_on="2">One of them keeps it &lt;lit&gt; all day.' in message
    assert message.endswith("</summary>")


def test_two_answers_with_the_same_message_are_marked_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sj, "_model_id", lambda: "model-invented")
    twin = CASE.model_copy(update={"qid": "q2"})
    batch, qids = sj.items([CASE, twin], TITLES)
    assert len(batch) == 1 and list(qids.values()) == [["q1", "q2"]]


async def test_the_batch_is_submitted_once_and_resumed_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sj, "_model_id", lambda: "model-invented")
    submitted: list[int] = []

    async def submit(role: str, prompt: Any, items: Any, *, schema: Any) -> Any:
        assert (role, prompt, schema) == ("judge", sj.PROMPT, sj.SummaryMarks)
        submitted.append(len(items))
        return SimpleNamespace(job_id="job-invented")

    async def poll(job_id: str) -> Any:
        return SimpleNamespace(status="ended")

    async def fetch(job_id: str) -> list[str]:
        return ["the results"]

    key = sj.items([CASE], TITLES)[0][0].key
    monkeypatch.setattr(sj, "submit_batch", submit)
    monkeypatch.setattr(sj, "poll_batch", poll)
    monkeypatch.setattr(sj, "fetch_batch", fetch)
    monkeypatch.setattr(sj, "parse_results", lambda results, schema: {key: marks(*GOOD)})
    first = await sj.judge_summaries([CASE], TITLES, tmp_path)
    again = await sj.judge_summaries([CASE], TITLES, tmp_path)
    assert submitted == [1]  # rule 10: the second call resumes, it never pays twice
    assert first == again == {"q1": marks(*GOOD)}
    assert (tmp_path / sj.JOB_FILE).exists()


def test_the_shares_count_labels_coverage_and_the_marks_that_failed(tmp_path: Path) -> None:
    marked = sj.label_all(
        [CASE, CASE.model_copy(update={"qid": "q2"}), CASE.model_copy(update={"qid": "q3"})],
        {
            "q1": marks(*GOOD),
            "q2": marks((1, True, True, True), (2, False, False, True), coverage="most"),
        },
    )
    shares = sj.shares(marked)
    assert (shares["right"], shares["wrong"], shares["unjudged"]) == (1, 1, 1)
    assert shares["right_share"] == 0.5
    assert shares["coverage"] == {"all": 1, "most": 1}
    assert shares["sentences_failed"] == {"faithful": 1, "owners_kept": 1}
    sj.write_marks(marked, tmp_path)
    written = (tmp_path / sj.MARKS_FILE).read_text(encoding="utf-8")
    assert "lamp" not in written  # marks and reasons only, never a statement or a summary


def test_a_run_made_without_the_summary_has_nothing_to_judge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typer.testing import CliRunner

    from vedic.evals import cli, runner

    monkeypatch.setattr(runner, "load_info", lambda run: SimpleNamespace(summary=False))
    result = CliRunner().invoke(cli.app, ["judge-summary", "--run", "r1", "--max-usd", "0"])
    assert result.exit_code == 2 and "without --summary" in result.output


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_titles(v) for k, v in value.items() if k != "title"}
    if isinstance(value, list):
        return [_drop_titles(v) for v in value]
    return value


def test_the_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    from vedic.core.config import REPO_ROOT
    from vedic.llm.claude import build_request

    request = build_request(
        model_id="invented", max_tokens=1, effort=None, system="", user="", schema=sj.SummaryMarks
    )
    sent = _drop_titles(request["output_config"]["format"]["schema"])
    saved = REPO_ROOT / "prompts" / sj.PROMPT.name / "schema.json"
    assert sent == json.loads(saved.read_text(encoding="utf-8"))
    assert sent["additionalProperties"] is False


def test_the_judge_prompt_loads_in_nfc_and_holds_no_message() -> None:
    from vedic.llm.prompts import load_prompt

    text = load_prompt(sj.PROMPT).text
    assert unicodedata.is_normalized("NFC", text)
    assert "<statement" not in text and "<sentence" not in text  # they come in the message
